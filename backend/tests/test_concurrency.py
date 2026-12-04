"""Concurrency and chaos (R5, R17; statement section 19 "Idempotency" and "chaos test"): two identical submissions at the
same moment give one effect and two records; a worker that crashes in the middle of a job and a model adapter that dies
in the middle of a run lose nothing and duplicate nothing."""

import threading

import pytest
from fastapi.testclient import TestClient

from app.adapters import store
from app.ai import reasoning
from app.application import runner, service
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def events(c, incident_id, kind):
    return [h for h in c.get(f"/api/incidents/{incident_id}").json()["history"] if h["event_type"] == kind]


def approved_incident(c):
    inc = c.post("/api/scenarios/A/run", json={"reading": "corrected"}).json()
    action = inc["plan"]["actions"][0]
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    return inc, action


def test_two_identical_submissions_at_once_give_one_effect_and_two_records(c):
    inc, action = approved_incident(c)
    body = {**SRE, "action_id": action["id"], "idempotency_key": "same-key"}
    start = threading.Barrier(2)
    answers = []

    def submit():
        start.wait()  # both requests leave together
        answers.append(TestClient(app).post(f"/api/incidents/{inc['id']}/actions", json=body).json())

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(a["replayed"] for a in answers) == [False, True]
    assert len(events(c, inc["id"], "action_executed")) == 1
    assert len(events(c, inc["id"], "action_replayed")) == 1


def test_worker_crash_mid_job_is_rolled_back_and_the_next_worker_applies_once(c, monkeypatch):
    monkeypatch.setenv("CHA_PROCESSING", "worker")
    inc, action = approved_incident(c)
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": action["id"], "idempotency_key": "chaos-1"})
    real_effect = service._execute_effect

    def crash(*args, **kwargs):
        raise RuntimeError("worker process killed mid-job")

    monkeypatch.setattr(service, "_execute_effect", crash)
    job = store.claim_job("crashing-worker", lease_seconds=-1)  # its lease runs out while it is "dead"
    with pytest.raises(RuntimeError):
        runner.run_job(job, "crashing-worker")
    assert events(c, inc["id"], "action_executed") == []  # nothing half-applied

    monkeypatch.setattr(service, "_execute_effect", real_effect)
    assert runner.run_due("live-worker") >= 1
    assert len(events(c, inc["id"], "action_executed")) == 1
    assert c.get(f"/api/incidents/{inc['id']}").json()["status"] == "VERIFYING"
    assert store.queue_state()["depth"] == 0


def test_model_adapter_dying_mid_run_leaves_the_incident_with_a_human(c, monkeypatch):
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "llm"})

    def adapter_died(*args, **kwargs):
        raise ConnectionError("model adapter process went away")

    monkeypatch.setattr(reasoning, "_llm_call", adapter_died)
    inc = c.post("/api/scenarios/A/run", json={"reading": "corrected"}).json()
    assert inc["id"] and inc["status"] in {"AWAITING_APPROVAL", "NEEDS_REVIEW"}
    assert inc["ai"]["status"] in {"unavailable", "manual_review"}
    assert "model adapter crashed: ConnectionError" in inc["ai"]["error"]  # shown, not swallowed
    assert inc["attribution"]["status"] == "attributed"  # the rules result is kept; nothing is lost
    listed = [i["id"] for i in c.get("/api/incidents").json()["incidents"]]
    assert listed.count(inc["id"]) == 1


def test_an_invalid_transition_is_a_409_not_a_500(c, monkeypatch):
    from app.domain import lifecycle

    def refuse(*args, **kwargs):
        raise lifecycle.InvalidTransition("RESOLVED", "EXECUTING")

    monkeypatch.setattr(service, "close", refuse)
    inc = c.post("/api/scenarios/A/run", json={"reading": "corrected"}).json()
    r = c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "done"})
    assert r.status_code == 409 and r.json()["error"] == "INVALID_TRANSITION"


def test_approving_an_action_a_guard_refused_is_itself_refused_and_changes_nothing(c):
    inc = c.post("/api/scenarios/H/run", json={"reading": "corrected"}).json()
    assert inc["status"] == "ESCALATED"
    refused = next(a for a in inc["plan"]["actions"] if inc["chain"][a["id"]]["verdict"] == "refused")
    r = c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": refused["id"], "decision": "approve", "rationale": "try it"})
    assert r.status_code == 409 and r.json()["error"] == "GUARD_REFUSED"
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "ESCALATED" and after["approvals"] == []
