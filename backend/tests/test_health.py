"""R17 tests: liveness, readiness probe of the shared store, and the Idempotency-Key on scenario runs.
Runs on a throw-away database and never calls a live model."""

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


def test_healthz_is_liveness_only(c):
    r = c.get("/api/healthz")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_readyz_ready_when_store_reads_and_writes(c):
    r = c.get("/api/readyz")
    body = r.json()
    assert r.status_code == 200 and body["ready"] is True and body["failing"] == []
    assert body["checks"]["state_store"]["ok"] is True
    assert body["info"]["reasoning_adapter"] == "rules"
    # the probe write is rolled back: no probe row is left in the settings table
    assert store.PROBE_KEY not in store.get_settings()


def test_readyz_503_names_the_store_when_it_is_missing(c, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", Path(tempfile.mkdtemp()) / "missing" / "gone.db")
    r = c.get("/api/readyz")
    body = r.json()
    assert r.status_code == 503 and body["ready"] is False
    assert body["failing"] == ["state_store"] and body["checks"]["state_store"]["error"]


def test_readyz_503_when_store_is_write_locked(c):
    holder = store.connect()
    holder.execute("BEGIN IMMEDIATE")
    try:
        body = store.probe_store(timeout_s=0.2)
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert body["ok"] is False and "locked" in body["error"]


def test_same_idempotency_key_runs_a_scenario_once(c):
    headers = {"Idempotency-Key": "run-key-1"}
    first = c.post("/api/scenarios/A/run", json={"reading": "corrected"}, headers=headers)
    second = c.post("/api/scenarios/A/run", json={"reading": "corrected"}, headers=headers)
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert len(c.get("/api/incidents").json()["incidents"]) == 1


def test_key_reused_for_another_scenario_is_refused(c):
    headers = {"Idempotency-Key": "run-key-2"}
    c.post("/api/scenarios/A/run", json={"reading": "corrected"}, headers=headers)
    r = c.post("/api/scenarios/B/run", json={"reading": "corrected"}, headers=headers)
    assert r.status_code == 422 and r.json()["error"] == "KEY_REUSED"


def test_failed_run_releases_its_key(c):
    headers = {"Idempotency-Key": "run-key-3"}
    r = c.post("/api/scenarios/NOPE/run", json={"reading": "corrected"}, headers=headers)
    assert r.status_code == 404
    with store.transaction() as conn:
        assert store.get_key(conn, "run-key-3") is None


def test_run_without_key_is_unchanged(c):
    c.post("/api/scenarios/A/run", json={"reading": "corrected"})
    c.post("/api/scenarios/A/run", json={"reading": "corrected"})
    assert len(c.get("/api/incidents").json()["incidents"]) == 2
