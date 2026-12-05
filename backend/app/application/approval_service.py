"""Approval & Human-Decision Service — Stage 2 of 3 (backend/app/application/approval_service.py)

Ordered Pipeline: incident_service (Collect -> Observe -> Attribute -> Plan)
                  -> approval_service (Confirm/Correct -> Approve/Edit -> Config)
                  -> execution_service (Execute -> Outbox/Saga -> Verify -> Close)

Full Flow:
  STEP 1: Attribution decisions (confirm, correct, decline) with operator intent corrections (R14, R15)
  STEP 2: Plan edit validation and approval/rejection bound to the exact action hash (R4, R15)
  STEP 3: Runtime configuration changes (autonomy, kill switch, objective) and re-evaluation of waiting incidents
"""

from __future__ import annotations

import copy
import math

from app import config as config_mod
from app.adapters import store
from app.application import incident_service
from app.domain import attribution as attribution_mod
from app.domain import safety

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

INTENTS = ("mistake", "deliberate_mitigation", "ambiguous")


# --------------------------------------------------------------------
# ATTRIBUTION DECISIONS & CORRECTIONS
# --------------------------------------------------------------------

def decide_attribution(
    incident_id: str,
    decision: str,
    actor: str,
    role: str,
    rationale: str,
    correction: dict | None,
) -> dict:
    """Record a human attribution decision (confirm, correct, or decline) and advance planning when confirmed."""
    cfg = config_mod.effective()
    with store.transaction() as conn:
        inc = incident_service._load(conn, incident_id)
        if decision == "confirm":
            incident_service._authorise(cfg, role, "confirm_attribution")
            if not (rationale or "").strip():
                raise incident_service.ApiError(422, "RATIONALE_REQUIRED", "a rationale is required to confirm a cause", "field: rationale")
            inc["attribution_decision"] = {"state": "human_confirmed", "by": actor, "role": role, "rationale": rationale}
            store.add_event(conn, inc["id"], "attribution_confirmed", actor, role, f"cause confirmed: {rationale}", {}, inc["scenario_now"])
            finding = inc["attribution"].get("finding") or {}
            if inc["status"] == "NEEDS_REVIEW":
                accepted = "the correlated change" if finding.get("change_event") else f'the reading "{finding.get("kind") or "no cause"}"'
                incident_service._transition(conn, inc, "ATTRIBUTING", actor, role, f"reviewer input: {rationale}")
                incident_service._transition(
                    conn,
                    inc,
                    "ATTRIBUTED",
                    actor,
                    role,
                    f"{accepted} accepted by a human reviewer (machine verdict was {inc['attribution']['status']})",
                )
                incident_service._plan(conn, inc, cfg)
            elif inc["status"] == "ATTRIBUTED" and not inc.get("plan"):
                incident_service._plan(conn, inc, cfg)
        elif decision == "correct":
            incident_service._authorise(cfg, role, "correct_attribution")
            _apply_correction(conn, inc, cfg, correction or {}, actor, role, rationale)
        elif decision == "decline":
            incident_service._authorise(cfg, role, "correct_attribution")
            if inc["status"] == "ATTRIBUTED":
                incident_service._transition(conn, inc, "NEEDS_REVIEW", actor, role, f"operator declined the attribution: {rationale}")
            store.add_event(conn, inc["id"], "cause_declined", actor, role, f"declined by operator: {rationale}", {}, inc["scenario_now"])
        else:
            raise incident_service.ApiError(422, "INVALID_DECISION", "decision must be confirm, correct or decline", "field: decision")
        store.save_incident(conn, inc)
    incident_service.run_inline_jobs()
    return incident_service.view(incident_id)


