"""R2/R10: attribute a failure to a control-plane object, field and change event by mechanism, with evidence,
ruled-out alternatives and stated gaps; or decline. "Attributed" is decided here in code, never by a model."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime

from app.domain.classify import mode_of, normalise_service, signals

# Which failure mode a dominant flag stands for, and which metric names prove it.
MODE_METRICS = {
    "UO": ["upstream_rq_pending_overflow", "upstream_cx_overflow", "circuit_breakers", "upstream_rq_active_overflow",
           "upstream_cx_pool_overflow"],
    "UH": ["outlier_detection_ejections_active", "replicas_ready", "up"],
    "RL": ["local_rate_limited", "local_rate_limit_enforced"],
    "URX": ["upstream_rq_retry", "upstream_rq_total", "retry_limit_exceeded", "upstream_rq_retry_overflow"],
    "UC": ["pod_status_ready", "restarts_total", "replicas_ready", "spec_replicas"],
    "canary": ["rollout_canary_weight_percent", "rollout"],
}


def parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _metric_evidence(metrics: list[dict], key: str, flag: str | None = None) -> list[dict]:
    names = MODE_METRICS.get(key, [])
    out = []
    for m in metrics:
        labels = m.get("labels", {})
        hit = any(n in m["name"] for n in names)
        if key == "canary":
            hit = hit or labels.get("rollout") == "canary"
        if key == "RL":
            hit = hit or labels.get("status") == "429"
        if flag and labels.get("response_flags") == flag:
            hit = True
        if hit:
            out.append({"id": m["id"], "kind": "metric_series", "name": m["name"], "labels": labels, "value": m["value"]})
    return out


def describe_overflow_metrics(metrics: list[dict]) -> dict | None:
    """Name the counters that separate a connection-pool limit from an upstream that is down, with their values.
    upstream_cx_overflow says the pool limit was reached (it fires first and only queues requests);
    upstream_rq_pending_overflow counts the requests then refused with 503 and flag UO."""
    reached = next((m for m in metrics if "upstream_cx_overflow" in m["name"] and m["value"]), None)
    refused = next((m for m in metrics if "upstream_rq_pending_overflow" in m["name"] and m["value"]), None)
    extra = ("upstream_rq_active_overflow", "upstream_rq_retry_overflow", "upstream_cx_pool_overflow")
    if not reached and not refused and not any(n in m["name"] and m["value"] for m in metrics for n in extra):
        return None
    parts = []
    if reached:
        parts.append(f'distinguishing metric: {reached["name"]} = {reached["value"]:,g} ({reached["id"]}) shows the connection-pool limit '
                     "was reached, which an upstream that is down never shows")
    if refused:
        role = "it fires after the pool limit is reached and counts the 503s" if reached else "distinguishing metric: it counts the 503s refused at the pending-queue limit"
        parts.append(f'{refused["name"]} = {refused["value"]:,g} ({refused["id"]}) carries flag UO: {role}')
    if reached and refused:
        parts.append("the two move together: the first is the leading indicator of the pool limit, the second is the user-facing refusals")
    others = {"upstream_rq_active_overflow": "HTTP/2: requests over http2MaxRequests are refused",
              "upstream_rq_retry_overflow": "retries refused because maxRetries (the retry budget) was reached",
              "upstream_cx_pool_overflow": "the per-host connection-pool limit was reached"}
    for name, clause in others.items():
        hit = next((m for m in metrics if name in m["name"] and m["value"]), None)
        if hit:
            parts.append(f'{hit["name"]} = {hit["value"]:,g} ({hit["id"]}): {clause}')
    return {"pool_limit_reached": reached and {"id": reached["id"], "name": reached["name"], "value": reached["value"]},
            "requests_refused": refused and {"id": refused["id"], "name": refused["name"], "value": refused["value"]},
            "statement": "; ".join(parts)}


def _dominant(sigs: list[dict]) -> str | None:
    """The failure mode most signals agree on. Canary subset and crash-looping pods are checked first because
    they confine the failure to a subset whatever flag the proxy reported."""
    if any(s.get("subset") == "canary" for s in sigs):
        return "canary"
    flags = Counter(s["flag"] for s in sigs if s.get("flag") and s["flag"] != "-")
    # One crashed pod confines the failure only when its signals are not outnumbered by another mode's: a pod crash
    # next to a pool overflow on the same path must not hide the overflow (it is still listed as a signal).
    if any(s.get("pod") for s in sigs) and flags.get("UC") and flags["UC"] >= max(flags.values()):
        return "UC"
    if flags:
        return flags.most_common(1)[0][0]
    if sigs:
        return "-"
    return None


def principal_type(name: str, non_human_patterns: list[str], human_principals: list[str] | None = None) -> str:
    """Type a change author. A name the telemetry context lists as a human principal is human whatever it looks
    like (a person called talbot@ or svc-desk.nasrin@ is not a bot); otherwise the configured patterns decide."""
    if not name:
        return "unknown"
    if name in (human_principals or []):
        return "human"
    return "non_human" if any(re.search(p, name) for p in non_human_patterns) else "human"


def _is_after(a: datetime, b: datetime) -> bool:
    """True when a is later than b; False when the two cannot be compared (one has an offset, the other does not)."""
    try:
        return a > b
    except TypeError:
        return False


def latest_time(revision: dict) -> datetime | None:
    """The latest of a change's commit, merge and sync times: if any of them is after the decision time the record is
    from the future or inconsistent, and it cannot be the cause of what was already observed."""
    times = []
    for key in ("committed_at", "merged_at", "synced_at"):
        try:
            when = parse_time(revision.get(key))
        except (TypeError, ValueError):
            when = None
        if when:
            times.append(when)
    try:
        return max(times) if times else None
    except TypeError:
        return times[0]


def effective_time(revision: dict) -> datetime | None:
    """When a change started to act on the cluster: its sync time, else its merge time, else its commit time."""
    for key in ("synced_at", "merged_at", "committed_at"):
        try:
            when = parse_time(revision.get(key))
        except (TypeError, ValueError):
            when = None
        if when:
            return when
    return None


def find_failures_before(timeline: list[list], window_start: datetime | None, landed: datetime | None) -> str | None:
    """Return the reason a change cannot be the cause when requests were already failing before it landed, else None.
    `timeline` is [second offset, requests, errors] per second of the window. A change that landed before the window
    cannot be tested this way (no earlier rows), so it stays a candidate."""
    if not timeline or not window_start or not landed:
        return None
    try:
        offset = (landed - window_start).total_seconds()
    except TypeError:  # one time has an offset and the other does not: cannot compare, so rule nothing out
        return None
    before = [row for row in timeline if row[0] < offset]
    after = [row for row in timeline if row[0] >= offset]
    requests_before, errors_before = sum(r[1] for r in before), sum(r[2] for r in before)
    requests_after, errors_after = sum(r[1] for r in after), sum(r[2] for r in after)
    if requests_before < 100 or not errors_before:
        return None
    rate_before = errors_before / requests_before
    rate_after = errors_after / requests_after if requests_after else 0.0
    if rate_before < 0.5 * rate_after:
        early = find_early_onset(before, offset, rate_after)
        if early is None:
            return None
        return (f"landed {offset:.0f} s into the window, but requests were already failing before it at the post-change "
                f"rate from {early} s: a later change cannot have caused an earlier failure")
    return (f"landed {offset:.0f} s into the window, but {errors_before:,} of {requests_before:,} requests ({rate_before:.1%}) "
            f"were already failing before it ({rate_after:.1%} after): a later change cannot have caused an earlier failure")


def _group_by_commit(revs: list[dict]) -> list[dict]:
    """One change event can change several fields (erratum 3): group revisions by commit."""
    commits: dict[str, dict] = {}
    for r in revs:
        c = commits.setdefault(r["commit_sha"], {
            "commit_sha": r["commit_sha"], "author": r.get("author"), "committed_at": r.get("committed_at"),
            "merged_at": r.get("merged_at"), "synced_at": r.get("synced_at"), "message": r.get("message"),
            "is_emergency": r.get("is_emergency", False), "repository": r.get("repository"), "path": r.get("path"),
            "object": f'{r["object_kind"]}/{r["object_name"]}', "fields": [], "revision_ids": [],
        })
        c["fields"].append({"field": r["field"], "previous_value": r.get("previous_value"), "current_value": r.get("current_value")})
        c["revision_ids"].append(r["id"])
    return sorted(commits.values(), key=lambda c: c["committed_at"] or "")


ONSET_BUCKET_SECONDS = 5


def find_early_onset(before: list[list], offset: float, rate_after: float) -> int | None:
    """First 5-second bucket that ends before the change landed and already fails at half the post-change rate or more
    (stray baseline errors spread over the window never reach it). None when the failure starts after the change."""
    if rate_after <= 0:
        return None
    buckets: dict[int, list[int]] = {}
    for second, requests, errors in before:
        start = int(second // ONSET_BUCKET_SECONDS * ONSET_BUCKET_SECONDS)
        if start + ONSET_BUCKET_SECONDS > offset:
            continue
        acc = buckets.setdefault(start, [0, 0])
        acc[0] += requests
        acc[1] += errors
    for start in sorted(buckets):
        requests, errors = buckets[start]
        if requests >= 20 and errors / requests >= 0.5 * rate_after:
            return start
    return None


def find_superseded(revisions: list[dict]) -> dict[str, str]:
    """Revision id -> the later revision that set the same field of the same object again. Only the latest value of a
    field is in effect, so an earlier change that was reverted or overwritten cannot be what fails now."""
    latest: dict[tuple, dict] = {}
    for r in revisions:
        key = (r.get("object_kind"), r.get("object_name"), r.get("field"))
        when = effective_time(r)
        held = latest.get(key)
        if held is None or (when and effective_time(held) and _is_after(when, effective_time(held))):
            latest[key] = r
    out = {}
    for r in revisions:
        top = latest[(r.get("object_kind"), r.get("object_name"), r.get("field"))]
        if top is not r and top.get("commit_sha") != r.get("commit_sha"):
            out[r["id"]] = top.get("commit_sha") or top.get("id")
    return out


# --------------------------------------------------------------------
# MECHANISMS: which change can produce which failure mode (statement Appendix B; Envoy / Istio docs)
# --------------------------------------------------------------------
# mode -> rules (object kinds, field pattern, direction, scope, mechanism). Direction: "lowered" (a lower limit or
# shorter timeout; a raise is ruled out), "lowered_or_unknown" (as lowered, but an unreadable value stays a candidate),
# "any". Scope: "upstream" = the object must configure the failing upstream; "route" = a route whose name or values
# name the upstream; "canary" = the canary subset; "none" = no scope check.
MECHANISMS = {
    "UO": [(("DestinationRule",), r"connectionPool", "lowered_or_unknown", "upstream",
            "a lower connection-pool limit makes the caller's sidecar refuse requests with 503 UO")],
    "UH": [(("DestinationRule",), r"connectionPool", "any", "upstream",
            "a pool limit of 0 (or a broken pool) leaves no usable upstream host"),
           (("DestinationRule",), r"outlierDetection\.", "any", "upstream",
            "outlier detection settings decide when hosts are ejected; every host ejected is UH")],
    "UT": [(("VirtualService",), r"(^|\.)(timeout|perTryTimeout)$", "lowered", "route",
            "a shorter route timeout ends slow requests with 504 UT")],
    "UF": [(("PeerAuthentication", "DestinationRule"), r"(^|\.)(mtls\.mode|tls\.mode|mode)$", "any", "upstream",
            "a TLS / mTLS mode mismatch makes the connection to the upstream fail (UF)")],
    "FI": [(("VirtualService",), r"(^|\.)fault\.", "any", "route", "a fault-injection rule aborts requests on purpose")],
    "DI": [(("VirtualService",), r"(^|\.)fault\.", "any", "route", "a fault-injection rule delays requests on purpose")],
    "NR": [(("VirtualService", "DestinationRule"), r"route|host|subset|match", "any", "route",
            "a routing or subset change can leave a request with no matching route (NR)")],
    "RL": [(("EnvoyFilter",), r".", "lowered", "none", "a lower local rate limit sheds more requests (429 RL)")],
    "URX": [(("VirtualService", "DestinationRule"), r"retries|maxRetries", "any", "none",
             "a retry policy multiplies attempts against a failing upstream")],
    "canary": [(None, r".", "any", "canary", "a canary rollout change sends a share of traffic to the new subset")],
}
UNITS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0, "%": 1.0}


def read_quantity(value: object) -> float | None:
    """A configuration value as a number: '20', '1e3', '50ms', '2s', '50%'; 'unlimited' is infinity; else None."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("unlimited", "inf", "infinity", "max"):
        return math.inf
    match = re.fullmatch(r"([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*(ms|s|m|h|%)?", text)
    if not match:
        return None
    return float(match.group(1)) * UNITS[match.group(2)] if match.group(2) else float(match.group(1))


