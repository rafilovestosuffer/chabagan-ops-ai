"""R7 / R13 telemetry: OTLP receivers store each record once, the pipeline fault detectors fire on small synthetic
payloads, own spans are projected from the event stream, and /api/metrics + /api/telemetry/self work.
Runs on a throw-away database, never calls a live model or a live Collector."""

import gzip
import json
import os
import tempfile
import time
from pathlib import Path

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient

from app.adapters import own_telemetry, store, telemetry_store
from app.application import telemetry
from app.domain import pipeline_faults
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}
FIXTURE_I = Path(__file__).resolve().parents[2] / "fixtures" / "advanced" / "scenario-I.json"


def _client():
    store.reset()
    c = TestClient(app)
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return c


def _attr(key, value):
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    return {"key": key, "value": {"stringValue": value}}


def _span(trace, span, parent, name, kind, status=0, attrs=None):
    return {"traceId": trace, "spanId": span, "parentSpanId": parent, "name": name, "kind": kind,
            "startTimeUnixNano": "1000", "endTimeUnixNano": "2000", "status": {"code": status},
            "attributes": [_attr(k, v) for k, v in (attrs or {}).items()]}


def _traces(spans, service="payments-api", collector=None):
    res = [_attr("service.name", service)] + ([_attr("collector.name", collector)] if collector else [])
    return {"resourceSpans": [{"resource": {"attributes": res}, "scopeSpans": [{"scope": {"name": "t"}, "spans": spans}]}]}


def _metrics(name, points):
    dps = []
    for ts, value, exemplars in points:
        dps.append({"timeUnixNano": str(ts), "asDouble": value, "attributes": [_attr("route", "/x")],
                    "exemplars": [{"traceId": t, "spanId": "00000000000000aa", "asDouble": 1} for t in exemplars]})
    metric = {"name": name, "sum": {"dataPoints": dps, "isMonotonic": True, "aggregationTemporality": 2}}
    return {"resourceMetrics": [{"resource": {"attributes": [_attr("service.name", "cha-bagan-ops")]},
                                 "scopeMetrics": [{"scope": {"name": "t"}, "metrics": [metric]}]}]}


def _ingest_header(resp):
    parts = dict(p.split("=") for p in resp.headers["X-Cha-Ingest"].split("; "))
    return int(parts["accepted"]), int(parts["duplicates"])


# ---------- receivers and dedupe ----------

def test_three_signals_land_in_three_tables_and_retries_are_not_double_counted():
    c = _client()
    doc = json.loads(FIXTURE_I.read_text(encoding="utf-8"))
    r = c.post("/api/otlp/v1/traces", json=doc["otlp"]["traces"])
    assert r.status_code == 200 and r.json() == {}
    assert _ingest_header(r) == (44, 0)
    # The exporter retries the same batch (gzip this time): every span is a duplicate.
    body = gzip.compress(json.dumps(doc["otlp"]["traces"]).encode())
    r = c.post("/api/otlp/v1/traces", content=body, headers={"Content-Type": "application/json", "Content-Encoding": "gzip"})
    assert _ingest_header(r) == (0, 44)
    assert _ingest_header(c.post("/api/otlp/v1/logs", json=doc["otlp"]["logs"])) == (4, 0)
    assert _ingest_header(c.post("/api/otlp/v1/logs", json=doc["otlp"]["logs"])) == (0, 4)
    m = _metrics("cha_up", [(1_000, 1.0, []), (2_000, 1.0, [])])
    assert _ingest_header(c.post("/api/otlp/v1/metrics", json=m)) == (2, 0)
    assert _ingest_header(c.post("/api/otlp/v1/metrics", json=m)) == (0, 2)
    assert telemetry_store.count_rows() == {"traces": 44, "logs": 4, "metrics": 2}


def test_protobuf_is_refused_with_a_hint():
    r = _client().post("/api/otlp/v1/traces", content=b"\x0a\x00", headers={"Content-Type": "application/x-protobuf"})
    assert r.status_code == 415 and r.json()["error"] == "OTLP_JSON_ONLY"


