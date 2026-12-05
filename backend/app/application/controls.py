"""Human Controls (backend/app/application/controls.py) — the human checkpoints of R15 beyond approve/confirm/close.

Full Flow:
  STEP 1: Take over a running agent: the agent stops acting on this incident from its next step
  STEP 2: Override the severity, or send the incident back to review, with a recorded rationale
  STEP 3: Reopen a resolved incident; the earlier closure stays in its history
  STEP 4: Post-incident review (R14) and evidence re-run (R9), both read from the stored record and events
Every command checks the role, writes an event with person, role, time and rationale, and moves the lifecycle
only through its transition table.
"""

from __future__ import annotations

import hashlib
import json

from app import config as config_mod
from app.adapters import store
from app.application import service
from app.application.service import ApiError
from app.domain import review

SEVERITIES = ("SEV-1", "SEV-2", "SEV-3", "SEV-4")


def _require_rationale(rationale: str) -> None:
    if not rationale:
        raise ApiError(422, "RATIONALE_REQUIRED", "a rationale is required for every human decision", "field: rationale")


def take_over(incident_id: str, actor: str, role: str, rationale: str) -> dict:
    """STEP 1: from now on only humans act on this incident; queued automatic actions are not applied."""
    cfg = config_mod.effective()
    _require_rationale(rationale)
    with store.transaction() as conn:
        inc = service._load(conn, incident_id)
        service._authorise(cfg, role, "resume")
        inc["taken_over_by"] = {"actor": actor, "role": role, "rationale": rationale, "at": store.now_utc()}
        store.add_event(conn, inc["id"], "agent_taken_over", actor, role,
                        f"{actor} took over from the agent: {rationale}", {}, inc["scenario_now"])
        store.save_incident(conn, inc)
    return service.view(incident_id)


def override_severity(incident_id: str, severity: str, actor: str, role: str, rationale: str) -> dict:
    """STEP 2a: a human sets the severity; the computed one stays visible next to it."""
    cfg = config_mod.effective()
    _require_rationale(rationale)
    if severity not in SEVERITIES:
        raise ApiError(422, "INVALID_SEVERITY", f"severity must be one of {SEVERITIES}", "field: severity")
    with store.transaction() as conn:
        inc = service._load(conn, incident_id)
        service._authorise(cfg, role, "change_config")
        computed = inc.get("severity")
        inc["severity_override"] = {"severity": severity, "computed": computed, "by": actor, "rationale": rationale}
        inc["severity"] = severity
        store.add_event(conn, inc["id"], "severity_overridden", actor, role,
                        f"{computed} -> {severity} set by {actor}: {rationale}", {"severity": severity, "computed": computed}, inc["scenario_now"])
        store.save_incident(conn, inc)
    return service.view(incident_id)


def send_back_to_review(incident_id: str, actor: str, role: str, rationale: str) -> dict:
    """STEP 2b: the plan becomes a draft and nothing runs until a human confirms the cause again."""
    cfg = config_mod.effective()
    _require_rationale(rationale)
    with store.transaction() as conn:
        inc = service._load(conn, incident_id)
        service._authorise(cfg, role, "correct_attribution")
        if inc["status"] not in ("ATTRIBUTED", "AWAITING_APPROVAL"):
            raise ApiError(409, "WRONG_STATUS", f"only an attributed or held incident goes back to review; it is {inc['status']}",
                           f"current status: {inc['status']}")
        service._transition(conn, inc, "NEEDS_REVIEW", actor, role, f"sent back to review: {rationale}")
        if inc.get("plan"):
            inc["plan"]["draft"] = True
        store.add_event(conn, inc["id"], "sent_back_to_review", actor, role, rationale, {}, inc["scenario_now"])
        store.save_incident(conn, inc)
    return service.view(incident_id)


