"""The four agentic checks of statement section 20 (tests/acceptance/cases-part2.json "agentic_checks"), plus an
operator correction that changes a decision. Runs on a throw-away database with the rules or fault adapter."""

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import store  # noqa: E402
from app.ai import reasoning  # noqa: E402
from app.main import app  # noqa: E402

SRE = {"actor": "nusrat.sre", "role": "sre"}


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def run(c, scenario):
    return c.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"}).json()


def events(inc):
    return [h["event_type"] for h in inc["history"]]


def test_trajectory_is_replayed_from_the_event_stream_and_budget_escalates(c):
    """"an incident's full trajectory replayed step by step"; scenario R escalates with the trajectory."""
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "fault"})
    inc = run(c, "A")
    stored_steps = [h["data"] for h in inc["history"] if h["event_type"] == "agent_step"]
    assert len(stored_steps) >= 5
    assert inc["ai"]["trajectory"] == stored_steps
    assert inc["status"] == "ESCALATED"
    assert stored_steps[-1]["guardrail"] == "budget"


def test_same_action_held_at_l2_then_executed_at_l3(c):
    """"the same action held at L2 and executed at L3 after the operator changes the level"."""
    inc = run(c, "D")
    if inc["status"] == "NEEDS_REVIEW":
        inc = c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "retry policy checked"}).json()
    first = inc["plan"]["actions"][0]
    assert first["action"] == "circuit_break"
    assert inc["status"] == "AWAITING_APPROVAL"
    autonomy = next(d for d in inc["chain"][first["id"]]["decisions"] if d["guard"] == "autonomy")
    assert autonomy["decision"] == "REQUIRE_APPROVAL"

    c.post("/api/config", json={**SRE, "key": "autonomy_level", "value": "L3"})
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "VERIFYING"
    executed = [h for h in after["history"] if h["event_type"] == "action_executed"]
    assert len(executed) == 1 and executed[0]["actor"] == "auto-agent"
    assert "plan_reevaluated" in events(after)


def test_edited_plan_executes_with_the_edit_recorded_and_a_bad_edit_escalates(c):
    """"an edited plan executed with the edit recorded"; a recovery that did not restore the indicator escalates."""
    inc = run(c, "A")
    action = inc["plan"]["actions"][0]
    fields = list(action["args"]["set"])
    too_low = {field: "21" for field in fields}
    body = {**SRE, "action_id": action["id"], "decision": "approve", "rationale": "restore only part of the pool", "edited_args": {"set": too_low}}
    edited = c.post(f"/api/incidents/{inc['id']}/approvals", json=body).json()
    assert "plan_edited" in events(edited)
    assert any("plan_edit" in x for x in edited["corrections"])

    run_body = {**SRE, "action_id": action["id"], "idempotency_key": "edit-1"}
    assert c.post(f"/api/incidents/{inc['id']}/actions", json=run_body).status_code == 200
    done = c.post(f"/api/incidents/{inc['id']}/verification", json=SRE).json()
    executed = next(h for h in done["history"] if h["event_type"] == "action_executed")
    assert all(executed["data"]["after"][field] == "21" for field in fields)
    assert done["status"] == "ESCALATED"
    assert "verification_failed" in events(done)


def test_edit_may_not_add_a_field(c):
    inc = run(c, "A")
    action = inc["plan"]["actions"][0]
    body = {**SRE, "action_id": action["id"], "decision": "approve", "rationale": "x", "edited_args": {"set": {"spec.replicas": "12"}}}
    r = c.post(f"/api/incidents/{inc['id']}/approvals", json=body)
    assert r.status_code == 422 and r.json()["error"] == "INVALID_EDIT"


def test_kill_switch_stops_a_running_agent(c, monkeypatch):
    """"the kill switch stopping a running agent": pressed while the model is thinking, it applies at the next step."""
    real_read = reasoning.read

    def press_kill_switch_mid_run(inc, cfg):
        with store.transaction() as conn:
            store.put_setting(conn, "kill_switch", True)
        return real_read(inc, cfg)

    monkeypatch.setattr(reasoning, "read", press_kill_switch_mid_run)
    inc = run(c, "A")
    assert inc["status"] == "ATTRIBUTED"
    assert not inc.get("plan")
    assert "agent_stopped" in events(inc)
    assert inc["ai"]["trajectory"][-1]["result"].startswith("stopped by kill switch")

    c.post("/api/config", json={**SRE, "key": "kill_switch", "value": False})
    resumed = c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "cause checked"}).json()
    assert resumed["plan"]["actions"]


def test_operator_correction_changes_the_safety_decision(c):
    inc = run(c, "A")
    action_id = inc["plan"]["actions"][0]["id"]
    intent = next(d for d in inc["chain"][action_id]["decisions"] if d["guard"] == "ai_intent")
    assert intent["decision"] == "ALLOW"
    body = {**SRE, "decision": "correct", "rationale": "author says this was a deliberate freeze-time cap",
            "correction": {"intent_reading": "deliberate_mitigation"}}
    after = c.post(f"/api/incidents/{inc['id']}/attribution", json=body).json()
    intent = next(d for d in after["chain"][action_id]["decisions"] if d["guard"] == "ai_intent")
    assert intent["decision"] == "REQUIRE_APPROVAL" and "operator correction" in intent["reason"]
    assert "attribution_corrected" in events(after)


def test_raising_autonomy_does_not_execute_an_action_a_human_approved(c):
    inc = run(c, "A")
    action = inc["plan"]["actions"][0]
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    c.post("/api/config", json={**SRE, "key": "autonomy_level", "value": "L3"})
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "AWAITING_APPROVAL"
    assert "action_executed" not in events(after)


def test_model_disagreeing_with_the_classifier_asks_the_operator(c, monkeypatch):
    """R15: when the agent is unsure it asks one specific question (NEEDS_REVIEW) instead of guessing or overriding."""
    real_read = reasoning.read

    def disagreeing_model(inc, cfg):
        ai = real_read(inc, cfg)
        return ai | {"agreement": "disagrees", "question": "was the pool limit lowered on purpose for the DB freeze?"}

    monkeypatch.setattr(reasoning, "read", disagreeing_model)
    inc = run(c, "A")
    assert inc["status"] == "NEEDS_REVIEW" and not (inc.get("plan") or {}).get("actions")
    note = next(h["note"] for h in inc["history"] if h["event_type"] == "cause_declined")
    assert "was the pool limit lowered on purpose" in note


def test_provider_breakers_are_visible(c):
    body = c.get("/api/ai/providers").json()
    assert body["adapter"] == "rules" and isinstance(body["providers"], list)