def test_queries_return_evidence_records_that_rerun_to_the_same_digest():
    c = _client()
    doc = json.loads(FIXTURE_I.read_text(encoding="utf-8"))
    c.post("/api/otlp/v1/traces", json=doc["otlp"]["traces"])
    c.post("/api/otlp/v1/logs", json=doc["otlp"]["logs"])
    first = telemetry_store.query_spans(trace_id="1bacb788f6226855f8add2be5ced19b3")
    assert len(first["rows"]) == 3
    assert set(first["evidence"]) >= {"id", "backend", "query", "digest"}
    assert first["evidence"]["backend"] == "sqlite:otel_spans"
    assert telemetry_store.query_spans(trace_id="1bacb788f6226855f8add2be5ced19b3")["evidence"]["digest"] == first["evidence"]["digest"]
    logs = telemetry_store.query_logs(trace_id="1bacb788f6226855f8add2be5ced19b3")
    assert len(logs["rows"]) == 1 and "overflow" in logs["rows"][0]["body"]
    via_api = c.get("/api/telemetry/query", params={"signal": "traces", "trace_id": "1bacb788f6226855f8add2be5ced19b3"}).json()
    assert via_api["evidence"]["digest"] == first["evidence"]["digest"]


# ---------- pipeline fault detectors (pure) ----------

def _rows(payload, source="otelcol-a"):
    return telemetry_store.flatten_spans(payload, source)


def test_broken_traceparent_orphan_client_span_in_scenario_I_is_evidence():
    doc = json.loads(FIXTURE_I.read_text(encoding="utf-8"))
    findings = pipeline_faults.find_orphan_client_spans(_rows(doc["otlp"]["traces"]))
    assert findings, "scenario I ships a CLIENT span that lost its parent"
    assert all(f["used_as"] == "evidence" for f in findings)
    assert any(f["peer"] == "ledger-service" for f in findings)


def test_broken_traceparent_trace_id_changes_across_a_hop():
    spans = _rows(_traces([
        _span("a" * 32, "1" * 16, "", "POST /charge", 2),
        _span("a" * 32, "2" * 16, "1" * 16, "ledger", 3),
        _span("b" * 32, "3" * 16, "2" * 16, "POST /ledger", 2),  # new trace id, parent in trace a
    ]))
    findings = pipeline_faults.find_cross_trace_parents(spans)
    assert len(findings) == 1 and findings[0]["subtype"] == "trace_id_mismatch" and findings[0]["trace_id"] == "b" * 32
    assert pipeline_faults.find_orphan_client_spans(spans) == []


def test_split_tail_sampler_partial_error_trace_across_two_collectors():
    a = _rows(_traces([_span("c" * 32, "1" * 16, "", "root", 2, status=2)], collector="otelcol-a"))
    b = _rows(_traces([_span("c" * 32, "4" * 16, "9" * 16, "db", 3, status=2)], collector="otelcol-b"))
    findings = pipeline_faults.find_split_sampled_traces(a + b)
    assert len(findings) == 1
    assert findings[0]["missing_parents"] == 1 and findings[0]["collectors"] == ["otelcol-a", "otelcol-b"]
    complete = _rows(_traces([_span("d" * 32, "1" * 16, "", "root", 2, status=2),
                              _span("d" * 32, "2" * 16, "1" * 16, "child", 3)]))
    assert pipeline_faults.find_split_sampled_traces(complete) == []


def test_split_tail_sampler_lost_leaf_call_is_caught_but_an_unreached_server_span_is_not():
    # What the live --split replay of scenario K produced: the successful kyc CLIENT span went to the other
    # replica and was sampled away, so nothing dangles; the root's kyc call is missing from the error trace.
    full = _rows(_traces([_span("e" * 32, "1" * 16, "", "POST /charge", 2),
                          _span("e" * 32, "2" * 16, "1" * 16, "kyc", 3),
                          _span("e" * 32, "3" * 16, "1" * 16, "ledger", 3),
                          _span("e" * 32, "4" * 16, "3" * 16, "POST /ledger", 2)]))
    partial = _rows(_traces([_span("f" * 32, "1" * 16, "", "POST /charge", 2, status=2),
                             _span("f" * 32, "3" * 16, "1" * 16, "ledger", 3, status=2)]))
    # Scenario I shape: the ledger call overflowed (UO) before reaching ledger, so no ledger SERVER span exists.
    unreached = _rows(_traces([_span("a1" * 16, "1" * 16, "", "POST /charge", 2, status=2),
                               _span("a1" * 16, "2" * 16, "1" * 16, "kyc", 3),
                               _span("a1" * 16, "3" * 16, "1" * 16, "ledger", 3, status=2)]))
    findings = pipeline_faults.find_split_sampled_traces(full + partial + unreached)
    assert len(findings) == 1
    assert findings[0]["trace_id"] == "f" * 32 and findings[0]["missing_calls"] == ["kyc"]
    assert findings[0]["strength"] == "suspected" and findings[0]["subtype"] == "partial_error_trace"
    routed = _rows(_traces([_span("9" * 32, "1" * 16, "", "POST /charge", 2)], collector="otelcol-a"))
    routed += _rows(_traces([_span("9" * 32, "2" * 16, "1" * 16, "kyc", 3)], collector="otelcol-b"))
    split = pipeline_faults.find_split_sampled_traces(routed)
    assert split[0]["subtype"] == "split_routing" and split[0]["strength"] == "confirmed"


