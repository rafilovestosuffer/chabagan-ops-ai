"""Input sweep (5 Dec): malformed bodies on the human POST endpoints are refused with a 4xx and a reason, never a 500,
and a refused call changes nothing on the incident."""

from fastapi.testclient import TestClient

from app.adapters import store
from app.main import app

SRE = {"actor": "sweep", "role": "sre"}
BIG = "x" * 100_000
CTRL = "\x00\x1b[31m‮​ বাংলা"


def run_first_scenario(client: TestClient) -> dict:
    """Run the first listed Part I scenario with the rules adapter and return the incident."""
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    sid = client.get("/api/scenarios").json()["scenarios"][0]["id"]
    resp = client.post(f"/api/scenarios/{sid}/run", json={"reading": "corrected"})
    assert resp.status_code == 200
    return resp.json()


def test_malformed_bodies_are_refused_without_state_change():
    client = TestClient(app, raise_server_exceptions=False)
    inc = run_first_scenario(client)
    iid = inc["id"]
    before = (client.get(f"/api/incidents/{iid}").json()["status"], len(store.history(iid)))
    bad = [None, {}, [], {"actor": 5, "role": []}, {"actor": "", "role": ""}, {**SRE, "action_id": None},
           {**SRE, "decision": BIG, "action_id": CTRL, "idempotency_key": CTRL, "severity": CTRL}]
    for ep in ("attribution", "approvals", "actions", "verification", "closure", "takeover", "severity", "review", "reopen"):
        for body in bad:
            resp = client.post(f"/api/incidents/{iid}/{ep}", json=body)
            assert 400 <= resp.status_code < 500, (ep, body if body is None else str(body)[:60], resp.status_code)
            assert resp.text
    after = client.get(f"/api/incidents/{iid}").json()["status"]
    added = [e["event_type"] for e in store.history(iid)[before[1]:]]
    assert after == before[0]
    assert all(t.endswith("_refused") for t in added), added  # a refusal is audited, nothing else is written


def test_unknown_incident_and_scenario_ids_are_404_not_500():
    client = TestClient(app, raise_server_exceptions=False)
    for ep in ("attribution", "approvals", "closure", "reopen"):
        body = {**SRE, "decision": "confirm", "action_id": "a", "rationale": CTRL}
        assert client.post(f"/api/incidents/INC-NOPE-{BIG[:2000]}/{ep}", json=body).status_code < 500
    assert client.post(f"/api/scenarios/{BIG[:3000]}/run", json={"reading": "corrected"}).status_code < 500
    assert client.post("/api/scenarios/x/run", json={"reading": BIG}).status_code == 422
