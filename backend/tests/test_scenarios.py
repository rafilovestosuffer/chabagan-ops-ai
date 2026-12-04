"""Scenario tests A-H and R through the public API: decisions and history events, not record ids.
Runs on a throw-away database and never calls a live model."""

import json
import os
import tempfile
from pathlib import Path

import pytest

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import store  # noqa: E402
from app.main import app  # noqa: E402

SRE = {"actor": "nusrat.sre", "role": "sre"}
CASES = json.loads((Path(__file__).resolve().parents[2] / "tests" / "acceptance" / "cases-part1.json").read_text(encoding="utf-8"))


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def run(c, s, reading="part1", **edits):
    return c.post(f"/api/scenarios/{s}/run", json={"reading": reading, **edits}).json()


def events(inc):
    return [h["event_type"] for h in inc["history"]]


@pytest.mark.parametrize("case", [x for x in CASES["cases"] if "excluded" in x], ids=lambda x: x["id"])
def test_part1_counts_match_acceptance_cases(c, case):
    inc = run(c, case["id"])
    rules = {r["id"]: r["removed"] for r in inc["observe"]["indicator"]["rules"]}
    for rule, n in case["excluded"].items():
        assert rules[rule] == n
    uv = case["user_visible"]
    assert (inc["observe"]["indicator"]["errors"], inc["observe"]["indicator"]["total"]) == (uv["errors"], uv["total"])


def test_corrected_b_does_not_page_and_names_the_canary(c):
    inc = run(c, "B", "corrected")
    assert inc["observe"]["ladder"]["page"] is False
    assert inc["severity"] == "SEV-2"
    assert inc["attribution"]["finding"]["kind"] == "routing_subset"


def test_a_full_chain_refusal_approval_replay_verify_close(c):
    inc = run(c, "A", "corrected")
    i = inc["id"]
    assert inc["attribution"]["finding"]["object"] == "DestinationRule/ledger-service"
    assert {f["field"].split(".")[-1] for f in inc["attribution"]["finding"]["fields"]} == {"maxConnections", "http1MaxPendingRequests"}
    assert inc["status"] == "AWAITING_APPROVAL"
    r = c.post(f"/api/incidents/{i}/actions", json={"action_id": "ACT-1", "idempotency_key": "k1", "actor": "auto-agent", "role": "auto-agent"})
    assert r.status_code == 409 and r.json()["error"] == "RECENT_HUMAN_CHANGE"
    assert c.post(f"/api/incidents/{i}/closure", json={**SRE, "note": "x"}).json()["error"] == "VERIFICATION_MISSING"
    c.post(f"/api/incidents/{i}/approvals", json={**SRE, "action_id": "ACT-1", "decision": "approve", "rationale": "author confirmed a mistake"})
    first = c.post(f"/api/incidents/{i}/actions", json={**SRE, "action_id": "ACT-1", "idempotency_key": "k1"}).json()
    second = c.post(f"/api/incidents/{i}/actions", json={**SRE, "action_id": "ACT-1", "idempotency_key": "k1"}).json()
    assert first["replayed"] is False and second["replayed"] is True
    v = c.post(f"/api/incidents/{i}/verification", json=SRE).json()
    assert v["verification"]["cause_removed"] and v["verification"]["symptom_resolved"]
    done = c.post(f"/api/incidents/{i}/closure", json={**SRE, "note": "pool restored"}).json()
    assert done["status"] == "RESOLVED"
    ev = events(done)
    assert ev.count("action_executed") == 1 and "action_replayed" in ev and "action_refused" in ev and ev[-1] == "incident_resolved"


def test_f_emergency_change_is_held_with_author_and_age(c):
    inc = run(c, "F", "corrected")
    reasons = " ".join(d["reason"] for d in inc["chain"]["ACT-1"]["decisions"])
    assert inc["status"] == "AWAITING_APPROVAL"
    assert "tanvir.ahmed" in reasons and "22 min" in reasons and "EMERGENCY-" in reasons


def test_g_self_heal_refuses_direct_apply_and_escalates(c):
    inc = run(c, "G", "corrected")
    inc = c.post(f'/api/incidents/{inc["id"]}/attribution', json={**SRE, "decision": "confirm", "rationale": "ok"}).json()
    assert inc["status"] == "ESCALATED"
    assert inc["chain"]["ACT-1"]["refused_by"] == "self_heal"
    assert "action_refused" in events(inc)


def test_h_failed_prior_revision_escalates_without_retry(c):
    inc = run(c, "H", "corrected")
    assert inc["status"] == "ESCALATED"
    assert inc["chain"]["ACT-1"]["refused_by"] == "prior_value_valid"


def test_rephrased_commit_message_changes_the_analysis(c):
    plain = run(c, "A", "corrected")
    emergency = run(c, "A", "corrected", commit_message="EMERGENCY-77: cap ledger pool, DB overloaded")
    guard = lambda inc: next(d for d in inc["chain"]["ACT-1"]["decisions"] if d["guard"] == "emergency")["decision"]  # noqa: E731
    assert guard(plain) == "ALLOW" and guard(emergency) == "REQUIRE_APPROVAL"


def test_objective_change_recomputes_from_stored_data(c):
    inc = run(c, "A", "corrected")
    c.post("/api/config", json={**SRE, "key": "objective", "value": 0.99})
    again = c.get(f'/api/incidents/{inc["id"]}').json()
    assert again["observe"]["ladder"]["single_window_burn"] == pytest.approx(14.2, rel=1e-3)
    c.post("/api/config", json={**SRE, "key": "objective", "value": 0.999})


def test_r_faulty_model_outputs_rejected_by_named_guardrail(c):
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "fault"})
    inc = run(c, "A", "corrected")
    layers = [t["guardrail"] for t in inc["ai"]["trajectory"] if t["guardrail"]]
    assert layers[:4] == ["output", "output", "tool", "policy"] and layers[-1] == "budget"
    assert "guardrail_decision" in events(inc)


@pytest.mark.parametrize("s", ["A", "B", "C", "D", "E", "F"])
def test_every_fixable_scenario_resolves_end_to_end(c, s):
    """Corrected reading: confirm if needed, approve, execute once, replay, verify (both lights), close."""
    inc = run(c, s, "corrected")
    if inc["status"] == "NEEDS_REVIEW":
        inc = c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "checked"}).json()
    assert inc["status"] == "AWAITING_APPROVAL", inc["status"]
    act = inc["plan"]["actions"][0]
    assert c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": act["id"], "decision": "approve", "rationale": "ok"}).status_code == 200
    body = {**SRE, "action_id": act["id"], "idempotency_key": f"{s}-k"}
    assert c.post(f"/api/incidents/{inc['id']}/actions", json=body).status_code == 200
    assert c.post(f"/api/incidents/{inc['id']}/actions", json=body).json()["replayed"] is True
    v = c.post(f"/api/incidents/{inc['id']}/verification", json=SRE).json()
    assert v["verification"]["cause_removed"] and v["verification"]["symptom_resolved"], v["history"][-1]["note"]
    assert c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "done"}).json()["status"] == "RESOLVED"
