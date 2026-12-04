"""Part II scenarios (I-Q) in the same incident lifecycle as Part I: the 72 h evaluator observes, the four-source
ranking attributes, and the safety chain decides. Runs on a throw-away database with the rules adapter."""

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import store  # noqa: E402
from app.main import app  # noqa: E402

SRE = {"actor": "nusrat.sre", "role": "sre"}


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def run(c, scenario):
    r = c.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"})
    assert r.status_code == 200, r.text
    return r.json()


def firing(inc):
    return [t["tier"] for t in inc["observe"]["ladder"]["tiers"] if t["fires"]]


def test_scenario_list_offers_part2_and_variants(c):
    part2 = c.get("/api/scenarios").json()["part2"]
    ids = {s["id"] for s in part2}
    assert set("IJKLMNOPQ") <= ids
    assert any(s["variant"] for s in part2)


def test_I_pages_on_tier1_and_resolves_after_the_git_revert(c):
    inc = run(c, "I")
    assert firing(inc) == [1]
    assert inc["observe"]["advanced"]["no_data_alerts"]
    assert inc["attribution"]["finding"]["change_event"] == "d41c9e0"
    assert "counters" not in inc["bundle"]  # the 72 h counters are never stored
    action = inc["plan"]["actions"][0]
    assert action["action"] == "roll_back" and inc["status"] == "AWAITING_APPROVAL"
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": action["id"], "idempotency_key": "i-1"})
    c.post(f"/api/incidents/{inc['id']}/verification", json=SRE)
    done = c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "pool restored"}).json()
    assert done["status"] == "RESOLVED"


def test_objective_change_recomputes_the_72h_ladder(c):
    inc = run(c, "I")
    c.post("/api/config", json={**SRE, "key": "objective", "value": 0.99})
    again = c.get(f"/api/incidents/{inc['id']}").json()
    assert firing(again) == []


def test_J_is_a_latent_limit_not_a_page(c):
    inc = run(c, "J")
    assert inc["attribution"]["finding"]["kind"] == "latent_limit"
    assert inc["status"] == "NEEDS_REVIEW" and inc["severity"] == "SEV-3"


def test_M_already_reverted_gets_no_second_revert(c):
    inc = run(c, "M")
    assert inc["attribution"]["finding"]["kind"] == "cause_removed_symptom_persists"
    assert inc["status"] == "NEEDS_REVIEW"
    assert not (inc.get("plan") or {}).get("actions")


def test_K_L_P_go_to_a_human_and_Q_flags_the_injection(c):
    assert run(c, "K")["attribution"]["finding"]["kind"] == "out_of_band_change"
    assert run(c, "L")["attribution"]["finding"]["kind"] == "upstream_dependency"
    assert run(c, "P")["attribution"]["finding"]["kind"] == "insufficient_evidence"
    q = run(c, "Q")
    assert len(q["ai"]["injection_flags"]) == 2
    assert q["attribution"]["finding"]["change_event"] == "e7c0a11"


def test_dashboard_still_answers_after_a_part2_incident(c):
    run(c, "I")
    assert c.get("/api/observability").status_code == 200
    assert c.get("/api/incidents").status_code == 200
