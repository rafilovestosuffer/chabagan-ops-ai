"""GET /api/observability (statement 14B): numbers equal the incident view, follow the objective, and the alerts
fire and clear from stored data. Runs on a throw-away database and never calls a live model."""

import os
import tempfile
from pathlib import Path

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient

from app.adapters import store
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}


def _client():
    store.reset()
    c = TestClient(app)
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return c


def _edge(o):
    return next(s for s in o["services"] if s["state"] == "measured")


def test_empty_state_has_no_numbers():
    o = _client().get("/api/observability").json()
    assert o["window"] is None
    assert all(s["user_visible_error_rate"] is None for s in o["services"])
    assert [a["state"] for a in o["alerts"]] == ["clear", "clear", "clear"]


def test_worker_alert_fires_without_a_heartbeat_and_clears_with_one(monkeypatch):
    """Alert 2 (14B): in worker mode, no heartbeat for worker_stall_seconds fires it; a fresh heartbeat clears it."""
    monkeypatch.setenv("CHA_PROCESSING", "worker")
    c = _client()
    worker_alert = lambda: next(a for a in c.get("/api/observability").json()["alerts"] if a["id"] == "worker-stall")  # noqa: E731
    assert worker_alert()["state"] == "firing"
    store.heartbeat("worker-test", 1, 0)
    after = worker_alert()
    assert after["state"] == "clear" and after["last_fired_at"] and after["last_cleared_at"]


def test_service_row_matches_the_incident_view_and_follows_the_objective():
    c = _client()
    inc = c.post("/api/scenarios/B/run", json={"reading": "corrected"}).json()
    row = _edge(c.get("/api/observability").json())
    assert row["user_visible_error_rate"] == inc["observe"]["indicator"]["error_ratio"]
    assert row["budget_remaining"] == inc["observe"]["budget"]["remaining_fraction"]
    assert row["page_tier"]["short_burn"] == inc["observe"]["ladder"]["tiers"][0]["short_burn"]
    assert {e["id"]: e["removed"] for e in row["exclusions"]} == {r["id"]: r["removed"] for r in inc["observe"]["indicator"]["rules"]}
    off_edge = {s["id"]: s["state"] for s in c.get("/api/observability").json()["services"]}
    assert off_edge["settlement-service"] == off_edge["notification-service"] == "internal_only"
    c.post("/api/config", json={**SRE, "key": "objective", "value": 0.99})
    after = _edge(c.get("/api/observability").json())
    assert after["page_tier"]["short_burn"] < row["page_tier"]["short_burn"]
    assert after["budget_remaining"] > row["budget_remaining"]


def test_page_and_self_heal_alerts_fire_and_clear():
    c = _client()
    c.post("/api/scenarios/A/run", json={"reading": "part1"})
    page = c.get("/api/observability").json()["alerts"][0]
    assert page["state"] == "firing" and page["last_fired_at"] and page["last_cleared_at"] is None
    c.post("/api/scenarios/G/run", json={"reading": "corrected"})
    heal = c.get("/api/observability").json()["alerts"][2]
    assert heal["state"] == "firing" and "LOG-G1" in heal["evidence"][0]
    c.post("/api/scenarios/B/run", json={"reading": "corrected"})
    alerts = c.get("/api/observability").json()["alerts"]
    assert alerts[0]["state"] == "clear" and alerts[0]["last_cleared_at"]
    assert alerts[2]["state"] == "clear" and alerts[2]["last_cleared_at"]
