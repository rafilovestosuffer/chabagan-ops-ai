"""Own Telemetry Adapter (backend/app/adapters/own_telemetry.py)

The platform's own OpenTelemetry signals without an SDK dependency (R13): spans and logs are projected from the
stored incident events into OTLP/JSON, metrics are exposed in Prometheus / OpenMetrics text for the Collector's
prometheus receiver.

Full Flow:
  STEP 1: Derive stable trace and span ids from incident and event ids (a re-export never double-counts) (R13)
  STEP 2: Project events into spans — one per incident, per lifecycle stage, per tool call and per LLM call (R13)
  STEP 3: Project events into OTel log records carrying the same trace and span ids (R13)
  STEP 4: Post OTLP/JSON to the Collector (R7)
  STEP 5: Format the platform's metrics as Prometheus or OpenMetrics text, with an exemplar (R13, 14B)
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from datetime import datetime

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

KIND_INTERNAL = 1
KIND_CLIENT = 3
STATUS_UNSET = 0
STATUS_ERROR = 2
SCOPE = {"name": "cha-bagan-ops.own-telemetry", "version": "1"}

# Events that are a tool call; the value is the tool name (agent_step names its own tool in data["tool"]).
TOOL_EVENTS = {
    "agent_step": None,
    "action_executed": "remediation",
    "action_replayed": "remediation",
    "action_refused": "remediation",
    "recovery_verified": "verify",
    "verification_failed": "verify",
}
ERROR_EVENTS = ("verification_failed", "incident_escalated")
WARN_EVENTS = ("action_refused", "verification_failed", "incident_escalated", "guardrail_decision", "injection_flagged",
               "closure_refused", "approval_rejected")
OPENMETRICS_TYPE = "application/openmetrics-text; version=1.0.0; charset=utf-8"
PROMETHEUS_TYPE = "text/plain; version=0.0.4; charset=utf-8"


# --------------------------------------------------------------------
# STEP 1: STABLE IDS
# --------------------------------------------------------------------

def build_trace_id(incident_id: str) -> str:
    """Return the 32-hex trace id of one incident (stable, so exporting twice stores each span once)."""
    return hashlib.sha256(f"cha-trace:{incident_id}".encode()).hexdigest()[:32]


def build_span_id(incident_id: str, key: str) -> str:
    """Return the 16-hex span id for one part of an incident's trace."""
    return hashlib.sha256(f"cha-span:{incident_id}:{key}".encode()).hexdigest()[:16]


def parse_event_ns(ts: str) -> int:
    """Return unix nanoseconds for a stored event timestamp (ISO 8601, second resolution)."""
    return int(datetime.fromisoformat(ts).timestamp()) * 1_000_000_000


def build_attribute(key: str, value) -> dict:
    """Return one OTLP/JSON attribute."""
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def build_attributes(values: dict) -> list[dict]:
    """Return an OTLP/JSON attribute list, skipping None values."""
    out: list[dict] = []
    for key, value in values.items():
        if value is not None:
            out.append(build_attribute(key, value))
    return out


def build_span(trace_id: str, span_id: str, parent_id: str, name: str, kind: int, start_ns: int, end_ns: int,
               status: int, attributes: dict) -> dict:
    """Return one OTLP/JSON span."""
    return {"traceId": trace_id, "spanId": span_id, "parentSpanId": parent_id, "name": name, "kind": kind,
            "startTimeUnixNano": str(start_ns), "endTimeUnixNano": str(max(end_ns, start_ns)),
            "status": {"code": status}, "attributes": build_attributes(attributes)}


# --------------------------------------------------------------------
# STEP 2: SPANS FROM EVENTS
# --------------------------------------------------------------------

def find_stage_bounds(events: list[dict]) -> list[dict]:
    """Return the lifecycle stages of an incident: each transition event opens a stage that the next one closes."""
    stages: list[dict] = []
    last_ns = parse_event_ns(events[-1]["ts"])
    for event in events:
        to = (event.get("data") or {}).get("to")
        if not to:
            continue
        if stages:
            stages[-1]["end_ns"] = parse_event_ns(event["ts"])
        stages.append({"event": event, "status": to, "start_ns": parse_event_ns(event["ts"]), "end_ns": last_ns})
    return stages


def find_stage_for(stages: list[dict], event_id: int) -> dict | None:
    """Return the stage that was open when the given event was written."""
    current = None
    for stage in stages:
        if stage["event"]["id"] <= event_id:
            current = stage
    return current


