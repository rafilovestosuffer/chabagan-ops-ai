"""Part II variants (R10, R8, R11 inputs): one test per variant file, each asserting the top candidate, the status and
the key reason words that the statement and the fixture research expect.

Expected behaviour is cited from docs/research/fixtures-variants.md ("Correct behaviour" lines) and, for N, from
docs/research/fixtures-advanced-NQ.md section N.5; R10 itself is docs/PROBLEM.md lines 1998-2006."""

import importlib.util
import json
from functools import cache
from pathlib import Path

import pytest

from app import config
from app.adapters import advanced
from app.domain import changes, slo72

REPO = Path(__file__).resolve().parents[2]


@cache
def _raw(name: str) -> str:
    return json.dumps(advanced.load(None, name))


@cache
def _result(name: str) -> dict:
    return changes.analyse(advanced.to_bundle(json.loads(_raw(name))))


def _context(name: str) -> dict:
    return json.loads(_raw(name))["context"]


def _candidate(result: dict, change_event: str) -> dict:
    for candidate in result["candidates"]:
        if candidate["change_event"] == change_event:
            return candidate
    raise AssertionError(f"{change_event} not ranked")


def _ruled_out(result: dict, change_event: str) -> dict:
    for item in result["ruled_out"]:
        if item.get("change_event") == change_event:
            return item
    raise AssertionError(f"{change_event} not in ruled_out")


def _field(entry: dict) -> tuple[str, str, str]:
    field = entry["fields"][0]
    return field["field"].split(".")[-1], field["previous_value"], field["current_value"]


# ---- R10 variants ----


def test_stats_missing_counter_is_unknown_not_zero_and_confidence_drops():
    """fixtures-variants.md 172-174: attribute to http1MaxPendingRequests 1024->10, say the pending/active/ejection
    counters are not exported by proxyStatsMatcher, never read them as zero, lower the confidence."""
    result = _result("stats-missing")
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and _field(top) == ("http1MaxPendingRequests", "1024", "10")
    assert top["counter_confirmed"] is False
    assert (result["status"], result["confidence"]) == ("attributed", "medium")
    disc = result["discriminator"]
    assert "upstream_rq_pending_overflow not exported (proxyStatsMatcher)" in disc
    assert "upstream_rq_pending_overflow +0" not in disc and "ejections_active max 0" not in disc
    gap = " ".join(result["gaps"])
    assert ".*upstream_cx_.*" in gap and "never as 0" in gap and "ejection cannot be ruled out" in gap


def test_http2_names_http2MaxRequests_and_calls_maxConnections_a_red_herring():
    """fixtures-variants.md 198-200: http2MaxRequests 1000->50 is the limit (rq_active_overflow); maxConnections
    200->100 in the same commit is a red herring (cx_overflow stays 0 under HTTP/2)."""
    result = _result("http2")
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and top["mechanism_field"].endswith("http2MaxRequests")
    assert "upstream_rq_active_overflow +8," in top["reason"]
    verdicts = {item["field"].split(".")[-1]: item["match"] for item in top["field_verdicts"]}
    assert verdicts == {"http2MaxRequests": "exact", "maxConnections": "contradicted"}
    assert "red herring" in top["reason"] and "HTTP/2" in top["reason"]
    assert (result["status"], result["confidence"]) == ("attributed", "high")


def test_ambient_waypoint_limit_is_at_the_shared_waypoint_not_the_caller():
    """fixtures-variants.md 234-236: the limit is at ledger-service-waypoint, every caller is in the blast radius,
    and scaling payments-api does not raise a limit shared at the waypoint (errata 7)."""
    result = _result("ambient-waypoint")
    waypoint = _context("ambient-waypoint")["waypoints"][0]
    assert result["enforcement_point"] == waypoint["name"]
    assert set(result["callers"]) == set(waypoint["callers"])
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and _field(top) == ("maxConnections", "400", "40")
    assert waypoint["name"] in top["reason"] and top["counter_confirmed"] is True
    disc = result["discriminator"]
    assert "reporter=waypoint" in disc and "scaling a caller does not raise it" in disc
    assert "not exported" not in disc and "sidecar refused" not in disc
    assert not any("not exported" in gap for gap in result["gaps"])
    scale = [item for item in result["ruled_out"] if "scale payments-api" in item["alternative"]]
    assert scale and "every caller shares" in scale[0]["reason"]


