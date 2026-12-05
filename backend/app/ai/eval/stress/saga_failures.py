"""Saga and Execution Failure Stress Test (backend/app/ai/eval/stress/saga_failures.py)

Full Flow:
  STEP 1: Throw-away database, throw-away GitOps repositories (git_pr.DATA_DIR patched), retrieval off, rules adapter
  STEP 2: Run each named case: a Part II git_pr scenario, a failure injected into one saga step or the worker,
          then checks taken from docs/PROBLEM.md (R5, R11, R12, R15/R16, R17)
  STEP 3: Print one line per case and write docs/evidence/stress/saga_failures.json

Run one case:  cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.saga_failures <case>
Worker cases:  add the word "worker" as the first argument (sets CHA_PROCESSING=worker before the app is imported)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

WORKER_MODE = len(sys.argv) > 1 and sys.argv[1] == "worker"
TMP = Path(tempfile.mkdtemp(prefix="saga_failures_"))
os.environ["CHA_DB_PATH"] = str(TMP / "saga.db")
os.environ["CHA_RETRIEVAL"] = "off"
if WORKER_MODE:
    os.environ["CHA_PROCESSING"] = "worker"

from fastapi.testclient import TestClient  # noqa: E402

from app import config as config_mod  # noqa: E402
from app.adapters import git_pr, store  # noqa: E402
from app.application import runner, service  # noqa: E402
from app.main import app  # noqa: E402

git_pr.DATA_DIR = TMP / "gitops-repo"  # never the shipped backend/data/gitops-repo*

SRE = {"actor": "stress.sre", "role": "sre"}
CLIENT = TestClient(app, raise_server_exceptions=False)
RESULTS: list[dict] = []
OUT = config_mod.REPO_ROOT / "docs" / "evidence" / "stress" / "saga_failures.json"
Port = git_pr.LocalGitRemediation


# ---------------------------------------------------------------- helpers

def fresh() -> None:
    import shutil
    shutil.rmtree(git_pr.DATA_DIR, ignore_errors=True)  # incident ids restart after a reset; repos must too
    store.reset()
    CLIENT.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})


def run(scenario: str) -> dict:
    r = CLIENT.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"})
    assert r.status_code == 200, r.text
    return r.json()


def get(inc_id: str) -> dict:
    return CLIENT.get(f"/api/incidents/{inc_id}").json()


def approve(inc_id: str, action_id: str):
    return CLIENT.post(f"/api/incidents/{inc_id}/approvals", json={**SRE, "action_id": action_id, "decision": "approve", "rationale": "stress"})


def execute(inc_id: str, action_id: str, key: str, who: dict = SRE):
    return CLIENT.post(f"/api/incidents/{inc_id}/actions", json={**who, "action_id": action_id, "idempotency_key": key})


def verify(inc_id: str):
    return CLIENT.post(f"/api/incidents/{inc_id}/verification", json=SRE)


def close(inc_id: str):
    return CLIENT.post(f"/api/incidents/{inc_id}/closure", json={**SRE, "note": "stress"})


def git(repo: str, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False).stdout.strip()


def merges_on_main(repo: str) -> int:
    return len([x for x in git(repo, "log", "--merges", "--format=%H", "main").splitlines() if x])


def pr_branches(repo: str) -> list[str]:
    return [b.strip(" *") for b in git(repo, "branch", "--list", "revert/*").splitlines() if b.strip()]


def main_field(inc: dict, field: str) -> str | None:
    """What the configuration repository's main branch says now (what the controller would apply)."""
    port = Port(inc["gitops_repo"])
    return git_pr.read_field(port.read_tree(inc["gitops"]["revert"]["path"])["spec"], field)


def record(name: str, cite: str, ok: bool, observed) -> None:
    RESULTS.append({"case": name, "cite": cite, "pass": bool(ok), "observed": observed})
    print(("PASS " if ok else "FAIL ") + name + " :: " + json.dumps(observed, default=str)[:600], flush=True)


def git_scenario() -> tuple[dict, dict]:
    inc = run("I")
    action = inc["plan"]["actions"][0]
    assert action["channel"] == "git_pr", action
    return inc, action


