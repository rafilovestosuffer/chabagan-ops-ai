"""Human checkpoints of R15 and the learning loop of R14: take over, severity override, back to review, reopen,
correction reuse on a later incident, the generated post-incident review and the evidence re-run."""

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


def kinds(inc):
    return [h["event_type"] for h in inc["history"]]


def test_take_over_while_the_agent_thinks_stops_it(c, monkeypatch):
    real_read = reasoning.read

    def human_takes_over_mid_run(inc, cfg):
        with store.transaction() as conn:
            stored = store.get_incident(conn, inc["id"])
            stored["taken_over_by"] = {"actor": "nusrat.sre", "role": "sre", "rationale": "I have this", "at": "now"}
            store.save_incident(conn, stored)
        return real_read(inc, cfg)

    monkeypatch.setattr(reasoning, "read", human_takes_over_mid_run)
    inc = run(c, "A")
    assert inc["status"] == "ATTRIBUTED" and not inc.get("plan")
    assert "agent_stopped" in kinds(inc)


def test_taken_over_incident_is_not_executed_by_the_agent_at_L3(c):
    inc = run(c, "D")
    if inc["status"] == "NEEDS_REVIEW":
        c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "checked"})
    c.post(f"/api/incidents/{inc['id']}/takeover", json={**SRE, "rationale": "manual handling"})
    c.post("/api/config", json={**SRE, "key": "autonomy_level", "value": "L3"})
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "AWAITING_APPROVAL"
    assert "action_executed" not in kinds(after)


def test_severity_override_and_back_to_review(c):
    inc = run(c, "A")
    r = c.post(f"/api/incidents/{inc['id']}/severity", json={**SRE, "severity": "SEV-2", "rationale": "only refunds affected"}).json()
    assert r["severity"] == "SEV-2" and r["severity_override"]["computed"] == "SEV-1"
    back = c.post(f"/api/incidents/{inc['id']}/review", json={**SRE, "rationale": "cause unclear"}).json()
    assert back["status"] == "NEEDS_REVIEW" and back["plan"]["draft"] is True
    assert c.post(f"/api/incidents/{inc['id']}/review", json={**SRE, "rationale": ""}).status_code == 422


def test_reopen_keeps_the_earlier_closure(c):
    inc = run(c, "B")
    if inc["status"] == "NEEDS_REVIEW":
        inc = c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "ok"}).json()
    action = inc["plan"]["actions"][0]
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": action["id"], "idempotency_key": "re-1"})
    c.post(f"/api/incidents/{inc['id']}/verification", json=SRE)
    closed = c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "done"}).json()
    assert closed["status"] == "RESOLVED" and closed["closure"]["objective"] == 0.999
    reopened = c.post(f"/api/incidents/{inc['id']}/reopen", json={**SRE, "rationale": "errors are back"}).json()
    assert reopened["status"] == "NEEDS_REVIEW"
    assert reopened["earlier_closures"][0]["closure"]["note"] == "done"


def test_a_later_decision_is_changed_by_an_earlier_correction(c):
    """R14: "one later decision visibly changed by an earlier correction"."""
    first = run(c, "A")
    action_id = first["plan"]["actions"][0]["id"]
    body = {**SRE, "decision": "correct", "rationale": "the author confirmed a deliberate cap", "correction": {"intent_reading": "deliberate_mitigation"}}
    c.post(f"/api/incidents/{first['id']}/attribution", json=body)
    second = run(c, "A")
    assert second["attribution_decision"]["state"] == "correction_reused"
    assert second["attribution_decision"]["reused_from"]["incident"] == first["id"]
    intent = next(d for d in second["chain"][action_id]["decisions"] if d["guard"] == "ai_intent")
    assert intent["decision"] == "REQUIRE_APPROVAL" and "operator correction" in intent["reason"]
    assert "correction_reused" in kinds(second)


def test_postmortem_and_evidence_rerun_come_from_the_store(c):
    inc = run(c, "A")
    review = c.get(f"/api/incidents/{inc['id']}/postmortem").json()
    assert review["milestones"]["detected"]["at"] and review["timeline"]
    assert review["generated_from"].endswith("events in the audit store")
    evidence_id = inc["attribution"]["evidence"][0]["id"]
    rerun = c.get(f"/api/incidents/{inc['id']}/evidence/{evidence_id}").json()
    assert rerun["found"] is True and rerun["recomputed_digest"]
    assert c.get(f"/api/incidents/{inc['id']}/evidence/NOPE-1").status_code == 404
