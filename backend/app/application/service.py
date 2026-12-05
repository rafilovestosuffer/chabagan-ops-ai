"""Application layer: the pipeline (Collect -> Observe -> Correlate/Attribute -> Decide -> Remediate -> Verify)
and the human commands. Moves the lifecycle only through recorded transitions; every decision writes a history event."""

from __future__ import annotations

import copy
import hashlib
import json
import uuid

from app import config as config_mod
from app.adapters import fixtures, store
from app.ai import reasoning
from app.application import advanced
from app.domain import attribution as attribution_mod
from app.adapters import git_pr
from app.domain import gitops, impact, intake, lifecycle, recovery, safety, saga, simulator, slo


class ApiError(Exception):
    """An answer to the caller. Raised inside a transaction it commits the events written so far (the refusal
    record) without saving any state change, because callers only save the incident on success."""

    commit_on_raise = True

    def __init__(self, status: int, code: str, message: str, detail: str = ""):
        super().__init__(message)
        self.status, self.code, self.message, self.detail = status, code, message, detail


SYSTEM = "platform"


# ---------- helpers ----------

def _transition(conn, inc: dict, target: str, actor: str, role: str | None, note: str, data: dict | None = None) -> None:
    event = lifecycle.check(inc["status"], target)
    previous = inc["status"]
    inc["status"] = target
    store.add_event(conn, inc["id"], event, actor, role, f"{previous} -> {target}: {note}", (data or {}) | {"from": previous, "to": target}, inc.get("scenario_now"))
    # Observers of the state change, written as outbox jobs in this same transaction (never lost, never doubled).
    if target == "ESCALATED":
        store.enqueue(conn, inc["id"], "notify", {"reason": note})
    if target == "AWAITING_APPROVAL":
        minutes = config_mod.effective()["agent"]["approval_timeout_minutes"]
        store.enqueue(conn, inc["id"], "approval_timeout", {"minutes": minutes}, delay_seconds=int(minutes * 60))


def _env(inc: dict, cfg: dict) -> dict:
    return {
        "now": attribution_mod.parse_time(inc["scenario_now"]), "safety": cfg["safety"], "autonomy": cfg["autonomy"],
        "autonomy_level": config_mod.autonomy_level(cfg), "context": inc["bundle"].get("context", {}),
        "ai_intent": _intent_reading(inc), "gitops": cfg["gitops"], "flap_range": inc.get("flap_range"),
    }


def _intent_reading(inc: dict) -> dict | None:
    """The intent reading the ai_intent guard uses: an operator's correction wins over the model's reading."""
    corrected = (inc.get("attribution_decision") or {}).get("intent_correction")
    if corrected:
        return {"intent_reading": corrected, "quoted_words": [], "source": "operator correction"}
    return (inc.get("ai") or {}).get("llm")


def _apply_edits(bundle: dict, edits: dict) -> list[str]:
    """Judge rephrasing (Scenario Lab): replace the commit message / proxy log text before the analysis runs."""
    applied = []
    if edits.get("commit_message"):
        for r in bundle.get("config_revisions", []):
            r["message"] = edits["commit_message"]
            r["is_emergency"] = safety.matches_emergency(edits["commit_message"], bundle.get("context"), config_mod.effective()["safety"])
        applied.append(f'commit message replaced with "{edits["commit_message"]}"')
    if edits.get("log_message"):
        for line in bundle.get("log_lines", []):
            if line.get("level") in ("warn", "error"):
                body = json.loads(line["message"]) if line["message"].startswith("{") else {}
                body["msg"] = edits["log_message"]
                line["message"] = json.dumps(body)
                line.pop("response_flags", None)
        applied.append(f'proxy log text replaced with "{edits["log_message"]}"')
    if edits.get("strip_span_flags"):
        for s in bundle.get("trace_spans", []):
            s.get("attributes", {}).pop("response_flags", None)
        applied.append("response_flags removed from every span")
    return applied


# ---------- observe (computed on read, so a changed objective recomputes from stored counts) ----------

def observe(inc: dict, cfg: dict) -> dict:
    if advanced.is_advanced(inc):
        return advanced.observe(inc, cfg)
    excl = config_mod.exclusions(cfg)
    ind = slo.indicator(inc["groups"], excl)
    objective = cfg["slo"]["objective"]
    prior = cfg["reading"][inc["reading"]]["prior_period"]
    tiers = config_mod.tiers(cfg, inc["reading"])
    lad = slo.ladder(ind["errors"], ind["total"], inc["observed_minutes"], objective, tiers, prior)
    bud = slo.budget(ind["errors"], ind["total"], inc["observed_minutes"], objective, cfg["slo"]["window_days"])
    to_page = slo.minutes_to_tier(ind["errors"], ind["total"], inc["observed_minutes"], objective, tiers[0], prior)
    for r in ind["rules"]:
        w = r["error_ratio_without_rule"]
        r["burn_without_rule"] = round(slo.burn_factor(w, objective), 2) if w is not None else None
    raw_burn = slo.burn_factor(ind["raw_error_ratio"] or 0, objective)
    side = []
    canary = [g for g in inc["groups"] if g["is_canary"]]
    if canary:
        n = sum(g["count"] for g in canary)
        e = sum(g["count"] for g in canary if g["error"])
        side.append({"name": "canary health", "value": f"{e:,} of {n:,} canary requests failed ({e / n:.1%})", "note": "excluded from the SLI, but real users on the canary saw these failures"})
    shed = [g for g in inc["groups"] if g["mesh_rejected"]]
    if shed:
        n = sum(g["count"] for g in shed)
        side.append({"name": "shed rate", "value": f"{n:,} of {ind['raw_total']:,} requests shed by the local rate limiter ({n / ind['raw_total']:.1%})", "note": "excluded from the SLI; these users were refused"})
    return {
        "objective": objective, "window_days": cfg["slo"]["window_days"], "reading": inc["reading"], "prior_period": prior,
        "measured_at": cfg["slo"]["measured_at"], "indicator": ind, "routes": slo.per_route(inc["groups"], excl),
        "ladder": lad, "budget": bud, "minutes_to_tier1": to_page, "raw_burn": round(raw_burn, 2),
        "side_indicators": side, "metric_path": metric_path(inc["bundle"].get("metric_series", []), objective),
        "thresholds": [{"tier": t.tier, "long": t.long_minutes, "short": t.short_minutes, "factor": t.factor} for t in tiers],
    }


def metric_path(metrics: list[dict], objective: float) -> dict | None:
    """The second, independent route to the indicator: edge counters, with exclusions applied by label."""
    edge = [m for m in metrics if m["labels"].get("source") == "gateway-edge"]
    tot = [m for m in edge if m["name"] == "http_requests_total" and "rollout" not in m["labels"]]
    err = [m for m in edge if m["name"] == "http_requests_errors_total" and "rollout" not in m["labels"] and "status" not in m["labels"]]
    if not tot:
        return None
    total = tot[0]["value"]
    errors_all = err[0]["value"] if err else sum(m["value"] for m in edge if m["name"] == "http_requests_errors_total" and "rollout" not in m["labels"])
    removed, ids = [], [tot[0]["id"]] + ([err[0]["id"]] if err else [])
    can_t = [m for m in edge if m["name"] == "http_requests_total" and m["labels"].get("rollout") == "canary"]
    can_e = [m for m in edge if m["name"] == "http_requests_errors_total" and m["labels"].get("rollout") == "canary"]
    errors, kept = errors_all, total
    if can_t:
        kept -= can_t[0]["value"]
        errors -= can_e[0]["value"] if can_e else 0
        removed.append(f'canary-route: {can_t[0]["value"]:,} requests ({can_t[0]["id"]})')
        ids += [can_t[0]["id"]] + ([can_e[0]["id"]] if can_e else [])
    rl = [m for m in edge if m["name"] == "http_requests_errors_total" and m["labels"].get("status") == "429"]
    if rl:
        kept -= rl[0]["value"]
        errors -= rl[0]["value"]
        removed.append(f'mesh-local-rate-limit: {rl[0]["value"]:,} requests ({rl[0]["id"]})')
        ids.append(rl[0]["id"])
    ratio = errors / kept if kept else 0
    return {"total": kept, "errors": errors, "error_ratio": ratio, "burn": round(slo.burn_factor(ratio, objective), 2), "removed": removed, "series": ids,
            "note": "gateway-edge counters count user requests, not attempts, so retried attempts never enter this path"}