def reopen(incident_id: str, actor: str, role: str, rationale: str) -> dict:
    """STEP 3: a resolved incident comes back for review. The closure and verification move to `earlier_closures`."""
    cfg = config_mod.effective()
    _require_rationale(rationale)
    with store.transaction() as conn:
        inc = service._load(conn, incident_id)
        service._authorise(cfg, role, "reopen")
        if inc["status"] != "RESOLVED":
            raise ApiError(409, "WRONG_STATUS", f"only a resolved incident can be reopened; it is {inc['status']}", f"current status: {inc['status']}")
        # The approvals belong to the closed round. They are kept in the record but no longer count: after a reopen
        # every action needs a fresh human approval, so an old approval can never run a second rollback.
        inc.setdefault("earlier_closures", []).append({"closure": inc["closure"], "verification": inc["verification"],
                                                       "approvals": inc.get("approvals", [])})
        inc["closure"], inc["verification"], inc["approvals"], inc["chain"] = None, None, [], {}
        service._transition(conn, inc, "ATTRIBUTING", actor, role, f"reopened by {actor}: {rationale}")
        service._transition(conn, inc, "NEEDS_REVIEW", actor, role, "a human reviews the cause again; the earlier closure is kept")
        store.save_incident(conn, inc)
    return service.view(incident_id)


def post_incident_review(incident_id: str) -> dict:
    """STEP 4a (R14): generated from the record and the event stream, so it always matches the audit."""
    inc = store.read_incident(incident_id)
    if not inc:
        raise ApiError(404, "UNKNOWN_INCIDENT", f"incident {incident_id} not found", "no identifier was substituted")
    return review.build_review(inc, store.history(incident_id))


def rerun_evidence(incident_id: str, evidence_id: str) -> dict:
    """STEP 4b (R9): run the evidence query again against the stored telemetry and check the digest still matches."""
    inc = store.read_incident(incident_id)
    if not inc:
        raise ApiError(404, "UNKNOWN_INCIDENT", f"incident {incident_id} not found", "no identifier was substituted")
    item = next((e for e in inc["attribution"].get("evidence", []) if e.get("id") == evidence_id), None)
    if item is None and evidence_id in json.dumps(inc.get("attribution") or {}, default=str):
        item = {"id": evidence_id, "cited_in": "attribution"}  # cited outside the evidence list (candidates, finding)
    if item is None and evidence_id in json.dumps(inc.get("ai") or {}, default=str):
        item = {"id": evidence_id, "cited_in": "ai reading"}  # cited only by the reasoning adapter's reading
    if item is None:
        raise ApiError(404, "UNKNOWN_EVIDENCE", f"evidence {evidence_id} is not on {incident_id}", "no identifier was substituted")
    record = _find_record(inc["bundle"], evidence_id)
    digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:12] if record else None
    return {"evidence": item, "record": record, "found": record is not None, "recomputed_digest": digest,
            "query": item.get("query"), "backend": item.get("backend", "fixture"),
            "note": "re-read from the stored telemetry of this incident" if record
            else "the incident cites this record but its source data is missing from the store: a gap"}


def _find_record(bundle: dict, evidence_id: str) -> dict | None:
    """Find the cited record in the known telemetry lists first, then in any other list of records in the bundle
    (Part II change records live under other keys; a change ID is CHG-<sha or event>)."""
    bare = evidence_id.removeprefix("CHG-").removeprefix("flag-")
    known = ("metric_series", "log_lines", "trace_spans", "config_revisions")
    keys = list(known) + [k for k in bundle if k not in known]
    for key in keys:
        records = bundle.get(key)
        if not isinstance(records, list):
            continue
        for record in records:
            if isinstance(record, dict) and _matches(record, evidence_id, bare):
                return record
    return None


def _matches(record: dict, evidence_id: str, bare: str) -> bool:
    """A record matches by its ID, span ID, or (for changes) its commit SHA or change event."""
    if evidence_id in (record.get("id"), record.get("span_id")):
        return True
    if not evidence_id.startswith("CHG-"):
        return False
    return any(str(record.get(f) or "").startswith(bare) for f in ("commit_sha", "change_event", "sha", "event_id") if record.get(f))