def test_exemplars_dropped_and_join_gaps():
    points = telemetry_store.flatten_metrics(_metrics("cha_actions_executed_total", [(1, 1.0, []), (2, 2.0, [])]), "a")
    dropped = pipeline_faults.find_dropped_exemplars(points, ["cha_actions_executed"])
    assert len(dropped) == 1 and dropped[0]["metric"] == "cha_actions_executed"
    with_ex = telemetry_store.flatten_metrics(_metrics("cha_actions_executed_total", [(3, 3.0, ["e" * 32])]), "a")
    assert pipeline_faults.find_dropped_exemplars(with_ex, ["cha_actions_executed"]) == []
    gaps = pipeline_faults.find_exemplar_join_gaps(with_ex, known_trace_ids=set())
    assert len(gaps) == 1 and gaps[0]["trace_id"] == "e" * 32
    assert pipeline_faults.find_exemplar_join_gaps(with_ex, known_trace_ids={"e" * 32}) == []


def test_collector_outage_is_a_labelled_window_and_counted_once():
    now = 10_000.0
    receipts = []
    for t in range(0, 300, 10):  # scrape every 10 s for 5 min ...
        receipts.append({"received_unix": now - 400 + t, "accepted": 5, "duplicates": 0})
    # ... then 90 s of silence, then the Collector is back and resends one batch it had queued
    receipts.append({"received_unix": now - 400 + 290 + 90, "accepted": 5, "duplicates": 5})
    verdict = pipeline_faults.evaluate_degraded_mode(receipts, gap_seconds=30, dead_mans_seconds=45, now=now)
    assert verdict["active"] is False and len(verdict["closed_windows"]) == 1
    window = verdict["closed_windows"][0]
    assert window["seconds"] == 90 and window["duplicates_ignored"] == 5
    during = pipeline_faults.evaluate_degraded_mode(receipts[:-1], 30, 45, now=now - 400 + 290 + 60)
    assert during["active"] is True and during["state"] == "degraded" and during["windows"][-1]["ongoing"]
    # A counter re-sent after the hole and a restart reset: each timestamp counts once, the reset is not negative.
    points = [{"ts_ns": 1, "value": 10}, {"ts_ns": 2, "value": 15}, {"ts_ns": 2, "value": 15}, {"ts_ns": 3, "value": 4}]
    assert pipeline_faults.compute_counter_increase(points) == 9


def test_direct_writes_during_an_outage_do_not_hide_the_hole():
    receipts = [{"source": "otelcol", "received_unix": 0.0, "accepted": 1, "duplicates": 0},
                {"source": "direct", "received_unix": 40.0, "accepted": 19, "duplicates": 30},
                {"source": "otelcol", "received_unix": 95.0, "accepted": 1, "duplicates": 0}]
    delivered, direct = telemetry.split_receipts(receipts)
    assert len(delivered) == 2 and len(direct) == 1
    verdict = pipeline_faults.evaluate_degraded_mode(delivered, 30, 45, now=96.0)
    assert [w["seconds"] for w in verdict["closed_windows"]] == [95.0]


def test_pipeline_endpoint_reports_findings_and_degraded_flag():
    c = _client()
    doc = json.loads(FIXTURE_I.read_text(encoding="utf-8"))
    c.post("/api/otlp/v1/traces", json=doc["otlp"]["traces"])
    p = c.get("/api/telemetry/pipeline").json()
    assert p["counts"]["broken_traceparent"] >= 1
    assert p["stored"]["traces"] == 44
    assert p["degraded"]["state"] == "ok"
    assert p["evidence"][0]["backend"] == "sqlite:otel_spans"


# ---------- own telemetry (R13) ----------