# ---------- run a scenario: replay -> detect -> attribute -> decide ----------

def run_scenario(scenario_id: str, reading: str | None, edits: dict | None, actor: str) -> dict:
    cfg = config_mod.effective()
    reading = reading or cfg["reading"]["default"]
    if reading not in ("part1", "corrected"):
        raise ApiError(422, "INVALID_READING", "reading must be part1 or corrected", "field: reading")
    try:
        if scenario_id in advanced.scenario_ids():
            inc = advanced.new_incident(scenario_id, reading, cfg, edits or {}, _apply_edits)
        else:
            inc = _new_request_incident(scenario_id, reading, cfg, edits or {})
        obs = observe(inc, cfg)
    except ApiError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError, OSError) as exc:
        # The telemetry could not be interpreted. Nothing is guessed and no incident is invented: the input stays
        # as it is on disk, the refusal is recorded, and a human reviews the record (statement section 9).
        problem = f"{type(exc).__name__}: {str(exc)[:200]}"
        with store.transaction() as conn:
            store.add_event(conn, "platform", "input_unreadable", SYSTEM, None,
                            f"scenario {scenario_id} could not be interpreted ({problem}); input preserved, manual review needed",
                            {"scenario": scenario_id, "reading": reading})
        raise ApiError(422, "UNREADABLE_INPUT", f"the telemetry for scenario {scenario_id} could not be interpreted; nothing was "
                       "guessed and no action was planned", f"manual review needed: {problem}") from exc
    _record_detection(inc, obs, inc["edits"])
    # The model call can take 25 s. It runs with no database lock held, so the kill switch, approvals and the
    # other API instance keep working while it thinks.
    inc["ai"] = reasoning.read(inc, cfg)
    _decide_after_reasoning(inc)
    run_inline_jobs()
    return view(inc["id"])


def _new_request_incident(scenario_id: str, reading: str, cfg: dict, edits: dict) -> dict:
    """Part I fixtures: five minutes of request rows, aggregated into groups, attributed by the Part I rules."""
    try:
        data = fixtures.load(cfg["reading"][reading]["fixtures"], scenario_id)
    except KeyError:
        raise ApiError(404, "UNKNOWN_SCENARIO", f"scenario {scenario_id} not found", "see GET /api/scenarios") from None
    rows = data.pop("request_rows")
    bundle = {k: data.get(k) for k in ("window", "context", "metric_series", "log_lines", "trace_spans", "config_revisions")}
    bundle = copy.deepcopy(bundle)
    # Intake: records the analysis cannot read are repaired or set aside and listed as gaps, never guessed around.
    intake.clean_request_bundle(bundle, rows, intake.find_entry_service(bundle.get("context"), cfg["slo"]["service"]))
    applied = _apply_edits(bundle, edits)
    window = bundle["window"]
    bundle["request_timeline"] = _request_timeline(rows, window)
    # "rule_out": a change that landed after requests were already failing is not the cause. The as-written (part1)
    # fixtures place the commit inside the window (statement erratum: "Commit 02:01 / onset 02:05 contradicts a
    # 02:00-02:05 window"), so that reading only notes the contradiction and still names the change.
    bundle["timing_check"] = cfg["reading"][reading].get("timing_check", "rule_out")
    return {
        "scenario": scenario_id, "title": data.get("title"), "reading": reading, "status": "DETECTED",
        "scenario_now": bundle["context"].get("decision_time") or window["end"], "observed_minutes": _window_minutes(window),
        "groups": slo.aggregate(rows), "bundle": bundle, "edits": applied, "approvals": [], "executions": [],
        "verification": None, "verification_failures": 0, "closure": None, "corrections": [],
        "attribution": attribution_mod.attribute(bundle, cfg["safety"]),
    }


def _window_minutes(window: dict) -> float:
    """Length of the observed window in minutes, read from the fixture (5 when its times cannot be read)."""
    try:
        minutes = (attribution_mod.parse_time(window["end"]) - attribution_mod.parse_time(window["start"])).total_seconds() / 60
    except (KeyError, TypeError, ValueError, AttributeError):
        return 5
    return minutes if minutes > 0 else 5


def _request_timeline(rows: list[dict], window: dict) -> list[list]:
    """[second offset, requests, errors] per second of the window, so attribution can test whether requests were
    already failing before a change landed. Row times are second offsets (compact files) or ISO times (verbose)."""
    try:
        start = attribution_mod.parse_time(window.get("start"))
    except (TypeError, ValueError):
        start = None
    seconds: dict[int, list] = {}
    for row in rows:
        stamp = row.get("timestamp")
        if isinstance(stamp, str) and start:
            try:
                stamp = (attribution_mod.parse_time(stamp) - start).total_seconds()
            except (TypeError, ValueError):
                stamp = None
        if not isinstance(stamp, (int, float)) or isinstance(stamp, bool):
            continue
        slot = seconds.setdefault(int(stamp), [int(stamp), 0, 0])
        slot[1] += 1
        slot[2] += 1 if row.get("outcome") == "error" else 0
    return [seconds[k] for k in sorted(seconds)]


def _percent(ratio: float | None, digits: int = 2) -> str:
    """A ratio as a percentage, or the plain words when there were no requests to measure."""
    return "not measurable (no requests in the window)" if ratio is None else f"{ratio:.{digits}%}"


def _record_detection(inc: dict, obs: dict, applied: list[str]) -> None:
    """First short transaction: the incident exists, its indicator is recorded and attribution has started."""
    att = inc["attribution"]
    scenario_id, reading = inc["scenario"], inc["reading"]
    with store.transaction() as conn:
        inc["id"], seq = store.next_incident_id(conn)
        store.insert_incident(conn, inc, seq)
        store.add_event(conn, inc["id"], "incident_detected", SYSTEM, None,
                        f'replayed scenario {scenario_id} ({reading} reading): {obs["indicator"]["raw_errors"]:,} of {obs["indicator"]["raw_total"]:,} requests failed at the edge; failure mode {att["failure_mode"]}',
                        {"edits": applied}, inc["scenario_now"])
        store.add_event(conn, inc["id"], "indicator_computed", SYSTEM, None,
                        f'user-visible {obs["indicator"]["errors"]:,} / {obs["indicator"]["total"]:,} = {_percent(obs["indicator"]["error_ratio"])}; '
                        f'{obs["ladder"].get("single_window", "5m")} burn {obs["ladder"]["single_window_burn"]}x; objective {obs["objective"]}; prior period {obs["prior_period"]}',
                        {"rules": [{k: r[k] for k in ("id", "removed")} for r in obs["indicator"]["rules"]], "objective": obs["objective"]}, inc["scenario_now"])
        _transition(conn, inc, "ATTRIBUTING", SYSTEM, None, "correlating metrics, logs, traces and change history")
        store.save_incident(conn, inc)


