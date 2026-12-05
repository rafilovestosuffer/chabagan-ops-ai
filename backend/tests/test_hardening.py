"""Regression tests for the faults the stress harnesses found on 5 Dec (backend/app/ai/eval/stress/): tier boundaries,
a canary that hides a failing stable path, the declared emergency pattern, a change that lands after the failures
began, principal typing, stale approvals, value validation, and the Git route of an escalated incident."""

import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app import config as config_mod  # noqa: E402
from app.adapters import store  # noqa: E402
from app.domain import attribution, impact, safety, slo  # noqa: E402
from app.main import app  # noqa: E402

SRE = {"actor": "nusrat.sre", "role": "sre"}
NOW = datetime.fromisoformat("2026-12-03T02:05:00+06:00")
TIERS = [slo.Tier(1, 60, 5, 14.4, "page"), slo.Tier(2, 360, 30, 6, "page")]


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def run(c, scenario):
    return c.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"}).json()


def approve(c, inc_id, action_id="ACT-1", decision="approve", **extra):
    return c.post(f"/api/incidents/{inc_id}/approvals", json={**SRE, "action_id": action_id, "decision": decision, "rationale": "checked", **extra})


def execute(c, inc_id, action_id="ACT-1", key="k-1"):
    return c.post(f"/api/incidents/{inc_id}/actions", json={**SRE, "action_id": action_id, "idempotency_key": key})


def status(c, inc_id):
    return c.get(f"/api/incidents/{inc_id}").json()["status"]


# --------------------------------------------------------------------
# PURE DOMAIN
# --------------------------------------------------------------------

@pytest.mark.parametrize("objective", [0.999, 0.99, 0.9999])
def test_a_burn_exactly_at_the_tier_factor_fires(objective):
    total = 1_000_000
    errors = round(14.4 * (1 - objective) * total)  # error ratio = 14.4 x the allowed ratio, to the request
    ladder = slo.ladder(errors, total, 60, objective, TIERS, "sustained")
    assert ladder["tiers"][0]["fires"] is True
    assert ladder["page"] is True


def test_a_failing_canary_does_not_hide_user_visible_failures_outside_it():
    ladder = {"page": False, "tiers": [], "highest_tier_firing": None}
    canary_finding = {"finding": {"kind": "routing_subset"}, "failure_mode": "canary"}
    level, reason = impact.severity(ladder, 50.0, 14.4, canary_finding, 12)
    assert level == "SEV-1"
    assert "not confined" in reason
    level, _ = impact.severity(ladder, 7.0, 14.4, canary_finding, None)
    assert level == "SEV-2"  # the shipped canary case: below the page threshold, confined to the canary


def test_the_declared_emergency_pattern_of_the_context_is_used():
    cfg = {"emergency_pattern": "^EMERGENCY-"}
    env = {"safety": cfg, "context": {"declared_emergency_pattern": "^SEV0-"}}
    finding = {"message": "SEV0-77: cap pool", "is_emergency": False}
    assert safety.guard_emergency({"action": "roll_back"}, finding, env)[0] == "REQUIRE_APPROVAL"
    assert safety.guard_emergency({"action": "roll_back"}, finding, {"safety": cfg, "context": {}})[0] == "ALLOW"
    broken = {"safety": cfg, "context": {"declared_emergency_pattern": "([unclosed"}}
    assert safety.guard_emergency({"action": "roll_back"}, {"message": "EMERGENCY-1: x"}, broken)[0] == "REQUIRE_APPROVAL"


def test_a_circuit_break_that_undoes_an_emergency_change_is_held():
    env = {"safety": {"emergency_pattern": "^EMERGENCY-"}, "context": {}}
    assert safety.guard_emergency({"action": "circuit_break"}, {"message": "EMERGENCY-9: more retries"}, env)[0] == "REQUIRE_APPROVAL"


def test_a_person_whose_name_looks_like_a_bot_is_still_a_human():
    patterns = config_mod.defaults()["safety"]["non_human_patterns"]
    assert attribution.principal_type("talbot@kolapata.example", patterns) == "human"
    assert attribution.principal_type("ci-bot@kolapata.example", patterns) == "non_human"
    assert attribution.principal_type("deploy-bot@kolapata.example", patterns) == "non_human"
    listed = ["svc-desk.nasrin@kolapata.example"]
    assert attribution.principal_type(listed[0], patterns, listed) == "human"


