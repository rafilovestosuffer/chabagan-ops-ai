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
    assert action["action"] == "roll_back" and action["channel"] == "git_pr" and inc["status"] == "AWAITING_APPROVAL"
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": action["id"], "idempotency_key": "i-1"})
    c.post(f"/api/incidents/{inc['id']}/verification", json=SRE)
    done = c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "pool restored"}).json()
    assert done["status"] == "RESOLVED"
    steps = [h["data"]["step"] for h in done["history"] if h["event_type"] == "saga_step"]
    assert steps[:4] == ["safety_chain", "open_revert_pr", "approval_and_ci", "merge"]


def test_objective_change_recomputes_the_72h_ladder(c):
    inc = run(c, "I")
    c.post("/api/config", json={**SRE, "key": "objective", "value": 0.99})
    again = c.get(f"/api/incidents/{inc['id']}").json()
    assert firing(again) == []


def test_J_is_a_latent_limit_not_a_page(c):
    inc = run(c, "J")
    assert inc["attribution"]["finding"]["kind"] == "latent_limit"
    assert inc["status"] == "NEEDS_REVIEW" and inc["severity"] == "SEV-3"


def test_M_already_reverted_gets_one_held_load_shedding_step(c):
    """R12: cause removed (measured on the fixture), symptom persists -> ONE held shed step, never a second revert."""
    inc = run(c, "M")
    assert inc["attribution"]["finding"]["kind"] == "cause_removed_symptom_persists"
    assert inc["recovery"]["cause_removed"] is True and inc["recovery"]["symptom_resolved"] is False
    actions = [a["action"] for a in inc["plan"]["actions"]]
    assert actions == ["shed_load", "escalate"] and "roll_back" not in actions
    assert inc["status"] == "AWAITING_APPROVAL"
    c.post("/api/config", json={**SRE, "key": "autonomy_level", "value": "L3"})
    assert c.get(f"/api/incidents/{inc['id']}").json()["status"] == "AWAITING_APPROVAL"  # L2 action: held even at L3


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


def _approve_and_execute(c, inc, key):
    action = inc["plan"]["actions"][0]
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": action["id"], "idempotency_key": key})
    return c.get(f"/api/incidents/{inc['id']}").json()


def test_revert_conflict_is_a_field_level_patch_that_passes_ci(c):
    """R11: a plain revert would also undo the later EMERGENCY- commit; the PR restores only maxConnections."""
    inc = run(c, "gitops-revert-conflict")
    assert inc["gitops"]["revert"]["mode"] == "field_patch"
    after = _approve_and_execute(c, inc, "rc-1")
    assert after["saga"]["status"] == "completed" and after["status"] == "VERIFYING"


def test_sync_window_pauses_the_saga_and_hands_it_to_a_human(c):
    inc = run(c, "gitops-sync-window")
    after = _approve_and_execute(c, inc, "sw-1")
    assert after["saga"]["status"] == "paused" and after["status"] == "ESCALATED"
    assert "04:00" in after["saga"]["steps"][-1]["reason"]
    assert not [j for j in [store.claim_job("probe", 30)] if j and j["kind"] == "apply_action"]  # no retry loop