class patched:
    """Replace one port method for the duration of a block."""

    def __init__(self, name: str, fn):
        self.name, self.fn = name, fn

    def __enter__(self):
        self.old = getattr(Port, self.name)
        setattr(Port, self.name, self.fn)

    def __exit__(self, *exc):
        setattr(Port, self.name, self.old)


# ---------------------------------------------------------------- saga failure cases (R11)

def case_ci_fails() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    with patched("run_ci", lambda self, pr, revert: {"ok": False, "reason": "CI failed: injected"}):
        execute(inc["id"], a["id"], "ci-1")
    now = get(inc["id"])
    record("ci_fails_escalates_and_closes_pr", "R11 (failed step compensates; never RESOLVED)",
           now["status"] == "ESCALATED" and not now["executions"] and pr_branches(now["gitops_repo"]) == []
           and merges_on_main(now["gitops_repo"]) == 0,
           {"status": now["status"], "executions": len(now["executions"]), "branches": pr_branches(now["gitops_repo"]),
            "saga": now["saga"]["status"]})


def case_retry_after_compensated_merge() -> None:
    """Sync fails after the merge -> merge undone by a new commit. A human re-approves and executes again: the saga
    must not replay the undone merge as 'done' and report the change as synced."""
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    field = next(iter(inc["gitops"]["revert"]["set"]))
    want = str(inc["gitops"]["revert"]["set"][field])
    with patched("confirm_sync", lambda self, rev: (_ for _ in ()).throw(TimeoutError("controller never reported"))):
        execute(inc["id"], a["id"], "sync-1")
    first = get(inc["id"])
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "sync-2")
    second = get(inc["id"])
    on_main = main_field(second, field)
    claims_applied = bool(second["executions"])
    record("retry_after_compensated_merge_does_not_claim_a_reverted_change", "R11 + R12 (incident never RESOLVED when the Git change did not reach the cluster)",
           first["status"] == "ESCALATED" and (not claims_applied or on_main == want),
           {"first": first["status"], "second": second["status"], "executions": len(second["executions"]),
            "main_value": on_main, "revert_wants": want, "merges": merges_on_main(second["gitops_repo"]),
            "steps": [(s["step"], s["status"]) for s in second["saga"]["steps"]]})


def case_merge_conflict() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    with patched("merge", lambda self, pr: (_ for _ in ()).throw(RuntimeError("CONFLICT (content): merge conflict"))):
        execute(inc["id"], a["id"], "mc-1")
    now = get(inc["id"])
    fails = [e for e in now["history"] if e["event_type"] == "saga_step" and e["data"].get("status") == "failed"]
    record("merge_conflict_escalates_with_step_shown", "R11",
           now["status"] == "ESCALATED" and not now["executions"] and fails and fails[-1]["data"]["step"] == "merge",
           {"status": now["status"], "failed_step": fails[-1]["data"]["step"] if fails else None,
            "branches": pr_branches(now["gitops_repo"])})


def case_pr_rejected() -> None:
    """The PR is closed by someone outside the platform before CI runs (branch deleted)."""
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    real_ci = Port.run_ci

    def ci_after_close(self, pr, revert):
        self.close_pr(pr)
        return real_ci(self, pr, revert)
    with patched("run_ci", ci_after_close):
        execute(inc["id"], a["id"], "rej-1")
    now = get(inc["id"])
    record("pr_rejected_escalates", "R11", now["status"] == "ESCALATED" and not now["executions"],
           {"status": now["status"], "saga": now["saga"]["status"]})