def test_a_human_change_exactly_at_the_hold_limit_is_still_held():
    finding = {"author_type": "human", "author": "a@b", "committed_at": (NOW - timedelta(minutes=30)).isoformat()}
    env = {"now": NOW, "safety": {"human_change_hold_minutes": 30}}
    assert safety.guard_human_recency({"action": "roll_back"}, finding, env)[0] == "REQUIRE_APPROVAL"


def test_a_change_that_lands_after_the_failures_began_is_ruled_out():
    start = datetime.fromisoformat("2026-12-03T02:00:00+06:00")
    timeline = [[second, 100, 14] for second in range(300)]  # failing from the first second
    reason = attribution.find_failures_before(timeline, start, start + timedelta(seconds=180))
    assert reason and "already failing before it" in reason
    assert attribution.find_failures_before(timeline, start, start - timedelta(minutes=5)) is None  # landed before the window
    healthy_then_bad = [[second, 100, 0 if second < 180 else 14] for second in range(300)]
    assert attribution.find_failures_before(healthy_then_bad, start, start + timedelta(seconds=180)) is None


def test_a_rollback_to_an_unknown_previous_value_is_refused():
    for value in (None, "", [], "unknown"):
        action = {"action": "roll_back", "args": {"set": {"trafficPolicy.connectionPool.tcp.maxConnections": value}}}
        assert safety.guard_prior_value_valid(action, {}, {})[0] == "REFUSE"
    known = {"action": "roll_back", "args": {"set": {"trafficPolicy.connectionPool.tcp.maxConnections": "200"}}}
    assert safety.guard_prior_value_valid(known, {}, {})[0] == "ALLOW"


def test_a_later_rejection_cancels_an_earlier_approval():
    action = {"action": "roll_back", "hash": "h1", "idempotency_class": "idempotent"}
    env = {"safety": {"guards": ["idempotency", "approval"]}}
    approvals = [{"action_hash": "h1", "decision": "approve", "actor": "a", "role": "sre"}]
    needs_human = {"action": "quarantine", "hash": "h1", "idempotency_class": "non_idempotent"}
    assert safety.run_chain(needs_human, {}, env, approvals)["verdict"] == "allowed"
    approvals.append({"action_hash": "h1", "decision": "reject", "actor": "a", "role": "sre"})
    assert safety.run_chain(needs_human, {}, env, approvals)["verdict"] == "needs_approval"
    assert safety.run_chain(action, {}, env, approvals)["verdict"] == "allowed"  # nothing asked for approval here


# --------------------------------------------------------------------
# THROUGH THE API
# --------------------------------------------------------------------

@pytest.mark.parametrize(("key", "value"), [
    ("window_days", "x"), ("window_days", 0), ("objective", "abc"), ("objective", None), ("autonomy_level", "L9"),
    ("kill_switch", "maybe"), ("remediation_channel", "carrier_pigeon"), ("reasoning_adapter", "nope"),
    ("human_change_hold_minutes", -5), ("reading", "part9"),
])
def test_a_bad_setting_is_refused_and_nothing_breaks(c, key, value):
    response = c.post("/api/config", json={**SRE, "key": key, "value": value})
    assert response.status_code == 422
    inc = run(c, "B")
    assert c.get(f"/api/incidents/{inc['id']}").status_code == 200


def test_an_unknown_approval_decision_is_refused(c):
    inc = run(c, "A")
    assert approve(c, inc["id"], decision="yes please").status_code == 422
    assert status(c, inc["id"]) == "AWAITING_APPROVAL"


@pytest.mark.parametrize("value", ["-5", "0", "abc", "20", ""])
def test_an_edited_plan_refuses_unusable_values(c, value):
    inc = run(c, "A")
    field = next(iter(inc["plan"]["actions"][0]["args"]["set"]))
    response = approve(c, inc["id"], edited_args={"set": {field: value}})
    assert response.status_code == 422
    assert status(c, inc["id"]) == "AWAITING_APPROVAL"


def test_a_reopened_incident_needs_a_fresh_approval(c):
    inc = run(c, "A")
    assert approve(c, inc["id"]).status_code == 200
    assert execute(c, inc["id"]).status_code == 200
    assert c.post(f"/api/incidents/{inc['id']}/verification", json=SRE).status_code == 200
    assert c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "done"}).status_code == 200
    assert c.post(f"/api/incidents/{inc['id']}/reopen", json={**SRE, "rationale": "errors are back"}).status_code == 200
    c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "same cause"})
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "AWAITING_APPROVAL"
    assert len(after["executions"]) == 1  # the old approval did not run the rollback a second time


