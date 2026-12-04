"""Part II scenarios (I-Q and the fixture variants) in the same incident lifecycle as Part I: the 72 h counters are
evaluated by the R8 evaluator (Observe) and the changes from four sources are ranked by mechanism (Attribute)."""

from __future__ import annotations

import copy
from functools import lru_cache

from app import config as config_mod
from app.adapters import advanced as advanced_fixtures
from app.domain import changes, slo72

FORMAT = "advanced"


def is_advanced(inc: dict) -> bool:
    return inc.get("source") == FORMAT


def scenario_names() -> list[dict]:
    """Every Part II scenario and variant the fixtures folder holds, for the scenario picker."""
    return advanced_fixtures.list_advanced(config_mod.REPO_ROOT)


def scenario_ids() -> set[str]:
    return {entry["id"] for entry in scenario_names()}


def new_incident(name: str, reading: str, cfg: dict, edits: dict, apply_edits) -> dict:
    """Load the fixture, apply any judge rephrasing, rank the changes from the four sources, and return the incident
    record. The 72 h counters are dropped before it is stored: Observe re-reads them from the fixture."""
    bundle = copy.deepcopy(advanced_fixtures.to_bundle(load_doc(name)))
    applied = apply_edits(bundle, edits)
    attribution = _mark_already_reverted(changes.analyse(bundle))
    del bundle["counters"]
    return {
        "scenario": name, "title": bundle.get("title"), "reading": reading, "status": "DETECTED", "source": FORMAT,
        "fixture": name, "service": cfg["slo"]["service"], "scenario_now": bundle["context"]["decision_time"],
        "observed_minutes": None, "groups": [], "bundle": bundle, "edits": applied, "approvals": [], "executions": [],
        "verification": None, "verification_failures": 0, "closure": None, "corrections": [], "attribution": attribution,
    }


def _find_revert(att: dict) -> dict | None:
    """A later change on the same object and field that puts back the value the cause replaced."""
    finding = att.get("finding") or {}
    if finding.get("kind") != "config_change":
        return None
    for cause_field in finding["fields"]:
        for c in att.get("candidates", []):
            if c.get("undone_by"):
                continue  # a fix the controller undid again (Flux) did not remove the cause
            for f in c["fields"]:
                same_place = c["object"] == finding["object"] and f["field"] == cause_field["field"]
                if same_place and f["current_value"] == cause_field["previous_value"] and c["at"] > finding["at"]:
                    return c
    return None


def _mark_already_reverted(att: dict) -> dict:
    """Scenario M: the cause was already reverted and users still fail. A second revert would change nothing, so the
    incident goes to a human as "cause removed, symptom persists" instead of getting a roll-back plan (R12)."""
    revert = _find_revert(att)
    if revert is None:
        return att
    finding = att["finding"]
    finding["kind"] = "cause_removed_symptom_persists"
    finding["already_reverted_by"] = revert["change_event"]
    finding["statement"] = (f'{finding["change_event"]} was already reverted by {revert["change_event"]} at {revert["at"]}, '
                            "but requests still fail: the cause is removed and the symptom persists. "
                            "A second revert would change nothing; the load on the upstream needs a human decision.")
    att["gaps"] = att.get("gaps", []) + ["cause removed, symptom persists: recovery needs load shedding, not another revert"]
    return att


@lru_cache(maxsize=32)
def load_doc(name: str) -> dict:
    """The raw fixture. Cached: a 72 h file is about 400 KB and the console polls every 2 s."""
    return advanced_fixtures.load(config_mod.REPO_ROOT, name)


@lru_cache(maxsize=64)
def _evaluate_cached(name: str, service: str, objective: float, latency_ms: float, latency_objective: float,
                     budgeting: str, slice_threshold: float, reading: str) -> dict:
    cfg = config_mod.effective()
    tiers = config_mod.tiers(cfg, reading)
    return slo72.evaluate(load_doc(name), service, objective, tiers, latency_ms, latency_objective, budgeting, slice_threshold)


def evaluate(inc: dict, cfg: dict) -> dict:
    """R8 evaluation, recomputed from the stored counters whenever the objective changes (never re-ingested)."""
    s = cfg["slo72"]
    return _evaluate_cached(inc["fixture"], inc["service"], cfg["slo"]["objective"], s["latency_threshold_ms"],
                            s["latency_objective"], s["budgeting"], s["slice_threshold"], inc["reading"])


def observe(inc: dict, cfg: dict) -> dict:
    """The Observe view of a 72 h incident, with the keys the shared code (severity, closure, dashboard) reads."""
    result = evaluate(inc, cfg)
    tiers = [_tier_row(t) for t in result["tiers"]]
    firing = [t for t in tiers if t["fires"]]
    pages = [t for t in firing if t["action"] == "page"]
    sli = result["sli"]
    budget = result["budget"]
    return {
        "objective": cfg["slo"]["objective"], "window_days": cfg["slo"]["window_days"], "reading": inc["reading"],
        "prior_period": "measured (72 h of data)", "measured_at": result["service"], "advanced": result,
        "indicator": {"errors": sli["bad"], "total": sli["total"], "error_ratio": sli["error_ratio"],
                      "raw_errors": sli["bad"], "raw_total": sli["total"], "raw_error_ratio": sli["error_ratio"], "rules": []},
        "ladder": {"tiers": tiers, "page": bool(pages), "highest_tier_firing": firing[0]["tier"] if firing else None,
                   "single_window_burn": round(result["burns"][0]["burn"] or 0, 2)},
        "budget": {"consumed_fraction": budget["consumed_fraction"], "remaining_fraction": max(0.0, 1 - budget["consumed_fraction"]),
                   "consumed_failures": budget["bad"], "allowed_failures": round(budget["allowed_bad"])},
        "routes": [], "minutes_to_tier1": None, "side_indicators": [], "metric_path": None, "raw_burn": None,
        "thresholds": [{"tier": t["tier"], "factor": t["factor"]} for t in tiers],
    }


def _tier_row(t: dict) -> dict:
    """One evaluator tier in the row shape the Part I severity rule reads."""
    return {"tier": t["tier"], "long_window": t["long_window"], "short_window": t["short_window"], "factor": t["factor"],
            "long_burn": t["long_burn"] or 0.0, "short_burn": t["short_burn"] or 0.0, "fires": t["firing_now"], "action": t["action"]}


def impact(inc: dict) -> dict:
    """Blast radius from the attribution only: the counters hold no per-request retry data (stated as a gap)."""
    att = inc["attribution"]
    finding = att.get("finding") or {}
    path = [inc["service"]] + ([att["upstream"]] if att.get("upstream") else [])
    routes = finding.get("routes") or []
    return {
        "blast_radius": {"scope": finding.get("scope", "service"), "call_path": path, "routes": routes,
                         "user_visible_requests": 0, "user_visible_errors": 0, "pod": finding.get("pod"),
                         "not_affected": "only services on the evidence path are counted"},
        "retries": {"attempts": 0, "requests": 0, "retries": 0, "failed_attempts": 0, "failed_requests": 0,
                    "internal_error_rate": 0.0, "user_visible_error_rate": 0.0, "rate_ratio": None,
                    "attempts_per_failed_request": None, "load_amplification": None, "counters": {},
                    "note": "the 72 h counters carry no retry series; amplification cannot be measured here"},
    }
