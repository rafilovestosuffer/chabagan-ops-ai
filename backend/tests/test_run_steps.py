"""The reasoning step runs with no database lock held: while the model is thinking, another writer (an operator
pressing the kill switch, or the second API instance) can still commit."""

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import store  # noqa: E402
from app.ai import reasoning  # noqa: E402
from app.main import app  # noqa: E402

SRE = {"actor": "nusrat.sre", "role": "sre"}


@pytest.fixture()
def c():
    store.reset()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def test_writer_not_blocked_during_model_call(c, monkeypatch):
    real_read = reasoning.read
    written = {}

    def slow_model(inc, cfg):
        # Another writer commits while the model is "thinking". If the run still held the write lock, this
        # transaction would wait for the busy timeout and then fail.
        with store.transaction() as conn:
            store.put_setting(conn, "objective", 0.99)
            store.add_event(conn, "platform", "config_changed", "other.operator", "sre", "objective set to 0.99", {})
        written["ok"] = True
        return real_read(inc, cfg)

    monkeypatch.setattr(reasoning, "read", slow_model)
    inc = c.post("/api/scenarios/A/run", json={"reading": "corrected"}).json()
    assert written["ok"]
    assert inc["status"] != "DETECTED"
    # The decide step read the configuration again, so it saw the change made during the model call.
    assert inc["observe"]["objective"] == 0.99