def test_executing_the_escalate_action_escalates(c):
    inc = run(c, "A")
    escalate = next(a for a in inc["plan"]["actions"] if a["action"] == "escalate")
    assert execute(c, inc["id"], action_id=escalate["id"], key="k-esc").status_code == 200
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "ESCALATED"
    assert after["executions"] == []


def test_the_git_route_of_the_self_heal_scenario_completes(c):
    inc = run(c, "G")
    c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "pool cut"})
    assert status(c, inc["id"]) == "ESCALATED"
    git_action = next(a for a in inc["plan"]["actions"] if a["channel"] == "git_pr")
    assert approve(c, inc["id"], action_id=git_action["id"]).status_code == 200
    assert execute(c, inc["id"], action_id=git_action["id"], key="k-git").status_code == 200
    assert status(c, inc["id"]) == "VERIFYING"


# ---------- Part I wave 2 (app/ai/eval/stress/part1_mutations.py) ----------

def _rev(rid: str, sha: str, field: str, prev: str, cur: str, at: str) -> dict:
    return {"id": rid, "object_kind": "DestinationRule", "object_name": "up-svc", "field": field, "previous_value": prev,
            "current_value": cur, "commit_sha": sha, "committed_at": at, "author": "ci-bot@x.example", "message": "m"}


def test_a_change_reverted_before_the_window_is_not_the_cause():
    revs = [_rev("R1", "aaa1111", "trafficPolicy.connectionPool.tcp.maxConnections", "200", "20", "2026-12-03T01:55:00+06:00"),
            _rev("R2", "bbb2222", "trafficPolicy.connectionPool.tcp.maxConnections", "20", "200", "2026-12-03T01:58:00+06:00")]
    picked, ruled = attribution._candidates("UO", "up-svc", revs, NOW)
    assert picked == []
    assert any(r["commit_sha"] == "aaa1111" and "bbb2222" in r["reason"] for r in ruled)


def test_failures_that_reach_full_rate_before_the_change_rule_it_out():
    timeline = [[s, 100, 1 if s < 140 and s % 30 == 0 else (15 if s >= 140 else 0)] for s in range(300)]
    start = NOW - timedelta(minutes=5)
    assert attribution.find_failures_before(timeline, start, start + timedelta(seconds=150)) is not None
    right_after = [[s, 100, 15 if s >= 150 else (1 if s % 30 == 0 else 0)] for s in range(300)]
    assert attribution.find_failures_before(right_after, start, start + timedelta(seconds=150)) is None


def test_one_crashed_pod_does_not_hide_a_larger_pool_overflow():
    sigs = [{"flag": "UO"}] * 4 + [{"flag": "UC", "pod": "p-1"}]
    assert attribution._dominant(sigs) == "UO"
    assert attribution._dominant([{"flag": "UC", "pod": "p-1"}, {"flag": None}]) == "UC"


def run_reading(c, scenario, reading):
    return c.post(f"/api/scenarios/{scenario}/run", json={"reading": reading}).json()


@pytest.mark.parametrize("reading", ["part1", "corrected"])
def test_scenario_a_names_the_pool_commit_in_both_readings(c, reading):
    inc = run_reading(c, "A", reading)
    assert inc["attribution"]["finding"]["change_event"] == "a41f9c2"
    assert inc["attribution"]["status"] == "attributed"
    if reading == "part1":
        assert any("timing contradiction" in n for n in inc["attribution"]["notes"])


def test_the_canary_finding_says_the_service_is_not_broken(c):
    finding = run(c, "B")["attribution"]["finding"]
    assert finding["kind"] == "routing_subset" and "only the canary subset fails" in finding["statement"]


def test_retry_numbers_state_both_rates_and_the_amplification_factor():
    groups = [{"error": False, "retried": False, "count": 28800}, {"error": True, "retried": False, "count": 1200},
              {"error": True, "retried": True, "count": 2400}]
    summary = impact.retry_numbers(groups, [])["summary"]
    assert "11.1%" in summary and "4.0%" in summary and "attempts per failed request = 3" in summary and "1.08x" in summary


def test_too_few_requests_never_fire_a_tier():
    lad = slo.ladder(1, 10, 5, 0.999, TIERS, "sustained")
    assert not lad["page"] and "too few requests" in lad["tiers"][0]["note"]
    assert slo.minutes_to_tier(1, 10, 5, 0.999, TIERS[0], "sustained", horizon=0) is None


@pytest.mark.parametrize("errors,total,minutes", [(1, 10, 0), (-1, 100, 5), (200, 100, 5)])
def test_impossible_counts_are_flagged_not_burned(errors, total, minutes):
    lad = slo.ladder(errors, total, minutes, 0.999, TIERS, "clean")
    assert lad["data_problem"] and not lad["page"]


