"""Regressions found by app/ai/eval/stress/metamorphic_sweep.py (new generator seeds and renamed fixtures):
background failure classes cannot hide the incident, the rules' question fits the output schema, and a Part I
fixture with renamed services still finds its user-facing service."""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient

from app.adapters import fixtures, store
from app.ai import agent
from app.domain import intake
from app.domain.changes import signals
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}


def test_a_tiny_early_class_is_ranked_after_the_incident_class():
    # seed 242622: 1,247 application 500s over 945 minutes vs 6,482 pool overflows over 30 minutes
    noise = {"code": "500", "flag": "-", "destination": "payments-api", "onset": 3375, "total": 1247.0}
    incident = {"code": "503", "flag": "UO", "destination": "ledger-service", "onset": 4290, "total": 6482.0}
    ordered = signals.order_failure_classes([noise, incident], 4320)
    assert ordered[0] is incident


def test_comparable_classes_keep_earliest_onset_first():
    first = {"code": "503", "flag": "-", "destination": "fx", "onset": 4280, "total": 3000.0}
    second = {"code": "503", "flag": "UO", "destination": "ledger", "onset": 4290, "total": 6000.0}
    assert signals.order_failure_classes([second, first], 4320)[0] is first


def test_rules_question_is_capped_at_the_schema_length():
    att = {"status": "correlated", "gaps": ["x" * 900]}
    question = agent.build_rules_question(att, agent.NONE_CHOICE, "unknown")
    assert question is not None
    assert len(question) <= agent.MAX_QUESTION_CHARS


def test_entry_service_comes_from_the_edge_path_when_the_configured_name_is_absent():
    context = {"services": [{"id": "checkout-api"}, {"id": "vault-service"}],
               "edge_path": ["frontdoor-edge", "checkout-api", ["vault-service"]]}
    assert intake.find_entry_service(context, "payments-api") == "checkout-api"
    context["services"].append({"id": "payments-api"})
    assert intake.find_entry_service(context, "payments-api") == "payments-api"
    assert intake.find_entry_service(None, "payments-api") == "payments-api"


@pytest.fixture()
def renamed_part1(monkeypatch):
    """A copy of the fixtures whose Part I scenario A names checkout-api / vault-service / frontdoor-edge."""
    root = Path(tempfile.mkdtemp())
    shutil.copytree(fixtures.REPO / "fixtures", root / "fixtures")
    for folder in ("corrected", ""):
        path = root / "fixtures" / folder / "scenario-A.compact.json"
        text = path.read_text(encoding="utf-8")
        for old, new in (("payments", "checkout"), ("ledger", "vault"), ("gateway", "frontdoor")):
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(fixtures, "REPO", root)
    fixtures.catalogue.cache_clear()
    yield root
    fixtures.catalogue.cache_clear()


def test_renamed_part1_a_is_attributed_and_held_for_approval(renamed_part1):
    store.reset()
    c = TestClient(app)
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    r = c.post("/api/scenarios/A/run", json={"reading": "corrected"})
    assert r.status_code == 200, r.text
    inc = r.json()
    assert (inc["ai"].get("proposal") or inc["ai"].get("draft"))["choice"] == "a41f9c2"
    assert inc["status"] == "AWAITING_APPROVAL"
    assert not any("not in the service directory" in g for g in inc["bundle"].get("intake_gaps") or [])
