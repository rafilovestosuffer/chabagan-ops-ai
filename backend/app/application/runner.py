"""Outbox Job Runner (backend/app/application/runner.py)

Runs the jobs the application stored in the outbox with each state change (Transactional Outbox, R17).
Full Flow:
  STEP 1: Claim the oldest due job under a lease (store.claim_job; exclusive across processes)
  STEP 2: In one transaction: check the lease is still ours (fencing), run the handler, mark the job done
  STEP 3: A worker that died mid-job loses its lease; the next claim re-runs the job, and the fencing check plus
          the handler's own state check keep the effect at exactly once
  STEP 4: A handler that raises is recorded (job_failed event with the error) and retried after the lease ends;
          after MAX_ATTEMPTS the job is parked and an incident still EXECUTING escalates to a human
"""

from __future__ import annotations

from app.adapters import store
from app.application import service

LEASE_SECONDS = 30
MAX_ATTEMPTS = 3

HANDLERS = {
    "apply_action": service.apply_queued_action,
    "notify": service.send_notification,
    "approval_timeout": service.expire_approval,
}


def run_job(job: dict, worker: str) -> dict:
    """STEP 2: the effect and the job's completion commit together, or neither does."""
    with store.transaction() as conn:
        if not store.still_holds(conn, job["id"], worker):
            return {"skipped": "lease taken over by another worker"}
        result = HANDLERS[job["kind"]](conn, job)
        store.finish_job(conn, job["id"], worker, result)
    return result


def record_failure(job: dict, worker: str, error: Exception) -> None:
    """STEP 4: the handler's transaction rolled back. Record the error; park the job after MAX_ATTEMPTS."""
    reason = f"{type(error).__name__}: {str(error)[:300]}"
    with store.transaction() as conn:
        if not store.still_holds(conn, job["id"], worker):
            return
        store.add_event(conn, job["incident_id"], "job_failed", worker, None,
                        f'job {job["id"]} {job["kind"]} failed (attempt {job["attempts"]} of {MAX_ATTEMPTS}): {reason}',
                        {"job_id": job["id"], "attempts": job["attempts"], "error": reason})
        if job["attempts"] < MAX_ATTEMPTS:
            return  # the lease expires and the next claim retries it
        store.finish_job(conn, job["id"], worker, {"failed": True, "error": reason})
        inc = store.read_incident(job["incident_id"]) if job["kind"] == "apply_action" else None
        if inc and inc["status"] == "EXECUTING":
            inc = service._load(conn, job["incident_id"])
            service._transition(conn, inc, "ESCALATED", service.SYSTEM, None,
                                f'job {job["id"]} failed {MAX_ATTEMPTS} times ({reason}); parked, a human owns the outcome')
            store.save_incident(conn, inc)


def run_due(worker: str, limit: int = 50) -> int:
    """Run every job that is due now, one at a time. Returns how many ran. A failing job never stops the loop."""
    ran = 0
    while ran < limit:
        job = store.claim_job(worker, LEASE_SECONDS)
        if job is None:
            break
        try:
            run_job(job, worker)
        except Exception as error:  # noqa: BLE001  (recorded and retried, never swallowed; the worker keeps running)
            record_failure(job, worker, error)
        ran += 1
    return ran