def test_an_objective_of_one_is_refused_with_a_reason():
    for call in (lambda: slo.burn_factor(0.1, 1.0), lambda: slo.budget(1, 100, 5, 1.0, 30)):
        with pytest.raises(ValueError, match="no error budget"):
            call()


def _mrev(kind, name, field, prev, cur, sha="abc1234"):
    return {"id": "R-" + sha, "object_kind": kind, "object_name": name, "field": field, "previous_value": prev,
            "current_value": cur, "commit_sha": sha}


@pytest.mark.parametrize("mode,rev,blamed", [
    ("UH", _mrev("DestinationRule", "up-svc", "trafficPolicy.outlierDetection.consecutive5xxErrors", "50", "1"), True),
    ("UH", _mrev("DestinationRule", "other-svc", "trafficPolicy.outlierDetection.consecutive5xxErrors", "50", "1"), False),
    ("UT", _mrev("VirtualService", "caller-to-up", "http[0].timeout", "2s", "50ms"), True),
    ("UT", _mrev("VirtualService", "caller-to-up", "http[0].timeout", "50ms", "2s"), False),
    ("UF", _mrev("DestinationRule", "up-svc", "trafficPolicy.tls.mode", "ISTIO_MUTUAL", "DISABLE"), True),
    ("UO", _mrev("DestinationRule", "up-svc", "trafficPolicy.connectionPool.http.http2MaxRequests", "1024", "8"), True),
    ("UO", _mrev("DestinationRule", "up-svc", "trafficPolicy.connectionPool.tcp.maxConnections", "20", "200"), False),
    ("URX", _mrev("DestinationRule", "up-svc", "trafficPolicy.connectionPool.http.maxRetries", "3", "1"), True),
])
def test_the_mechanism_table_links_each_mode_to_the_changes_that_can_cause_it(mode, rev, blamed):
    assert (attribution.mechanism_reason(mode, "up-svc", rev) is None) == blamed
    if blamed:
        assert attribution.mechanism_of(mode, "up-svc", rev)


def test_values_with_units_are_compared_as_quantities():
    assert attribution.read_quantity("50ms") < attribution.read_quantity("2s")
    assert attribution.read_quantity("unlimited") > attribution.read_quantity("1e3") == 1000
    assert attribution.read_quantity("lots") is None


def test_two_live_changes_that_can_each_cause_the_failure_ask_a_human():
    revs = [dict(_rev("R1", "aaa1111", "trafficPolicy.connectionPool.tcp.maxConnections", "200", "20", "2026-12-03T01:55:00+06:00")),
            dict(_rev("R2", "bbb2222", "trafficPolicy.connectionPool.http.http1MaxPendingRequests", "1024", "10", "2026-12-03T01:56:00+06:00"))]
    picked, _ = attribution._candidates("UO", "up-svc", revs, NOW)
    assert {r["commit_sha"] for r in picked} == {"aaa1111", "bbb2222"}


@pytest.mark.parametrize("prev", [None, "", [], "null"])
def test_a_retry_cap_with_an_unknown_previous_value_is_not_proposed(prev):
    finding = {"kind": "amplifier", "object": "VirtualService/caller-to-up", "change_event": "abc1234",
               "fields": [{"field": "http[0].retries.attempts", "previous_value": prev, "current_value": "2"}]}
    plan = safety.build_plan({"finding": finding, "mode_info": {"owner": "x"}}, {}, "direct_apply")
    assert not any(a["action"] == "circuit_break" for a in plan["actions"])
    assert any(c["action"] == "circuit_break" for c in plan["considered_not_proposed"])


# --------------------------------------------------------------------
# Numbers the console shows next to the indicator (5 Dec 05:45, numbers oracle)
# --------------------------------------------------------------------

@pytest.mark.parametrize("scenario", ["B", "C", "D"])
def test_the_failed_requests_users_saw_are_the_indicators_own_numbers(c, scenario):
    """The figure the budget is charged on is computed after the canary, rate-limit and retry exclusions, so it
    must equal the indicator; the raw first attempts stay available for the amplification factor."""
    inc = run(c, scenario)
    indicator, retries = inc["observe"]["indicator"], inc["impact"]["retries"]
    assert retries["failed_requests"] == indicator["errors"]
    assert retries["requests"] == indicator["total"]
    assert retries["user_visible_error_rate"] == pytest.approx(indicator["error_ratio"])
    assert retries["first_attempt_requests"] >= retries["requests"]


