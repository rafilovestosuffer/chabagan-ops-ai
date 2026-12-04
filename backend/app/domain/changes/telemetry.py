"""Traces and logs for change attribution (backend/app/domain/changes/telemetry.py): the failing and slow spans on
the edge, the log lines joined to them, the alert storm and the dependency a destination's own error names (R9).

Flow:
  STEP 1: Collect every service the telemetry shows on a call path (metric labels and spans)
  STEP 2: Find failing edge spans, joined by trace id (an orphan CLIENT span means the call never arrived)
  STEP 3: Join warn/error log lines by trace id, or by edge service and time when untraced
  STEP 4: Group alert notifications that fire within minutes of each other into one symptom set
"""

from __future__ import annotations

from datetime import timedelta

from app.domain import classify
from app.domain.changes import common

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# Alerts that fire within this many minutes of the first one belong to the same storm (O: 15 in one minute).
ALERT_GROUP_MINUTES = 10
# OpenTelemetry semantic-convention keys that name a dependency in a log or span (L: db.system=postgresql).
DEPENDENCY_KEYS = ("db.system", "messaging.system", "rpc.system", "peer.service")
WARN_LEVELS = ("warn", "warning", "error", "fatal")


# --------------------------------------------------------------------
# CALL PATH
# --------------------------------------------------------------------


def read_span_upstream(span: dict) -> str | None:
    """Return the service a CLIENT span called, from upstream_cluster or server.address."""
    attributes = span.get("attributes") or {}
    return classify.normalise_service(attributes.get("upstream_cluster") or attributes.get("server.address"))


def collect_path_services(table: list[dict], spans: list[dict]) -> set[str]:
    """Return every service the telemetry shows on a call path (metric labels and spans, never pod names)."""
    services: set[str] = set()
    for series in table:
        labels = series["labels"]
        for key in ("destination_service", "source_workload", "workload"):
            if labels.get(key):
                services.add(labels[key])
        if labels.get("cluster"):
            services.add(classify.normalise_service(labels["cluster"]))
    for span in spans:
        if span.get("service"):
            services.add(span["service"])
        upstream = read_span_upstream(span)
        if upstream:
            services.add(upstream)
    return services


# --------------------------------------------------------------------
# SPANS
# --------------------------------------------------------------------


def is_failing_span(span: dict) -> bool:
    """Return True for a span with ERROR status or an HTTP 5xx/429."""
    status = span.get("http_status") or 0
    return span.get("status_code") == "ERROR" or status >= 500 or status == 429


def map_servers_by_trace(spans: list[dict]) -> dict[str, set]:
    """Return trace id -> the services that have a SERVER span in that trace."""
    servers: dict[str, set] = {}
    for span in spans:
        if span["span_kind"] == "SERVER":
            servers.setdefault(span["trace_id"], set()).add(span["service"])
    return servers


def find_edge_spans(spans: list[dict], destination: str | None) -> list[dict]:
    """Return failing spans on the edge: caller CLIENT spans to the destination and its own SERVER spans."""
    servers_by_trace = map_servers_by_trace(spans)
    found: list[dict] = []
    for span in spans:
        if not destination or not is_failing_span(span):
            continue
        is_client = span["span_kind"] == "CLIENT" and read_span_upstream(span) == destination
        is_server = span["span_kind"] == "SERVER" and span["service"] == destination
        if not (is_client or is_server):
            continue
        # Join by trace id, not parent link: one failing trace in I has an empty parentSpanId on the CLIENT span.
        reached = destination in servers_by_trace.get(span["trace_id"], set())
        found.append({"span": span, "reached_destination": reached})
    return found


def collect_failing_traces(spans: list[dict], destination: str | None) -> set[str]:
    """Return the trace ids of the failing edge spans (log lines join to the failure through them)."""
    trace_ids: set[str] = set()
    for found in find_edge_spans(spans, destination):
        trace_ids.add(found["span"]["trace_id"])
    return trace_ids


def find_slow_server_spans(spans: list[dict], threshold_ms: float) -> list[dict]:
    """Return SERVER spans slower than a latency bucket bound."""
    slow: list[dict] = []
    for span in spans:
        if span["span_kind"] == "SERVER" and (span.get("duration_ms") or 0) > threshold_ms:
            slow.append(span)
    return slow


# --------------------------------------------------------------------
# LOGS AND ALERTS
# --------------------------------------------------------------------


def is_alert_record(line: dict) -> bool:
    """Return True for a log record that is an alert notification (alertname label, or an 'ALERT' line)."""
    if "alertname" in (line.get("attributes") or {}):
        return True
    return (line.get("message") or "").startswith("ALERT")


def read_log_time(line: dict) -> str:
    """Return the sort key of a log record (its timestamp)."""
    return line.get("timestamp") or ""


def select_first_alerts(logs: list[dict]) -> list[dict]:
    """Return the alert records within ALERT_GROUP_MINUTES of the first alert, in time order."""
    alerts: list[dict] = []
    for line in logs:
        if is_alert_record(line) and line.get("timestamp"):
            alerts.append(line)
    alerts.sort(key=read_log_time)
    if not alerts:
        return alerts
    first = common.parse_time(alerts[0]["timestamp"])
    group: list[dict] = []
    for line in alerts:
        if common.parse_time(line["timestamp"]) - first <= timedelta(minutes=ALERT_GROUP_MINUTES):
            group.append(line)
    return group


def group_alerts(logs: list[dict]) -> dict | None:
    """Return the alert storm: every alert within ALERT_GROUP_MINUTES of the first one, as one symptom group."""
    group = select_first_alerts(logs)
    if not group:
        return None
    services: set[str] = set()
    names: set[str] = set()
    for line in group:
        services.add(line.get("service") or "unknown")
        names.add(str((line.get("attributes") or {}).get("alertname") or "unnamed"))
    return {
        "count": len(group), "services": sorted(services), "alertnames": sorted(names),
        "first_at": group[0]["timestamp"], "last_at": group[-1]["timestamp"], "records": group,
    }


def find_edge_logs(logs: list[dict], ctx: dict, failing_traces: set[str]) -> list[dict]:
    """Return warn/error records joined to the failure by trace id, or by edge service and time when untraced."""
    onset_time = common.parse_time(ctx["onset_at"])
    found: list[dict] = []
    for line in logs:
        if is_alert_record(line) or line.get("level") not in WARN_LEVELS:
            continue
        if line.get("trace_id") and line["trace_id"] in failing_traces:
            found.append({"line": line, "join": "trace_id"})
            continue
        moment = common.parse_time(line.get("timestamp"))
        on_edge = line.get("service") in (ctx["destination"], ctx["caller"])
        if on_edge and onset_time and moment and moment >= onset_time:
            found.append({"line": line, "join": "service and time (no matching trace_id)"})
    return found


def find_dependency(logs: list[dict], destination: str | None) -> dict | None:
    """Return the dependency a destination's own error log names through a semantic-convention attribute."""
    for line in logs:
        if line.get("service") != destination or line.get("level") not in ("error", "fatal"):
            continue
        attributes = line.get("attributes") or {}
        for key in DEPENDENCY_KEYS:
            if attributes.get(key):
                return {"system": attributes[key], "attribute": key, "log": line}
    return None