def _decide_after_reasoning(inc: dict) -> None:
    """Second short transaction: record what the reasoning step returned, then attribute and plan. Configuration is
    read again here, so a kill switch or autonomy change made while the model was thinking applies to this step."""
    cfg = config_mod.effective()
    att = inc["attribution"]
    bundle = inc["bundle"]
    obs = observe(inc, cfg)
    with store.transaction() as conn:
        if inc["ai"].get("guardrail_rejections"):
            for rej in inc["ai"]["guardrail_rejections"]:
                store.add_event(conn, inc["id"], "guardrail_decision", "guardrail", None, rej["reason"], rej, inc["scenario_now"])
        if inc["ai"].get("injection_flags"):
            store.add_event(conn, inc["id"], "injection_flagged", "guardrail", None,
                            f'{len(inc["ai"]["injection_flags"])} instruction(s) found inside untrusted data; treated as data, not followed',
                            {"flags": inc["ai"]["injection_flags"]}, inc["scenario_now"])
        _record_agent_steps(conn, inc)
        inc["attribution_decision"] = {"state": "machine_proposed"}
        _reuse_correction(conn, inc)
        _set_severity(conn, inc, obs)
        if att["status"] == "attributed" and inc["ai"].get("agreement") == "disagrees":
            # The model read the evidence differently from the classifier. Neither overrides the other: a human
            # answers the agent's one question (R15 "asks the operator one specific question instead of guessing").
            question = inc["ai"].get("question") or "the model and the rules disagree on the cause: which is it?"
            _transition(conn, inc, "NEEDS_REVIEW", "agent", None, f"model disagrees with the classifier; question: {question}",
                        {"question": question, "classifier_choice": inc["ai"].get("classifier_choice")})
        elif att["status"] == "attributed":
            f = att["finding"]
            fields = "; ".join(f'{x["field"]} {x["previous_value"]} -> {x["current_value"]}' for x in f["fields"])
            _transition(conn, inc, "ATTRIBUTED", SYSTEM, None, f'{f["object"]}: {fields}, change {f["change_event"]}',
                        {"evidence": [e["id"] for e in att["evidence"]], "ruled_out": att["ruled_out"]})
            if _agent_may_continue(conn, inc, cfg):
                _plan(conn, inc, cfg)
        else:
            _transition(conn, inc, "NEEDS_REVIEW", SYSTEM, None,
                        f'{att["status"]}: {(att.get("finding") or {}).get("statement") or (att.get("finding") or {}).get("reason", "")}; gaps: {"; ".join(att["gaps"])}',
                        {"gaps": att["gaps"]})
            if (att.get("finding") or {}).get("kind") in ("workload_health", "routing_subset", "amplifier", "config_change"):
                # Draft only: shown with its safety-chain decisions, but nothing runs until a human confirms the cause.
                inc["plan"] = safety.build_plan(att, bundle["context"], cfg["remediation"]["default_channel"])
                inc["plan"]["draft"] = True
                inc["chain"] = {a["id"]: safety.run_chain(a, att.get("finding") or {}, _env(inc, cfg), []) for a in inc["plan"]["actions"]}
                store.add_event(conn, inc["id"], "plan_proposed", SYSTEM, None, "draft plan for review: " + ", ".join(f'{a["action"]} via {a["channel"]}' for a in inc["plan"]["actions"]), {}, inc["scenario_now"])
        store.save_incident(conn, inc)


def _reuse_correction(conn, inc: dict) -> None:
    """R14: an operator's earlier intent correction on the same object and fields applies to this incident too, so
    the safety chain decides with it. The reuse names the correction it came from; a human can still change it."""
    signature = _correction_signature(inc)
    if not signature["object"]:
        return
    earlier = [e for e in store.events_of(("attribution_corrected",)) if (e["data"] or {}).get("signature") == signature]
    if not earlier:
        return
    source = earlier[-1]
    reading = source["data"]["after"]
    inc["attribution_decision"] = {"state": "correction_reused", "intent_correction": reading, "model_reading": source["data"]["before"],
                                   "by": source["actor"], "reused_from": {"incident": source["entity_id"], "event": source["id"]}}
    store.add_event(conn, inc["id"], "correction_reused", SYSTEM, None,
                    f'intent reading set to {reading} by correction #{source["id"]} ({source["actor"]} on {source["entity_id"]})',
                    {"from_event": source["id"], "from_incident": source["entity_id"], "intent_reading": reading}, inc["scenario_now"])


def _record_agent_steps(conn, inc: dict) -> None:
    """Every reasoning step becomes an agent_step event, so the trajectory shown on screen is rebuilt from the
    event stream (R15: "an incident's full trajectory replayed step by step")."""
    for step in inc["ai"].get("trajectory", []):
        note = f'step {step.get("step")}: {step.get("tool")} -> {step.get("result")}'
        store.add_event(conn, inc["id"], "agent_step", "agent", None, note, step, inc["scenario_now"])


def _agent_may_continue(conn, inc: dict, cfg: dict) -> bool:
    """Checked before the agent plans. The kill switch drops the incident to L0 (observe only) within one step; a
    budget breach in the reasoning step stops the agent and escalates with the trajectory (R15, R16)."""
    steps = max([s.get("step") or 0 for s in inc["ai"].get("trajectory", [])] or [0])  # step 0 is the input rail
    taken = _load(conn, inc["id"]).get("taken_over_by")
    if taken:
        inc["taken_over_by"] = taken
        store.add_event(conn, inc["id"], "agent_stopped", taken["actor"], taken["role"],
                        f'{taken["actor"]} took over while the agent was thinking; the agent does not plan', {"at_step": steps + 1}, inc["scenario_now"])
        return False
    if config_mod.autonomy_level(cfg) == "L0":
        stop = {"step": steps + 1, "tool": "stop", "result": f"stopped by kill switch at step {steps + 1}", "guardrail": None}
        inc["ai"].setdefault("trajectory", []).append(stop)
        store.add_event(conn, inc["id"], "agent_step", "agent", None, stop["result"], stop, inc["scenario_now"])
        store.add_event(conn, inc["id"], "agent_stopped", "kill_switch", None,
                        "kill switch is on: the agent observes only; a human plans and acts", {"at_step": steps + 1}, inc["scenario_now"])
        return False
    if inc["ai"].get("stopped"):
        _transition(conn, inc, "PLANNING", "agent", None, "the agent proposed plans")
        _transition(conn, inc, "ESCALATED", "guardrail", None, f'agent stopped: {inc["ai"]["stopped"]}',
                    {"trajectory": inc["ai"].get("trajectory", [])})
        store.add_event(conn, inc["id"], "incident_escalated", "guardrail", None,
                        "budget guardrail stopped the agent; escalated with its trajectory", {}, inc["scenario_now"])
        return False
    return True


def _set_severity(conn, inc: dict, obs: dict) -> None:
    tier1 = obs["ladder"]["tiers"][0]
    sev, reason = impact.severity(obs["ladder"], tier1["short_burn"], tier1["factor"], inc["attribution"], obs["minutes_to_tier1"])
    if obs.get("sli_summary"):
        # Part II: say which indicator fires (a gray failure fires the latency SLI while availability stays quiet).
        reason = f'{reason}; {obs["sli_summary"]}'
    if inc.get("severity_override"):
        override = inc["severity_override"]
        sev, reason = override["severity"], f'set by {override["by"]}: {override["rationale"]} (computed: {sev}, {reason})'
    if sev != inc.get("severity"):
        store.add_event(conn, inc["id"], "severity_changed", SYSTEM, None, f"{inc.get('severity') or 'none'} -> {sev}: {reason}", {"severity": sev}, inc.get("scenario_now"))
    inc["severity"], inc["severity_reason"] = sev, reason


def _plan(conn, inc: dict, cfg: dict) -> None:
    """ATTRIBUTED -> PLANNING -> (AWAITING_APPROVAL | ESCALATED | EXECUTING) through the safety chain."""
    _transition(conn, inc, "PLANNING", SYSTEM, None, "building the recovery-ladder plan")
    finding = inc["attribution"].get("finding") or {}
    inc["gitops"] = gitops.assess(inc["bundle"], finding, attribution_mod.parse_time(inc["scenario_now"]), cfg["gitops"])
    _note_flap_range(inc, cfg)
    plan = _recovery_plan(inc, cfg) or safety.build_plan(inc["attribution"], inc["bundle"]["context"], _channel(inc, cfg))
    _explain_git_revert(inc, plan)
    inc["plan"] = plan
    store.add_event(conn, inc["id"], "plan_proposed", SYSTEM, None,
                    "; ".join(f'{a["id"]} {a["ladder_level"]} {a["target"]} via {a["channel"]} ({a["idempotency_class"]}, {a["reversibility"]})' for a in plan["actions"]),
                    {"actions": plan["actions"]}, inc["scenario_now"])
    _evaluate(conn, inc, cfg)