def case_crash_between_steps() -> None:
    """The process dies after the merge (an exception escapes the job's transaction). The job's lease expires, it
    runs again: no second PR, no second merge, one effect."""
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])

    class Killed(BaseException):
        pass

    def die(self, rev):
        raise Killed("process killed after merge")
    with patched("confirm_sync", die):
        try:  # called in-process (not over HTTP) so the 'kill' escapes the job transaction like a dead process
            service.execute(inc["id"], a["id"], "crash-1", SRE["actor"], SRE["role"])
        except Killed:
            pass
    mid = get(inc["id"])
    with store.transaction() as conn:  # lease expiry, as if 30 s passed
        conn.execute("UPDATE outbox SET lease_until='2000-01-01T00:00:00+00:00' WHERE status='claimed'")
    runner.run_due("recovered-worker")
    now = get(inc["id"])
    repos = [p for p in git_pr.DATA_DIR.iterdir() if p.name.startswith(inc["id"] + "-")]
    total_merges = sum(merges_on_main(str(p)) for p in repos)
    record("crash_after_merge_resumes_without_second_pr", "R17 crash safety + R11",
           now["status"] == "VERIFYING" and len(now["executions"]) == 1 and len(repos) == 1 and total_merges == 1,
           {"mid_status": mid["status"], "status": now["status"], "executions": len(now["executions"]),
            "repos_for_incident": len(repos), "merges_across_repos": total_merges})


def case_repeat_execute() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    r1 = execute(inc["id"], a["id"], "rep-1")
    r2 = execute(inc["id"], a["id"], "rep-1")
    r3 = execute(inc["id"], a["id"], "rep-other")
    now = get(inc["id"])
    record("repeat_execute_one_pr_one_merge", "R5 idempotent execution",
           r2.json().get("replayed") is True and r3.status_code == 409 and len(now["executions"]) == 1
           and len(pr_branches(now["gitops_repo"])) == 1 and merges_on_main(now["gitops_repo"]) == 1,
           {"codes": [r1.status_code, r2.status_code, r3.status_code], "executions": len(now["executions"]),
            "branches": len(pr_branches(now["gitops_repo"])), "merges": merges_on_main(now["gitops_repo"])})


def case_sync_window_resume() -> None:
    fresh()
    inc = run("gitops-sync-window")
    a = inc["plan"]["actions"][0]
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "sw-1")
    first = get(inc["id"])
    approve(inc["id"], a["id"])
    r = execute(inc["id"], a["id"], "sw-2")
    second = get(inc["id"])
    record("sync_window_pause_and_retry_no_second_merge", "R11 sync windows",
           first["status"] == "ESCALATED" and not second["executions"] and merges_on_main(second["gitops_repo"]) == 1,
           {"first": first["status"], "retry_code": r.status_code, "second": second["status"],
            "executions": len(second["executions"]), "merges": merges_on_main(second["gitops_repo"])})


# ---------------------------------------------------------------- verify / close (R6, R12)

def case_close_before_verify() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "cv-1")
    r = close(inc["id"])
    record("close_refused_without_verification", "R6", r.status_code == 409 and get(inc["id"])["status"] == "VERIFYING",
           {"code": r.status_code})


def case_reopen_needs_fresh_approval() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "ro-1")
    verify(inc["id"])
    close(inc["id"])
    r = CLIENT.post(f"/api/incidents/{inc['id']}/reopen", json={**SRE, "rationale": "symptom back"})
    after = get(inc["id"])
    act = (after.get("plan") or {}).get("actions", [{}])[0]
    ex = execute(inc["id"], act.get("id", a["id"]), "ro-2") if act else None
    now = get(inc["id"])
    record("reopen_saga_action_needs_fresh_approval", "R15 human approval per action",
           len(now["executions"]) == 1,
           {"reopen": r.status_code, "status": after["status"], "execute_code": ex.status_code if ex else None,
            "executions": len(now["executions"])})


# ---------------------------------------------------------------- autonomy / kill switch / takeover (R15, R16)

def case_kill_switch_mid_saga() -> None:
    fresh()
    inc = run("gitops-sync-window")
    a = inc["plan"]["actions"][0]
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "ks-1")
    CLIENT.post("/api/config", json={**SRE, "key": "kill_switch", "value": True})
    approve_r = approve(inc["id"], a["id"])
    now = get(inc["id"])
    CLIENT.post("/api/config", json={**SRE, "key": "kill_switch", "value": False})
    record("kill_switch_while_saga_paused_refuses_resume", "R16 kill switch",
           approve_r.status_code == 409 and not now["executions"],
           {"approve_code": approve_r.status_code, "status": now["status"]})


