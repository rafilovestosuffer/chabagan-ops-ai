"""Execution, Saga, Verification & Closure Service — Stage 3 of 3 (backend/app/application/execution_service.py)

Ordered Pipeline: incident_service (Collect -> Observe -> Attribute -> Plan)
                  -> approval_service (Confirm/Correct -> Approve/Edit -> Config)
                  -> execution_service (Execute -> Outbox/Saga -> Verify -> Close)

Full Flow:
  STEP 1: Idempotent command execution (R5): validate fields, idempotency key, role, safety chain, dispatch to outbox
  STEP 2: Outbox job handlers (R11, R17): apply_queued_action, Git remediation saga, notifications, approval timeout
  STEP 3: Verify recovery (R6, R12): measure cause removed & symptom resolved separately; escalate on failure (no loop)
  STEP 4: Human closure (R6): record error budget consumed and transition VERIFYING -> RESOLVED
"""

from __future__ import annotations

import hashlib
import uuid

from app import config as config_mod
from app.adapters import git_pr, store
from app.application import incident_service
from app.domain import gitops, safety, saga, simulator, slo

# --------------------------------------------------------------------
# COMMAND EXECUTION (R5 — idempotent dispatch)
# --------------------------------------------------------------------

def execute(incident_id: str, action_id: str, idempotency_key: str, actor: str, role: str) -> tuple[int, dict]:
    """Validate fields, idempotency, authorisation, safety chain and state, then dispatch the action via the outbox."""
    cfg = config_mod.effective()
    if not idempotency_key or not action_id:
        raise incident_service.ApiError(
            422,
            "MISSING_FIELD",
            "action_id and idempotency_key are required",
            "fields: action_id, idempotency_key",
        )
    request_hash = hashlib.sha256(f"{incident_id}|{action_id}".encode()).hexdigest()[:16]
    with store.transaction() as conn:
        inc = incident_service._load(conn, incident_id)
        action = next((a for a in (inc.get("plan") or {}).get("actions", []) if a["id"] == action_id), None)
        if not action:
            raise incident_service.ApiError(
                404,
                "UNKNOWN_ACTION",
                f"action {action_id} not found on {incident_id}",
                "no identifier was substituted",
            )
        prior = store.get_key(conn, idempotency_key)
        if prior:
            if prior["request_hash"] != request_hash:
                raise incident_service.ApiError(
                    422,
                    "KEY_REUSED",
                    "this idempotency key was used for a different action",
                    f'key bound to {prior["action_id"]} on {prior["incident_id"]}',
                )
            store.add_event(
                conn,
                inc["id"],
                "action_replayed",
                actor,
                role,
                f"duplicate submission of {action_id} with key {idempotency_key} suppressed; the side effect was not applied again",
                {"original": prior["outcome"]},
                inc["scenario_now"],
            )
            return 200, {"replayed": True, "original_outcome": prior["outcome"], "incident": None}
        if role not in cfg["roles"] or "execute" not in cfg["roles"][role]:
            incident_service._authorise(cfg, role, "execute")
        if role == "auto-agent" and inc.get("taken_over_by"):
            owner = inc["taken_over_by"].get("actor")
            store.add_event(
                conn,
                inc["id"],
                "action_refused",
                actor,
                role,
                f"{action_id} refused: {owner} took the incident over; the agent may not act on it",
                {},
                inc["scenario_now"],
            )
            raise incident_service.ApiError(
                409,
                "TAKEN_OVER",
                f"{owner} took this incident over; the agent may not execute {action_id}",
                "a human role must execute it",
            )
        verdict = safety.run_chain(action, inc["attribution"].get("finding") or {}, incident_service._env(inc, cfg), inc["approvals"])
        if verdict["verdict"] != "allowed":
            store.add_event(
                conn,
                inc["id"],
                "action_refused",
                actor,
                role,
                f'{action_id} refused: ' + (verdict.get("reason") or " | ".join(verdict.get("reasons", []))),
                {"decisions": verdict["decisions"]},
                inc["scenario_now"],
            )
            if verdict["verdict"] == "refused":
                raise incident_service.ApiError(409, "GUARD_REFUSED", f'guard {verdict["refused_by"]} refused {action_id}', verdict["reason"])
            human = next((d for d in verdict["decisions"] if d["guard"] == "human_recency" and d["decision"] == "REQUIRE_APPROVAL"), None)
            if human:
                raise incident_service.ApiError(
                    409,
                    "RECENT_HUMAN_CHANGE",
                    human["reason"],
                    f'incident stays {inc["status"]}; ask an sre or platform role to review and approve {action_id}',
                )
            raise incident_service.ApiError(
                409,
                "APPROVAL_MISSING",
                f"{action_id} requires approval that has not been granted",
                f'approver role: sre or platform; incident stays {inc["status"]}; reasons: ' + " | ".join(verdict.get("reasons", [])),
            )
        if inc["status"] not in ("AWAITING_APPROVAL", "PLANNING"):
            raise incident_service.ApiError(409, "WRONG_STATUS", f"cannot execute from {inc['status']}", f"current status: {inc['status']}")
        if action["action"] == "escalate":
            incident_service._transition(
                conn,
                inc,
                "ESCALATED",
                actor,
                role,
                f"{action_id}: handed to the human on call by {actor}; no change was applied",
            )
            outcome = {"escalated": True, "action_id": action_id}
            store.put_key(conn, idempotency_key, request_hash, inc["id"], action_id, outcome)
            store.save_incident(conn, inc)
            return 200, {"replayed": False, "outcome": outcome, "incident": None}
        incident_service._transition(conn, inc, "EXECUTING", actor, role, f"{action_id} approved and queued")
        outcome = incident_service._dispatch(conn, inc, action, actor, role)
        store.put_key(conn, idempotency_key, request_hash, inc["id"], action_id, outcome)
        store.save_incident(conn, inc)
    incident_service.run_inline_jobs()
    return 200, {"replayed": False, "outcome": outcome, "incident": incident_service.view(incident_id)}