def test_outlier_partial_is_matched_through_the_ejection_gauge():
    """fixtures-variants.md 260-262: partial ejection (3 hosts), no availability loss, latency regression;
    attribute to consecutive5xxErrors 5->1 through the ejection gauge."""
    result = _result("outlier-partial")
    assert result["failure_mode"] is None and result["classes"] == []
    assert result["mechanism"] == "partial_ejection"
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and top["mechanism_match"] == "exact"
    assert _field(top) == ("consecutive5xxErrors", "5", "1")
    assert "3 hosts ejected" in top["reason"]
    assert "availability is unchanged" in result["discriminator"]
    assert result["status"] == "attributed"


def test_outlier_full_is_no_healthy_upstream():
    """fixtures-variants.md 285-287: 503 UH = every host ejected (no healthy upstream), attributed to
    maxEjectionPercent 50->100, not pool overflow and not a ledger-service fault."""
    result = _result("outlier-full")
    assert result["failure_mode"] == "UH" and result["mechanism"] == "no_healthy_upstream"
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and _field(top) == ("maxEjectionPercent", "50", "100")
    assert "no healthy upstream" in top["reason"] and "max 8" in top["reason"]
    assert "0 at reporter=destination" in result["discriminator"]
    assert result["status"] == "attributed"


def test_authorship_real_change_is_the_kubectl_edit_and_identities_stay_apart():
    """fixtures-variants.md 395-397: the cause is the kubectl edit in the audit log; each Git decoy is ruled out
    with a reason; author, merger, bot and unknown identities are reported separately."""
    result = _result("authorship-ambiguity")
    top = result["candidates"][0]
    assert top["source"] == "k8s_audit" and top["object"] == "DestinationRule/ledger-service"
    assert top["author_type"] == "human" and "kubectl" in top["reason"]
    finding = result["finding"]
    assert finding["kind"] == "out_of_band_change" and finding["revertable_in_git"] is False
    assert "maxConnections 200" in finding["statement"]
    searched = {item["source"] for item in result["sources_searched"]}
    assert searched == {"git", "gitops", "k8s_audit", "feature_flag"}
    git = [event for event in json.loads(_raw("authorship-ambiguity"))["change_events"]
           if event["source"] == "git" and event["at"] >= "2026-12-03"]
    by_sha = {event["sha"]: event for event in git}
    bot = next(sha for sha, event in by_sha.items() if "[bot]" in event["author"])
    squash = next(sha for sha, event in by_sha.items() if event.get("squash"))
    unsigned = next(sha for sha, event in by_sha.items() if event["signed"] is False)
    bot_entry = _ruled_out(result, bot)
    assert (bot_entry["author_type"], bot_entry["merger_type"]) == ("bot", "human")
    assert "is a bot" in bot_entry["reason"]
    assert "504" in _ruled_out(result, squash)["reason"] and "squash" in _ruled_out(result, squash)["reason"]
    unsigned_entry = _ruled_out(result, unsigned)
    assert unsigned_entry["author_type"] == "unknown" and unsigned_entry["signed"] is False
    assert "no value changed" in unsigned_entry["reason"] and "unsigned" in unsigned_entry["reason"]


# ---- R11 inputs (GitOps variants): the attribution the remediation step reads ----


def test_gitops_revert_conflict_ranks_the_pool_change_and_keeps_the_emergency_change():
    """fixtures-variants.md 315-317: the suspect is the maxConnections commit; the later EMERGENCY commit (change
    record CHG-2207) touched the same object and must be kept, so the fix is field-level. Both lower a limit whose
    counter rose, so the tie is stated and the confidence lowered."""
    result = _result("gitops-revert-conflict")
    first, second = result["candidates"][:2]
    assert first["verdict"] == "cause" and _field(first) == ("maxConnections", "200", "20")
    assert second["is_emergency"] is True and second["change_record"] == "CHG-2207"
    assert "change record CHG-2207" in second["reason"]
    assert "with the 01:34 sync of " + second["change_event"] in first["reason"]
    later = result["finding"]["later_changes"]
    assert [item["change_record"] for item in later] == ["CHG-2207"]
    assert "restore only maxConnections" in result["finding"]["statement"]
    assert (result["status"], result["confidence"]) == ("attributed", "medium")
    assert any("cannot separate" in gap for gap in result["gaps"])