def _explain_git_revert(inc: dict, plan: dict) -> None:
    """A Git roll-back that is not a plain revert says why in its rationale (a later commit must be kept, or the
    same field was changed again). The rationale is not part of the action hash, so approvals are unaffected."""
    revert = inc["gitops"].get("revert") or {}
    if revert.get("mode") not in ("field_patch", "conflict"):
        return
    for action in plan.get("actions", []):
        if action.get("action") == "roll_back" and action.get("channel") == "git_pr":
            action["rationale"] = f'{action["rationale"]}; {revert["reason"]}'


def _note_flap_range(inc: dict, cfg: dict) -> None:
    """Measure what a direct fix would flap between when the controller keeps restoring Git's value: the healthy
    baseline while the fix holds, and the failure rate measured now each time the bad value comes back. Stored
    once at planning time, so the self-heal guard and the plan say the same numbers."""
    out_of_band = inc["gitops"]["out_of_band"]
    if not out_of_band.get("will_regress") or out_of_band.get("silent"):
        return
    if (inc["gitops"].get("sync_window") or {}).get("blocks_sync"):
        return  # paused controller: the fix regresses once, when the window ends; it does not flap
    obs = observe(inc, cfg)
    tiers = (obs.get("ladder") or {}).get("tiers") or []
    short_burn = tiers[0].get("short_burn") if tiers else None
    if short_burn is None or obs.get("objective") is None:
        return
    # The short-window failure rate the paging tier is judged on: burn x the allowed error ratio.
    observed = min(1.0, short_burn * (1 - obs["objective"]))
    inc["flap_range"] = {"healthy": cfg["simulator"]["baseline_error_ratio"], "failing": observed,
                         "backoff_seconds": inc["gitops"]["owner"].get("backoff_seconds") or []}
    out_of_band["flap_range"] = inc["flap_range"]
    out_of_band["reason"] += safety.describe_flap(inc["flap_range"])


def _channel(inc: dict, cfg: dict) -> str:
    """Part II changes come from the configuration repository, so their roll-back is a revert PR through Git (R11);
    Part I keeps the configured channel (runtime setting remediation_channel)."""
    finding = inc["attribution"].get("finding") or {}
    if advanced.is_advanced(inc) and finding.get("source") == "git" and finding.get("revertable_in_git"):
        return "git_pr"
    return cfg["remediation"]["default_channel"]


def _recovery_plan(inc: dict, cfg: dict) -> dict | None:
    """Scenario M (R12): the cause is already reverted and users still fail. Measured on the fixture over the hold
    period, the plan is ONE held load-shedding step; a second revert or a retry loop is never proposed."""
    finding = inc["attribution"].get("finding") or {}
    if finding.get("kind") != "cause_removed_symptom_persists":
        return None
    result = recovery.verify_after_revert(advanced.load_doc(inc["fixture"]), inc["bundle"], finding, inc["service"],
                                          cfg["slo"]["objective"], cfg["recovery"]["hold_minutes"], cfg["remediation"]["default_channel"])
    inc["recovery"] = result
    if not result.get("next_step"):
        return None  # the measurement found nothing to shed (or no revert): fall back to the normal ladder plan
    step = dict(result["next_step"])
    step["args"] = dict(step["args"]) | {"set": {"local_rate_limit.shed_fraction": str(step["args"]["local_rate_limit"]["shed_fraction"])}}
    escalate = {"id": "ACT-ESC-1", "ladder_level": "escalate", "ladder_position": 5, "action": "escalate", "target": "human on call",
                "args": {}, "idempotency_class": "idempotent", "reversibility": "n/a", "blast_radius": "none", "channel": "notification",
                "rationale": "a human owns the outcome if load shedding is not approved", "hash": "esc"}
    return {"actions": [step, escalate], "note": result["reason"]}


def _evaluate(conn, inc: dict, cfg: dict) -> None:
    env = _env(inc, cfg)
    finding = inc["attribution"].get("finding") or {}
    inc["chain"] = {a["id"]: safety.run_chain(a, finding, env, inc["approvals"]) for a in inc["plan"]["actions"]}
    primary = inc["plan"]["actions"][0]
    verdict = inc["chain"][primary["id"]]
    if primary["action"] == "escalate":
        _transition(conn, inc, "ESCALATED", SYSTEM, None, "no remediation on the ladder applies; a human owns the outcome")
        return
    if verdict["verdict"] == "refused":
        alt = [a for a in inc["plan"]["actions"][1:] if a["action"] != "escalate"]
        store.add_event(conn, inc["id"], "action_refused", SYSTEM, None,
                        f'{primary["id"]} {primary["action"]} on {primary["target"]} via {primary["channel"]} refused by guard {verdict["refused_by"]}: {verdict["reason"]}',
                        {"action": primary, "decisions": verdict["decisions"]}, inc["scenario_now"])
        evidence = [e["id"] for e in inc["attribution"]["evidence"]]
        _transition(conn, inc, "ESCALATED", SYSTEM, None,
                    f'automatic handling stopped: {verdict["reason"]}' + (f'; alternative {alt[0]["id"]} via {alt[0]["channel"]} needs a human' if alt else ""),
                    {"evidence_bundle": evidence, "controller_evidence": _controller_evidence(inc)})
        return
    if verdict["verdict"] == "needs_approval":
        _transition(conn, inc, "AWAITING_APPROVAL", SYSTEM, None,
                    f'{primary["id"]} held: ' + " | ".join(verdict["reasons"]), {"action_id": primary["id"], "reasons": verdict["reasons"], "approver_role": "sre or platform"})
        return
    # allowed without a human (L3, idempotent, reversible, no recent human or emergency change)
    _transition(conn, inc, "EXECUTING", "auto-agent", None, f'{primary["id"]} allowed by every guard at autonomy {env["autonomy_level"]}')
    _dispatch(conn, inc, primary, "auto-agent", None)


def _controller_evidence(inc: dict) -> list[str]:
    b = inc["bundle"]
    ids = [m["id"] for m in b.get("metric_series", []) if m["name"].startswith("argocd") or m["name"].startswith("flux")]
    ids += [line["id"] for line in b.get("log_lines", []) if "self-heal" in line.get("message", "") or "out-of-band" in line.get("message", "")]
    return ids


# ---------- human commands ----------

def _load(conn, incident_id: str) -> dict:
    inc = store.get_incident(conn, incident_id)
    if not inc:
        raise ApiError(404, "UNKNOWN_INCIDENT", f"incident {incident_id} not found", "no identifier was substituted")
    return inc


def _authorise(cfg: dict, role: str, permission: str) -> None:
    allowed = cfg["roles"].get(role)
    if allowed is None:
        raise ApiError(403, "UNKNOWN_ROLE", f"role {role} is not defined", "roles: " + ", ".join(cfg["roles"]))
    if permission not in allowed:
        holders = [r for r, perms in cfg["roles"].items() if permission in perms]
        raise ApiError(403, "FORBIDDEN", f"role {role} may not {permission}", "held by: " + ", ".join(holders))


def decide_attribution(incident_id: str, decision: str, actor: str, role: str, rationale: str, correction: dict | None) -> dict:
    cfg = config_mod.effective()
    with store.transaction() as conn:
        inc = _load(conn, incident_id)
        if decision == "confirm":
            _authorise(cfg, role, "confirm_attribution")
            if not (rationale or "").strip():
                raise ApiError(422, "RATIONALE_REQUIRED", "a rationale is required to confirm a cause", "field: rationale")
            inc["attribution_decision"] = {"state": "human_confirmed", "by": actor, "role": role, "rationale": rationale}
            store.add_event(conn, inc["id"], "attribution_confirmed", actor, role, f"cause confirmed: {rationale}", {}, inc["scenario_now"])
            finding = inc["attribution"].get("finding") or {}
            if inc["status"] == "NEEDS_REVIEW":
                # A human supplied the missing judgement. With a change, that change is accepted as the cause; without one
                # (upstream dependency, latency, insufficient evidence) the reading is accepted and the plan has no rollback
                # to offer, so it hands the incident to the owner instead of leaving it in review with nothing to do.
                accepted = "the correlated change" if finding.get("change_event") else f'the reading "{finding.get("kind") or "no cause"}"'
                _transition(conn, inc, "ATTRIBUTING", actor, role, f"reviewer input: {rationale}")
                _transition(conn, inc, "ATTRIBUTED", actor, role, f"{accepted} accepted by a human reviewer (machine verdict was {inc['attribution']['status']})")
                _plan(conn, inc, cfg)
            elif inc["status"] == "ATTRIBUTED" and not inc.get("plan"):
                # The agent was stopped before planning (kill switch); a human confirming the cause starts the plan.
                _plan(conn, inc, cfg)
        elif decision == "correct":
            _authorise(cfg, role, "correct_attribution")
            _apply_correction(conn, inc, cfg, correction or {}, actor, role, rationale)
        elif decision == "decline":
            _authorise(cfg, role, "correct_attribution")
            if inc["status"] == "ATTRIBUTED":
                _transition(conn, inc, "NEEDS_REVIEW", actor, role, f"operator declined the attribution: {rationale}")
            store.add_event(conn, inc["id"], "cause_declined", actor, role, f"declined by operator: {rationale}", {}, inc["scenario_now"])
        else:
            raise ApiError(422, "INVALID_DECISION", "decision must be confirm, correct or decline", "field: decision")
        store.save_incident(conn, inc)
    run_inline_jobs()
    return view(incident_id)


