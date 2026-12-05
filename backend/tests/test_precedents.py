"""Similar past incidents (backend/app/application/precedents.py): only closed, human-handled, injection-free incidents
are precedents; they are filtered by structure, ranked by meaning, described without names, and a suggestion changes
nothing until a human posts it. The embedding call is a fake (hashed bag of words): no live provider is called."""

import hashlib
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import store  # noqa: E402
from app.ai import retrieval  # noqa: E402
from app.application import precedents  # noqa: E402
from app.main import app  # noqa: E402

SRE = {"actor": "nusrat.sre", "role": "sre"}


def bag_of_words(texts: list[str], settings: dict) -> list[list[float]]:
    """Return a 64-number vector per text from its words: shared words make texts similar."""
    vectors: list[list[float]] = []
    for text in texts:
        vector = [0.0] * 64
        for word in text.lower().replace(";", " ").replace(":", " ").split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
        vectors.append(vector)
    return vectors


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.setenv("CHA_RETRIEVAL", "on")
    monkeypatch.setattr(retrieval, "call_embedding_api", bag_of_words)
    retrieval.PROVIDER_STATE.update(failed_at=0.0, error=None)
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def resolve(c, scenario: str, intent: str | None = None) -> dict:
    """Run a scenario (corrected reading), optionally correct the intent, then approve, execute, verify and close."""
    inc = c.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"}).json()
    if intent:
        inc = c.post(f"/api/incidents/{inc['id']}/attribution",
                     json={**SRE, "decision": "correct", "rationale": "author says the cap was a typo", "correction": {"intent_reading": intent}}).json()
    if inc["status"] == "NEEDS_REVIEW":
        inc = c.post(f"/api/incidents/{inc['id']}/attribution", json={**SRE, "decision": "confirm", "rationale": "checked"}).json()
    act = inc["plan"]["actions"][0]
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": act["id"], "decision": "approve", "rationale": "ok"})
    c.post(f"/api/incidents/{inc['id']}/actions", json={**SRE, "action_id": act["id"], "idempotency_key": f"{scenario}-{inc['id']}"})
    c.post(f"/api/incidents/{inc['id']}/verification", json=SRE)
    done = c.post(f"/api/incidents/{inc['id']}/closure", json={**SRE, "note": "done"}).json()
    assert done["status"] == "RESOLVED", done["status"]
    return done


def test_a_resolved_incident_with_a_correction_is_offered_for_a_similar_one(c):
    earlier = resolve(c, "A", intent="mistake")
    later = c.post("/api/scenarios/F/run", json={"reading": "corrected"}).json()
    body = c.get(f"/api/incidents/{later['id']}/precedents").json()
    assert body["status"] == "ok"
    top = body["items"][0]
    assert top["incident"] == earlier["id"]
    assert top["suggestion"]["intent_reading"] == "mistake"
    assert top["suggestion"]["from_incident"] == earlier["id"]
    assert 0 < top["similarity"] <= 1
    # offered, not applied: the later incident's history has no correction until a human posts one
    assert not [h for h in later["history"] if h["event_type"] == "attribution_corrected"]


def test_accepting_a_suggestion_is_recorded_as_that_humans_correction(c):
    resolve(c, "A", intent="mistake")
    later = c.post("/api/scenarios/F/run", json={"reading": "corrected"}).json()
    suggestion = c.get(f"/api/incidents/{later['id']}/precedents").json()["items"][0]["suggestion"]
    after = c.post(f"/api/incidents/{later['id']}/attribution",
                   json={"actor": "farhana.sre", "role": "sre", "decision": "correct",
                         "rationale": f'reused from precedent {suggestion["from_incident"]}',
                         "correction": {"intent_reading": suggestion["intent_reading"]}}).json()
    corrected = [h for h in after["history"] if h["event_type"] == "attribution_corrected"]
    assert corrected and corrected[-1]["actor"] == "farhana.sre"


def test_open_incidents_are_not_precedents(c):
    c.post("/api/scenarios/A/run", json={"reading": "corrected"})  # still waiting for approval
    later = c.post("/api/scenarios/F/run", json={"reading": "corrected"}).json()
    body = c.get(f"/api/incidents/{later['id']}/precedents").json()
    assert body["corpus_size"] == 0 and body["items"] == []


def test_an_incident_that_carried_an_injection_is_never_a_precedent():
    assert precedents.is_precedent({"status": "RESOLVED", "ai": {"injection_flags": [{"record": "CFG-1"}]}}) is False
    assert precedents.is_precedent({"status": "RESOLVED", "ai": {"injection_flags": []}}) is True
    assert precedents.is_precedent({"status": "ESCALATED", "attribution_decision": {"state": "machine_proposed"}}) is False
    assert precedents.is_precedent({"status": "ESCALATED", "attribution_decision": {"state": "human_confirmed"}}) is True


def test_structure_filter_needs_a_shared_mode_or_kind_and_field():
    def incident(mode, obj, field):
        return {"attribution": {"failure_mode": mode, "finding": {"object": obj, "fields": [{"field": field, "previous_value": "200", "current_value": "20"}]}}}

    pool = incident("pool_overflow", "DestinationRule/ledger-service", "trafficPolicy.connectionPool.tcp.maxConnections")
    sibling = incident("-", "DestinationRule/fx-rates-cache", "trafficPolicy.connectionPool.tcp.maxConnections")
    limiter = incident("local_rate_limit", "EnvoyFilter/gateway-edge", "spec.rate")
    assert precedents.share_structure(pool, sibling) is True    # same kind and field: may be shown ...
    assert precedents.share_structure(pool, limiter) is False   # nothing in common: never shown


def test_a_precedent_on_a_different_object_is_labelled_and_names_stay_out_of_the_words(c):
    earlier = resolve(c, "A", intent="mistake")
    description = precedents.describe_precedent(store.read_incident(earlier["id"]))
    assert "ledger-service" not in description and "farhana" not in description
    assert "DestinationRule" in description
    other = {"id": "INC-X", "attribution": {"finding": {"object": "DestinationRule/fx-rates-cache"}}}
    item = precedents.build_item(store.read_incident(earlier["id"]), other, 0.9)
    assert item["same_object"] is False and item["object"] == "DestinationRule/fx-rates-cache"


def test_retrieval_off_reports_its_status_and_changes_nothing(c, monkeypatch):
    resolve(c, "A", intent="mistake")
    monkeypatch.setenv("CHA_RETRIEVAL", "off")
    later = c.post("/api/scenarios/F/run", json={"reading": "corrected"}).json()
    body = c.get(f"/api/incidents/{later['id']}/precedents").json()
    assert body["status"] == "off" and body["items"] == []
