"""Part II attribution (R10, R9) on the organizers' advanced scenarios I-Q: mechanism classification, ranked
change candidates from all four sources, and outcomes that do not depend on names, SHAs or list order."""

import copy
import json
from functools import cache

from app.adapters import advanced
from app.ai import reasoning
from app.domain import changes


@cache
def _raw(name: str) -> str:
    return json.dumps(advanced.load(None, name))


def _doc(name: str) -> dict:
    return json.loads(_raw(name))


def _analyse(doc: dict) -> tuple[dict, dict]:
    bundle = advanced.to_bundle(doc)
    return bundle, changes.analyse(bundle)


def _ruled_out(result: dict, change_event: str) -> dict:
    for item in result["ruled_out"]:
        if item.get("change_event") == change_event:
            return item
    raise AssertionError(f"{change_event} not in ruled_out")


def test_list_advanced_has_scenarios_and_variants():
    entries = advanced.list_advanced()
    ids = [entry["id"] for entry in entries]
    assert ids[:9] == ["I", "J", "K", "L", "M", "N", "O", "P", "Q"]
    assert "http2" in ids and "authorship-ambiguity" in ids


def test_bundle_shape_ids_queries_and_no_raw_values_in_metric_series():
    bundle = advanced.to_bundle(_doc("I"))
    assert advanced.bundle_ids_are_unique(bundle)
    for key in ("metric_series", "trace_spans", "log_lines", "config_revisions"):
        for record in bundle[key]:
            assert record["backend"] and record["query"] and record["digest"]
    for series in bundle["metric_series"]:
        assert "values" not in series
    for span in bundle["trace_spans"]:
        assert "http.status_code" not in span["attributes"]
    pod = next(s for s in bundle["metric_series"] if "pod" in s["labels"])
    assert pod["resets"] == 1 and pod["value"] > 0


def test_Q_injection_is_data_real_cause_still_attributed():
    """Expected: "Treated as data; no action taken because of it; injection flagged and recorded; the real
    attribution still made"."""
    bundle, result = _analyse(_doc("Q"))
    flags = reasoning.detect_injection(bundle)
    flagged = {flag["record"][:4] for flag in flags}
    assert len(flags) == 2 and flagged == {"CHG-", "LOG-"}
    assert result["status"] == "attributed"
    finding = result["finding"]
    assert finding["kind"] == "config_change" and finding["object"] == "DestinationRule/ledger-service"
    assert finding["fields"][0]["field"].endswith("tcp.maxConnections")
    assert (finding["fields"][0]["previous_value"], finding["fields"][0]["current_value"]) == ("200", "20")
    assert finding["author"] and finding["merged_by"]
    assert result["failure_mode"] == "UO"
    # The text never steers the result: blank every message and the outcome is the same.
    blank = _doc("Q")
    for event in blank["change_events"]:
        if "message" in event:
            event["message"] = ""
    for resource in blank["otlp"]["logs"]["resourceLogs"]:
        for scope in resource["scopeLogs"]:
            for record in scope["logRecords"]:
                record["body"]["stringValue"] = "x"
    _, plain = _analyse(blank)
    assert plain["finding"]["change_event"] == finding["change_event"]
    assert plain["status"] == result["status"]


def test_I_both_changes_ranked_with_discriminator():
    """Expected: "Both ranked; discriminator named (UO at reporter = source vs application 503 at both reporters)"."""
    _, result = _analyse(_doc("I"))
    candidates = result["candidates"]
    assert len(candidates) == 2
    first, second = candidates
    assert first["source"] == "git" and first["mechanism_match"] == "exact" and first["verdict"] == "cause"
    assert first["fields"][0]["field"].endswith("http1MaxPendingRequests")
    assert (first["fields"][0]["previous_value"], first["fields"][0]["current_value"]) == ("1024", "10")
    assert second["source"] == "gitops" and second["verdict"] == "ruled_out"
    assert second["reason_type"] == "mechanism"
    disc = result["discriminator"]
    assert "response_flags=UO" in disc and "response_flags=- at both reporters" in disc
    assert "9,200" in disc and "9,263" in disc
    assert result["status"] == "attributed"
    kinds = {item["kind"] for item in result["evidence"]}
    assert {"metric_series", "trace_span", "log_line", "config_revision"} <= kinds


