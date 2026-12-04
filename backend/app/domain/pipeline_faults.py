"""Telemetry Pipeline Fault Detectors (backend/app/domain/pipeline_faults.py)

Pure rules over what the three telemetry backends hold (R7). No DB, no HTTP: the application layer passes plain
rows (spans, metric points, ingest receipts) in and gets findings out.

Full Flow:
  STEP 1: Broken traceparent (R7, R9) — orphan CLIENT spans and SERVER spans parented across trace ids
  STEP 2: Split tail sampler (R7) — error traces stored with missing parents, or split across Collectors
  STEP 3: Dropped exemplars (R7, R9) — exemplar trace ids that join no stored trace, or metrics whose exemplars vanished
  STEP 4: Collector outage (R7, R13) — a hole in every signal = labelled degraded window; counters counted once
"""

from __future__ import annotations

import itertools

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

SPAN_KIND_SERVER = 2
SPAN_KIND_CLIENT = 3
STATUS_ERROR = 2


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def index_spans_by_trace(spans: list[dict]) -> dict[str, dict[str, dict]]:
    """Return {trace_id: {span_id: span}} for the given span rows."""
    traces: dict[str, dict[str, dict]] = {}
    for span in spans:
        traces.setdefault(span["trace_id"], {})[span["span_id"]] = span
    return traces


def index_spans_by_id(spans: list[dict]) -> dict[str, list[dict]]:
    """Return {span_id: [spans]} across all traces (a span id can repeat only when propagation is broken)."""
    by_id: dict[str, list[dict]] = {}
    for span in spans:
        by_id.setdefault(span["span_id"], []).append(span)
    return by_id


def format_span_ref(span: dict) -> str:
    """Return a short readable reference to one span: service/name trace/span."""
    return f'{span.get("service") or "?"} "{span.get("name")}" trace {span["trace_id"]} span {span["span_id"]}'


# --------------------------------------------------------------------
# STEP 1: BROKEN TRACEPARENT
# --------------------------------------------------------------------

def find_orphan_client_spans(spans: list[dict]) -> list[dict]:
    """Return a finding for every CLIENT span that has no parent at all (the caller's traceparent was lost)."""
    findings: list[dict] = []
    for span in spans:
        if span.get("kind") != SPAN_KIND_CLIENT or span.get("parent_span_id"):
            continue
        peer = (span.get("attributes") or {}).get("server.address")
        findings.append({
            "fault": "broken_traceparent",
            "subtype": "orphan_client_span",
            "trace_id": span["trace_id"],
            "span_id": span["span_id"],
            "service": span.get("service"),
            "peer": peer,
            "detail": f"CLIENT span without a parent: {format_span_ref(span)}; the call to {peer or 'its peer'} "
                      "lost the caller's traceparent. Kept and used as evidence, not dropped.",
            "used_as": "evidence",
        })
    return findings


def find_cross_trace_parents(spans: list[dict]) -> list[dict]:
    """Return a finding for every SERVER span whose parent span id exists only under a different trace id."""
    by_trace = index_spans_by_trace(spans)
    by_id = index_spans_by_id(spans)
    findings: list[dict] = []
    for span in spans:
        parent_id = span.get("parent_span_id")
        if span.get("kind") != SPAN_KIND_SERVER or not parent_id:
            continue
        if parent_id in by_trace.get(span["trace_id"], {}):
            continue
        for candidate in by_id.get(parent_id, []):
            if candidate["trace_id"] == span["trace_id"]:
                continue
            findings.append({
                "fault": "broken_traceparent",
                "subtype": "trace_id_mismatch",
                "trace_id": span["trace_id"],
                "span_id": span["span_id"],
                "service": span.get("service"),
                "peer": candidate.get("service"),
                "detail": f"SERVER span {format_span_ref(span)} names parent {parent_id}, which lives in trace "
                          f'{candidate["trace_id"]}: the trace id changed across the hop.',
                "used_as": "evidence",
            })
    return findings


