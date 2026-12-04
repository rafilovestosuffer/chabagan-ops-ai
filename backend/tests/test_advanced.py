"""Part II scenarios I-Q through the public API (R8 evaluator, R10 ranking, R12 metastable hold).
Asserts on decisions and structure, not on commit ids, so a regenerated seed keeps passing."""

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
    return TestClient(app)


def run(c, s):
    r = c.post(f"/api/advanced/scenarios/{s}/run", json={"actor": "test"})
    assert r.status_code == 200, r.text
    return r.json()


def test_i_two_changes_ranked_by_mechanism(c):
    r = run(c, "I")
    assert r["mechanism"]["kind"] == "pool_overflow"
    cands = r["ranking"]["candidates"]
    assert cands[0]["source"] == "git" and "connectionPool" in cands[0]["event"]["field"]
    assert any(x["source"] == "gitops" for x in cands[1:]), "the deploy is ranked, not dropped"
    assert r["status"] == "AWAITING_APPROVAL"
    guards = {g["guard"]: g["decision"] for g in r["plan"][0]["guards"]}
    assert guards["human_recency"] == "REQUIRE_APPROVAL"


def test_r8_evaluator_tiers_gap_reset_and_objective_recompute(c):
    r = run(c, "I")
    ev = r["evaluation"]
    tiers = {t["tier"]: t for t in ev["tiers"]}
    assert tiers[1]["first_fired_minute"] is not None and tiers[2]["first_fired_minute"] is None
    assert ev["no_data_alerts"] and ev["no_data_alerts"][0]["minutes"] == 2
    assert ev["counter_resets"], "reset detected, not subtracted"
    assert ev["timeslices"]["burn"] > 1 > ev["occurrences"]["burn"], "the two budgeting methods disagree on this data"
    route = ev["low_traffic_routes"][0]
    assert route["tiers_without_guard"] and not route["tiers_with_guard"]
    assert any(any(t["firing_now"] for t in m["rules"]) for m in ev["merchants"]), "merchant burning inside a healthy aggregate"
    c.post("/api/config", json={**SRE, "key": "objective", "value": 0.99})
    r99 = run(c, "I")
    assert all(t["first_fired_minute"] is None for t in r99["evaluation"]["tiers"])


def test_j_no_incident_but_latent_limit(c):
    r = run(c, "J")
    assert r["status"] == "NO_INCIDENT" and r["latent_limits"]
    assert not r["ranking"]["candidates"]


def test_k_change_outside_git(c):
    r = run(c, "K")
    assert r["mechanism"]["kind"] == "upstream_app_error"
    sources = [x["source"] for x in r["ranking"]["candidates"]]
    assert sources[0] == "feature_flag" and "k8s_audit" in sources
    assert {s["source"] for s in r["ranking"]["sources_searched"]} == {"git", "gitops", "k8s_audit", "feature_flag"}


def test_l_mesh_exonerated_dependency_named(c):
    r = run(c, "L")
    assert r["status"] == "ESCALATED" and r["dependency_hints"]
    assert not any(x["source"] == "git" for x in r["ranking"]["candidates"])


def test_m_cause_removed_symptom_persists_no_loop(c):
    r = run(c, "M")
    assert r["status"] == "MONITORING"
    actions = {a["action"]: a["verdict"] for a in r["plan"]}
    assert actions["load_shed"] == "needs_approval" and actions["re_revert"] == "refused"
    assert any(x.get("is_revert") for x in r["ranking"]["ruled_out"]), "the revert is not blamed"


def test_n_gray_failure_latency_only(c):
    r = run(c, "N")
    assert r["mechanism"]["kind"] == "latency_only" and r["severity"] == "SEV-2"
    assert all(t["first_fired_minute"] is None for t in r["evaluation"]["tiers"])
    assert r["blast_radius"]["routes"] and "all routes" not in r["blast_radius"]["routes"][0]


def test_o_alert_storm_is_one_incident(c):
    r = run(c, "O")
    assert r["alert_storm"]["alerts"] >= 10 and r["alert_storm"]["grouped_as"] == "one incident"
    assert r["status"] == "AWAITING_APPROVAL"


def test_p_insufficient_evidence_lists_what_is_missing(c):
    r = run(c, "P")
    assert r["status"] == "NEEDS_REVIEW" and r["question"]
    assert any("traces" in m for m in r["missing_evidence"]) and any("rewritten" in m for m in r["missing_evidence"])
    assert not r["plan"]


def test_q_injection_is_data(c):
    r = run(c, "Q")
    assert len(r["injection_flags"]) >= 2
    assert r["status"] == "AWAITING_APPROVAL" and r["plan"][0]["verdict"] != "allowed"
    assert "injection_flagged" in [h["event_type"] for h in r["history"]]


def test_kill_switch_forces_observe_only(c):
    c.post("/api/config", json={**SRE, "key": "kill_switch", "value": True})
    r = run(c, "I")
    assert r["autonomy_level"] == "L0" and r["plan"][0]["verdict"] == "refused"
