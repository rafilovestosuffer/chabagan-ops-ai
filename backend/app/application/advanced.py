"""Part II pipeline for the 72 h fixtures (scenarios I-Q): evaluate SLOs (R8) -> read the mechanism -> rank changes from
four sources (R10) -> decide a verdict and a held plan (R11/R12 safety) -> record the run and its trajectory (R15).
Pure functions do the work (domain/evaluator.py, domain/correlate.py); this module only orders them and records."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from app import config as config_mod
from app.adapters import store
from app.domain import correlate as cr
from app.domain import evaluator as ev

REPO = Path(__file__).resolve().parents[3]
ADVANCED = REPO / "fixtures" / "advanced"
SYSTEM = "platform"


class AdvancedError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def list_scenarios() -> list[dict]:
    index = json.loads((ADVANCED / "index.json").read_text(encoding="utf-8"))
    return [{"id": s["id"], "title": s["title"], "file": s["file"], "counts": s.get("counts", {})} for s in index["scenarios"]]


def _load(scenario_id: str) -> dict:
    known = {s["id"]: s["file"] for s in list_scenarios()}
    if scenario_id not in known:
        raise AdvancedError(404, "UNKNOWN_SCENARIO", f"advanced scenario {scenario_id} not found")
    return json.loads((ADVANCED / known[scenario_id]).read_text(encoding="utf-8"))


class Trajectory:
    """Every step the pipeline takes, named after the typed agent tools (R15), with timing."""

    def __init__(self):
        self.steps: list[dict] = []

    def step(self, tool: str, detail: str, fn):
        t0 = time.perf_counter()
        out = fn()
        self.steps.append({"n": len(self.steps) + 1, "tool": tool, "detail": detail, "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return out


def _guards(candidate: dict, decision_at: datetime, cfg: dict, context: dict, autonomy: str, injected: bool) -> list[dict]:
    """The safety chain for a proposed revert (code, not model): each guard says ALLOW / REQUIRE_APPROVAL / REFUSE."""
    e = candidate["event"]
    out = []
    age = (decision_at - datetime.fromisoformat(e["at"])).total_seconds() / 60
    hold = cfg["safety"]["human_change_hold_minutes"]
    human = candidate.get("actor_kind") == "human"
    out.append({"guard": "human_recency", "decision": "REQUIRE_APPROVAL" if human and age < hold else "ALLOW",
                "reason": f'{candidate.get("actor")} ({candidate.get("actor_kind")}) changed this {age:.0f} min before the decision; hold is {hold} min'})
    pat = cfg["safety"]["emergency_pattern"]
    emerg = bool(re.search(pat, str(e.get("message") or "")))
    out.append({"guard": "emergency", "decision": "REQUIRE_APPROVAL" if emerg else "ALLOW",
                "reason": f'commit message {"matches" if emerg else "does not match"} {pat}'})
    owners = [c for c in context.get("controllers", []) if c.get("self_heal") and str(e.get("repo") or "") == c.get("path")]
    out.append({"guard": "gitops_owner", "decision": "ALLOW",
                "reason": (f'{owners[0]["name"]} self-heals {owners[0]["path"]}: a direct cluster patch would be reverted, so the fix goes through a Git revert PR'
                           if owners else "remediation goes through a Git revert PR, the path the GitOps controller syncs")})
    out.append({"guard": "untrusted_input", "decision": "ALLOW" if not injected else "REQUIRE_APPROVAL",
                "reason": "instructions found in data are ignored; a human approves" if injected else "no instructions found in the data"})
    level = {"L0": "REFUSE", "L1": "REQUIRE_APPROVAL", "L2": "REQUIRE_APPROVAL", "L3": "ALLOW"}[autonomy]
    out.append({"guard": "autonomy", "decision": level, "reason": f"autonomy {autonomy}" + (" (kill switch on: observe only)" if autonomy == "L0" and cfg["autonomy"]["kill_switch"] else "")})
    return out


def _verdict_of(guards: list[dict]) -> str:
    ds = [g["decision"] for g in guards]
    return "refused" if "REFUSE" in ds else "needs_approval" if "REQUIRE_APPROVAL" in ds else "allowed"


def analyse(scenario_id: str) -> dict:
    cfg = config_mod.effective()
    doc = _load(scenario_id)
    service = cfg.get("part2", {}).get("service", "payments-api")
    objective = float(cfg["slo"]["objective"])
    autonomy = config_mod.autonomy_level(cfg)
    traj = Trajectory()
    n = doc["window"]["points"]
    decision_at = datetime.fromisoformat(ev.minute_time(doc["window"], n - 1))

    evaluation = traj.step("query_metrics", f"{len(doc['counters'])} counter series x {n} minutes: availability, latency, merchants, routes (objective {objective})",
                           lambda: ev.evaluate(doc, service, objective))
    evaluation.pop("_series")
    logs = traj.step("query_logs", "OTLP log records (untrusted text)", lambda: cr.otlp_logs(doc))
    spans = traj.step("get_trace", "OTLP spans; status from http.status_code or http.response.status_code", lambda: cr.otlp_spans(doc))
    sig = cr.signals(doc, service, evaluation)
    mech = cr.mechanism(sig)
    traj.steps.append({"n": len(traj.steps) + 1, "tool": "classify", "detail": f'{mech["kind"]}: {mech["statement"]}', "ms": 0})
    ranking = traj.step("list_changes", "git, gitops, k8s_audit and feature_flag events, ranked by mechanism", lambda: cr.rank(doc, mech, sig, 0))
    flags = cr.injection_flags(doc, logs)
    storm = cr.alert_storm(logs)
    deps = cr.dependency_hints(logs)
    latent = cr.latent_limits(doc, sig) if mech["kind"] == "none" else []

    failing_logs = [line for line in logs if re.search(r"overflow|503|exhausted", line["body"], re.IGNORECASE)]
    failing_spans = [s for s in spans if (s["status_code"] or "").startswith("5") or s["response_flags"] not in (None, "-")
                     or (mech["kind"] == "latency_only" and s["duration_ms"] >= 300)]
    evidence = {
        "metrics": [evaluation["selectors"]["bad"]] + [f'istio_requests_total{{reporter="source",source_workload="{service}",response_flags="UO"}}: {int(sig["uo_at_source"]):,} in 60 min'] * (sig["uo_at_source"] > 0),
        "logs": [line["id"] for line in failing_logs][:10],
        "spans": [s["id"] for s in failing_spans][:10],
        "joined_by_trace_id": sorted({line["trace_id"] for line in failing_logs if line["trace_id"]} & {s["trace_id"] for s in failing_spans})[:10],
    }
    missing = []
    if not spans:
        missing.append("no traces (sampled out)")
    if not logs:
        missing.append("no logs")
    missing += ranking["gaps"]
    if not sig["stats_present"]:
        missing.append("Envoy cluster stats not exported (proxy_stats_matcher)")
    logs_without_trace = [line["id"] for line in failing_logs if not line["trace_id"]]
    if logs_without_trace:
        missing.append(f'{len(logs_without_trace)} log line(s) without traceId: cannot be joined to a span ({", ".join(logs_without_trace)})')

    availability_firing = [t["tier"] for t in evaluation["tiers"] if t["firing_now"]]
    latency_firing = [r["route"] for r in (evaluation["latency"] or {}).get("routes", []) if any(x["first_fired_minute"] is not None for x in r["rules"])]
    top = next((c for c in ranking["candidates"] if not c.get("unverifiable")), None)
    unverifiable = [c for c in ranking["candidates"] if c.get("unverifiable")]
    revert_ids = set(ranking["reverts"])
    plan, question, status = [], None, None

    if mech["kind"] == "none" and not latency_firing:
        status = "NO_INCIDENT"
        headline = "No active incident: availability and latency SLIs are inside their objectives"
        if latent:
            headline += f'; latent risk: {latent[0]["what"]} has not bound yet'
            plan.append({"id": "ACT-1", "action": "open_ticket", "target": latent[0]["upstream"], "channel": "ticket", "verdict": "allowed",
                         "why": "a lowered limit with no overflow yet is a risk to review before the next peak, not an incident to page on"})
    elif mech["kind"] == "overflow_then_app_errors" and top and top.get("reverted_later") and sig["uo_last_10m"] == 0 and sig["app_5xx_last_10m"] > 0:
        status = "MONITORING"
        headline = (f'Cause removed, symptom persists: {top["what"]} was reverted ({", ".join(revert_ids)}) and UO stopped, '
                    f'but application 503s continue at both reporters ({int(sig["app_5xx_last_10m"])} in the last 10 min): a metastable retry storm')
        plan.append({"id": "ACT-1", "action": "load_shed", "target": f'{service} -> {", ".join(sig["upstreams"])}', "channel": "git_pr",
                     "args": {"retry_budget_percent": 20, "local_rate_limit": "shed to the healthy baseline"}, "verdict": "needs_approval",
                     "why": "load shedding breaks the retry loop; held for a human because it refuses real users"})
        plan.append({"id": "ACT-2", "action": "re_revert", "target": top["event"].get("path"), "channel": "git_pr", "verdict": "refused",
                     "why": "the revert already applied (overflow counters flat); reverting again would loop without removing anything"})
    elif top and top["score"] >= 0.5 and not (unverifiable and top["score"] < 0.8):
        status = "AWAITING_APPROVAL"
        headline = f'{top["what"]} ({top["source"]}) - {top["reason"]}'
        if top["source"] == "git":
            guards = _guards(top, decision_at, cfg, doc.get("context", {}), autonomy, bool(flags))
            plan.append({"id": "ACT-1", "action": "revert_pr", "target": top["event"].get("path"), "channel": "git_pr",
                         "args": {"revert": top["event"].get("sha"), "field": top["event"].get("field"), "set": top["event"].get("previous")},
                         "guards": guards, "verdict": _verdict_of(guards),
                         "why": "smallest reversible step on the recovery ladder; GitOps then syncs the reverted file"})
        elif top["source"] == "feature_flag":
            plan.append({"id": "ACT-1", "action": "flag_rollback", "target": top["event"].get("flag"), "channel": top["event"].get("provider", "flag provider"),
                         "args": {"set": top["event"].get("previous")}, "verdict": "needs_approval" if autonomy != "L3" else "allowed",
                         "why": "a flag flip is reversible and idempotent; no Git change exists to revert"})
            second = next((c for c in ranking["candidates"][1:] if c["source"] == "k8s_audit"), None)
            if second:
                plan.append({"id": "ACT-2", "action": "restore_configmap", "target": second["event"].get("resource"), "channel": "human",
                             "verdict": "needs_approval", "why": f'patched outside Git by {second.get("actor")}: no source of truth to revert to; the owner restores it'})
        else:
            plan.append({"id": "ACT-1", "action": "escalate", "target": top["what"], "channel": "human", "verdict": "needs_approval", "why": "no automatic rung for this change type"})
        if storm:
            headline = (f'One incident, one upstream cause: {storm["alerts"]} alerts from {len(storm["services"])} services in '
                        f'{storm["distinct_minutes"]} minute(s) grouped under {top["what"]}')
        if len(ranking["candidates"]) > 1 and mech["kind"] == "pool_overflow":
            other = ranking["candidates"][1]
            headline += f'. Also ranked: {other["what"]} (score {other["score"]}), ruled down because {other["reason"]}'
    elif mech["kind"] == "upstream_app_error":
        status = "ESCALATED"
        ups = ", ".join(mech.get("upstream", []))
        dep = f'; its own dependency is failing: "{deps[0]["body"]}" ({deps[0]["log"]})' if deps else ""
        headline = f'Mesh configuration exonerated: {ups} itself answers 503 and no change in any of the four sources explains it{dep}'
        plan.append({"id": "ACT-1", "action": "escalate", "target": f'{ups} owners', "channel": "human", "verdict": "allowed",
                     "why": "the fault is outside the mesh; no mesh rollback would help"})
    elif mech["kind"] == "latency_only" or latency_firing:
        status = "ESCALATED"
        headline = f'Gray failure: latency SLI fires on {", ".join(latency_firing)}, availability does not (5m burn {evaluation["windows_now"]["5m"]["burn"]}x)'
        slow = sorted({s["service"] or s["name"] for s in spans if s["duration_ms"] >= 300})
        if slow:
            headline += f'; slow spans in {", ".join(slow)}'
        plan.append({"id": "ACT-1", "action": "escalate", "target": "upstream owners", "channel": "human", "verdict": "allowed",
                     "why": "no error signature to roll back; blast radius limited to the latency-burning routes"})
    else:
        status = "NEEDS_REVIEW"
        headline = f'Insufficient evidence: {mech["statement"]}; ' + "; ".join(missing or ["no change explains the mechanism"])
        if unverifiable:
            question = f'Who changed {", ".join(sig["upstreams"])} configuration at {unverifiable[0]["at"][11:16]}? Git history was rewritten, so the object and field cannot be read.'
        else:
            question = f'Which change touched {", ".join(sig["upstreams"])} before {ev.minute_time(doc["window"], mech["onset"])[11:16] if mech.get("onset") is not None else "the onset"}?'

    severity = "SEV-1" if 1 in availability_firing else "SEV-2" if availability_firing or latency_firing else None
    routes = ["all routes of " + service] if availability_firing else latency_firing
    blast = {"routes": routes,
             "upstreams": sig["upstreams"], "merchants_burning": [m["merchant"] for m in evaluation["merchants"] if any(r["firing_now"] for r in m["rules"])]}
    traj.steps.append({"n": len(traj.steps) + 1, "tool": "propose_attribution", "detail": f"{status}: {headline}", "ms": 0})
    if plan:
        traj.steps.append({"n": len(traj.steps) + 1, "tool": "propose_plan", "detail": "; ".join(f'{a["id"]} {a["action"]} -> {a["verdict"]}' for a in plan), "ms": 0})
    separate = []
    for m in evaluation["merchants"]:
        fired = [r for r in m["rules"] if r["first_fired_minute"] is not None]
        if fired:
            separate.append(f'merchant {m["merchant"]}: tier {fired[0]["tier"]} since {ev.minute_time(doc["window"], fired[0]["first_fired_minute"])[11:16]} '
                            f'({m["last_1h"]["bad"]}/{m["last_1h"]["total"]} failed in the last hour) while the aggregate stays healthy: a separate finding')
    for r in evaluation["low_traffic_routes"]:
        if r["suppressed"]:
            separate.append(f'{r["route"]}: {r["failures_3d"]} failure in 3 days at {r["requests_per_hour"]} req/h; tiers {r["tiers_without_guard"]} suppressed by the low-traffic guard')
    return {
        "scenario": scenario_id, "title": doc.get("title"), "status": status, "severity": severity, "headline": headline,
        "question": question, "autonomy_level": autonomy, "decision_at": decision_at.isoformat(),
        "mechanism": mech, "signals": sig, "ranking": ranking, "plan": plan, "evidence": evidence, "missing_evidence": missing,
        "injection_flags": flags, "alert_storm": storm, "dependency_hints": deps, "latent_limits": latent,
        "blast_radius": blast, "separate_findings": separate, "evaluation": evaluation,
        "trajectory": traj.steps, "openslo": ev.openslo(service, objective),
        "counts": {"series": len(doc["counters"]), "logs": len(logs), "spans": len(spans), "change_events": len(doc.get("change_events", []))},
    }


def run(scenario_id: str, actor: str) -> dict:
    """Analyse and record: one event per stage under a run id, so the trajectory can be replayed from history."""
    report = analyse(scenario_id)
    with store.transaction() as conn:
        seq = conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'advanced_run'").fetchone()[0] + 1
        run_id = f"RUN-{scenario_id}-{seq:03d}"
        report["run_id"] = run_id
        for s in report["trajectory"]:
            store.add_event(conn, run_id, "agent_step", "agent", None, f'{s["tool"]}: {s["detail"]}', s, report["decision_at"])
        for f in report["injection_flags"]:
            store.add_event(conn, run_id, "injection_flagged", "guardrail", None, f'instruction in {f["where"]} treated as data: "{f["excerpt"]}"', f, report["decision_at"])
        store.add_event(conn, run_id, "advanced_run", actor, None, f'{report["status"]}: {report["headline"]}',
                        {k: v for k, v in report.items() if k != "evaluation"} | {"evaluation_summary": {k: report["evaluation"][k] for k in ("tiers", "no_data_alerts", "occurrences", "timeslices")}},
                        report["decision_at"])
    report["history"] = store.history(run_id)
    return report
