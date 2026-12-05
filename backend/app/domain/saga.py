"""Remediation Saga (backend/app/domain/saga.py): Command + Saga. Each step has an idempotency key, a precondition,
an execute and a compensate; on a failure the compensations of the completed steps run in reverse (R11).

Full Flow (run_saga):
  STEP 1: Replay steps whose idempotency key is already done (a resumed saga never repeats a side effect)
  STEP 2: Check the precondition: READY runs, WAIT pauses the saga (approval, sync window), FAIL fails it
  STEP 3: Execute; a failed result or an exception fails the step
  STEP 4: On failure, compensate every completed step in reverse order and record each result

Standard remediation (build_remediation_steps, R11 / Figure 10):
  safety chain -> open revert PR (field-level when needed) -> human approval + CI -> merge -> sync confirmed -> verify
The side effects come from a port (adapters/git_pr.py or a fake in tests); this module only orders and records them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.domain import safety

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

READY = "READY"
WAIT = "WAIT"
FAIL = "FAIL"


@dataclass(frozen=True)
class Step:
    """One command of a saga. execute returns {"ok": bool, "reason": str, ...}; compensate gets that output back."""

    name: str
    idempotency_key: str
    precondition: Callable[[dict], tuple[str, str]]
    execute: Callable[[dict], dict]
    compensate: Callable[[dict, dict], dict]


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def always_ready(ctx: dict) -> tuple[str, str]:
    """Return READY: the step has no precondition."""
    return READY, "no precondition"


def nothing_to_undo(reason: str) -> Callable[[dict, dict], dict]:
    """Return a compensation for a step that changed nothing, which still records why."""
    def compensate(ctx: dict, output: dict) -> dict:
        return {"ok": True, "reason": reason}
    return compensate


def build_entry(step: Step, status: str, reason: str, output: dict | None = None) -> dict:
    """Return one line of the saga record (what the UI and the audit trail show)."""
    return {"step": step.name, "idempotency_key": step.idempotency_key, "status": status, "reason": reason,
            "output": output or {}}


def execute_step(step: Step, ctx: dict) -> dict:
    """Run one step's execute; an exception becomes a failed result with its message (never swallowed)."""
    try:
        output = step.execute(ctx)
    except Exception as error:  # noqa: BLE001  (an adapter failure must fail the step and trigger compensation)
        return {"ok": False, "reason": f"{type(error).__name__}: {error}"}
    return output


def compensate_completed(completed: list[tuple[Step, dict]], ctx: dict) -> list[dict]:
    """Run the compensation of every completed step, newest first, and return what each did."""
    results: list[dict] = []
    for step, output in reversed(completed):
        try:
            undone = step.compensate(ctx, output)
        except Exception as error:  # noqa: BLE001  (record it and keep compensating the earlier steps)
            undone = {"ok": False, "reason": f"{type(error).__name__}: {error}"}
        results.append({"step": step.name, "ok": bool(undone.get("ok")), "reason": undone.get("reason", "")})
    return results


def finish_failed(record: dict, completed: list[tuple[Step, dict]], ctx: dict) -> dict:
    """Compensate in reverse, then mark the record compensated (or compensation_failed if any undo failed)."""
    record["compensations"] = compensate_completed(completed, ctx)
    # A compensated step is no longer done: a retry must run it again, never replay an undone merge as synced.
    for step, _ in completed:
        ctx.setdefault("done", {}).pop(step.idempotency_key, None)
    all_undone = True
    for item in record["compensations"]:
        if not item["ok"]:
            all_undone = False
    record["status"] = "compensated" if all_undone else "compensation_failed"
    return record


# --------------------------------------------------------------------
# SAGA RUNNER
# --------------------------------------------------------------------

def run_saga(steps: list[Step], ctx: dict) -> dict:
    """Run the steps in order and return the record. Completed keys are kept in ctx["done"] so a paused saga
    resumes where it stopped: status is completed | paused | compensated | compensation_failed."""
    done = ctx.setdefault("done", {})
    record: dict = {"status": "running", "steps": [], "compensations": []}
    completed: list[tuple[Step, dict]] = []
    for step in steps:
        # STEP 1: Replay a step that already ran
        if step.idempotency_key in done:
            completed.append((step, done[step.idempotency_key]))
            record["steps"].append(build_entry(step, "replayed", "already done; not repeated", done[step.idempotency_key]))
            continue
        # STEP 2: Precondition
        verdict, why = step.precondition(ctx)
        if verdict == WAIT:
            record["steps"].append(build_entry(step, "waiting", why))
            record["status"] = "paused"
            return record
        if verdict == FAIL:
            record["steps"].append(build_entry(step, "failed", why))
            return finish_failed(record, completed, ctx)
        # STEP 3: Execute
        output = execute_step(step, ctx)
        if not output.get("ok"):
            record["steps"].append(build_entry(step, "failed", output.get("reason", "failed"), output))
            # STEP 4: Compensate in reverse
            return finish_failed(record, completed, ctx)
        done[step.idempotency_key] = output
        completed.append((step, output))
        record["steps"].append(build_entry(step, "done", output.get("reason", "done"), output))
    record["status"] = "completed"
    return record


# --------------------------------------------------------------------
# STANDARD REMEDIATION STEPS
# --------------------------------------------------------------------

