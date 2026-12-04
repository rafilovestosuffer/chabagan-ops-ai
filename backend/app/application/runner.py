"""Outbox Job Runner (backend/app/application/runner.py)

Runs the jobs the application stored in the outbox with each state change (Transactional Outbox, R17).
Full Flow:
  STEP 1: Claim the oldest due job under a lease (store.claim_job; exclusive across processes)
  STEP 2: In one transaction: check the lease is still ours (fencing), run the handler, mark the job done
  STEP 3: A worker that died mid-job loses its lease; the next claim re-runs the job, and the fencing check plus
          the handler's own state check keep the effect at exactly once
"""

from __future__ import annotations

from app.adapters import store
from app.application import service

LEASE_SECONDS = 30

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


def run_due(worker: str, limit: int = 50) -> int:
    """Run every job that is due now, one at a time. Returns how many ran."""
    ran = 0
    while ran < limit:
        job = store.claim_job(worker, LEASE_SECONDS)
        if job is None:
            break
        run_job(job, worker)
        ran += 1
    return ran