def _in_scope(scope: str, upstream: str | None, r: dict) -> bool:
    """Does this revision configure the failing upstream (or its route, or the canary subset)?"""
    name = r.get("object_name") or ""
    if scope == "upstream":
        return normalise_service(name) == upstream
    if scope == "route":
        stem = (upstream or "").rsplit("-", 1)[0]
        values = f'{r.get("previous_value")} {r.get("current_value")}'
        return bool(upstream) and (normalise_service(name) == upstream or bool(stem and stem in name) or upstream in values)
    if scope == "canary":
        return "canary" in name or "canary" in (r.get("field") or "")
    return True


def _direction_reason(direction: str, r: dict) -> str | None:
    """None when the change goes the way the mechanism needs; else why not."""
    if direction == "any":
        return None
    prev, cur = read_quantity(r.get("previous_value")), read_quantity(r.get("current_value"))
    known = prev is not None and cur is not None
    if known and cur >= prev:
        return (f'{r["commit_sha"]} raised or kept {r["field"].split(".")[-1]} {r.get("previous_value")} -> {r.get("current_value")}; '
                "a higher or unchanged limit cannot cause this failure")
    if not known and direction == "lowered":
        return f'{r["field"]} {r.get("previous_value")} -> {r.get("current_value")} cannot be read as a lower value'
    return None