INTENTS = ("mistake", "deliberate_mitigation", "ambiguous")


def _apply_correction(conn, inc: dict, cfg: dict, correction: dict, actor: str, role: str, rationale: str) -> None:
    """An operator corrects the machine's reading of the change's intent. The correction is stored, recorded as an
    event, and the safety chain is evaluated again with it, so the decision on screen visibly changes (R15, R14)."""
    reading = correction.get("intent_reading")
    if reading not in INTENTS:
        raise ApiError(422, "INVALID_CORRECTION", f"correction.intent_reading must be one of {INTENTS}", "field: correction.intent_reading")
    model = ((inc.get("ai") or {}).get("llm") or {}).get("intent_reading") or "unknown"
    inc["attribution_decision"] = {"state": "human_corrected", "by": actor, "role": role, "rationale": rationale,
                                   "intent_correction": reading, "model_reading": model}
    inc["corrections"].append({"by": actor, "role": role, "rationale": rationale, "intent_reading": {"before": model, "after": reading},
                               "signature": _correction_signature(inc)})
    store.add_event(conn, inc["id"], "attribution_corrected", actor, role, f"intent reading corrected from {model} to {reading}: {rationale}",
                    {"before": model, "after": reading, "signature": _correction_signature(inc)}, inc["scenario_now"])
    if inc.get("plan") and not inc["plan"].get("draft"):
        env = _env(inc, cfg)
        finding = inc["attribution"].get("finding") or {}
        inc["chain"] = {a["id"]: safety.run_chain(a, finding, env, inc["approvals"]) for a in inc["plan"]["actions"]}


def _correction_signature(inc: dict) -> dict:
    """What makes a later incident 'the same kind of change': the object and the fields it changed."""
    finding = inc["attribution"].get("finding") or {}
    return {"object": finding.get("object"), "fields": sorted(x["field"] for x in finding.get("fields", []))}


def _validate_edit(action: dict, edited_args: dict) -> None:
    """An edited plan may change the values the action sets, never what it touches (no new fields, no new target)."""
    original = set((action["args"].get("set") or {}).keys())
    edited = set((edited_args.get("set") or {}).keys())
    if not edited or not edited <= original:
        raise ApiError(422, "INVALID_EDIT", "an edit may only change the values of fields this action already sets",
                       "allowed fields: " + ", ".join(sorted(original)))
    failing = action["args"].get("expect_current") or {}
    for field, value in edited_args["set"].items():
        problem = _find_edit_problem(action["args"]["set"][field], value, failing.get(field))
        if problem:
            raise ApiError(422, "INVALID_EDIT", f"{field}: {problem}", f"field: edited_args.set.{field}")


def _find_edit_problem(planned, value, failing) -> str | None:
    """Return why an edited value is not acceptable, or None. A numeric field keeps a usable number; an edit can
    never put back the value that is failing now."""
    if value is None or isinstance(value, (dict, list, bool)) or not str(value).strip():
        return "a value is required"
    planned_number = attribution_mod._num(planned)
    if planned_number is not None:
        number = attribution_mod._num(value)
        if number is None or number != number or number in (float("inf"), float("-inf")):
            return f"must be a number like the planned value {planned}"
        if number < 0 or (number == 0 and planned_number > 0):
            return f"must be greater than 0 (the planned value is {planned})"
    if failing is not None and str(value).strip() == str(failing).strip():
        return f"{value} is the value that is failing now"
    return None


def approve(incident_id: str, action_id: str, decision: str, actor: str, role: str, rationale: str, edited_args: dict | None) -> dict:
    cfg = config_mod.effective()
    if not rationale:
        raise ApiError(422, "RATIONALE_REQUIRED", "a rationale is required for every approval decision", "field: rationale")
    with store.transaction() as conn:
        inc = _load(conn, incident_id)
        action = next((a for a in (inc.get("plan") or {}).get("actions", []) if a["id"] == action_id), None)
        if not action:
            raise ApiError(404, "UNKNOWN_ACTION", f"action {action_id} not found on {incident_id}", "no identifier was substituted")
        if decision not in ("approve", "reject"):
            raise ApiError(422, "INVALID_DECISION", "decision must be approve or reject", "field: decision")
        _authorise(cfg, role, "approve" if decision == "approve" else "reject")
        if inc["status"] not in ("AWAITING_APPROVAL", "ESCALATED"):
            raise ApiError(409, "WRONG_STATUS", f"incident is {inc['status']}; approvals are taken in AWAITING_APPROVAL or ESCALATED", f"current status: {inc['status']}")
        if edited_args:
            _validate_edit(action, edited_args)
            before = copy.deepcopy(action["args"])
            action["args"] = {**action["args"], "set": edited_args["set"]}
            edited_args = action["args"]
            action["hash"] = safety.action_hash(action)
            inc["corrections"].append({"by": actor, "rationale": rationale, "plan_edit": {"action_id": action_id, "before": before, "after": edited_args}})
            store.add_event(conn, inc["id"], "plan_edited", actor, role, f"{action_id} arguments edited: {before} -> {edited_args}", {"before": before, "after": edited_args}, inc["scenario_now"])
        record = {"action_id": action_id, "action_hash": action["hash"], "decision": decision, "actor": actor, "role": role, "rationale": rationale}
        if decision == "approve":
            # An approval cannot lift a hard refusal (prior value broken, controller contention, kill switch): refuse it
            # here, before the status changes, instead of parking the incident in AWAITING_APPROVAL with an action that
            # can never run. An edit that removes the reason for the refusal is re-checked by this same call.
            trial = safety.run_chain(action, inc["attribution"].get("finding") or {}, _env(inc, cfg), inc["approvals"] + [record])
            if trial["verdict"] == "refused":
                raise ApiError(409, "GUARD_REFUSED", f'guard {trial["refused_by"]} refuses {action_id}; an approval cannot override it',
                               trial["reason"])
        inc["approvals"].append(record)
        if decision == "approve":
            if inc["status"] == "ESCALATED":
                _transition(conn, inc, "PLANNING", actor, role, f"human resumed ownership: {rationale}")
                _transition(conn, inc, "AWAITING_APPROVAL", SYSTEM, None, f"{action_id} queued for the approved execution")
            store.add_event(conn, inc["id"], "approval_granted", actor, role, f"{action_id} {action['action']} {action['target']} approved: {rationale}", record, inc["scenario_now"])
            inc["chain"][action_id] = safety.run_chain(action, inc["attribution"].get("finding") or {}, _env(inc, cfg), inc["approvals"])
        else:
            store.add_event(conn, inc["id"], "approval_rejected", actor, role, f"{action_id} rejected: {rationale}", record, inc["scenario_now"])
            if inc["status"] == "AWAITING_APPROVAL":
                _transition(conn, inc, "NEEDS_REVIEW", actor, role, f"plan rejected: {rationale}")
        store.save_incident(conn, inc)
    run_inline_jobs()
    return view(incident_id)