def test_gitops_flux_slow_out_of_band_fix_is_a_revert_that_flux_undid():
    """fixtures-variants.md 374-376: the audit patch to 200 is an out-of-band fix of the bad commit, undone by the
    Flux reconcile (drift corrected, interval 10m); the quiet minutes are not a recovery."""
    result = _result("gitops-flux-slow")
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and _field(top) == ("maxConnections", "200", "20")
    fix = next(c for c in result["candidates"] if c["source"] == "k8s_audit")
    assert fix["verdict"] == "ruled_out" and fix["mechanism_match"] == "contradicted"
    assert f"20 (set by {top['change_event']}) -> 200" in fix["reason"]
    assert f"it reverts {top['change_event']}" in fix["reason"] and "undone at 01:54" in fix["reason"]
    assert fix["undone_by"] and fix["undone_by"].startswith("sync-")
    note = " ".join(result["notes"])
    assert "paused from 01:45 and resumed at 01:54" in note and "10m" in note
    assert result["finding"]["synced_at"] is None  # a drift correction does not date the first sync


def test_gitops_sync_window_skipped_sync_applied_nothing():
    """fixtures-variants.md 341-343: the sync-skipped event (deny window) applied nothing; the commit is the cause."""
    result = _result("gitops-sync-window")
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and _field(top) == ("maxConnections", "200", "20")
    skipped = next(item for item in result["ruled_out"] if item.get("source") == "gitops"
                   and "skipped" in item["reason"])
    assert "deny window active" in skipped["reason"]


# ---- R8 variant and the gray failure ----


def test_latency_queueing_latency_degrades_before_the_first_503():
    """fixtures-variants.md 141-143: latency onset 01:25 (cx_overflow queues), 503 UO from 01:35 (pending
    overflow); commit 01:24 and sync 01:25 recorded separately; the commit is not ruled out for being early."""
    result = _result("latency-queueing")
    assert result["onset"]["at"].endswith("01:25:00+06:00")
    assert result["classes"][0]["onset_at"].endswith("01:35:00+06:00")
    note = " ".join(result["notes"])
    assert "10 min before the first 503 UO" in note
    assert "upstream_cx_overflow from 01:25" in note and "upstream_rq_pending_overflow from 01:35" in note
    top = result["candidates"][0]
    assert top["verdict"] == "cause" and "committed 01:24, synced 01:25" in top["reason"]
    assert "maxConnections" in top["reason"] and "http1MaxPendingRequests" in top["reason"]


def _load_generator():
    spec = importlib.util.spec_from_file_location("make_fixtures", REPO / "tools" / "make_fixtures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("seed", [20261203, 7, 4242])
def test_N_gray_failure_latency_fires_availability_does_not_on_three_seeds(seed):
    """fixtures-advanced-NQ.md 143-150 (N.5): latency fires, availability does not; no change event; four sources
    searched with zero candidates; routes /v1/payments/charge and /ledger/entries; pods cannot be named.
    The document is generated in memory (tools/make_fixtures.adv_scenario); nothing is written to fixtures/."""
    doc = _load_generator().adv_scenario("N", seed)
    result = changes.analyse(advanced.to_bundle(doc))
    assert result["failure_mode"] is None and result["classes"] == []
    assert result["mechanism"] == "latency_degradation"
    finding = result["finding"]
    assert finding["kind"] == "latency_degradation" and finding["change_event"] is None
    assert set(finding["routes"]) >= {"/v1/payments/charge", "/ledger/entries"}
    assert result["candidates"] == []
    assert [item["candidates"] for item in result["sources_searched"]] == [0, 0, 0, 0]
    assert result["onset"]["at"].endswith("01:35:00+06:00")
    assert any("pods are slow cannot be named" in gap for gap in result["gaps"])
    evaluated = slo72.evaluate(doc, "payments-api", 0.999, config.tiers(config.defaults()), 300, 0.985,
                               "Occurrences", 0.01)
    for row in evaluated["tiers"]:
        assert row["first_fired_minute"] is None
    assert evaluated["latency"]["degradation_onset_minute"] is not None


# ---- R9: evidence queries cover the incident window ----


def test_metric_evidence_queries_the_incident_window_not_72_hours():
    """R9: an evidence link opens the query for the incident (onset to decision time), not the 72 h lookback."""
    result = _result("I")
    metrics = [item for item in result["evidence"] if item["kind"] == "metric_series"]
    assert metrics
    for item in metrics:
        assert "[72h]" not in item["query"] and "[30m] @ " in item["query"]
        assert item["range"]["from"] == result["onset"]["at"]
