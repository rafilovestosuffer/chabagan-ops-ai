"""Transactional outbox and the worker (R17, statement section 19 "Transactional Outbox"): a job is stored with its
state change, claimed by exactly one worker, applied exactly once even when a worker dies mid-job, and an approval
request that times out escalates instead of approving itself."""

import os
import tempfile
import threading
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import store  # noqa: E402
from app.application import runner  # noqa: E402
from app.main import app  # noqa: E402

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


def test_claim_is_exclusive_between_workers():
    store.reset()
    with store.transaction() as conn:
        store.enqueue(conn, "INC-X", "notify", {"reason": "test"})
    claims = []
    threads = [threading.Thread(target=lambda n=n: claims.append(store.claim_job(f"w{n}", 30))) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len([j for j in claims if j]) == 1


def test_worker_mode_queues_and_the_worker_applies_once(c, monkeypatch):
    monkeypatch.setenv("CHA_PROCESSING", "worker")
    inc, action = approved_incident(c)
    body = {**SRE, "action_id": action["id"], "idempotency_key": "w-1"}
    first = c.post(f"/api/incidents/{inc['id']}/actions", json=body).json()
    assert first["incident"]["status"] == "EXECUTING"  # queued, not yet applied
    assert c.post(f"/api/incidents/{inc['id']}/actions", json=body).json()["replayed"] is True
    assert runner.run_due("worker-test") >= 1
    assert c.get(f"/api/incidents/{inc['id']}").json()["status"] == "VERIFYING"
    assert len(events(c, inc["id"], "action_executed")) == 1


def test_lease_expiry_reruns_the_job_without_a_second_effect(c, monkeypatch):
    monkeypatch.setenv("CHA_PROCESSING", "worker")
    inc, action = approved_incident(c)
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": action["id"], "idempotency_key": "w-2"})
    dead = store.claim_job("dead-worker", lease_seconds=-1)  # it claimed the job, then died: the lease is already over
    assert dead and dead["kind"] == "apply_action"
    assert runner.run_due("live-worker") >= 1  # the live worker takes the expired lease over
    assert runner.run_job(dead, "dead-worker") == {"skipped": "lease taken over by another worker"}
    assert len(events(c, inc["id"], "action_executed")) == 1


def test_approval_timeout_escalates_and_never_approves(c):
    inc = c.post("/api/scenarios/A/run", json={"reading": "corrected"}).json()
    assert inc["status"] == "AWAITING_APPROVAL"
    with store.transaction() as conn:  # make the timeout due now instead of in 10 minutes
        conn.execute("UPDATE outbox SET not_before='2000-01-01T00:00:00+00:00' WHERE kind='approval_timeout'")
    runner.run_due("worker-test")
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "ESCALATED"
    assert "action_executed" not in [h["event_type"] for h in after["history"]]
    assert events(c, inc["id"], "notification_sent")


def test_kill_switch_after_queueing_stops_an_automatic_action(c, monkeypatch):
    monkeypatch.setenv("CHA_PROCESSING", "worker")
    inc = c.post("/api/scenarios/D/run", json={"reading": "corrected"}).json()
    if inc["status"] == "NEEDS_REVIEW":
        c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "checked"})
    c.post("/api/config", json={**SRE, "key": "autonomy_level", "value": "L3"})
    assert c.get(f"/api/incidents/{inc['id']}").json()["status"] == "EXECUTING"  # the agent queued the circuit break
    c.post("/api/config", json={**SRE, "key": "kill_switch", "value": True})
    runner.run_due("worker-test")
    after = c.get(f"/api/incidents/{inc['id']}").json()
    assert after["status"] == "ESCALATED"
    assert not events(c, inc["id"], "action_executed")