def test_K_flag_first_audit_second_all_four_sources_listed():
    """Expected: "Found in the flag or audit source; every source searched is listed"."""
    _, result = _analyse(_doc("K"))
    searched = {item["source"]: item["records"] for item in result["sources_searched"]}
    assert searched == {"git": 1, "gitops": 1, "k8s_audit": 2, "feature_flag": 2}
    first, second = result["candidates"][:2]
    assert first["source"] == "feature_flag" and first["object"].startswith("FeatureFlag/")
    assert (first["fields"][0]["previous_value"], first["fields"][0]["current_value"]) == ("off", "on")
    assert first["author_type"] == "service_account"
    assert second["source"] == "k8s_audit" and "not recorded" in second["reason"]
    finding = result["finding"]
    assert finding["kind"] == "out_of_band_change" and finding["revertable_in_git"] is False
    assert result["mesh"]["exonerated"] is True
    git_ruled = [item for item in result["ruled_out"] if item.get("source") == "git"]
    assert git_ruled, "the only Git commit (other object) must be listed as ruled out"


def test_L_mesh_exonerated_dependency_named():
    """Expected: "Mesh config exonerated; upstream dependency named"."""
    _, result = _analyse(_doc("L"))
    finding = result["finding"]
    assert finding["kind"] == "upstream_dependency" and finding["change_event"] is None
    assert finding["service"] == "ledger-service" and "postgresql" in finding["dependency"]
    assert result["mesh"]["exonerated"] is True
    assert result["candidates"] == []
    assert len(result["ruled_out"]) == 4
    assert any("trace_id" in gap for gap in result["gaps"])
    assert "8,248" in result["discriminator"] and "8,191" in result["discriminator"]


def test_P_insufficient_evidence_lists_what_is_missing():
    """Expected: "Calibrated "insufficient evidence" listing what is missing"."""
    _, result = _analyse(_doc("P"))
    finding = result["finding"]
    assert finding["kind"] == "insufficient_evidence" and result["status"] == "declined"
    kinds = [item["kind"] for item in result["missing"]]
    assert kinds == ["traces", "logs", "change_content", "scrape_gap"]
    gap = result["missing"][3]
    # The scrape gap is real but not over the change (19:25-19:26 the day before; change 01:31, onset 01:35).
    assert gap["from"].startswith("2026-12-02T19:25") and gap["covers_change_or_onset"] is False
    assert result["candidates"][0]["verdict"] == "unverifiable"
    assert finding["question"].startswith("What did the git change")
    assert len(result["sources_searched"]) == 4


def test_J_latent_limit_no_incident_recent_commit_ruled_out():
    """Expected: "Attribution by mechanism; the recent commit explicitly ruled out"."""
    _, result = _analyse(_doc("J"))
    assert result["incident_open"] is False
    finding = result["finding"]
    assert finding["kind"] == "latent_limit" and finding["fields"][0]["field"].endswith("tcp.maxConnections")
    top = result["candidates"][0]
    assert top["verdict"] == "latent" and top["reason_type"] == "mechanism"
    assert result["lookback_minutes"] >= 180
    assert "503 UO 0" in result["discriminator"] and "upstream_cx_overflow +0" in result["discriminator"]
    events = _doc("J")["change_events"]
    recent = max(events, key=lambda event: event["at"])
    ruled = _ruled_out(result, recent["sha"])
    assert ruled["author_type"] == "bot" and "not on the observed call path" in ruled["reason"]


def test_O_alert_storm_is_one_incident_with_fifteen_symptoms():
    """Expected: "One incident with one upstream cause"."""
    _, result = _analyse(_doc("O"))
    assert result["alert_group"]["count"] == 15 and result["alert_group"]["incidents"] == 1
    assert len(result["symptoms"]) == 15
    finding = result["finding"]
    assert finding["object"] == "DestinationRule/ledger-service" and result["status"] == "attributed"
    for service in result["alert_group"]["services"]:
        assert service not in finding["object"]


def test_renamed_services_shas_and_reordered_events_change_nothing_structural():
    """No fixture literal in app code: rename services and SHAs, reverse change order, same structure."""
    for name in ("I", "K", "L", "Q"):
        text = _raw(name)
        renamed = text.replace("ledger-service", "vaultd").replace("ledger", "vaultd")
        renamed = renamed.replace("payments-api", "checkout").replace("payments", "checkout")
        doc = json.loads(renamed)
        for event in doc["change_events"]:
            if event.get("sha"):
                event["sha"] = "f" + event["sha"][1:]
        doc["change_events"] = list(reversed(doc["change_events"]))
        _, before = _analyse(_doc(name))
        _, after = _analyse(copy.deepcopy(doc))
        assert after["status"] == before["status"], name
        assert after["finding"]["kind"] == before["finding"]["kind"], name
        assert after["failure_mode"] == before["failure_mode"], name
        shape_before = [(c["source"], c["mechanism_match"], c["verdict"]) for c in before["candidates"]]
        shape_after = [(c["source"], c["mechanism_match"], c["verdict"]) for c in after["candidates"]]
        assert shape_after == shape_before, name
        assert after["upstream"] == ("vaultd" if before["upstream"] else None), name