def execute(incident_id: str, action_id: str, idempotency_key: str, actor: str, role: str) -> tuple[int, dict]:
    """Validation order (Section 12): fields -> identifiers -> idempotency -> authorisation and approval -> state."""
    cfg = config_mod.effective()
    if not idempotency_key or not action_id:
        raise ApiError(422, "MISSING_FIELD", "action_id and idempotency_key are required", "fields: action_id, idempotency_key")
    request_hash = hashlib.sha256(f"{incident_id}|{action_id}".encode()).hexdigest()[:16]
    with store.transaction() as conn:
        inc = _load(conn, incident_id)
        action = next((a for a in (inc.get("plan") or {}).get("actions", []) if a["id"] == action_id), None)
        if not action:
            raise ApiError(404, "UNKNOWN_ACTION", f"action {action_id} not found on {incident_id}", "no identifier was substituted")
        prior = store.get_key(conn, idempotency_key)
        if prior:
            if prior["request_hash"] != request_hash:
                raise ApiError(422, "KEY_REUSED", "this idempotency key was used for a different action", f'key bound to {prior["action_id"]} on {prior["incident_id"]}')
            store.add_event(conn, inc["id"], "action_replayed", actor, role,
                            f"duplicate submission of {action_id} with key {idempotency_key} suppressed; the side effect was not applied again",
                            {"original": prior["outcome"]}, inc["scenario_now"])
            return 200, {"replayed": True, "original_outcome": prior["outcome"], "incident": None}
        if role not in cfg["roles"] or "execute" not in cfg["roles"][role]:
            _authorise(cfg, role, "execute")
        if role == "auto-agent" and inc.get("taken_over_by"):
            # After a human takes over, only humans act on the incident (R15): the agent's request is refused outright.
            owner = inc["taken_over_by"].get("actor")
            store.add_event(conn, inc["id"], "action_refused", actor, role, f"{action_id} refused: {owner} took the incident over; the agent may not act on it", {}, inc["scenario_now"])
            raise ApiError(409, "TAKEN_OVER", f"{owner} took this incident over; the agent may not execute {action_id}", "a human role must execute it")
        verdict = safety.run_chain(action, inc["attribution"].get("finding") or {}, _env(inc, cfg), inc["approvals"])
        if verdict["verdict"] != "allowed":
            store.add_event(conn, inc["id"], "action_refused", actor, role,
                            f'{action_id} refused: ' + (verdict.get("reason") or " | ".join(verdict.get("reasons", []))),
                            {"decisions": verdict["decisions"]}, inc["scenario_now"])
            if verdict["verdict"] == "refused":
                raise ApiError(409, "GUARD_REFUSED", f'guard {verdict["refused_by"]} refused {action_id}', verdict["reason"])
            human = next((d for d in verdict["decisions"] if d["guard"] == "human_recency" and d["decision"] == "REQUIRE_APPROVAL"), None)
            if human:
                raise ApiError(409, "RECENT_HUMAN_CHANGE", human["reason"],
                               f'incident stays {inc["status"]}; ask an sre or platform role to review and approve {action_id}')
            raise ApiError(409, "APPROVAL_MISSING", f"{action_id} requires approval that has not been granted",
                           f'approver role: sre or platform; incident stays {inc["status"]}; reasons: ' + " | ".join(verdict.get("reasons", [])))
        if inc["status"] != "AWAITING_APPROVAL" and inc["status"] != "PLANNING":
            raise ApiError(409, "WRONG_STATUS", f"cannot execute from {inc['status']}", f"current status: {inc['status']}")
        if action["action"] == "escalate":
            # Handing over to a human changes nothing in the cluster: the incident escalates, it is not "verifying".
            _transition(conn, inc, "ESCALATED", actor, role, f"{action_id}: handed to the human on call by {actor}; no change was applied")
            outcome = {"escalated": True, "action_id": action_id}
            store.put_key(conn, idempotency_key, request_hash, inc["id"], action_id, outcome)
            store.save_incident(conn, inc)
            return 200, {"replayed": False, "outcome": outcome, "incident": None}
        _transition(conn, inc, "EXECUTING", actor, role, f"{action_id} approved and queued")
        outcome = _dispatch(conn, inc, action, actor, role)
        store.put_key(conn, idempotency_key, request_hash, inc["id"], action_id, outcome)
        store.save_incident(conn, inc)
    run_inline_jobs()
    return 200, {"replayed": False, "outcome": outcome, "incident": view(incident_id)}


def _dispatch(conn, inc: dict, action: dict, actor: str, role: str | None) -> dict:
    """Command dispatch through the outbox: the job is stored with the EXECUTING state change in one transaction.
    A worker (or this request, in inline mode) applies it once; the idempotency key stops a second submit."""
    if action["channel"] == "git_pr":
        # Named here, in the same transaction as the job: a worker that dies mid-saga rolls back its own transaction,
        # and a name chosen inside the job would be lost and the retry would open a second PR in a new repository.
        inc.setdefault("gitops_repo", str(git_pr.DATA_DIR / f'{inc["id"]}-{uuid.uuid4().hex[:8]}'))
    job_id = store.enqueue(conn, inc["id"], "apply_action", {"action_id": action["id"], "actor": actor, "role": role})
    store.add_event(conn, inc["id"], "action_dispatched", actor, role,
                    f'{action["id"]} {action["action"]} {action["target"]} queued as job {job_id}', {"job_id": job_id}, inc["scenario_now"])
    return {"queued": True, "job_id": job_id, "action_id": action["id"]}


def run_inline_jobs() -> None:
    """Inline mode (tests, a single laptop process): the request that created work runs the due jobs before it
    answers. Worker mode (R17): a separate `python -m app.worker` process runs them and this does nothing."""
    if config_mod.processing_mode() != "inline":
        return
    from app.application import runner  # imported here: the runner calls back into this module's handlers
    runner.run_due(worker="api-inline")


# ---------- outbox job handlers (called by app/application/runner.py inside the job's transaction) ----------

def apply_queued_action(conn, job: dict) -> dict:
    """Apply a dispatched action once. If the kill switch was pressed after an automatic action was queued, it is
    not applied: the incident escalates instead (the kill switch drops every incident to L0 within one step)."""
    inc = _load(conn, job["incident_id"])
    payload = job["payload"]
    if inc["status"] != "EXECUTING":
        return {"skipped": f'incident is {inc["status"]}, not EXECUTING'}
    action = next(a for a in inc["plan"]["actions"] if a["id"] == payload["action_id"])
    if payload["actor"] == "auto-agent" and inc.get("taken_over_by"):
        _transition(conn, inc, "ESCALATED", inc["taken_over_by"]["actor"], inc["taken_over_by"]["role"],
                    f'{action["id"]} was queued by the agent before a human took over; not applied')
        store.save_incident(conn, inc)
        return {"skipped": "taken over"}
    if payload["actor"] == "auto-agent" and config_mod.autonomy_level(config_mod.effective()) == "L0":
        _transition(conn, inc, "ESCALATED", "kill_switch", None, f'{action["id"]} was queued by the agent but the kill switch is on; not applied')
        store.save_incident(conn, inc)
        return {"skipped": "kill switch"}
    if action["channel"] == "git_pr":
        try:
            outcome = _run_git_saga(conn, inc, action, job)
        except (KeyError, TypeError, ValueError, AttributeError, OSError, RuntimeError) as exc:
            # The change record cannot be turned into a Git revert (a field, value or path is missing or unreadable).
            # Nothing was applied: say so and hand the incident to a human instead of leaving it in EXECUTING.
            reason = f"Git remediation could not be prepared ({type(exc).__name__}: {str(exc)[:200]}); nothing was applied"
            store.add_event(conn, inc["id"], "action_failed", SYSTEM, None, f'{action["id"]}: {reason}', {"action_id": action["id"]}, inc["scenario_now"])
            _transition(conn, inc, "ESCALATED", SYSTEM, None, f"{reason}; a human owns the outcome")
            outcome = {"failed": True, "reason": reason}
    else:
        outcome = _execute_effect(conn, inc, action, payload["actor"], payload["role"])
    store.save_incident(conn, inc)
    return outcome