# --------------------------------------------------------------------
# OUTBOX JOB HANDLERS & GIT REMEDIATION SAGA (R11, R17)
# --------------------------------------------------------------------

def _call_execute_effect(conn, inc: dict, action: dict, actor: str, role: str | None) -> dict:
    """Dispatch through the service facade so monkeypatches on service._execute_effect remain effective."""
    from app.application import service

    return service._execute_effect(conn, inc, action, actor, role)


def apply_queued_action(conn, job: dict) -> dict:
    """Apply a dispatched action once; escalate instead if taken over or halted by the kill switch."""
    inc = incident_service._load(conn, job["incident_id"])
    payload = job["payload"]
    if inc["status"] != "EXECUTING":
        return {"skipped": f'incident is {inc["status"]}, not EXECUTING'}
    action = next(a for a in inc["plan"]["actions"] if a["id"] == payload["action_id"])
    if payload["actor"] == "auto-agent" and inc.get("taken_over_by"):
        incident_service._transition(
            conn,
            inc,
            "ESCALATED",
            inc["taken_over_by"]["actor"],
            inc["taken_over_by"]["role"],
            f'{action["id"]} was queued by the agent before a human took over; not applied',
        )
        store.save_incident(conn, inc)
        return {"skipped": "taken over"}
    if payload["actor"] == "auto-agent" and config_mod.autonomy_level(config_mod.effective()) == "L0":
        incident_service._transition(
            conn,
            inc,
            "ESCALATED",
            "kill_switch",
            None,
            f'{action["id"]} was queued by the agent but the kill switch is on; not applied',
        )
        store.save_incident(conn, inc)
        return {"skipped": "kill switch"}
    if action["channel"] == "git_pr":
        try:
            outcome = _run_git_saga(conn, inc, action, job)
        except (KeyError, TypeError, ValueError, AttributeError, OSError, RuntimeError) as exc:
            reason = f"Git remediation could not be prepared ({type(exc).__name__}: {str(exc)[:200]}); nothing was applied"
            store.add_event(conn, inc["id"], "action_failed", incident_service.SYSTEM, None, f'{action["id"]}: {reason}', {"action_id": action["id"]}, inc["scenario_now"])
            incident_service._transition(conn, inc, "ESCALATED", incident_service.SYSTEM, None, f"{reason}; a human owns the outcome")
            outcome = {"failed": True, "reason": reason}
    else:
        outcome = _call_execute_effect(conn, inc, action, payload["actor"], payload["role"])
    store.save_incident(conn, inc)
    return outcome