def build_llm_spans(incident_id: str, trace_id: str, parent_id: str, event: dict, start_ns: int) -> list[dict]:
    """Return one CLIENT span per model attempt recorded in an agent_step event (measured ms each)."""
    spans: list[dict] = []
    offset_ns = start_ns
    for index, attempt in enumerate((event.get("data") or {}).get("attempts") or []):
        duration_ns = int(attempt.get("ms") or 0) * 1_000_000
        failed = "error" in attempt
        spans.append(build_span(
            trace_id, build_span_id(incident_id, f'event:{event["id"]}:llm:{index}'), parent_id,
            f'llm {attempt.get("model")}', KIND_CLIENT, offset_ns, offset_ns + duration_ns,
            STATUS_ERROR if failed else STATUS_UNSET,
            {"cha.span_type": "llm_call", "gen_ai.request.model": attempt.get("model"),
             "cha.duration_ms": attempt.get("ms"), "error.type": attempt.get("error")},
        ))
        offset_ns += duration_ns
    return spans


def build_event_span(incident_id: str, trace_id: str, parent_id: str, event: dict) -> dict:
    """Return the span of one non-stage event: a tool call (with its measured ms when recorded) or a plain event."""
    data = event.get("data") or {}
    start_ns = parse_event_ns(event["ts"])
    is_tool = event["event_type"] in TOOL_EVENTS
    tool = data.get("tool") if event["event_type"] == "agent_step" else TOOL_EVENTS.get(event["event_type"])
    name = f"tool {tool}" if is_tool else event["event_type"]
    duration_ns = int(data.get("ms") or 0) * 1_000_000
    return build_span(
        trace_id, build_span_id(incident_id, f'event:{event["id"]}'), parent_id, name, KIND_INTERNAL, start_ns,
        start_ns + duration_ns, STATUS_ERROR if event["event_type"] in ERROR_EVENTS else STATUS_UNSET,
        {"cha.span_type": "tool_call" if is_tool else "event", "cha.event_type": event["event_type"],
         "cha.event_id": event["id"], "cha.actor": event.get("actor"), "cha.note": (event.get("note") or "")[:300],
         "cha.duration_measured": bool(data.get("ms"))},
    )


def project_incident_spans(incident_id: str, events: list[dict]) -> list[dict]:
    """Return the spans of one incident: root, one per lifecycle stage, one per tool call/event, one per LLM call."""
    if not events:
        return []
    trace_id = build_trace_id(incident_id)
    root_id = build_span_id(incident_id, "root")
    start_ns, end_ns = parse_event_ns(events[0]["ts"]), parse_event_ns(events[-1]["ts"])
    stages = find_stage_bounds(events)
    spans: list[dict] = [build_span(trace_id, root_id, "", f"incident {incident_id}", KIND_INTERNAL, start_ns, end_ns,
                                    STATUS_UNSET, {"cha.span_type": "incident", "cha.incident_id": incident_id,
                                                   "cha.events": len(events)})]
    for stage in stages:
        spans.append(build_span(
            trace_id, build_span_id(incident_id, f'stage:{stage["event"]["id"]}'), root_id, f'stage {stage["status"]}',
            KIND_INTERNAL, stage["start_ns"], stage["end_ns"], STATUS_UNSET,
            {"cha.span_type": "stage", "cha.stage": stage["status"], "cha.transition": stage["event"]["note"][:300]},
        ))
    for event in events:
        if (event.get("data") or {}).get("to"):
            continue
        stage = find_stage_for(stages, event["id"])
        parent_id = build_span_id(incident_id, f'stage:{stage["event"]["id"]}') if stage else root_id
        span = build_event_span(incident_id, trace_id, parent_id, event)
        spans.append(span)
        spans.extend(build_llm_spans(incident_id, trace_id, span["spanId"], event, int(span["startTimeUnixNano"])))
    return spans


# --------------------------------------------------------------------
# STEP 3: LOGS FROM EVENTS
# --------------------------------------------------------------------

def find_event_span_id(incident_id: str, event: dict) -> str:
    """Return the span id an event's log record belongs to (its stage span or its own span)."""
    if (event.get("data") or {}).get("to"):
        return build_span_id(incident_id, f'stage:{event["id"]}')
    return build_span_id(incident_id, f'event:{event["id"]}')


def project_incident_logs(incident_id: str, events: list[dict]) -> list[dict]:
    """Return one OTLP/JSON log record per stored event, carrying the incident's trace id."""
    records: list[dict] = []
    trace_id = build_trace_id(incident_id)
    for event in events:
        severity = "WARN" if event["event_type"] in WARN_EVENTS else "INFO"
        records.append({
            "timeUnixNano": str(parse_event_ns(event["ts"])),
            "severityText": severity,
            "body": {"stringValue": event.get("note") or event["event_type"]},
            "traceId": trace_id,
            "spanId": find_event_span_id(incident_id, event),
            "attributes": build_attributes({"cha.event_type": event["event_type"], "cha.event_id": event["id"],
                                            "cha.actor": event.get("actor"), "cha.role": event.get("role"),
                                            "cha.incident_id": incident_id}),
        })
    return records


