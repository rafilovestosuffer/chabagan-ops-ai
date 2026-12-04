"""Telemetry Pipeline and Own Telemetry Orchestrator (backend/app/application/telemetry.py)

Full Flow:
  STEP 1: Ingest OTLP/JSON from the Collector into one backend per signal (R7)
  STEP 2: Evaluate the pipeline: broken traceparent, split sampler, dropped exemplars, outage / degraded mode (R7)
  STEP 3: Export the platform's own spans and logs, through the Collector or straight to the store (R13)
  STEP 4: Serve the platform's own metrics for the Collector's prometheus receiver (R13, 14B)
  STEP 5: Report own SLO, dead-man's switch and degraded mode (R13)
"""

from __future__ import annotations

import time
import urllib.error

from app import config as config_mod
from app.adapters import own_telemetry, selfmetrics, store, telemetry_store
from app.application import service
from app.domain import pipeline_faults

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

SIGNALS = ("traces", "metrics", "logs")
NS = 1_000_000_000
_last_scrape: dict = {"unix": None}  # wall time this instance last served /api/metrics (per process)


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def load_settings() -> dict:
    """Return the [telemetry] section of the effective configuration."""
    return config_mod.effective()["telemetry"]


def load_platform_service() -> str:
    """Return the service name the platform's own telemetry carries."""
    return config_mod.effective()["observability"]["platform_service"]


# --------------------------------------------------------------------
# STEP 1: INGEST
# --------------------------------------------------------------------

def ingest_signal(signal: str, payload: dict, source: str) -> dict:
    """Store one OTLP/JSON export request in the backend of its signal and return accepted/duplicate counts."""
    if signal not in SIGNALS:
        raise service.ApiError(404, "UNKNOWN_SIGNAL", f"unknown OTLP signal {signal}", "use traces, metrics or logs")
    return telemetry_store.ingest(signal, payload, source)


# --------------------------------------------------------------------
# STEP 2: PIPELINE FAULTS
# --------------------------------------------------------------------

def collect_exemplar_trace_ids(points: list[dict]) -> list[str]:
    """Return every distinct trace id named by an exemplar on the given metric points."""
    ids: list[str] = []
    for point in points:
        for exemplar in point.get("exemplars") or []:
            if exemplar.get("trace_id") and exemplar["trace_id"] not in ids:
                ids.append(exemplar["trace_id"])
    return ids