def _run_git_saga(conn, inc: dict, action: dict, job: dict) -> dict:
    """Run the compensable Git remediation saga: revert PR -> approval & CI -> merge -> sync confirmed (R11)."""
    cfg = config_mod.effective()
    finding = inc["attribution"].get("finding") or {}
    inc.setdefault("gitops_repo", str(git_pr.DATA_DIR / f'{inc["id"]}-{uuid.uuid4().hex[:8]}'))
    port = git_pr.LocalGitRemediation(inc["gitops_repo"])
    port.seed(finding, gitops.list_git_records(inc["bundle"]["config_revisions"], finding))
    ctx = {
        "action": action,
        "finding": finding,
        "env": incident_service._env(inc, cfg),
        "approvals": inc["approvals"],
        "revert": inc["gitops"]["revert"],
        "gitops": inc["gitops"],
        "done": inc.setdefault("saga_done", {}).setdefault(action["id"], {}),
        "verify": lambda _ctx: {"deferred": True, "reason": "the Verify stage checks cause and symptom with the hold period"},
    }
    record = saga.run_remediation(port, ctx)
    inc["saga"] = dict(record)
    for step in record["steps"]:
        store.add_event(
            conn,
            inc["id"],
            "saga_step",
            job["payload"]["actor"],
            job["payload"]["role"],
            f'{step["step"]}: {step["status"]} ({step["reason"]})',
            step,
            inc["scenario_now"],
        )
    for comp in record.get("compensations", []):
        store.add_event(
            conn,
            inc["id"],
            "saga_compensated",
            incident_service.SYSTEM,
            None,
            f'compensated {comp["step"]}: {comp["reason"]}',
            comp,
            inc["scenario_now"],
        )
    if record["status"] == "paused":
        reason = record["steps"][-1]["reason"]
        incident_service._transition(conn, inc, "ESCALATED", incident_service.SYSTEM, None, f"Git revert merged; saga paused at sync: {reason}")
        return {"paused": True, "reason": reason}
    if record["status"] != "completed":
        incident_service._transition(
            conn,
            inc,
            "ESCALATED",
            incident_service.SYSTEM,
            None,
            f'Git remediation saga {record["status"]}; compensations ran in reverse',
        )
        return {"saga": record["status"]}
    return _call_execute_effect(
        conn,
        inc,
        action | {"args": {"set": record_set(inc)}},
        job["payload"]["actor"],
        job["payload"]["role"],
    )


def record_set(inc: dict) -> dict:
    """Return the field values the merged revert restored."""
    return dict(inc["gitops"]["revert"].get("set") or {})


def send_notification(conn, job: dict) -> dict:
    """Simulated notification adapter: record an on-call page in the audit stream."""
    note = f'on-call paged for {job["incident_id"]} (simulated notification adapter): {job["payload"]["reason"][:200]}'
    store.add_event(conn, job["incident_id"], "notification_sent", "notifier", None, note, {"channel": "simulated"}, None)
    return {"sent": True}