def build_export_payloads(history_by_incident: dict[str, list[dict]], service: str, instance: str) -> tuple[dict, dict]:
    """Return (traces, logs) OTLP/JSON export requests for the given incidents' event histories."""
    spans: list[dict] = []
    records: list[dict] = []
    for incident_id, events in history_by_incident.items():
        spans.extend(project_incident_spans(incident_id, events))
        records.extend(project_incident_logs(incident_id, events))
    resource = {"attributes": build_attributes({"service.name": service, "service.instance.id": instance})}
    traces = {"resourceSpans": [{"resource": resource, "scopeSpans": [{"scope": SCOPE, "spans": spans}]}]}
    logs = {"resourceLogs": [{"resource": resource, "scopeLogs": [{"scope": SCOPE, "logRecords": records}]}]}
    return traces, logs


# --------------------------------------------------------------------
# STEP 4: POST TO THE COLLECTOR
# --------------------------------------------------------------------

def post_otlp(endpoint: str, signal: str, payload: dict, timeout_s: float) -> int:
    """POST one OTLP/JSON export request to a Collector's OTLP/HTTP receiver; return the HTTP status."""
    request = urllib.request.Request(f"{endpoint.rstrip('/')}/v1/{signal}", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return response.status


# --------------------------------------------------------------------
# STEP 5: PROMETHEUS / OPENMETRICS TEXT
# --------------------------------------------------------------------

def escape_label(value) -> str:
    """Return a label value escaped for the Prometheus text formats."""
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def format_labels(labels: dict) -> str:
    """Return {k="v",...} or an empty string."""
    if not labels:
        return ""
    parts: list[str] = []
    for key, value in labels.items():
        parts.append(f'{key}="{escape_label(value)}"')
    return "{" + ",".join(parts) + "}"


def format_family(lines: list[str], name: str, kind: str, help_text: str, openmetrics: bool) -> None:
    """Append the HELP and TYPE lines of one metric family (OpenMetrics counters drop the _total suffix)."""
    family = name[:-6] if openmetrics and kind == "counter" and name.endswith("_total") else name
    lines.append(f"# HELP {family} {help_text}")
    lines.append(f"# TYPE {family} {kind}")


def format_request_metrics(lines: list[str], requests: list[tuple], openmetrics: bool) -> None:
    """Append cumulative request counts and latency sums per route, method and status."""
    format_family(lines, "cha_api_requests_total", "counter", "API requests served by this instance", openmetrics)
    for route, method, status, count, _sum_ms in requests:
        lines.append(f"cha_api_requests_total{format_labels({'route': route, 'method': method, 'code': status})} {count}")
    format_family(lines, "cha_api_request_duration_ms", "summary", "Server-side wall time of API requests (ms)", openmetrics)
    for route, method, status, count, sum_ms in requests:
        labels = format_labels({"route": route, "method": method, "code": status})
        lines.append(f"cha_api_request_duration_ms_sum{labels} {round(sum_ms, 3)}")
        lines.append(f"cha_api_request_duration_ms_count{labels} {count}")


def format_exemplar(exemplar: dict | None, openmetrics: bool) -> str:
    """Return the OpenMetrics exemplar suffix for a sample, or an empty string."""
    if not exemplar or not openmetrics:
        return ""
    labels = format_labels({"trace_id": exemplar["trace_id"], "span_id": exemplar["span_id"]})
    return f" # {labels} 1 {exemplar['ts_unix']:.3f}"


def format_metrics(snapshot: dict, openmetrics: bool) -> str:
    """Return the platform's own metrics as Prometheus 0.0.4 text or OpenMetrics 1.0 text (with an exemplar)."""
    lines: list[str] = []
    format_request_metrics(lines, snapshot["requests"], openmetrics)
    format_family(lines, "cha_incidents", "gauge", "Incidents by lifecycle status", openmetrics)
    for status, count in sorted(snapshot["incidents_by_status"].items()):
        lines.append(f"cha_incidents{format_labels({'status': status})} {count}")
    format_family(lines, "cha_actions_executed_total", "counter", "Remediation actions executed (from the audit trail)", openmetrics)
    exemplar = format_exemplar(snapshot.get("action_exemplar"), openmetrics)
    lines.append(f"cha_actions_executed_total {snapshot['actions_executed']}{exemplar}")
    format_family(lines, "cha_own_slo_availability", "gauge", "API availability over the own-SLO window (non-5xx share)", openmetrics)
    availability = snapshot["availability"]
    lines.append(f"cha_own_slo_availability {availability if availability is not None else 'NaN'}")
    format_family(lines, "cha_up", "gauge", "1 while this API instance serves the scrape (dead-man's heartbeat)", openmetrics)
    lines.append("cha_up 1")
    if openmetrics:
        lines.append("# EOF")
    return "\n".join(lines) + "\n"
