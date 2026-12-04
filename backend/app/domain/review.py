"""Post-incident Review (backend/app/domain/review.py) — R14 "generate a post-incident review".

Full Flow:
  STEP 1: Rebuild the timeline from the event stream (Event Sourcing: the review is a projection, never typed by hand)
  STEP 2: Measure time to attribute, to decide, to act and to recover from the event timestamps
  STEP 3: List every human decision and correction with person, role and rationale
  STEP 4: Turn the gaps, refusals and failed verifications into follow-up items
"""

from __future__ import annotations

from datetime import datetime

MILESTONES = {
    "detected": ("incident_detected",),
    "attributed": ("cause_attributed", "cause_declined"),
    "decided": ("approval_requested", "action_started", "incident_escalated"),
    "acted": ("action_executed",),
    "recovered": ("recovery_verified",),
    "closed": ("incident_resolved",),
}

def _first(events: list[dict], types: tuple[str, ...]) -> dict | None:
    return next((e for e in events if e["event_type"] in types), None)


def _minutes_between(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    seconds = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    return round(seconds / 60, 1)


def measure_milestones(events: list[dict]) -> dict:
    """STEP 2: wall-clock time of each milestone and the minutes from detection to it."""
    detected = _first(events, MILESTONES["detected"])
    start = detected["ts"] if detected else None
    out = {}
    for name, types in MILESTONES.items():
        event = _first(events, types)
        ts = event["ts"] if event else None
        out[name] = {"at": ts, "minutes_after_detection": _minutes_between(start, ts)}
    return out


def human_decisions(events: list[dict]) -> list[dict]:
    """STEP 3: only events written by a person (actors other than the platform, agent, guardrail and notifier)."""
    machine = {"platform", "agent", "auto-agent", "guardrail", "notifier", "observability", "kill_switch"}
    return [{"at": e["ts"], "who": e["actor"], "role": e.get("role"), "what": e["event_type"], "note": e.get("note")}
            for e in events if e["actor"] not in machine and e.get("role")]


def follow_ups(incident: dict, events: list[dict]) -> list[str]:
    """STEP 4: every follow-up comes from a recorded fact; nothing is invented."""
    items = [f"close the evidence gap: {g}" for g in (incident.get("attribution") or {}).get("gaps", [])]
    for e in events:
        if e["event_type"] == "action_refused":
            items.append(f"review the refused action: {e.get('note')}")
        if e["event_type"] == "verification_failed":
            items.append(f"the remediation did not restore the indicator: {e.get('note')}")
        if e["event_type"] == "injection_flagged":
            items.append("an instruction was found inside telemetry or a commit message: find who wrote it")
    finding = (incident.get("attribution") or {}).get("finding") or {}
    if finding.get("kind") == "latent_limit":
        items.append("raise the latent limit before the next traffic peak")
    return items


def build_review(incident: dict, events: list[dict]) -> dict:
    """STEP 1-4: the review document for one incident, from its stored record and its full event stream."""
    finding = (incident.get("attribution") or {}).get("finding") or {}
    return {
        "incident_id": incident["id"], "title": incident.get("title"), "status": incident["status"],
        "severity": incident.get("severity"), "severity_reason": incident.get("severity_reason"),
        "summary": finding.get("statement") or finding.get("reason") or "no cause was attributed",
        "cause": {"object": finding.get("object"), "change": finding.get("change_event"), "kind": finding.get("kind")},
        "milestones": measure_milestones(events),
        "timeline": [{"at": e["ts"], "event": e["event_type"], "who": e["actor"], "note": e.get("note")} for e in events],
        "human_decisions": human_decisions(events),
        "corrections": incident.get("corrections", []),
        "actions": incident.get("executions", []),
        "verification": incident.get("verification"),
        "budget_consumed_fraction": (incident.get("closure") or {}).get("budget_consumed_fraction"),
        "follow_ups": follow_ups(incident, events),
        "generated_from": f"{len(events)} events in the audit store",
    }