def expire_approval(conn, job: dict) -> dict:
    """Escalate an approval request that waited too long; never auto-approve (R15)."""
    inc = incident_service._load(conn, job["incident_id"])
    primary = ((inc.get("plan") or {}).get("actions") or [{}])[0]
    approved = any(a.get("action_id") == primary.get("id") and a.get("decision") == "approve" for a in inc["approvals"])
    if inc["status"] != "AWAITING_APPROVAL" or approved:
        return {"skipped": "already decided"}
    incident_service._transition(
        conn,
        inc,
        "ESCALATED",
        incident_service.SYSTEM,
        None,
        f'no human approved {primary.get("id")} within {job["payload"]["minutes"]} min; escalated, never auto-approved',
    )
    store.save_incident(conn, inc)
    return {"escalated": True}


def _execute_effect(conn, inc: dict, action: dict, actor: str, role: str | None) -> dict:
    """Simulated cluster adapter: apply target field values, record before/after, and move to VERIFYING."""
    f = inc["attribution"].get("finding") or {}
    live = inc.setdefault("live_config", {x["field"]: x["current_value"] for x in f.get("fields", [])})
    before = dict(live)
    for field, value in (action["args"].get("set") or {}).items():
        live[field] = value
    if action["action"] == "quarantine" and f.get("pod"):
        live[f'endpoints.{f["pod"]}'] = "removed"
    outcome = {
        "action_id": action["id"],
        "action": action["action"],
        "target": action["target"],
        "channel": action["channel"],
        "before": before,
        "after": dict(live),
        "actor": actor,
        "evidence": [e["id"] for e in inc["attribution"]["evidence"]],
        "simulated": True,
    }
    inc["executions"].append(outcome)
    store.add_event(
        conn,
        inc["id"],
        "action_executed",
        actor,
        role,
        f'{action["id"]} {action["action"]} {action["target"]} via {action["channel"]} (simulated cluster): {before} -> {dict(live)}',
        outcome,
        inc["scenario_now"],
    )
    incident_service._transition(conn, inc, "VERIFYING", actor, role, "waiting to observe the indicator recover")
    return outcome


# --------------------------------------------------------------------
# VERIFICATION & CLOSURE (R6, R12)
# --------------------------------------------------------------------