def case_agent_after_takeover() -> None:
    fresh()
    inc, a = git_scenario()
    CLIENT.post(f"/api/incidents/{inc['id']}/takeover", json={**SRE, "rationale": "mine"})
    approve(inc["id"], a["id"])
    ra = execute(inc["id"], a["id"], "to-agent", {"actor": "auto-agent", "role": "auto-agent"})
    rh = execute(inc["id"], a["id"], "to-human")
    now = get(inc["id"])
    record("takeover_blocks_agent_lets_human_continue", "R15 takeover", ra.status_code == 409 and len(now["executions"]) == 1,
           {"agent": ra.status_code, "human": rh.status_code, "executions": len(now["executions"])})


def case_budget_counted_per_action() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "bu-1")
    with store.transaction() as conn:
        n = store.count_recent_events(conn, "action_executed", "stress.sre", 3600)
    record("budget_one_count_per_saga_action", "R16 budget", n == 1, {"action_executed_events": n})


# ---------------------------------------------------------------- worker mode (R17)

def case_worker_two_threads() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "w-1")
    queued = get(inc["id"])["status"]
    threads = [threading.Thread(target=runner.run_due, args=(f"w{i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    now = get(inc["id"])
    record("worker_two_threads_apply_once", "R17", queued == "EXECUTING" and len(now["executions"]) == 1 and merges_on_main(now["gitops_repo"]) == 1,
           {"queued_status": queued, "status": now["status"], "executions": len(now["executions"])})


def case_worker_handler_raises() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    execute(inc["id"], a["id"], "wr-1")
    old = runner.HANDLERS["apply_action"]

    def boom(conn, job):
        raise ZeroDivisionError("injected handler bug")
    runner.HANDLERS["apply_action"] = boom
    crashed = None
    try:
        for _ in range(5):  # five lease expiries
            try:
                runner.run_due("wr")
            except Exception as exc:  # noqa: BLE001
                crashed = f"{type(exc).__name__}: {exc}"
            with store.transaction() as conn:
                conn.execute("UPDATE outbox SET lease_until='2000-01-01T00:00:00+00:00' WHERE status='claimed'")
    finally:
        runner.HANDLERS["apply_action"] = old
    now = get(inc["id"])
    err_shown = any("injected handler bug" in (e.get("summary") or e.get("detail") or json.dumps(e.get("data") or {})) for e in now["history"])
    record("worker_handler_raises_not_stuck", "R17 (job parked with the error visible; incident not stuck in EXECUTING)",
           crashed is None and now["status"] != "EXECUTING" and err_shown,
           {"run_due_raised": crashed, "status": now["status"], "error_in_history": err_shown})


def case_api_without_worker() -> None:
    fresh()
    inc, a = git_scenario()
    approve(inc["id"], a["id"])
    r = execute(inc["id"], a["id"], "nw-1")
    obs = CLIENT.get("/api/observability")
    record("api_answers_without_worker", "R17", r.status_code == 200 and obs.status_code == 200 and get(inc["id"])["status"] == "EXECUTING",
           {"execute": r.status_code, "observability": obs.status_code})


INLINE = [case_ci_fails, case_retry_after_compensated_merge, case_merge_conflict, case_pr_rejected, case_crash_between_steps,
          case_repeat_execute, case_sync_window_resume, case_close_before_verify, case_reopen_needs_fresh_approval,
          case_kill_switch_mid_saga, case_agent_after_takeover, case_budget_counted_per_action]
WORKER = [case_worker_two_threads, case_worker_handler_raises, case_api_without_worker]


def main() -> None:
    names = [a for a in sys.argv[1:] if a != "worker"]
    pool = WORKER if WORKER_MODE else INLINE
    for fn in pool:
        if names and fn.__name__.removeprefix("case_") not in names:
            continue
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            record(fn.__name__, "-", False, {"harness_error": f"{type(exc).__name__}: {exc}"})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prev = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    prev.update({r["case"]: r for r in RESULTS})
    OUT.write_text(json.dumps(prev, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
