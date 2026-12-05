"""Intake tests (tests/test_intake.py): malformed Part I / Part II input is repaired or set aside with a gap, never
an exception, and the shipped fixtures pass through unchanged."""

from __future__ import annotations

import copy
import json
from datetime import timedelta, timezone

from app.adapters import advanced, fixtures
from app.domain import classify, counters, intake
from app.domain.changes import common, signals

DHAKA = timezone(timedelta(hours=6))


def load_a() -> tuple[dict, list[dict]]:
    """Return scenario A's bundle and rows as service._new_request_incident builds them."""
    data = fixtures.load("fixtures/corrected", "A")
    rows = data.pop("request_rows")
    bundle = copy.deepcopy({k: data.get(k) for k in ("window", "context", "metric_series", "log_lines", "trace_spans", "config_revisions")})
    return bundle, rows


def test_times_in_every_form():
    assert intake.normalise_time("2026-12-03T02:00:00+06:00", DHAKA) == ("2026-12-03T02:00:00+06:00", None)
    assert intake.normalise_time("2026-12-02T20:00:00Z", DHAKA)[0] == "2026-12-02T20:00:00+00:00"
    naive, note = intake.normalise_time("2026-12-03T02:00:00", DHAKA)
    assert naive == "2026-12-03T02:00:00+06:00" and "offset" in note
    for epoch in (1796241600, "1796241600000", 1796241600000000, "1796241600000000000"):
        assert intake.normalise_time(epoch, DHAKA)[0] == "2026-12-03T02:00:00+06:00"
    assert intake.normalise_time("soon", DHAKA)[0] is None
    assert intake.normalise_time(None, DHAKA) == (None, None)


def test_shipped_bundle_is_unchanged():
    bundle, rows = load_a()
    before = json.dumps(bundle, sort_keys=True)
    gaps = intake.clean_request_bundle(bundle, rows, "payments-api")
    after = {k: v for k, v in bundle.items() if k not in ("intake_gaps", "incomplete_revisions")}
    assert json.dumps(after, sort_keys=True) == before
    assert bundle["incomplete_revisions"] == [] and gaps == []
    assert len(rows) == 30000


def test_broken_revision_is_set_aside_with_a_gap():
    bundle, rows = load_a()
    bundle["config_revisions"][0]["field"] = None
    bundle["config_revisions"][1]["previous_value"] = ["100"]
    bundle["config_revisions"][1]["committed_at"] = "2026-11-27T15:12:00"
    rid = bundle["config_revisions"][0]["id"]
    gaps = intake.clean_request_bundle(bundle, rows, "payments-api")
    assert [r["id"] for r in bundle["incomplete_revisions"]] == [rid]
    assert any(rid in g and "manual review" in g for g in gaps)
    assert bundle["config_revisions"][0]["previous_value"] is None
    assert bundle["config_revisions"][0]["committed_at"].endswith("+06:00")


def test_bad_evidence_records_and_rows():
    bundle, rows = load_a()
    bundle["metric_series"][0]["value"] = float("nan")
    bundle["metric_series"][1]["labels"] = None
    bundle["log_lines"][0]["message"] = None
    bundle["trace_spans"][0]["attributes"] = None
    bundle["log_lines"].append(dict(bundle["log_lines"][1]))
    bundle["context"] = None
    rows[0]["outcome"] = "timeout"
    rows[1]["attempt_number"] = "two"
    gaps = intake.clean_request_bundle(bundle, rows, "payments-api")
    assert len(rows) == 29999 and rows[0]["attempt_number"] == 1
    assert bundle["trace_spans"][0]["attributes"] == {} and bundle["log_lines"][0]["message"] == ""
    assert bundle["context"] == {"services": [], "edge_path": []}
    assert any("duplicate id" in g for g in gaps) and any("value" in g for g in gaps)
    classify.signals(bundle)  # tolerant after cleaning


def test_classify_alone_is_tolerant():
    assert classify.status_of(None) is None
    assert classify.status_of({"http.response.status_code": "five hundred"}) is None
    assert classify.parse_log_message(None) == {"msg": ""}
    out = classify.signals({"trace_spans": [{"id": "S", "status_code": "ERROR", "attributes": None}],
                            "log_lines": [{"id": "L", "level": "error", "message": None, "response_flags": "ZZ"}]})
    assert [s["evidence_id"] for s in out] == ["S", "L"]


def test_part2_faults_become_gaps():
    doc = copy.deepcopy(advanced.load(None, "I"))
    doc["counters"][0]["values"] = ["x", float("nan"), None]
    doc["window"] = None
    doc["change_events"][0]["at"] = "1796240400"
    spans = doc["otlp"]["traces"]["resourceSpans"][0]["scopeSpans"][0]["spans"]
    spans[0].pop("traceId")
    spans[1]["startTimeUnixNano"] = "soon"
    doc["otlp"]["logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]["attributes"] = "oops"
    bundle = advanced.to_bundle(doc)
    gaps = bundle["intake_gaps"]
    assert any("window" in g for g in gaps) and any("trace or span id" in g for g in gaps)
    assert any("unreadable samples" in g for g in gaps)
    assert len(bundle["counters"][0]["values"]) == len(bundle["counters"][1]["values"])


def test_part2_shipped_has_no_window_or_counter_gaps():
    bundle = advanced.to_bundle(advanced.load(None, "I"))
    assert not [g for g in bundle["intake_gaps"] if "window" in g or "counter" in g]


def test_arithmetic_helpers_tolerate_bad_values():
    totals, gaps = counters.running_total([1, "2", float("nan"), 4])
    assert totals == [0.0, 0.0, 0.0, 3.0] and gaps == {1, 2}
    assert signals.increase_between([0.0, 1.0], 0, 99) == 1.0
    assert common.format_count(float("nan")) == "0"
    assert common.minute_of({"start": "2026-12-03T02:00:00+06:00", "step_seconds": 60}, "2026-12-03T02:05:00") == 5
    assert common.parse_time("soon") is None


def test_missing_flag_columns_and_ambiguous_metrics_name_the_consequence():
    bundle, rows = load_a()
    for row in rows:
        row.pop("is_canary")
        row.pop("attempt_number")
    bundle["metric_series"].append({**bundle["metric_series"][0], "id": "MET-COPY"})
    gaps = intake.clean_request_bundle(bundle, rows, "payments-api")
    assert any("is_canary" in g and "canary-route" in g for g in gaps)
    assert any("retries" in g for g in gaps)
    assert any("MET-COPY" in g and "label is missing" in g for g in gaps)


def test_part2_document_without_window_or_counters_loads_in_a_safe_shape():
    doc = copy.deepcopy(advanced.load(None, "I"))
    doc["window"], doc["counters"] = None, None
    clean = advanced.repair_shape(doc)
    assert isinstance(clean["window"]["start"], str) and clean["counters"] == []
    assert advanced.repair_shape(advanced.load(None, "I"))["window"] == advanced.load(None, "I")["window"]


def test_more_envoy_flags_and_compound_values():
    assert classify.mode_of("FI")["mode"] == "fault_injected_abort"
    assert classify.mode_of("UAEX")["mode"] == "ext_authz_denied"
    assert classify.mode_of("UF,URX")["flag"] == "UF"
    assert classify.mode_of("ZZ")["mode"] == "unknown"
    assert classify.flag_from_text("fault filter abort") == "FI"
    assert classify.flag_from_text("ext_authz check denied") == "UAEX"
    assert classify.flag_from_text("upstream reset reason: overflow") == "UO"
