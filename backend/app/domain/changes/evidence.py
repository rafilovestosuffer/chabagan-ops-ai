"""Evidence links (backend/app/domain/changes/evidence.py): every metric series, span, log line and change record
the attribution rests on, each with its backend, the query that opens it and a digest of its content (R9).

Flow:
  STEP 1: Index every record of the bundle by id
  STEP 2: Link the failing series, the overflow counters and the latency buckets of the failing edge, each with a
          PromQL query over the incident window (onset to decision time), not the 72 h lookback
  STEP 3: Link the failing (or slow) spans and the log lines joined to them; log text is quoted as data
"""

from __future__ import annotations

from app.domain.changes import common, edge, signals, telemetry

# --------------------------------------------------------------------
# RECORDS
# --------------------------------------------------------------------


def index_records(bundle: dict) -> dict[str, dict]:
    """Return every evidence-able record of the bundle by id."""
    index: dict[str, dict] = {}
    for key in ("metric_series", "trace_spans", "log_lines", "config_revisions"):
        for record in bundle.get(key, []):
            index[record["id"]] = record
    return index


def link_evidence(record: dict | None, kind: str, detail: str, value: object = None) -> dict | None:
    """Return one evidence item that carries the record's backend, query and digest (R9)."""
    if record is None:
        return None
    return {"id": record["id"], "kind": kind, "backend": record.get("backend"), "query": record.get("query"),
            "digest": record.get("digest"), "detail": detail, "value": value}


# --------------------------------------------------------------------
# METRICS (queried over the incident window, not the 72 h lookback)
# --------------------------------------------------------------------


def format_selector(name: str, labels: dict) -> str:
    """Return a PromQL selector name{k="v",...} with sorted, escaped label values."""
    parts: list[str] = []
    for key in sorted(labels):
        value = str(labels[key]).replace("\\", "\\\\").replace('"', '\\"')
        parts.append(f'{key}="{value}"')
    return name + "{" + ",".join(parts) + "}"


def build_window_query(record: dict, window: dict, span: tuple[int, int]) -> str:
    """Return the PromQL that reads a series over minutes [first, last] only: increase() for counters,
    max_over_time() for gauges, evaluated at the last minute with the @ modifier."""
    first, last = span
    minutes = int((last - first + 1) * window["step_seconds"] / 60)
    end = common.parse_time(common.format_minute(window, last))
    function = "max_over_time" if record.get("type") == "gauge" else "increase"
    selector = format_selector(record["name"], record["labels"])
    return f"{function}({selector}[{minutes}m] @ {int(end.timestamp())})"


def link_metric(record: dict | None, ctx: dict, span: tuple[int, int], detail: str,
                value: object = None) -> dict | None:
    """Return a metric evidence item whose query covers the incident window (onset to decision), with its times."""
    item = link_evidence(record, "metric_series", detail, value)
    if item is None or ctx["onset"] is None or "labels" not in record:
        return item
    item["query"] = build_window_query(record, ctx["window"], span)
    item["range"] = {"from": common.format_minute(ctx["window"], span[0]),
                     "to": common.format_minute(ctx["window"], span[1])}
    return item


def collect_metric_evidence(table: list[dict], index: dict, ctx: dict) -> list[dict]:
    """Return the failing series, the counter-signature series and the overflow counters as evidence."""
    first, last = ctx["phase"]
    items: list[dict | None] = []
    for series in table:
        if not signals.is_edge_error_series(series):
            continue
        if ctx["destination"] and series["labels"].get("destination_service") != ctx["destination"]:
            continue
        grown = signals.increase_between(series["totals"], first, last)
        labels = series["labels"]
        detail = (f"{series['name']} reporter={labels.get('reporter')} response_flags={labels.get('response_flags')} "
                  f"code={labels.get('response_code')}: +{common.format_count(grown)} over the failure phase")
        items.append(link_metric(index.get(series["id"]), ctx, (first, last), detail, grown))
    for measured in ctx["overflow"]:
        for series_id in measured["ids"]:
            detail = f"{measured['counter']}: {common.format_count(measured['value'])} over the failure phase"
            items.append(link_metric(index.get(series_id), ctx, (first, last), detail, measured["value"]))
    if ctx["latency"]:
        span = (ctx["latency"].get("onset") or first, ctx["window"]["points"] - 1)
        for series_id in ctx["latency"]["series_ids"]:
            items.append(link_metric(index.get(series_id), ctx, span, edge.build_latency_sentence(ctx)))
    return common.drop_empty(items)


# --------------------------------------------------------------------
# TRACES AND LOGS
# --------------------------------------------------------------------


def describe_client_span(span: dict, reached: bool, destination: str | None) -> str:
    """Return the evidence sentence of a failing CLIENT span: did the call reach the destination?"""
    flag = (span.get("attributes") or {}).get("response_flags")
    head = f"{span['service']} CLIENT -> {destination}: {span.get('http_status')}, response_flags {flag}; "
    if reached:
        return head + f"{destination} SERVER span present in the trace"
    return head + f"the trace never reached {destination} (no SERVER span)"


def collect_span_evidence(spans: list[dict], ctx: dict) -> list[dict]:
    """Return failing edge spans (and slow destination spans for latency) as evidence."""
    items: list[dict | None] = []
    for found in telemetry.find_edge_spans(spans, ctx["destination"]):
        span = found["span"]
        if span["span_kind"] == "CLIENT":
            detail = describe_client_span(span, found["reached_destination"], ctx["destination"])
        else:
            detail = f"{span['service']} SERVER {span.get('name')}: {span.get('http_status')} ({span['status_code']})"
        items.append(link_evidence(span, "trace_span", detail))
    if ctx["latency_only"] and ctx["latency"]:
        threshold = common.to_number(ctx["latency"]["le"]) or 0.0
        for span in telemetry.find_slow_server_spans(spans, threshold):
            detail = f"{span['service']} SERVER {span.get('name')}: {span['duration_ms']} ms"
            items.append(link_evidence(span, "trace_span", detail))
    return common.drop_empty(items)


def collect_log_evidence(logs: list[dict], ctx: dict, failing_traces: set[str]) -> list[dict]:
    """Return warn/error log records joined to the failure; their text is quoted as data, never followed."""
    items: list[dict | None] = []
    for found in telemetry.find_edge_logs(logs, ctx, failing_traces):
        line = found["line"]
        detail = f"{line['service']} {line['level'].upper()} at {line['timestamp']} (joined by {found['join']})"
        items.append(link_evidence(line, "log_line", detail, line.get("message")))
    return common.drop_empty(items)


def collect_evidence(bundle: dict, table: list[dict], ctx: dict) -> list[dict]:
    """Return the metric, span and log evidence of the failing edge, in that order."""
    metrics = collect_metric_evidence(table, index_records(bundle), ctx)
    spans = collect_span_evidence(bundle["trace_spans"], ctx)
    failing_traces = telemetry.collect_failing_traces(bundle["trace_spans"], ctx["destination"])
    logs = collect_log_evidence(bundle["log_lines"], ctx, failing_traces)
    return metrics + spans + logs