def _run_git_saga(conn, inc: dict, action: dict, job: dict) -> dict:
    """R11: revert PR -> approval and CI -> merge -> sync confirmed, each step recorded and compensable. A deny sync
    window pauses the saga (the job comes back in a minute); a failed step runs the compensations in reverse."""
    cfg = config_mod.effective()
    finding = inc["attribution"].get("finding") or {}
    # One repository per incident, named once and stored: incident ids restart after a demo reset, so the id alone
    # could reopen an older incident's repository with different history.
    inc.setdefault("gitops_repo", str(git_pr.DATA_DIR / f'{inc["id"]}-{uuid.uuid4().hex[:8]}'))
    port = git_pr.LocalGitRemediation(inc["gitops_repo"])
    port.seed(finding, gitops.list_git_records(inc["bundle"]["config_revisions"], finding))
    ctx = {"action": action, "finding": finding, "env": _env(inc, cfg), "approvals": inc["approvals"],
           "revert": inc["gitops"]["revert"], "gitops": inc["gitops"], "done": inc.setdefault("saga_done", {}).setdefault(action["id"], {}),
           "verify": lambda ctx: {"deferred": True, "reason": "the Verify stage checks cause and symptom with the hold period"}}
    record = saga.run_remediation(port, ctx)
    inc["saga"] = {k: v for k, v in record.items()}
    for step in record["steps"]:
        store.add_event(conn, inc["id"], "saga_step", job["payload"]["actor"], job["payload"]["role"],
                        f'{step["step"]}: {step["status"]} ({step["reason"]})', step, inc["scenario_now"])
    for comp in record.get("compensations", []):
        store.add_event(conn, inc["id"], "saga_compensated", SYSTEM, None, f'compensated {comp["step"]}: {comp["reason"]}', comp, inc["scenario_now"])
    if record["status"] == "paused":
        # A deny sync window: the revert is merged but cannot sync yet. Automation stops here and a human decides
        # whether to wait for the window to end or to sync manually; nothing retries in a loop.
        reason = record["steps"][-1]["reason"]
        _transition(conn, inc, "ESCALATED", SYSTEM, None, f"Git revert merged; saga paused at sync: {reason}")
        return {"paused": True, "reason": reason}
    if record["status"] != "completed":
        _transition(conn, inc, "ESCALATED", SYSTEM, None, f'Git remediation saga {record["status"]}; compensations ran in reverse')
        return {"saga": record["status"]}
    return _execute_effect(conn, inc, action | {"args": {"set": record_set(inc)}}, job["payload"]["actor"], job["payload"]["role"])


def record_set(inc: dict) -> dict:
    """The field values the merged revert put back (a field-level patch keeps later emergency fields untouched)."""
    return dict(inc["gitops"]["revert"].get("set") or {})


def send_notification(conn, job: dict) -> dict:
    """Notification adapter (simulated): pages the on-call human. Recorded so the audit shows who was told and when."""
    note = f'on-call paged for {job["incident_id"]} (simulated notification adapter): {job["payload"]["reason"][:200]}'
    store.add_event(conn, job["incident_id"], "notification_sent", "notifier", None, note, {"channel": "simulated"}, None)
    return {"sent": True}


def expire_approval(conn, job: dict) -> dict:
    """An approval request that times out escalates; it never auto-approves (R15)."""
    inc = _load(conn, job["incident_id"])
    primary = ((inc.get("plan") or {}).get("actions") or [{}])[0]
    approved = any(a.get("action_id") == primary.get("id") and a.get("decision") == "approve" for a in inc["approvals"])
    if inc["status"] != "AWAITING_APPROVAL" or approved:
        return {"skipped": "already decided"}
    _transition(conn, inc, "ESCALATED", SYSTEM, None,
                f'no human approved {primary.get("id")} within {job["payload"]["minutes"]} min; escalated, never auto-approved')
    store.save_incident(conn, inc)
    return {"escalated": True}


def _execute_effect(conn, inc: dict, action: dict, actor: str, role: str | None) -> dict:
    """Simulated cluster adapter: set the fields, record before/after values. Then VERIFYING."""
    f = inc["attribution"].get("finding") or {}
    live = inc.setdefault("live_config", {x["field"]: x["current_value"] for x in f.get("fields", [])})
    before = dict(live)
    for field, value in (action["args"].get("set") or {}).items():
        live[field] = value
    if action["action"] == "quarantine" and f.get("pod"):
        live[f'endpoints.{f["pod"]}'] = "removed"
    outcome = {"action_id": action["id"], "action": action["action"], "target": action["target"], "channel": action["channel"],
               "before": before, "after": dict(live), "actor": actor, "evidence": [e["id"] for e in inc["attribution"]["evidence"]], "simulated": True}
    inc["executions"].append(outcome)
    store.add_event(conn, inc["id"], "action_executed", actor, role,
                    f'{action["id"]} {action["action"]} {action["target"]} via {action["channel"]} (simulated cluster): {before} -> {dict(live)}', outcome, inc["scenario_now"])
    _transition(conn, inc, "VERIFYING", actor, role, "waiting to observe the indicator recover")
    return outcome


def verify(incident_id: str, actor: str, role: str) -> dict:
    cfg = config_mod.effective()
    with store.transaction() as conn:
        inc = _load(conn, incident_id)
        _authorise(cfg, role, "verify")
        if inc["status"] != "VERIFYING":
            raise ApiError(409, "WRONG_STATUS", f"verification runs in VERIFYING; incident is {inc['status']}", f"current status: {inc['status']}")
        f = inc["attribution"].get("finding") or {}
        bad = {x["field"]: x["current_value"] for x in f.get("fields", [])}
        good = {x["field"]: x["previous_value"] for x in f.get("fields", [])}
        if f.get("prior_value_invalid"):
            # The prior revision itself is broken (H): the healthy reference is the value an operator sets in config.
            good = {k: cfg["simulator"]["healthy_reference_value"] for k in good}
        obs = observe(inc, cfg)
        live = inc.get("live_config", {})
        observed = obs["indicator"]["error_ratio"] or 0
        if f.get("kind") == "routing_subset":
            # Fall back: canary weight 0 sends every request to the stable subset, so the post window is the stable subset's own rate.
            stable = [g for g in inc["groups"] if not g["is_canary"]]
            total, errors = sum(g["count"] for g in stable), sum(g["count"] for g in stable if g["error"])
            cause_removed = str(live.get("canary_weight_percent")) == "0"
            ratio = errors / total if cause_removed and total else observed
            note = (f"canary weight 0: all traffic on the stable subset, which failed {errors} of {total} requests in the same window"
                    if cause_removed else "the canary subset still receives traffic")
        elif f.get("kind") == "cause_removed_symptom_persists":
            # M: the revert already removed the cause (measured on the fixture). After shedding, the post window is
            # simulated at the healthy baseline: the fixtures hold no data after a load-shedding step.
            cause_removed = True
            shed = "local_rate_limit.shed_fraction" in live
            ratio = cfg["simulator"]["baseline_error_ratio"] if shed else observed
            note = "load shedding applied; post window simulated at the baseline" if shed else "no load shedding applied yet"
        elif f.get("kind") == "workload_health":
            # Quarantine: the crash-looping replica leaves the endpoints; the Ready replicas serve its share.
            cause_removed = live.get(f'endpoints.{f.get("pod")}') == "removed"
            ratio = cfg["simulator"]["baseline_error_ratio"] if cause_removed else observed
            note = (f'{f.get("pod")} removed from endpoints; the remaining Ready replicas serve its traffic at the baseline error ratio'
                    if cause_removed else f'{f.get("pod")} still receives traffic')
        else:
            ratio, note = simulator.error_ratio(live, bad, good, observed, cfg["simulator"]["baseline_error_ratio"])
            cause_removed = all(live.get(k) == v for k, v in good.items()) if good else False
        post = simulator.post_window(ratio, obs["indicator"]["total"])
        objective = obs["objective"]
        burn = slo.burn_factor(post["error_ratio"], objective)
        symptom_resolved = burn < 1.0
        result = {"cause_removed": cause_removed, "symptom_resolved": symptom_resolved, "post_window": post, "post_burn": round(burn, 3),
                  "hold_seconds": cfg["simulator"]["hold_seconds"], "simulator_note": note, "simulated": True, "by": actor}
        if cause_removed and symptom_resolved:
            inc["verification"] = result
            store.add_event(conn, inc["id"], "recovery_verified", actor, role,
                            f'cause removed and symptom resolved: post-action error ratio {post["error_ratio"]:.3%}, burn {burn:.2f}x over a {cfg["simulator"]["hold_seconds"]} s hold (simulated)', result, inc["scenario_now"])
        else:
            inc["verification_failures"] += 1
            reason = f'cause removed: {cause_removed}; symptom resolved: {symptom_resolved} (post burn {burn:.1f}x; {note})'
            store.add_event(conn, inc["id"], "verification_failed", actor, role, reason, result, inc["scenario_now"])
            _transition(conn, inc, "PLANNING", actor, role, f"recovery not observed: {reason}")
            _transition(conn, inc, "ESCALATED", SYSTEM, None,
                        "no further automatic rung after a failed remediation; escalating with the evidence bundle instead of retrying",
                        {"evidence_bundle": [e["id"] for e in inc["attribution"]["evidence"]], "executions": inc["executions"], "verification": result})
            store.add_event(conn, inc["id"], "incident_escalated", SYSTEM, None, "failed remediation escalated (no loop)", {}, inc["scenario_now"])
        store.save_incident(conn, inc)
    run_inline_jobs()
    return view(incident_id)


