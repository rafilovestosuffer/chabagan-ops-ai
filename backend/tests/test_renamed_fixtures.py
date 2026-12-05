"""Renamed fixtures (found by app/ai/eval/robustness.py): the user-facing service of a Part II incident comes from the
data, not from the configured name, so a fixture whose services are renamed still observes, attributes and plans."""

import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient

from app.adapters import advanced as advanced_fixtures
from app.adapters import fixtures, store
from app.application import advanced as advanced_app
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}
RENAMES = {"payments": "checkout", "ledger": "vault"}


def rename(text: str) -> str:
    for old, new in RENAMES.items():
        text = text.replace(old, new)
    return text


@pytest.fixture()
def renamed_m(monkeypatch):
    """A copy of the fixtures folder whose scenario M names checkout-api / vault-service instead of the shipped names."""
    root = Path(tempfile.mkdtemp())
    shutil.copytree(fixtures.REPO / "fixtures", root / "fixtures")
    path = root / "fixtures" / "advanced" / "scenario-M.json"
    path.write_text(rename(path.read_text(encoding="utf-8")), encoding="utf-8")
    monkeypatch.setattr(fixtures, "REPO", root)
    monkeypatch.setattr(advanced_fixtures, "find_advanced_dir", lambda _root: root / "fixtures" / "advanced")
    advanced_app.load_doc.cache_clear()
    advanced_app._evaluate_cached.cache_clear()
    yield root
    advanced_app.load_doc.cache_clear()
    advanced_app._evaluate_cached.cache_clear()


def test_entry_service_is_read_from_the_counters_when_the_configured_name_is_absent():
    doc = json.loads(rename(json.dumps(advanced_fixtures.load(None, "M"))))
    assert advanced_app.find_entry_service(doc, "payments-api") == "checkout-api"
    shipped = advanced_fixtures.load(None, "M")
    assert advanced_app.find_entry_service(shipped, "payments-api") == "payments-api"


def test_renamed_m_still_gets_one_held_load_shedding_step(renamed_m):
    store.reset()
    c = TestClient(app)
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    r = c.post("/api/scenarios/M/run", json={"reading": "corrected"})
    assert r.status_code == 200, r.text
    inc = r.json()
    assert inc["service"] == "checkout-api"
    assert inc["recovery"]["cause_removed"] is True and inc["recovery"]["symptom_resolved"] is False
    assert [a["action"] for a in inc["plan"]["actions"]] == ["shed_load", "escalate"]