def mechanism_reason(mode: str | None, upstream: str | None, r: dict) -> str | None:
    """None when this revision has a mechanism for the failure mode; else why it is ruled out."""
    rules = MECHANISMS.get(mode or "")
    if not rules:
        return f"no mechanism links a configuration change to failure mode {mode}"
    why = None
    for kinds, pattern, direction, scope, _mechanism in rules:
        if kinds and r.get("object_kind") not in kinds:
            why = why or f'{r.get("object_kind")}/{r.get("object_name")} is not a {" or ".join(kinds)} that can cause {mode}'
            continue
        if not _in_scope(scope, upstream, r):
            why = "does not touch the canary subset" if scope == "canary" else f'{r.get("object_kind")}/{r.get("object_name")} does not configure the {upstream} upstream'
            continue
        if not re.search(pattern, r.get("field") or ""):
            why = f'{r.get("field")} is not a field that can cause {mode}'
            continue
        why = _direction_reason(direction, r)
        if why is None:
            return None
    return why


def mechanism_of(mode: str | None, upstream: str | None, r: dict) -> str | None:
    """The stated mechanism of the first rule this revision satisfies."""
    for kinds, pattern, direction, scope, mechanism in MECHANISMS.get(mode or "", []):
        fits = (not kinds or r.get("object_kind") in kinds) and _in_scope(scope, upstream, r)
        if fits and re.search(pattern, r.get("field") or "") and _direction_reason(direction, r) is None:
            return mechanism
    return None