def close(incident_id: str, actor: str, role: str, note: str) -> dict:
    cfg = config_mod.effective()
    with store.transaction() as conn:
        inc = _load(conn, incident_id)
        _authorise(cfg, role, "close")
        if not inc.get("verification"):
            store.add_event(conn, inc["id"], "closure_refused", actor, role, "closure refused: no recorded verification", {}, inc["scenario_now"])
            raise ApiError(409, "VERIFICATION_MISSING", "a verified recovery must be recorded before closure", f'incident is {inc["status"]}')
        obs = observe(inc, cfg)
        consumed = obs["budget"]["consumed_fraction"]
        inc["closure"] = {"by": actor, "role": role, "note": note, "budget_consumed_fraction": consumed, "objective": obs["objective"],
                          "budget_consumed_failures": obs["budget"]["consumed_failures"], "recovery": inc["verification"]}
        _transition(conn, inc, "RESOLVED", actor, role,
                    f'closed by {actor}: {note}; error budget consumed {consumed:.2%} ({obs["budget"]["consumed_failures"]:,} of {obs["budget"]["allowed_failures"]:,} allowed failures)',
                    inc["closure"])
        store.save_incident(conn, inc)
    run_inline_jobs()
    return view(incident_id)


def change_config(key: str, value, actor: str, role: str) -> dict:
    cfg = config_mod.effective()
    _authorise(cfg, role, "kill_switch" if key == "kill_switch" else "change_config")
    allowed = set(config_mod.RUNTIME_KEYS) | {f'exclusion:{e["id"]}' for e in cfg["exclusions"]}
    if key not in allowed:
        raise ApiError(422, "UNKNOWN_SETTING", f"{key} cannot be changed at runtime", "allowed: " + ", ".join(sorted(allowed)))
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
    run_inline_jobs()
    return config_mod.effective()


def _check_setting(key: str, value, cfg: dict):
    """Return the value to store for a runtime setting, or raise 422 naming what is allowed. A bad value is refused
    here, before it is stored, because a stored bad value would break every later read of the configuration."""
    def refuse(code: str, message: str):
        raise ApiError(422, code, message, "field: value")

    def number(low: float, high: float) -> float:
        if isinstance(value, bool) or attribution_mod._num(value) is None:
            refuse("INVALID_VALUE", f"{key} must be a number")
        parsed = float(value)
        if parsed != parsed or parsed < low or parsed > high:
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
        return one_of(["rules", "llm", "fault"])
    if key == "kill_switch" or key.startswith("exclusion:"):
        if not isinstance(value, bool):
            refuse("INVALID_VALUE", f"{key} must be true or false")
    return value


def _reevaluate_waiting(actor: str, role: str) -> None:
    """After the operator changes the autonomy level, every held incident runs its safety chain again. An action
    that was held at L2 may now run at L3 without a human (statement section 20: "the same action held at L2 and
    executed at L3 after the operator changes the level"). Nothing else changes: the other guards still apply."""
    cfg = config_mod.effective()
    for row in store.list_incident_rows():
        if row["status"] != "AWAITING_APPROVAL":
            continue
        if (store.read_incident(row["id"]) or {}).get("taken_over_by"):
            continue  # a human owns it: the agent does not act on it at any level
        with store.transaction() as conn:
            inc = _load(conn, row["id"])
            primary = inc["plan"]["actions"][0]
            env = _env(inc, cfg)
            verdict = safety.run_chain(primary, inc["attribution"].get("finding") or {}, env, inc["approvals"])
            inc["chain"][primary["id"]] = verdict
            store.add_event(conn, inc["id"], "plan_reevaluated", actor, role,
                            f'{primary["id"]} re-checked at autonomy {env["autonomy_level"]}: {verdict["verdict"]}', {}, inc["scenario_now"])
            # Only actions the guards allow with no human approval run on their own. An action a human approved but
            # did not execute stays with that human: raising autonomy must not press Execute for them.
            on_its_own = verdict["verdict"] == "allowed" and "approved_by" not in verdict
            if on_its_own and _within_action_budget(conn, cfg):
                _transition(conn, inc, "EXECUTING", "auto-agent", None,
                            f'{primary["id"]} allowed by every guard at autonomy {env["autonomy_level"]}')
                _dispatch(conn, inc, primary, "auto-agent", None)
            store.save_incident(conn, inc)


def _record_objective_change(actor: str, role: str) -> None:
    """R1: the indicator is recomputed from stored counts, never re-ingested; each open incident records the new burn."""
    cfg = config_mod.effective()
    for row in store.list_incident_rows():
        if row["status"] == "RESOLVED":
            continue
        with store.transaction() as conn:
            inc = _load(conn, row["id"])
            obs = observe(inc, cfg)
            store.add_event(conn, inc["id"], "indicator_computed", actor, role,
                            f'objective {obs["objective"]}: {_percent(obs["indicator"]["error_ratio"], 3)} failed, '
                            f'tier firing: {obs["ladder"]["highest_tier_firing"] or "none"} (recomputed from stored counts)',
                            {"objective": obs["objective"]}, inc["scenario_now"])
            if inc.get("attribution") and row["status"] != "DETECTED":
                # Severity is computed from the burn, so it follows the objective; a change is its own audit event.
                _set_severity(conn, inc, obs)
                store.save_incident(conn, inc)


def _within_action_budget(conn, cfg: dict) -> bool:
    """Per-hour cap on actions the agent executes on its own (R16 budget guardrail)."""
    limit = cfg["agent"]["max_actions_per_hour"]
    return store.count_recent_events(conn, "action_executed", "auto-agent", 3600) < limit


def view(incident_id: str) -> dict:
    inc = store.read_incident(incident_id)
    if not inc:
        raise ApiError(404, "UNKNOWN_INCIDENT", f"incident {incident_id} not found", "no identifier was substituted")
    cfg = config_mod.effective()
    inc["observe"] = observe(inc, cfg)
    if advanced.is_advanced(inc):
        inc["impact"] = advanced.impact(inc)
    else:
        inc["impact"] = {
            "blast_radius": impact.blast_radius(inc["attribution"], inc["observe"]["routes"], inc["bundle"]["context"].get("edge_path", []),
                                                inc["bundle"]["context"].get("services", [])),
            "retries": impact.retry_numbers(inc["groups"], inc["bundle"].get("metric_series", []), inc["observe"].get("indicator")),
        }
    inc["autonomy_level"] = config_mod.autonomy_level(cfg)
    inc["history"] = store.history(incident_id)
    steps = [e["data"] for e in inc["history"] if e["event_type"] == "agent_step"]
    if steps:
        # The trajectory is a projection of the event stream, not a copy kept in the record.
        inc["ai"]["trajectory"] = steps
    return inc