def verify(incident_id: str, actor: str, role: str) -> dict:
    """Verify cause removed and symptom resolved separately; escalate on failure without looping."""
    cfg = config_mod.effective()
    with store.transaction() as conn:
        inc = incident_service._load(conn, incident_id)
        incident_service._authorise(cfg, role, "verify")
        if inc["status"] != "VERIFYING":
            raise incident_service.ApiError(
                409,
                "WRONG_STATUS",
                f"verification runs in VERIFYING; incident is {inc['status']}",
                f"current status: {inc['status']}",
            )
        f = inc["attribution"].get("finding") or {}
        bad = {x["field"]: x["current_value"] for x in f.get("fields", [])}
        good = {x["field"]: x["previous_value"] for x in f.get("fields", [])}
        if f.get("prior_value_invalid"):
            good = {k: cfg["simulator"]["healthy_reference_value"] for k in good}
        obs = incident_service.observe(inc, cfg)
        live = inc.get("live_config", {})
        observed = obs["indicator"]["error_ratio"] or 0
        if f.get("kind") == "routing_subset":
            stable = [g for g in inc["groups"] if not g["is_canary"]]
            total, errors = sum(g["count"] for g in stable), sum(g["count"] for g in stable if g["error"])
            cause_removed = str(live.get("canary_weight_percent")) == "0"
            ratio = errors / total if cause_removed and total else observed
            note = (
                f"canary weight 0: all traffic on the stable subset, which failed {errors} of {total} requests in the same window"
                if cause_removed
                else "the canary subset still receives traffic"
            )
        elif f.get("kind") == "cause_removed_symptom_persists":
            cause_removed = True
            shed = "local_rate_limit.shed_fraction" in live
            ratio = cfg["simulator"]["baseline_error_ratio"] if shed else observed
            note = "load shedding applied; post window simulated at the baseline" if shed else "no load shedding applied yet"
        elif f.get("kind") == "workload_health":
            cause_removed = live.get(f'endpoints.{f.get("pod")}') == "removed"
            ratio = cfg["simulator"]["baseline_error_ratio"] if cause_removed else observed
            note = (
                f'{f.get("pod")} removed from endpoints; the remaining Ready replicas serve its traffic at the baseline error ratio'
                if cause_removed
                else f'{f.get("pod")} still receives traffic'
            )
        else:
            ratio, note = simulator.error_ratio(live, bad, good, observed, cfg["simulator"]["baseline_error_ratio"])
            cause_removed = all(live.get(k) == v for k, v in good.items()) if good else False
        post = simulator.post_window(ratio, obs["indicator"]["total"])
        objective = obs["objective"]
        burn = slo.burn_factor(post["error_ratio"], objective)
        symptom_resolved = burn < 1.0
        result = {
            "cause_removed": cause_removed,
            "symptom_resolved": symptom_resolved,
            "post_window": post,
            "post_burn": round(burn, 3),
            "hold_seconds": cfg["simulator"]["hold_seconds"],
            "simulator_note": note,
            "simulated": True,
            "by": actor,
        }
        if cause_removed and symptom_resolved:
            inc["verification"] = result
            store.add_event(
                conn,
                inc["id"],
                "recovery_verified",
                actor,
                role,
                f'cause removed and symptom resolved: post-action error ratio {post["error_ratio"]:.3%}, burn {burn:.2f}x over a {cfg["simulator"]["hold_seconds"]} s hold (simulated)',
                result,
                inc["scenario_now"],
            )
        else:
            inc["verification_failures"] += 1
            reason = f'cause removed: {cause_removed}; symptom resolved: {symptom_resolved} (post burn {burn:.1f}x; {note})'
            store.add_event(conn, inc["id"], "verification_failed", actor, role, reason, result, inc["scenario_now"])
            incident_service._transition(conn, inc, "PLANNING", actor, role, f"recovery not observed: {reason}")
            incident_service._transition(
                conn,
                inc,
                "ESCALATED",
                incident_service.SYSTEM,
                None,
                "no further automatic rung after a failed remediation; escalating with the evidence bundle instead of retrying",
                {"evidence_bundle": [e["id"] for e in inc["attribution"]["evidence"]], "executions": inc["executions"], "verification": result},
            )
            store.add_event(conn, inc["id"], "incident_escalated", incident_service.SYSTEM, None, "failed remediation escalated (no loop)", {}, inc["scenario_now"])
        store.save_incident(conn, inc)
    incident_service.run_inline_jobs()
    return incident_service.view(incident_id)


def close(incident_id: str, actor: str, role: str, note: str) -> dict:
    """Close a verified incident with recorded error budget consumption (R6)."""
    cfg = config_mod.effective()
    with store.transaction() as conn:
        inc = incident_service._load(conn, incident_id)
        incident_service._authorise(cfg, role, "close")
        if not inc.get("verification"):
            store.add_event(conn, inc["id"], "closure_refused", actor, role, "closure refused: no recorded verification", {}, inc["scenario_now"])
            raise incident_service.ApiError(409, "VERIFICATION_MISSING", "a verified recovery must be recorded before closure", f'incident is {inc["status"]}')
        obs = incident_service.observe(inc, cfg)
        consumed = obs["budget"]["consumed_fraction"]
        inc["closure"] = {
            "by": actor,
            "role": role,
            "note": note,
            "budget_consumed_fraction": consumed,
            "objective": obs["objective"],
            "budget_consumed_failures": obs["budget"]["consumed_failures"],
            "recovery": inc["verification"],
        }
        incident_service._transition(
            conn,
            inc,
            "RESOLVED",
            actor,
            role,
            f'closed by {actor}: {note}; error budget consumed {consumed:.2%} ({obs["budget"]["consumed_failures"]:,} of {obs["budget"]["allowed_failures"]:,} allowed failures)',
            inc["closure"],
        )
        store.save_incident(conn, inc)
    incident_service.run_inline_jobs()
    return incident_service.view(incident_id)