def run_safety_chain(ctx: dict) -> dict:
    """Run the Chain of Responsibility on the action; a refusal fails the saga before anything is written."""
    verdict = safety.run_chain(ctx["action"], ctx["finding"], ctx["env"], ctx.get("approvals", []))
    if verdict["verdict"] == "refused":
        return {"ok": False, "reason": f'refused by {verdict["refused_by"]}: {verdict["reason"]}', "chain": verdict}
    return {"ok": True, "reason": f'safety chain: {verdict["verdict"]}', "chain": verdict}


def check_revert_plan(ctx: dict) -> tuple[str, str]:
    """Return FAIL when the revert would undo a later change to the same field: a human must choose the value."""
    revert = ctx["revert"]
    if revert["mode"] == "conflict":
        return FAIL, revert["reason"]
    return READY, revert["reason"]


def check_approval(ctx: dict) -> tuple[str, str]:
    """Re-run the chain with the current approvals (a kill switch turned on while waiting still stops the saga):
    WAIT until a human approval bound to this exact action exists, FAIL on a refusal."""
    verdict = safety.run_chain(ctx["action"], ctx["finding"], ctx["env"], ctx.get("approvals", []))
    if verdict["verdict"] == "refused":
        return FAIL, f'refused by {verdict["refused_by"]}: {verdict["reason"]}'
    if verdict["verdict"] == "needs_approval":
        return WAIT, (f'waiting for a named human approval bound to action {ctx["action"]["hash"]}: '
                      + "; ".join(verdict["reasons"]))
    approver = verdict.get("approved_by")
    return READY, f"approved by {approver}" if approver else "the safety chain allowed the action without approval"


def check_sync_window(ctx: dict) -> tuple[str, str]:
    """Return WAIT while a sync window blocks the controller: the merged revert cannot sync before it ends."""
    window = (ctx.get("gitops") or {}).get("sync_window") or {}
    if window.get("blocks_sync") and not ctx.get("manual_sync_approved"):
        return WAIT, f'deny window ends {window.get("ends_clock")}; the merged revert syncs after that'
    return READY, "no sync window blocks the controller"


def run_verify(ctx: dict) -> dict:
    """Run the caller's verifier. Cause still present fails (compensate); cause removed with the symptom
    persisting is a held follow-up, not a failure: undoing the revert would bring the cause back (scenario M)."""
    result = ctx["verify"](ctx)
    if result.get("deferred"):
        # The application verifies in its own Verify stage, with the hold period and both lights (R6, R12).
        return {"ok": True, "outcome": "handed_to_verify", **result}
    if not result.get("cause_removed"):
        return {"ok": False, "reason": f'cause still present after sync: {result.get("reason", "")}', **result}
    if not result.get("symptom_resolved"):
        return {"ok": True, "outcome": "held_follow_up", **result}
    return {"ok": True, "outcome": "resolved", **result}


def read_output(ctx: dict, step: str) -> dict:
    """Return what an earlier step of this action returned (stored under its idempotency key)."""
    return ctx["done"][f'{ctx["action"]["hash"]}:{step}']


def open_pr(ctx: dict) -> dict:
    """Open the revert PR through the port (field-level patch when the revert plan says so)."""
    return ctx["port"].open_pr(ctx["revert"], ctx["action"])


def close_pr(ctx: dict, output: dict) -> dict:
    """Compensate open_pr: close the PR and delete its branch."""
    return ctx["port"].close_pr(output["pr"])


def run_ci(ctx: dict) -> dict:
    """Run the CI check on the PR branch."""
    return ctx["port"].run_ci(read_output(ctx, "pr")["pr"], ctx["revert"])


def merge_pr(ctx: dict) -> dict:
    """Merge the approved PR."""
    return ctx["port"].merge(read_output(ctx, "pr")["pr"])


def revert_merge(ctx: dict, output: dict) -> dict:
    """Compensate merge_pr: a new commit that undoes the merge (pushed history is never rewritten)."""
    return ctx["port"].revert_merge(output["revision"])


def confirm_sync(ctx: dict) -> dict:
    """Wait for the controller to apply the merged revision."""
    return ctx["port"].confirm_sync(read_output(ctx, "merge")["revision"])


def build_remediation_steps(key: str) -> list[Step]:
    """Return the six standard remediation steps for one action; `key` (the action hash) makes them idempotent."""
    return [
        Step("safety_chain", f"{key}:chain", always_ready, run_safety_chain,
             nothing_to_undo("the safety chain only reads; nothing to undo")),
        Step("open_revert_pr", f"{key}:pr", check_revert_plan, open_pr, close_pr),
        Step("approval_and_ci", f"{key}:ci", check_approval, run_ci,
             nothing_to_undo("approval marked spent: it cannot authorise a second run")),
        Step("merge", f"{key}:merge", always_ready, merge_pr, revert_merge),
        Step("sync_confirmed", f"{key}:sync", check_sync_window, confirm_sync,
             nothing_to_undo("the controller syncs the compensating commit of the merge step")),
        Step("verify", f"{key}:verify", always_ready, run_verify,
             nothing_to_undo("verification only reads; nothing to undo")),
    ]


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def run_remediation(port, ctx: dict) -> dict:
    """Run (or resume) the standard Git remediation saga for ctx["action"] and return its record.

    ctx needs: action, finding, env, approvals, revert (gitops.plan_git_revert), gitops (gitops.assess),
    verify (callable ctx -> {cause_removed, symptom_resolved, reason}); ctx["done"] carries progress between calls."""
    ctx["port"] = port
    steps = build_remediation_steps(ctx["action"]["hash"])
    record = run_saga(steps, ctx)
    record["action"] = ctx["action"]["id"]
    record["revert_mode"] = ctx["revert"]["mode"]
    return record
