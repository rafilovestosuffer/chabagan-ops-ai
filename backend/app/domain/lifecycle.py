"""Section 9 lifecycle as data (State pattern): every allowed transition with the event that triggers it.
Any transition not in the table is impossible; callers get the current status back in the error."""

from __future__ import annotations

TRANSITIONS = {
    ("DETECTED", "ATTRIBUTING"): "attribution_started",
    ("ATTRIBUTING", "ATTRIBUTED"): "cause_attributed",
    ("ATTRIBUTING", "NEEDS_REVIEW"): "cause_declined",
    ("NEEDS_REVIEW", "ATTRIBUTING"): "review_input",
    ("ATTRIBUTED", "PLANNING"): "plan_started",
    ("ATTRIBUTED", "NEEDS_REVIEW"): "attribution_corrected",
    ("PLANNING", "AWAITING_APPROVAL"): "approval_requested",
    ("PLANNING", "EXECUTING"): "action_started",
    ("PLANNING", "ESCALATED"): "incident_escalated",
    ("AWAITING_APPROVAL", "EXECUTING"): "execution_started",
    ("AWAITING_APPROVAL", "NEEDS_REVIEW"): "approval_rejected",
    ("AWAITING_APPROVAL", "ESCALATED"): "approval_timed_out",
    ("EXECUTING", "VERIFYING"): "verification_started",
    ("EXECUTING", "ESCALATED"): "incident_escalated",
    ("VERIFYING", "RESOLVED"): "incident_resolved",
    ("VERIFYING", "PLANNING"): "verification_failed",
    ("VERIFYING", "ESCALATED"): "incident_escalated",
    ("ESCALATED", "PLANNING"): "human_resumed",
    ("RESOLVED", "ATTRIBUTING"): "incident_reopened",
}

STATUSES = sorted({s for pair in TRANSITIONS for s in pair})


class InvalidTransition(Exception):
    def __init__(self, current: str, target: str):
        super().__init__(f"cannot move from {current} to {target}")
        self.current = current
        self.target = target


def check(current: str, target: str) -> str:
    """Return the event type of a valid transition, or raise InvalidTransition."""
    event = TRANSITIONS.get((current, target))
    if event is None:
        raise InvalidTransition(current, target)
    return event