def format_window_times(degraded: dict) -> dict:
    """Return the degraded verdict with ISO times added to each silent window."""
    for window in degraded.get("windows", []) + degraded.get("closed_windows", []):
        window["start_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(window["start"]))
        window["end_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(window["end"])) if window["end"] else None
    return degraded


def split_receipts(receipts: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return (receipts delivered by a Collector, receipts written directly by the platform while it was away)."""
    delivered: list[dict] = []
    direct: list[dict] = []
    for receipt in receipts:
        if receipt["source"] == "direct":
            direct.append(receipt)
        else:
            delivered.append(receipt)
    return delivered, direct


def query_exemplar_metrics(settings: dict, start_ns: int) -> list[dict]:
    """Return one metric query (evidence + rows) per metric that should carry exemplars, as exposed or with _total."""
    results: list[dict] = []
    for base in settings["exemplar_metrics"]:
        for name in (base, base + "_total"):
            results.append(telemetry_store.query_metric(name=name, start_ns=start_ns))
    return results


def build_pipeline_view() -> dict:
    """Run the pipeline fault detectors over the stored telemetry and return findings with their evidence."""
    settings = load_settings()
    now = time.time()
    # STEP 2a: Read the three backends (evidence records for every read)
    spans = telemetry_store.query_spans(limit=settings["detector_span_limit"])
    metric_queries = query_exemplar_metrics(settings, int((now - settings["lookback_seconds"]) * NS))
    points = {"rows": [], "evidence": []}
    for result in metric_queries:
        points["rows"].extend(result["rows"])
        points["evidence"].append(result["evidence"])
    known = telemetry_store.find_known_trace_ids(collect_exemplar_trace_ids(points["rows"]))
    # Only Collector deliveries define an outage; direct writes made while it was away are counted separately.
    delivered, direct = split_receipts(telemetry_store.list_receipts(now - settings["lookback_seconds"]))
    # STEP 2b: Detect
    findings = pipeline_faults.evaluate_pipeline(spans["rows"], points["rows"], known, delivered, settings, now)
    findings["degraded"] = format_window_times(findings["degraded"])
    findings["degraded"]["direct_writes"] = pipeline_faults.count_duplicates_after(direct, 0)
    return {
        "generated_at": store.now_utc(),
        "stored": telemetry_store.count_rows(),
        "evidence": [spans["evidence"], *points["evidence"]],
        "settings": {k: settings[k] for k in ("outage_gap_seconds", "dead_mans_seconds", "lookback_seconds", "exemplar_metrics")},
        **findings,
    }


# --------------------------------------------------------------------
# STEP 3: EXPORT OWN SPANS AND LOGS
# --------------------------------------------------------------------

def collect_histories(incident_id: str | None) -> dict[str, list[dict]]:
    """Return {incident_id: events} for one incident or for every stored incident."""
    if incident_id:
        events = store.history(incident_id)
        if not events:
            raise service.ApiError(404, "INCIDENT_NOT_FOUND", f"no events for {incident_id}", "see GET /api/incidents")
        return {incident_id: events}
    histories: dict[str, list[dict]] = {}
    for row in store.list_incident_rows():
        histories[row["id"]] = store.history(row["id"])
    return histories


def write_direct(traces: dict, logs: dict) -> list[dict]:
    """Write the payloads straight to the telemetry store (used while the Collector is unreachable)."""
    results: list[dict] = []
    results.append(telemetry_store.ingest("traces", traces, "direct"))
    results.append(telemetry_store.ingest("logs", logs, "direct"))
    return results


def export_own_telemetry(incident_id: str | None, instance: str) -> dict:
    """Project incident events into spans and logs and send them through the Collector, else straight to the store."""
    settings = load_settings()
    histories = collect_histories(incident_id)
    traces, logs = own_telemetry.build_export_payloads(histories, load_platform_service(), instance)
    span_count = len(traces["resourceSpans"][0]["scopeSpans"][0]["spans"])
    log_count = len(logs["resourceLogs"][0]["scopeLogs"][0]["logRecords"])
    summary = {"incidents": list(histories), "spans": span_count, "logs": log_count,
               "collector": settings["collector_otlp_http"]}
    try:
        statuses = {}
        for signal, payload in (("traces", traces), ("logs", logs)):
            statuses[signal] = own_telemetry.post_otlp(settings["collector_otlp_http"], signal, payload,
                                                       settings["export_timeout_seconds"])
        return summary | {"path": "collector", "http_status": statuses}
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        results = write_direct(traces, logs)
        return summary | {"path": "direct", "degraded": True, "collector_error": f"{type(exc).__name__}: {exc}",
                          "stored": results}


# --------------------------------------------------------------------
# STEP 4: OWN METRICS FOR THE PROMETHEUS RECEIVER
# --------------------------------------------------------------------

def compute_availability(settings: dict) -> dict:
    """Return the own SLO: API availability (non-5xx share) over the configured window from measured requests."""
    total, errors, covered = selfmetrics.window_counts(settings["own_slo_window_seconds"])
    objective = settings["own_slo_objective"]
    if total == 0:
        return {"objective": objective, "window_seconds": settings["own_slo_window_seconds"], "covered_seconds": covered,
                "requests": 0, "errors": 0, "availability": None, "burn_rate": None, "budget_remaining": None,
                "state": "no_traffic"}
    availability = (total - errors) / total
    burn = (errors / total) / (1 - objective)
    return {"objective": objective, "window_seconds": settings["own_slo_window_seconds"], "covered_seconds": covered,
            "requests": total, "errors": errors, "availability": round(availability, 5), "burn_rate": round(burn, 3),
            "budget_remaining": round(1 - burn, 4), "state": "met" if availability >= objective else "breached"}


def find_action_exemplar() -> tuple[int, dict | None]:
    """Return (actions executed, exemplar pointing at the latest action's span in its incident trace)."""
    executed = store.events_of(("action_executed",))
    if not executed:
        return 0, None
    latest = executed[-1]
    exemplar = {"trace_id": own_telemetry.build_trace_id(latest["entity_id"]),
                "span_id": own_telemetry.build_span_id(latest["entity_id"], f'event:{latest["id"]}'),
                "ts_unix": own_telemetry.parse_event_ns(latest["ts"]) / NS}
    return len(executed), exemplar


def count_incidents_by_status() -> dict:
    """Return {status: count} over stored incidents."""
    counts: dict = {}
    for row in store.list_incident_rows():
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return counts


def render_metrics(accept: str) -> tuple[str, str]:
    """Return (body, content type) of /api/metrics: OpenMetrics with an exemplar when the scraper accepts it."""
    _last_scrape["unix"] = time.time()
    actions, exemplar = find_action_exemplar()
    snapshot = {"requests": selfmetrics.totals(), "incidents_by_status": count_incidents_by_status(),
                "actions_executed": actions, "action_exemplar": exemplar,
                "availability": compute_availability(load_settings())["availability"]}
    openmetrics = "application/openmetrics-text" in (accept or "")
    content_type = own_telemetry.OPENMETRICS_TYPE if openmetrics else own_telemetry.PROMETHEUS_TYPE
    return own_telemetry.format_metrics(snapshot, openmetrics), content_type


# --------------------------------------------------------------------
# STEP 5: OWN SLO, DEAD-MAN'S SWITCH, DEGRADED MODE
# --------------------------------------------------------------------

def evaluate_dead_mans_switch(settings: dict, now: float) -> dict:
    """Return the dead-man's switch: fires when no metrics came back from the Collector for dead_mans_seconds."""
    last = telemetry_store.find_last_receipt("metrics")
    limit = settings["dead_mans_seconds"]
    served = _last_scrape["unix"]
    base = {"condition": f"no metrics delivered by the Collector for more than {limit} s",
            "recovery": "a metrics export from the Collector arrives again", "limit_seconds": limit,
            "last_scrape_served_seconds_ago": round(now - served, 1) if served else None}
    if last is None:
        return base | {"state": "never_received", "firing": False, "last_metrics_at": None,
                       "note": "no Collector has delivered metrics to this store yet; start it with scripts/start-collector.ps1"}
    age = round(now - last["received_unix"], 1)
    firing = age > limit
    return base | {"state": "firing" if firing else "clear", "firing": firing, "last_metrics_at": last["received_at"],
                   "seconds_since_last_metrics": age}


def find_llm_state() -> dict:
    """Return the state of the last recorded model call (from agent_step events), for degraded-mode labelling."""
    for event in store.all_events(limit=500):
        attempts = (event.get("data") or {}).get("attempts")
        if event["event_type"] != "agent_step" or not attempts:
            continue
        ok = False
        for attempt in attempts:
            ok = ok or bool(attempt.get("ok"))
        return {"state": "ok" if ok else "down", "at": event["ts"], "incident_id": event["entity_id"],
                "attempts": len(attempts)}
    return {"state": "not_used", "at": None}


def build_degraded_mode(dead_mans: dict) -> dict:
    """Return the labelled degraded mode across the Collector, the telemetry store and the LLM."""
    components: list[dict] = [
        {"name": "collector", "state": "down" if dead_mans["firing"] else dead_mans["state"]},
        {"name": "telemetry_store", "state": "ok" if store.reachable() else "down"},
        {"name": "llm", **find_llm_state()},
    ]
    down: list[str] = []
    for component in components:
        if component["state"] == "down":
            down.append(component["name"])
    label = f'DEGRADED: {", ".join(down)} down; analysis continues on stored data' if down else None
    return {"active": bool(down), "label": label, "components": components}


def build_self_view() -> dict:
    """Return the platform's own SLO, dead-man's switch and degraded mode (R13)."""
    settings = load_settings()
    now = time.time()
    dead_mans = evaluate_dead_mans_switch(settings, now)
    return {
        "generated_at": store.now_utc(),
        "own_slo": compute_availability(settings) | {
            "method": "share of /api requests answered without a 5xx in the window, measured by the ASGI middleware "
                      "of this instance (selfmetrics); all /api routes count, including telemetry ingest"},
        "dead_mans_switch": dead_mans,
        "degraded_mode": build_degraded_mode(dead_mans),
    }