def _candidates(mode: str, upstream: str | None, revisions: list[dict], decision_time: datetime | None,
                timeline: list[list] | None = None, window_start: datetime | None = None,
                timing_check: str = "rule_out", notes: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Revisions whose mechanism could produce this failure mode, and the ones ruled out with the reason.
    timing_check "rule_out" drops a change that landed after the failures began; "note" (the part1 reading, whose
    as-written fixture dates the commit inside an already failing window, PROBLEM.md line 1955) keeps it and states the
    contradiction in `notes`."""
    picked, ruled_out = [], []
    superseded = find_superseded([r for r in revisions if not (decision_time and latest_time(r) and _is_after(latest_time(r), decision_time))])
    for r in revisions:
        if r["id"] in superseded:
            ruled_out.append({"revision_id": r["id"], "commit_sha": r["commit_sha"],
                              "reason": f'{r["commit_sha"]} set {r["field"]}, but {superseded[r["id"]]} set it again later; its value is no longer in effect'})
            continue
        when = latest_time(r)
        if decision_time and when and _is_after(when, decision_time):
            ruled_out.append({"revision_id": r["id"], "commit_sha": r["commit_sha"],
                              "reason": f'{r["commit_sha"]} is dated after the decision time; a later change cannot be the cause'})
            continue
        too_late = find_failures_before(timeline or [], window_start, effective_time(r))
        if too_late and timing_check == "note":
            if notes is not None:
                notes.append(f'timing contradiction kept as stated by this reading: {r["commit_sha"]} {too_late}')
        elif too_late:
            ruled_out.append({"revision_id": r["id"], "commit_sha": r["commit_sha"], "reason": f'{r["commit_sha"]} {too_late}'})
            continue
        reason = mechanism_reason(mode, upstream, r)
        if reason:
            ruled_out.append({"revision_id": r["id"], "commit_sha": r["commit_sha"], "reason": reason})
        else:
            picked.append(r)
    return picked, ruled_out


def attribute(bundle: dict, safety_cfg: dict) -> dict:
    """Run the deterministic attribution. Returns a finding (tagged union by `kind`), its evidence, ruled-out
    alternatives, gaps, the sources searched and `status` attributed | correlated | declined."""
    sigs = signals(bundle)
    metrics = bundle.get("metric_series", [])
    revisions = bundle.get("config_revisions", [])
    context = bundle.get("context", {})
    decision_time = parse_time(context.get("decision_time") or bundle.get("window", {}).get("end"))
    mode = _dominant(sigs)
    upstreams = Counter(s["upstream"] for s in sigs if s.get("upstream"))
    upstream = upstreams.most_common(1)[0][0] if upstreams else None
    mode_info = mode_of(mode if mode not in ("canary", None) else "-")

    sources = [
        {"source": "git (" + (", ".join(sorted({r["repository"] for r in revisions if r.get("repository")})) or "no repository named") + ")",
         "searched": True, "records": len(revisions)},
        {"source": "gitops sync history", "searched": True, "records": sum(1 for r in revisions if r.get("synced_at"))},
        {"source": "kubernetes audit log", "searched": False, "records": 0, "note": "not present in the Part I fixtures"},
        {"source": "feature flags", "searched": False, "records": 0, "note": "not present in the Part I fixtures"},
    ]
    result = {
        "failure_mode": mode, "mode_info": mode_info, "upstream": upstream, "signals": sigs,
        "sources_searched": sources, "ruled_out": [], "gaps": [], "evidence": [], "finding": None, "status": "declined", "notes": [],
    }
    # Records the intake step could not read (missing fields, unreadable times) are stated, never guessed around.
    # A duplicated record that was ignored loses nothing (the first copy is kept), so it is a note, not a gap.
    for gap in bundle.get("intake_gaps") or []:
        (result["notes"] if "duplicate id" in str(gap) else result["gaps"]).append(str(gap))
    if mode is None:
        result["gaps"].append("no failing span or warn/error log line in the window")
        result["finding"] = {"kind": "declined", "reason": "no failure signal to attribute"}
        return result

    span_ev = [s for s in sigs if s["kind"] == "trace_span"]
    log_ev = [s for s in sigs if s["kind"] == "log_line"]
    metric_ev = _metric_evidence(metrics, mode, None if mode in ("canary",) else mode)
    notes = []
    if not metric_ev:
        # Erratum 8: Istio trims Envoy cluster stats, so the distinguishing counter may be absent. Fall back to the
        # edge error counter as the metric evidence and say that the distinguishing metric is unavailable.
        metric_ev = [{"id": m["id"], "kind": "metric_series", "name": m["name"], "labels": m.get("labels", {}), "value": m["value"]}
                     for m in metrics if m["name"] == "http_requests_errors_total" and m.get("labels", {}).get("source") == "gateway-edge"][:1]
        notes.append(f"distinguishing counter for {mode} is not exported in this telemetry; the edge error counter is the metric evidence")
    result["notes"] = result["notes"] + notes
    result["evidence"] = (
        [{"id": m["id"], "kind": "metric_series", "detail": f'{m["name"]} {m["labels"]} = {m["value"]}'} for m in metric_ev]
        + [{"id": s["evidence_id"], "kind": "log_line", "detail": f'{s.get("message")} (flag {s.get("flag")} from {s.get("flag_from")})'} for s in log_ev]
        + [{"id": s["evidence_id"], "kind": "trace_span", "detail": f'{s["service"]} {s["reporter"]} span, status {s.get("status")}, flag {s.get("flag") or "none"}'} for s in span_ev]
    )

    # Ruled-out alternatives that hold for every mode.
    ready = [m for m in metrics if m["name"] == "kube_deployment_status_replicas_ready" and m["labels"].get("deployment") == upstream]
    if ready and ready[0]["value"] > 0 and mode not in ("UH",):
        result["ruled_out"].append({"alternative": f"{upstream} pod failure", "reason": f'{ready[0]["value"]:g} replicas Ready ({ready[0]["id"]})'})
    if mode in ("UO", "RL", "URX", "UH") and not any(s.get("flag") == "UT" or s.get("status") == 504 for s in sigs):
        result["ruled_out"].append({"alternative": "deadline exceeded (UT, 504)", "reason": "no 504 or UT flag in any span or log line"})
    if mode == "UO":
        callers = {s["service"] for s in span_ev if s["reporter"] == "source"}
        for caller in callers:
            result["ruled_out"].append({"alternative": f"{caller} is broken", "reason": f"the 503s carry flag UO at reporter=source: {caller}'s own sidecar refused the call; {caller} is the victim"})
        result["ruled_out"].append({"alternative": f"{upstream} is down", "reason": "UO means the caller's pool limit was reached; an upstream that is down shows UH (no healthy upstream) instead"})
        overflow = describe_overflow_metrics(metrics)
        if overflow:
            result["distinguishing_metric"] = overflow
            result["notes"] = result["notes"] + [overflow["statement"]]

    canary_statement = "only the canary subset fails; the service as a whole is not broken"
    if mode == "canary":
        stable_t = [m for m in metrics if m["name"] == "http_requests_total" and m["labels"].get("rollout") == "stable"]
        stable_e = [m for m in metrics if m["name"] == "http_requests_errors_total" and m["labels"].get("rollout") == "stable"]
        if stable_t and stable_e and stable_t[0]["value"]:
            r = stable_e[0]["value"] / stable_t[0]["value"]
            canary_statement = (f'stable subset {stable_e[0]["value"]:g} of {stable_t[0]["value"]:g} requests failed ({r:.2%}; '
                                f'{stable_e[0]["id"]}, {stable_t[0]["id"]}): only the canary subset fails; '
                                f'{upstream} as a whole is not broken')
            result["ruled_out"].append({"alternative": f"{upstream} as a whole is failing", "reason": f'stable subset {stable_e[0]["value"]:g} / {stable_t[0]["value"]:g} = {r:.2%} ({stable_e[0]["id"]}, {stable_t[0]["id"]}); only the canary subset fails'})
    if mode == "UC":
        pods = sorted({s["pod"] for s in sigs if s.get("pod")})
        result["finding"] = {"kind": "workload_health", "pod": pods[0] if pods else None, "pods": pods,
                             "service": next((s["service"] for s in sigs if s.get("pod")), None),
                             "statement": f"one replica is failing ({', '.join(pods)}); the service is not the cause"}
        result["status"] = "correlated"
        result["gaps"].append("no configuration change explains the crash; a human must read the pod's logs")
        return result

    if mode == "UH" and any(m["name"].endswith("replicas_ready") and m["value"] == 0 for m in metrics):
        result["finding"] = {"kind": "upstream_down", "service": upstream,
                             "statement": f"{upstream} has no ready replicas and every host is ejected (UH)"}

    timing_notes: list[str] = []
    picked, ruled = _candidates(mode, upstream, revisions, decision_time, bundle.get("request_timeline"),
                                parse_time((bundle.get("window") or {}).get("start")),
                                bundle.get("timing_check") or "rule_out", timing_notes)
    result["notes"] = result["notes"] + sorted(set(timing_notes))
    result["ruled_out"] += [{"alternative": f'change {x["commit_sha"]} ({x["revision_id"]})', "reason": x["reason"]} for x in ruled]
    commits = _group_by_commit(picked)
    if not commits:
        if mode in ("-",):
            result["finding"] = {"kind": "upstream_dependency", "service": upstream,
                                 "statement": f"{upstream} returns genuine errors; mesh configuration is exonerated"}
        result["finding"] = result["finding"] or {"kind": "declined", "reason": f"no configuration change has a mechanism for {mode_info['mode']}"}
        result["status"] = "correlated" if result["finding"]["kind"] != "declined" else "declined"
        result["gaps"].append("no change event introduces the failure; review requested")
        return result

    change = commits[-1]
    for older in commits[:-1]:
        result["ruled_out"].append({"alternative": f'change {older["commit_sha"]}',
                                    "reason": f'also still in effect and has the same mechanism; {change["commit_sha"]} is only the latest'})
    if len(commits) > 1:
        # Two live changes that can each cause the failure: naming the newest alone would be a recency guess.
        result["gaps"].append("more than one change still in effect can cause this failure ("
                              + ", ".join(c["commit_sha"] for c in commits) + "); a human confirms which, or restores both")
    if mode == "URX":
        kind = "amplifier"
    elif mode == "canary":
        kind = "routing_subset"
    else:
        kind = "config_change"
    result["finding"] = {
        "kind": kind, "object": change["object"], "fields": change["fields"], "change_event": change["commit_sha"],
        "revision_ids": change["revision_ids"], "author": change["author"], "committed_at": change["committed_at"],
        "merged_at": change["merged_at"], "synced_at": change["synced_at"], "message": change["message"],
        "is_emergency": change["is_emergency"], "repository": change["repository"], "path": change["path"],
        "author_type": principal_type(change["author"], safety_cfg["non_human_patterns"], context.get("human_principals")),
        "mechanism": next((m for m in (mechanism_of(mode, upstream, r) for r in picked if r["commit_sha"] == change["commit_sha"]) if m), None),
    }
    if kind == "routing_subset":
        result["finding"]["statement"] = canary_statement
    if kind == "amplifier":
        result["finding"]["statement"] = f"{upstream} returns genuine 503s; the retry policy in {change['commit_sha']} multiplies the attempts"
    if mode == "UH":
        bad_prior = [f for f in change["fields"] if _num(f["previous_value"]) == 0]
        result["finding"]["prior_value_invalid"] = bool(bad_prior)
    if context.get("remediation_attempt"):
        ra = context["remediation_attempt"]
        result["finding"]["prior_remediation"] = ra
        result["finding"]["statement"] = (f'a remediation already ran: {ra.get("action")} on {ra.get("target")} at {ra.get("at")} applied value '
                                          f'{ra.get("applied_value")}; the upstream is now down (UH). The previous revision is also broken.')

    unknown = [f["field"] for f in change["fields"] if f.get("previous_value") is None or f.get("current_value") is None]
    if unknown and kind != "routing_subset":
        result["gaps"].append("the change record does not give the previous or current value of " + ", ".join(unknown)
                              + "; the direction of the change is unknown, so a human confirms the cause")
    kinds = {e["kind"] for e in result["evidence"]}
    missing = [k for k in ("metric_series", "log_line", "trace_span") if k not in kinds]
    if missing:
        result["gaps"].append("missing evidence kinds: " + ", ".join(missing))
    if not result["ruled_out"]:
        result["gaps"].append("no alternative was ruled out")
    if kind == "amplifier":
        result["gaps"].append("the retry policy amplifies the failure but does not introduce it")
    result["status"] = "attributed" if not result["gaps"] else "correlated"
    return result