def _apply_correction(conn, inc: dict, cfg: dict, correction: dict, actor: str, role: str, rationale: str) -> None:
    """Store an operator's intent correction and re-evaluate the safety chain with it (R14, R15)."""
    reading = correction.get("intent_reading")
    if reading not in INTENTS:
        raise incident_service.ApiError(
            422,
            "INVALID_CORRECTION",
            f"correction.intent_reading must be one of {INTENTS}",
            "field: correction.intent_reading",
        )
    model = ((inc.get("ai") or {}).get("llm") or {}).get("intent_reading") or "unknown"
    signature = incident_service._correction_signature(inc)
    inc["attribution_decision"] = {
        "state": "human_corrected",
        "by": actor,
        "role": role,
        "rationale": rationale,
        "intent_correction": reading,
        "model_reading": model,
    }
    inc["corrections"].append({
        "by": actor,
        "role": role,
        "rationale": rationale,
        "intent_reading": {"before": model, "after": reading},
        "signature": signature,
    })
    store.add_event(
        conn,
        inc["id"],
        "attribution_corrected",
        actor,
        role,
        f"intent reading corrected from {model} to {reading}: {rationale}",
        {"before": model, "after": reading, "signature": signature},
        inc["scenario_now"],
    )
    if inc.get("plan") and not inc["plan"].get("draft"):
        env = incident_service._env(inc, cfg)
        finding = inc["attribution"].get("finding") or {}
        inc["chain"] = {a["id"]: safety.run_chain(a, finding, env, inc["approvals"]) for a in inc["plan"]["actions"]}


# --------------------------------------------------------------------
# PLAN EDITS & APPROVALS
# --------------------------------------------------------------------

def _validate_edit(action: dict, edited_args: dict) -> None:
    """Ensure an edited plan only changes values of fields the action already sets and never restores the failing value."""
    original = set((action["args"].get("set") or {}).keys())
    edited = set((edited_args.get("set") or {}).keys())
    if not edited or not edited <= original:
        raise incident_service.ApiError(
            422,
            "INVALID_EDIT",
            "an edit may only change the values of fields this action already sets",
            "allowed fields: " + ", ".join(sorted(original)),
        )
    failing = action["args"].get("expect_current") or {}
    for field, value in edited_args["set"].items():
        problem = _find_edit_problem(action["args"]["set"][field], value, failing.get(field))
        if problem:
            raise incident_service.ApiError(422, "INVALID_EDIT", f"{field}: {problem}", f"field: edited_args.set.{field}")


def _find_edit_problem(planned, value, failing) -> str | None:
    """Return why an edited field value is invalid, or None when acceptable."""
    if value is None or isinstance(value, (dict, list, bool)) or not str(value).strip():
        return "a value is required"
    planned_number = attribution_mod._num(planned)
    if planned_number is not None:
        number = attribution_mod._num(value)
        if number is None or math.isnan(number) or math.isinf(number):
            return f"must be a number like the planned value {planned}"
        if number < 0 or (number == 0 and planned_number > 0):
            return f"must be greater than 0 (the planned value is {planned})"
    if failing is not None and str(value).strip() == str(failing).strip():
        return f"{value} is the value that is failing now"
    return None


