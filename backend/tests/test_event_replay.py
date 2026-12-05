"""Event-stream replay and the BU-4 action budget. Folding an incident's append-only events must rebuild its stored
status, approvals and executions; the per-hour cap on actions the agent runs alone counts only recent auto-agent runs."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.adapters import store
from app.application import approval_service
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def run(c, scenario):
    return c.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"}).json()


def fold(history: list[dict]) -> dict:
    """Rebuild status, approvals and executions from the event stream alone (oldest event first)."""
    state = {"status": None, "approvals": [], "executions": []}
    for event in history:
        data = event["data"]
        if event["event_type"] == "incident_detected":
            state["status"] = "DETECTED"
        if "from" in data and "to" in data:
            assert data["from"] == state["status"], f"broken chain at {event['event_type']}: {data}"
            state["status"] = data["to"]
        if event["event_type"] == "approval_granted":
            state["approvals"].append(event)
        if event["event_type"] == "action_executed":
            state["executions"].append(event)
    return state


def assert_replay_matches(inc: dict) -> None:
    """The fold of the stored events equals the incident's stored snapshot."""
    state = fold(inc["history"])
    assert state["status"] == inc["status"]
    assert len(state["approvals"]) == len(inc.get("approvals") or [])
    assert len(state["executions"]) == len(inc.get("executions") or [])


def test_replaying_the_event_stream_rebuilds_a_resolved_incident(c):
    """A from detection to RESOLVED: approve, execute (replayed once), verify, close; the fold equals the snapshot."""
    i = run(c, "A")["id"]
    c.post(f"/api/incidents/{i}/approvals", json={**SRE, "action_id": "ACT-1", "decision": "approve", "rationale": "author confirmed"})
    for _ in range(2):
        c.post(f"/api/incidents/{i}/actions", json={**SRE, "action_id": "ACT-1", "idempotency_key": "k1"})
    c.post(f"/api/incidents/{i}/verification", json=SRE)
    done = c.post(f"/api/incidents/{i}/closure", json={**SRE, "note": "pool restored"}).json()
    assert done["status"] == "RESOLVED"
    assert_replay_matches(done)
    assert len(fold(done["history"])["executions"]) == 1


@pytest.mark.parametrize("scenario", ["A", "B", "C", "D", "E", "F", "G", "H", "I", "M", "P"])
def test_replaying_the_event_stream_rebuilds_each_scenario_end_state(c, scenario):
    """Every scenario's stored status is reproduced by folding its events, whichever state it stopped in."""
    inc = run(c, scenario)
    assert_replay_matches(c.get(f"/api/incidents/{inc['id']}").json())


def test_action_budget_counts_only_recent_auto_agent_runs():
    """BU-4: at most max_actions_per_hour actions run by the agent alone; human runs and old runs do not count."""
    store.reset()
    cfg = {"agent": {"max_actions_per_hour": 3}}
    old = (datetime.now(UTC) - timedelta(hours=2)).isoformat(timespec="seconds")
    with store.transaction() as conn:
        for _ in range(2):
            store.add_event(conn, "INC-900", "action_executed", "auto-agent", "auto-agent", "auto run")
        store.add_event(conn, "INC-900", "action_executed", "nusrat.sre", "sre", "human run")
        conn.execute("INSERT INTO events(entity_id, event_type, actor, role, ts, scenario_ts, note, data) VALUES (?,?,?,?,?,?,?,?)",
                     ("INC-900", "action_executed", "auto-agent", "auto-agent", old, None, "two hours ago", "{}"))
        assert approval_service._within_action_budget(conn, cfg) is True
        store.add_event(conn, "INC-900", "action_executed", "auto-agent", "auto-agent", "third auto run")
        assert approval_service._within_action_budget(conn, cfg) is False