# --------------------------------------------------------------------
# STEP 2: SPLIT TAIL SAMPLER
# --------------------------------------------------------------------

def count_missing_parents(trace_spans: dict[str, dict]) -> int:
    """Return how many spans of one trace name a parent span that is not stored."""
    missing = 0
    for span in trace_spans.values():
        parent_id = span.get("parent_span_id")
        if parent_id and parent_id not in trace_spans:
            missing += 1
    return missing


def collect_trace_collectors(trace_spans: dict[str, dict]) -> list[str]:
    """Return the sorted names of the Collectors that delivered spans of one trace (direct writes are no sampler)."""
    names: set[str] = set()
    for span in trace_spans.values():
        if span.get("collector") != "direct":
            names.add(span.get("collector") or "unknown")
    return sorted(names)


def find_root_operation(trace_spans: dict[str, dict]) -> str | None:
    """Return "service name" of the trace's parentless SERVER span (its root operation), or None."""
    for span in trace_spans.values():
        if span.get("kind") == SPAN_KIND_SERVER and not span.get("parent_span_id"):
            return f'{span.get("service")} {span.get("name")}'
    return None


def has_orphan_client(trace_spans: dict[str, dict]) -> bool:
    """Return True when a CLIENT span of the trace has no parent (a broken traceparent explains missing spans)."""
    for span in trace_spans.values():
        if span.get("kind") == SPAN_KIND_CLIENT and not span.get("parent_span_id"):
            return True
    return False


def has_error_span(trace_spans: dict[str, dict]) -> bool:
    """Return True when any span of the trace has status ERROR."""
    for span in trace_spans.values():
        if span.get("status_code") == STATUS_ERROR:
            return True
    return False


def collect_root_calls(trace_spans: dict[str, dict]) -> set[str]:
    """Return the outgoing calls (CLIENT span names) made directly by the trace's root SERVER span."""
    root_ids: set[str] = set()
    for span in trace_spans.values():
        if span.get("kind") == SPAN_KIND_SERVER and not span.get("parent_span_id"):
            root_ids.add(span["span_id"])
    calls: set[str] = set()
    for span in trace_spans.values():
        if span.get("kind") == SPAN_KIND_CLIENT and span.get("parent_span_id") in root_ids:
            calls.add(span.get("name") or "?")
    return calls


def compute_operation_calls(traces: dict[str, dict[str, dict]]) -> dict[str, set[str]]:
    """Return {root operation: every outgoing call seen from that root in any stored trace}.

    A downstream SERVER span may legitimately be missing (the call failed before it arrived), but a call the
    root made in other traces of the same operation and lacks here is a span the pipeline lost."""
    calls: dict[str, set[str]] = {}
    for trace_spans in traces.values():
        operation = find_root_operation(trace_spans)
        if operation:
            calls.setdefault(operation, set()).update(collect_root_calls(trace_spans))
    return calls


def find_missing_calls(trace_spans: dict[str, dict], operation_calls: dict[str, set[str]]) -> list[str]:
    """Return the outgoing calls an error trace lacks compared with its root operation (empty if explained)."""
    if not has_error_span(trace_spans) or has_orphan_client(trace_spans):
        return []
    expected = operation_calls.get(find_root_operation(trace_spans) or "", set())
    return sorted(expected - collect_root_calls(trace_spans))


