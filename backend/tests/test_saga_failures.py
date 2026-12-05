"""Saga and outbox failure paths (R11, R17): a compensated step is not replayed as done on a retry, the GitOps
repository is named with the job (crash-safe), and a handler that raises is retried, then parked with the error."""

import pytest
from fastapi.testclient import TestClient

from app.adapters import git_pr, store
from app.application import runner
from app.domain import saga
from app.main import app

SRE = {"actor": "t.sre", "role": "sre"}


def _step(name: str, log: list, ok: bool = True) -> saga.Step:
    def execute(ctx):
        log.append(name)
        return {"ok": ok, "reason": name}
    return saga.Step(name, f"k:{name}", saga.always_ready, execute, saga.nothing_to_undo("undo"))


def test_retry_after_compensation_runs_every_step_again():
    log: list[str] = []
    ctx: dict = {}
    first = saga.run_saga([_step("pr", log), _step("merge", log), _step("sync", log, ok=False)], ctx)
    assert first["status"] == "compensated" and ctx["done"] == {}
    again = saga.run_saga([_step("pr", log), _step("merge", log), _step("sync", log)], ctx)
    assert again["status"] == "completed" and [s["status"] for s in again["steps"]] == ["done", "done", "done"]


@pytest.fixture()
def c(tmp_path, monkeypatch):
    store.reset()
    monkeypatch.setattr(git_pr, "DATA_DIR", tmp_path / "repos")
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    return client


def _approved_git_action(c) -> tuple[str, str]:
    inc = c.post("/api/scenarios/I/run", json={"reading": "corrected"}).json()
    action = inc["plan"]["actions"][0]
    assert action["channel"] == "git_pr"
    c.post(f"/api/incidents/{inc['id']}/approvals", json={**SRE, "action_id": action["id"], "decision": "approve", "rationale": "ok"})
    return inc["id"], action["id"]


def test_failing_job_is_retried_then_parked_and_escalated(c, monkeypatch):
    inc_id, action_id = _approved_git_action(c)
    monkeypatch.setattr(runner, "run_due", lambda worker, limit=50: 0)  # queue only: no inline run
    c.post(f"/api/incidents/{inc_id}/actions", json={**SRE, "action_id": action_id, "idempotency_key": "f-1"})
    monkeypatch.undo()
    assert c.get(f"/api/incidents/{inc_id}").json()["gitops_repo"]  # named with the job, before any saga step
    monkeypatch.setitem(runner.HANDLERS, "apply_action", lambda conn, job: 1 / 0)
    for _ in range(runner.MAX_ATTEMPTS):
        runner.run_due("t")  # never raises
        with store.transaction() as conn:
            conn.execute("UPDATE outbox SET lease_until='2000-01-01T00:00:00+00:00' WHERE status='claimed'")
    inc = c.get(f"/api/incidents/{inc_id}").json()
    assert inc["status"] == "ESCALATED"
    assert sum(e["event_type"] == "job_failed" for e in inc["history"]) == runner.MAX_ATTEMPTS