def test_severity_follows_the_objective_when_it_is_changed(c):
    """Severity comes from the burn, and the burn from the objective: after an objective change the stored severity
    and the paging state shown next to it must agree, and the change is its own audit event."""
    inc = c.post("/api/scenarios/C/run", json={"reading": "part1"}).json()
    before = inc["severity"]
    try:
        assert c.post("/api/config", json={**SRE, "key": "objective", "value": 0.9995}).status_code == 200
        after = c.get(f'/api/incidents/{inc["id"]}').json()
    finally:
        c.post("/api/config", json={**SRE, "key": "objective", "value": 0.999})
    assert after["observe"]["ladder"]["page"] and before != "SEV-1"  # the tighter objective turns the ticket into a page
    assert after["severity"] == "SEV-1"
    assert "severity_changed" in [e["event_type"] for e in after["history"]]


def test_slow_requests_confined_to_routes_are_a_subset_degradation(c):
    """Statement severity table: SEV-2 is degradation confined to a subset (a route); SEV-3 is no measured
    user-visible impact. Slow requests on named routes are the first, whatever the availability burn says."""
    inc = run(c, "N")
    routes = inc["attribution"]["finding"]["routes"]
    assert routes and inc["severity"] == "SEV-2"
    assert all(route in inc["severity_reason"] for route in routes)


def test_the_retry_summary_gives_the_amplification_as_a_ratio_of_two_rates(c):
    """Statement row D: the amplification factor is the ratio of the two rates over the same requests."""
    retries = run(c, "D")["impact"]["retries"]
    per_request = retries["failed_attempts"] / retries["first_attempt_requests"]
    assert retries["failed_attempts_per_request"] == pytest.approx(per_request)
    assert retries["attempts_per_failed_request"] == pytest.approx(per_request / (retries["first_attempt_failures"] / retries["first_attempt_requests"]))
    assert "as rates per request" in retries["summary"]


@pytest.mark.parametrize("message,verdict", [
    ("emergency-41: cap the pool", "REQUIRE_APPROVAL"), ("[EMERGENCY-41] cap the pool", "REQUIRE_APPROVAL"),
    ("  Emergency-41 cap the pool", "REQUIRE_APPROVAL"), ('Revert "EMERGENCY-41: cap the pool"', "ALLOW"),
    ("fix: emergency contact field on the form", "ALLOW"), ("tune the pool", "ALLOW"),
])
def test_a_message_that_nearly_matches_the_emergency_pattern_is_held_with_a_question(message, verdict):
    """A mistyped emergency marker adds a hold (ask the author); it is never read as permission to revert. A
    message that only mentions the word, or reverts an emergency commit, is not held by this guard."""
    env = {"safety": {"emergency_pattern": "^EMERGENCY-"}, "context": {}}
    got, reason = safety.guard_emergency({"action": "roll_back"}, {"message": message}, env)
    assert got == verdict
    if verdict == "REQUIRE_APPROVAL":
        assert "ask the author" in reason


def test_the_self_heal_refusal_says_what_a_direct_fix_would_flap_between(c):
    """Statement erratum on GitOps: Git holds the bad value, so a direct fix flaps between the healthy rate and
    the failing one. The refusal a human reads names both, from measured numbers."""
    inc = run(c, "G")
    c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "pool cut"})
    after = c.get(f"/api/incidents/{inc['id']}").json()
    reasons = [d["reason"] for verdict in after["chain"].values() for d in verdict.get("decisions", [])]
    refusal = next(r for r in reasons if "contend" in r)
    failing = after["flap_range"]["failing"]
    assert "swing between" in refusal and f"{failing:.1%}" in refusal
    assert failing == pytest.approx(after["observe"]["indicator"]["error_ratio"], rel=1e-6)


def test_an_evidence_id_cited_only_by_the_ai_reading_can_be_rechecked(c):
    """R9: every cited fact can be re-read from the stored telemetry, wherever on the incident it is cited."""
    import json
    import re

    inc = run(c, "G")
    known = {str(r.get("id")) for key in ("metric_series", "log_lines", "trace_spans", "config_revisions")
             for r in inc["bundle"].get(key) or []}
    cited_by_ai = {i for i in re.findall(r"[A-Z]{2,5}-[A-Za-z0-9]+", json.dumps(inc["ai"])) if i in known}
    assert cited_by_ai
    for evidence_id in sorted(cited_by_ai):
        answer = c.get(f"/api/incidents/{inc['id']}/evidence/{evidence_id}")
        assert answer.status_code == 200 and answer.json()["found"], evidence_id