def build_split_finding(trace_id: str, trace_spans: dict[str, dict], missing: int, collectors: list[str],
                        missing_calls: list[str]) -> dict:
    """Return one split-sampler finding with a readable detail and how strong the evidence is."""
    parts: list[str] = [f"trace {trace_id}: {len(trace_spans)} span(s) stored"]
    if missing:
        parts.append(f"{missing} span(s) name a parent that was never stored")
    if missing_calls:
        parts.append(f'root call(s) {", ".join(missing_calls)} seen in other traces of this operation are missing')
    if len(collectors) > 1:
        parts.append(f'spans arrived through {len(collectors)} Collectors ({", ".join(collectors)})')
    confirmed = bool(missing) or len(collectors) > 1
    return {
        "fault": "split_tail_sampler",
        "subtype": "partial_error_trace" if has_error_span(trace_spans) else "split_routing",
        "strength": "confirmed" if confirmed else "suspected",
        "trace_id": trace_id,
        "spans_stored": len(trace_spans),
        "missing_parents": missing,
        "missing_calls": missing_calls,
        "collectors": collectors,
        "detail": "; ".join(parts) + ". Sampling decisions were made on parts of one trace (no trace-id routing).",
    }


def find_split_sampled_traces(spans: list[dict]) -> list[dict]:
    """Return a finding for every trace split across Collectors and every error trace stored only in part."""
    traces = index_spans_by_trace(spans)
    operation_calls = compute_operation_calls(traces)
    findings: list[dict] = []
    for trace_id, trace_spans in traces.items():
        missing = count_missing_parents(trace_spans)
        collectors = collect_trace_collectors(trace_spans)
        missing_calls = find_missing_calls(trace_spans, operation_calls)
        partial_error = has_error_span(trace_spans) and (missing > 0 or bool(missing_calls))
        if partial_error or len(collectors) > 1:
            findings.append(build_split_finding(trace_id, trace_spans, missing, collectors, missing_calls))
    return findings


# --------------------------------------------------------------------
# STEP 3: DROPPED EXEMPLARS
# --------------------------------------------------------------------

def match_metric_name(name: str, expected: list[str]) -> str | None:
    """Return the expected base name that `name` matches (with or without a _total suffix), else None."""
    for base in expected:
        if name == base or name == base + "_total":
            return base
    return None


def find_exemplar_join_gaps(points: list[dict], known_trace_ids: set[str]) -> list[dict]:
    """Return a join gap for every exemplar trace id on a metric point that matches no stored trace."""
    gaps: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for point in points:
        for exemplar in point.get("exemplars") or []:
            trace_id = exemplar.get("trace_id")
            if not trace_id or trace_id in known_trace_ids or (point["name"], trace_id) in seen:
                continue
            seen.add((point["name"], trace_id))
            gaps.append({
                "fault": "exemplar_join_gap",
                "metric": point["name"],
                "trace_id": trace_id,
                "detail": f'exemplar on {point["name"]} names trace {trace_id}, which no trace backend holds: '
                          "metric-to-trace join failed (reported as a gap, not guessed).",
            })
    return gaps


def find_dropped_exemplars(points: list[dict], expected: list[str]) -> list[dict]:
    """Return a finding for each metric that should carry exemplars but arrived with none on any point."""
    stats: dict[str, list[int]] = {}
    for point in points:
        base = match_metric_name(point["name"], expected)
        if base is None:
            continue
        entry = stats.setdefault(base, [0, 0])
        entry[0] += 1
        if point.get("exemplars"):
            entry[1] += 1
    findings: list[dict] = []
    for base, (total, with_exemplars) in sorted(stats.items()):
        if with_exemplars:
            continue
        findings.append({
            "fault": "dropped_exemplars",
            "metric": base,
            "points": total,
            "detail": f"{base}: {total} point(s) stored, none with an exemplar, although the platform exposes one; "
                      "the metric-to-trace join is unavailable for this metric (gap).",
        })
    return findings


# --------------------------------------------------------------------
# STEP 4: COLLECTOR OUTAGE AND COUNTING ONCE
# --------------------------------------------------------------------