def approve(
    incident_id: str,
    action_id: str,
    decision: str,
    actor: str,
    role: str,
    rationale: str,
    edited_args: dict | None,
) -> dict:
    """Record a named human approval or rejection (with optional value edit) bound to the action hash."""
    cfg = config_mod.effective()
    if not rationale:
        raise incident_service.ApiError(422, "RATIONALE_REQUIRED", "a rationale is required for every approval decision", "field: rationale")
    with store.transaction() as conn:
        inc = incident_service._load(conn, incident_id)
        action = next((a for a in (inc.get("plan") or {}).get("actions", []) if a["id"] == action_id), None)
        if not action:
            raise incident_service.ApiError(404, "UNKNOWN_ACTION", f"action {action_id} not found on {incident_id}", "no identifier was substituted")
        if decision not in ("approve", "reject"):
            raise incident_service.ApiError(422, "INVALID_DECISION", "decision must be approve or reject", "field: decision")
        incident_service._authorise(cfg, role, "approve" if decision == "approve" else "reject")
        if inc["status"] not in ("AWAITING_APPROVAL", "ESCALATED"):
            raise incident_service.ApiError(
                409,
                "WRONG_STATUS",
                f"incident is {inc['status']}; approvals are taken in AWAITING_APPROVAL or ESCALATED",
                f"current status: {inc['status']}",
            )
        if edited_args:
            _validate_edit(action, edited_args)
            before = copy.deepcopy(action["args"])
            action["args"] = {**action["args"], "set": edited_args["set"]}
            edited_args = action["args"]
            action["hash"] = safety.action_hash(action)
            inc["corrections"].append({"by": actor, "rationale": rationale, "plan_edit": {"action_id": action_id, "before": before, "after": edited_args}})
            store.add_event(
                conn,
                inc["id"],
                "plan_edited",
                actor,
                role,
                f"{action_id} arguments edited: {before} -> {edited_args}",
                {"before": before, "after": edited_args},
                inc["scenario_now"],
            )
        record = {"action_id": action_id, "action_hash": action["hash"], "decision": decision, "actor": actor, "role": role, "rationale": rationale}
        if decision == "approve":
            trial = safety.run_chain(action, inc["attribution"].get("finding") or {}, incident_service._env(inc, cfg), inc["approvals"] + [record])
            if trial["verdict"] == "refused":
                raise incident_service.ApiError(
                    409,
                    "GUARD_REFUSED",
                    f'guard {trial["refused_by"]} refuses {action_id}; an approval cannot override it',
                    trial["reason"],
                )
        inc["approvals"].append(record)
        if decision == "approve":
            if inc["status"] == "ESCALATED":
                incident_service._transition(conn, inc, "PLANNING", actor, role, f"human resumed ownership: {rationale}")
                incident_service._transition(conn, inc, "AWAITING_APPROVAL", incident_service.SYSTEM, None, f"{action_id} queued for the approved execution")
            store.add_event(conn, inc["id"], "approval_granted", actor, role, f"{action_id} {action['action']} {action['target']} approved: {rationale}", record, inc["scenario_now"])
            inc["chain"][action_id] = safety.run_chain(action, inc["attribution"].get("finding") or {}, incident_service._env(inc, cfg), inc["approvals"])
        else:
            store.add_event(conn, inc["id"], "approval_rejected", actor, role, f"{action_id} rejected: {rationale}", record, inc["scenario_now"])
            if inc["status"] == "AWAITING_APPROVAL":
                incident_service._transition(conn, inc, "NEEDS_REVIEW", actor, role, f"plan rejected: {rationale}")
        store.save_incident(conn, inc)
    incident_service.run_inline_jobs()
    return incident_service.view(incident_id)


# --------------------------------------------------------------------
# RUNTIME CONFIGURATION & RE-EVALUATION
# --------------------------------------------------------------------

def change_config(key: str, value, actor: str, role: str) -> dict:
    """Update a runtime setting, audit it, and re-evaluate waiting incidents or recompute indicators as needed."""
    cfg = config_mod.effective()
    incident_service._authorise(cfg, role, "kill_switch" if key == "kill_switch" else "change_config")
    allowed = set(config_mod.RUNTIME_KEYS) | {f'exclusion:{e["id"]}' for e in cfg["exclusions"]}
    if key not in allowed:
        raise incident_service.ApiError(422, "UNKNOWN_SETTING", f"{key} cannot be changed at runtime", "allowed: " + ", ".join(sorted(allowed)))
    value = _check_setting(key, value, cfg)
    with store.transaction() as conn:
        store.put_setting(conn, key, value)
        store.add_event(conn, "platform", "config_changed", actor, role, f"{key} set to {value}", {"key": key, "value": value})
        if key in ("kill_switch", "autonomy_level"):
            store.add_event(conn, "platform", "kill_switch_set" if key == "kill_switch" else "autonomy_changed", actor, role, f"{key} = {value}", {})
    if key in ("kill_switch", "autonomy_level"):
        _reevaluate_waiting(actor, role)
    if key == "objective":
        _record_objective_change(actor, role)
    incident_service.run_inline_jobs()
    return config_mod.effective()