def _resolved_incident(c):
    inc = c.post("/api/scenarios/B/run", json={"reading": "corrected"}).json()
    c.post(f'/api/incidents/{inc["id"]}/attribution', json={**SRE, "decision": "confirm", "rationale": "ok"})
    return inc["id"]


def test_own_spans_cover_incident_stages_and_tool_calls():
    c = _client()
    incident_id = _resolved_incident(c)
    spans = own_telemetry.project_incident_spans(incident_id, store.history(incident_id))
    kinds = {}
    for s in spans:
        t = next(a["value"]["stringValue"] for a in s["attributes"] if a["key"] == "cha.span_type")
        kinds[t] = kinds.get(t, 0) + 1
    assert kinds["incident"] == 1 and kinds["stage"] >= 2
    ids = {s["spanId"] for s in spans}
    assert all(s["parentSpanId"] in ids for s in spans if s["parentSpanId"])
    assert len({s["traceId"] for s in spans}) == 1


def test_llm_attempts_become_client_spans_with_measured_ms():
    events = [
        {"id": 1, "ts": "2026-12-04T10:00:00+00:00", "event_type": "incident_detected", "actor": "platform", "note": "x", "data": {}},
        {"id": 2, "ts": "2026-12-04T10:00:00+00:00", "event_type": "status_changed", "actor": "platform", "note": "a -> b",
         "data": {"from": "DETECTED", "to": "ATTRIBUTING"}},
        {"id": 3, "ts": "2026-12-04T10:00:09+00:00", "event_type": "agent_step", "actor": "agent", "note": "step 1",
         "data": {"tool": "read_intent", "ms": 9000, "attempts": [{"model": "m1", "ms": 4000, "error": "HTTP 503"},
                                                                  {"model": "m2", "ms": 5000, "ok": True}]}},
    ]
    spans = own_telemetry.project_incident_spans("INC-T", events)
    llm = [s for s in spans if s["name"].startswith("llm ")]
    assert [s["name"] for s in llm] == ["llm m1", "llm m2"]
    assert llm[0]["status"]["code"] == 2 and llm[1]["status"]["code"] == 0
    assert int(llm[1]["endTimeUnixNano"]) - int(llm[1]["startTimeUnixNano"]) == 5_000_000_000
    tool = next(s for s in spans if s["name"] == "tool read_intent")
    assert llm[0]["parentSpanId"] == tool["spanId"]


def test_export_without_collector_writes_direct_and_reexport_is_not_double_counted(monkeypatch):
    c = _client()
    incident_id = _resolved_incident(c)
    settings = telemetry.load_settings() | {"collector_otlp_http": "http://127.0.0.1:9"}  # nothing listens on port 9
    monkeypatch.setattr(telemetry, "load_settings", lambda: settings)
    first = c.post("/api/telemetry/export", json={"incident_id": incident_id}).json()
    # The Collector is unreachable: the port refuses, so the platform labels the path and writes straight to the store.
    assert first["path"] == "direct" and first["degraded"] is True
    stored = telemetry_store.count_rows()
    assert stored["traces"] == first["spans"] and stored["logs"] == first["logs"]
    second = c.post("/api/telemetry/export", json={"incident_id": incident_id}).json()
    assert second["stored"][0]["duplicates"] == first["spans"]
    assert telemetry_store.count_rows() == stored


def test_metrics_endpoint_prometheus_and_openmetrics_with_exemplar():
    c = _client()
    c.get("/api/health")
    text = c.get("/api/metrics").text
    assert "# TYPE cha_api_requests_total counter" in text and "cha_up 1" in text and "# EOF" not in text
    om = c.get("/api/metrics", headers={"Accept": "application/openmetrics-text; version=1.0.0"})
    assert om.headers["content-type"].startswith("application/openmetrics-text")
    assert "# TYPE cha_api_requests counter" in om.text and om.text.endswith("# EOF\n")


def test_self_view_own_slo_and_dead_mans_switch():
    c = _client()
    for _ in range(5):
        c.get("/api/health")
    s = c.get("/api/telemetry/self").json()
    assert s["own_slo"]["objective"] == 0.99 and s["own_slo"]["requests"] >= 5
    assert s["dead_mans_switch"]["state"] == "never_received" and s["dead_mans_switch"]["firing"] is False
    c.post("/api/otlp/v1/metrics", json=_metrics("cha_up", [(time.time_ns(), 1.0, [])]))
    s = c.get("/api/telemetry/self").json()
    assert s["dead_mans_switch"]["state"] == "clear"
    assert s["degraded_mode"]["active"] is False