def find_silent_windows(receipts: list[dict], gap_seconds: float, now: float) -> list[dict]:
    """Return every hole longer than gap_seconds in the union of all signals' ingest receipts (oldest first).

    A hole in every signal at once means the Collector itself was down, not one service going quiet."""
    times: list[float] = []
    for receipt in receipts:
        times.append(receipt["received_unix"])
    times.sort()
    windows: list[dict] = []
    for previous, current in itertools.pairwise(times):
        if current - previous > gap_seconds:
            windows.append({"start": previous, "end": current, "seconds": round(current - previous, 1), "ongoing": False})
    if times and now - times[-1] > gap_seconds:
        windows.append({"start": times[-1], "end": None, "seconds": round(now - times[-1], 1), "ongoing": True})
    return windows


def count_duplicates_after(receipts: list[dict], since: float) -> dict:
    """Return how many records arrived after `since` and how many of them were duplicates ignored by the store."""
    accepted = 0
    duplicates = 0
    for receipt in receipts:
        if receipt["received_unix"] < since:
            continue
        accepted += receipt["accepted"]
        duplicates += receipt["duplicates"]
    return {"accepted": accepted, "duplicates_ignored": duplicates}


def compute_counter_increase(points: list[dict]) -> float:
    """Return a cumulative counter's increase, each timestamp counted once and a drop treated as a reset."""
    by_ts: dict[int, float] = {}
    for point in points:
        by_ts[point["ts_ns"]] = point["value"]
    increase = 0.0
    previous: float | None = None
    for ts in sorted(by_ts):
        value = by_ts[ts]
        if previous is not None:
            increase += value - previous if value >= previous else value
        previous = value
    return increase


def evaluate_degraded_mode(receipts: list[dict], gap_seconds: float, dead_mans_seconds: float, now: float) -> dict:
    """Return the degraded-mode verdict: active when no signal arrived for dead_mans_seconds, plus past holes."""
    windows = find_silent_windows(receipts, gap_seconds, now)
    if not receipts:
        return {"active": False, "state": "never_received", "windows": [],
                "reason": "no Collector has delivered telemetry to this store yet"}
    latest = 0.0
    for receipt in receipts:
        latest = max(latest, receipt["received_unix"])
    silent_for = round(now - latest, 1)
    closed: list[dict] = []
    for window in windows:
        if not window["ongoing"]:
            closed.append(window | count_duplicates_after(receipts, window["end"]))
    if silent_for > dead_mans_seconds:
        return {"active": True, "state": "degraded", "silent_seconds": silent_for, "windows": windows,
                "closed_windows": closed,
                "reason": f"no telemetry from the Collector for {silent_for} s (limit {dead_mans_seconds} s): "
                          "analysis continues on stored data and is labelled degraded"}
    return {"active": False, "state": "ok", "silent_seconds": silent_for, "windows": windows, "closed_windows": closed,
            "reason": f"last telemetry {silent_for} s ago"}


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def evaluate_pipeline(spans: list[dict], points: list[dict], known_trace_ids: set[str], receipts: list[dict],
                      settings: dict, now: float) -> dict:
    """Run every pipeline fault detector over the stored telemetry and return findings plus the degraded verdict."""
    # STEP 1: Broken traceparent
    traceparent = find_orphan_client_spans(spans) + find_cross_trace_parents(spans)
    # STEP 2: Split tail sampler
    split = find_split_sampled_traces(spans)
    # STEP 3: Dropped exemplars and exemplar join gaps
    exemplar_gaps = find_exemplar_join_gaps(points, known_trace_ids)
    dropped = find_dropped_exemplars(points, settings["exemplar_metrics"])
    # STEP 4: Collector outage (degraded mode)
    degraded = evaluate_degraded_mode(receipts, settings["outage_gap_seconds"], settings["dead_mans_seconds"], now)
    return {
        "broken_traceparent": traceparent,
        "split_tail_sampler": split,
        "exemplars": {"dropped": dropped, "join_gaps": exemplar_gaps},
        "degraded": degraded,
        "counts": {"broken_traceparent": len(traceparent), "split_tail_sampler": len(split),
                   "dropped_exemplars": len(dropped), "exemplar_join_gaps": len(exemplar_gaps),
                   "silent_windows": len(degraded["windows"])},
    }