def _check_setting(key: str, value, cfg: dict):
    """Validate and coerce a runtime setting value, or raise 422."""
    def refuse(code: str, message: str):
        raise incident_service.ApiError(422, code, message, "field: value")

    def number(low: float, high: float) -> float:
        if isinstance(value, bool) or attribution_mod._num(value) is None:
            refuse("INVALID_VALUE", f"{key} must be a number")
        parsed = float(value)
        if math.isnan(parsed) or parsed < low or parsed > high:
            refuse("INVALID_VALUE", f"{key} must be between {low} and {high}")
        return parsed

    def one_of(choices: list[str]) -> str:
        if value not in choices:
            refuse("INVALID_VALUE", f"{key} must be one of: " + ", ".join(choices))
        return value

    if key == "objective":
        if isinstance(value, bool) or attribution_mod._num(value) is None or not (0.5 < float(value) < 1):
            refuse("INVALID_OBJECTIVE", "objective must be between 0.5 and 1 (e.g. 0.999)")
        return float(value)
    if key == "window_days":
        days = number(1, 366)
        if days != int(days):
            refuse("INVALID_VALUE", "window_days must be a whole number of days")
        return int(days)
    if key == "human_change_hold_minutes":
        return number(0, 1440)
    if key == "reading":
        return one_of(sorted(k for k, v in cfg["reading"].items() if isinstance(v, dict)))
    if key == "autonomy_level":
        return one_of(safety.LEVELS)
    if key == "remediation_channel":
        return one_of(["direct_apply", "git_pr"])
    if key == "reasoning_adapter":
        return one_of(["auto", "rules", "llm", "fault"])
    if (key == "kill_switch" or key.startswith("exclusion:")) and not isinstance(value, bool):
        refuse("INVALID_VALUE", f"{key} must be true or false")
    return value


def _reevaluate_waiting(actor: str, role: str) -> None:
    """Re-run the safety chain on every AWAITING_APPROVAL incident after an autonomy or kill-switch change."""
    cfg = config_mod.effective()
    for row in store.list_incident_rows():
        if row["status"] != "AWAITING_APPROVAL":
            continue
        if (store.read_incident(row["id"]) or {}).get("taken_over_by"):
            continue
        with store.transaction() as conn:
            inc = incident_service._load(conn, row["id"])
            primary = inc["plan"]["actions"][0]
            env = incident_service._env(inc, cfg)
            verdict = safety.run_chain(primary, inc["attribution"].get("finding") or {}, env, inc["approvals"])
            inc["chain"][primary["id"]] = verdict
            store.add_event(
                conn,
                inc["id"],
                "plan_reevaluated",
                actor,
                role,
                f'{primary["id"]} re-checked at autonomy {env["autonomy_level"]}: {verdict["verdict"]}',
                {},
                inc["scenario_now"],
            )
            on_its_own = verdict["verdict"] == "allowed" and "approved_by" not in verdict
            if on_its_own and _within_action_budget(conn, cfg):
                incident_service._transition(
                    conn,
                    inc,
                    "EXECUTING",
                    "auto-agent",
                    None,
                    f'{primary["id"]} allowed by every guard at autonomy {env["autonomy_level"]}',
                )
                incident_service._dispatch(conn, inc, primary, "auto-agent", None)
            store.save_incident(conn, inc)


def _record_objective_change(actor: str, role: str) -> None:
    """Recompute the indicator and severity for every open incident after an SLO objective change (R1)."""
    cfg = config_mod.effective()
    for row in store.list_incident_rows():
        if row["status"] == "RESOLVED":
            continue
        with store.transaction() as conn:
            inc = incident_service._load(conn, row["id"])
            obs = incident_service.observe(inc, cfg)
            store.add_event(
                conn,
                inc["id"],
                "indicator_computed",
                actor,
                role,
                f'objective {obs["objective"]}: {incident_service._percent(obs["indicator"]["error_ratio"], 3)} failed, '
                f'tier firing: {obs["ladder"]["highest_tier_firing"] or "none"} (recomputed from stored counts)',
                {"objective": obs["objective"]},
                inc["scenario_now"],
            )
            if inc.get("attribution") and row["status"] != "DETECTED":
                incident_service._set_severity(conn, inc, obs)
                store.save_incident(conn, inc)


def _within_action_budget(conn, cfg: dict) -> bool:
    """Check the per-hour cap on actions the agent executes on its own (R16 budget guardrail)."""
    limit = cfg["agent"]["max_actions_per_hour"]
    return store.count_recent_events(conn, "action_executed", "auto-agent", 3600) < limit
