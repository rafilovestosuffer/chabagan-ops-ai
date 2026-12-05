"""Part II scenarios (I-Q and the fixture variants) in the same incident lifecycle as Part I: the 72 h counters are
evaluated by the R8 evaluator (Observe) and the changes from four sources are ranked by mechanism (Attribute)."""

from __future__ import annotations

import copy
import re
from functools import lru_cache

from app import config as config_mod
from app.adapters import advanced as advanced_fixtures
from app.domain import changes, recovery, slo72
from app.domain.changes import common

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
    attribution = _calibrate(_mark_already_reverted(changes.analyse(bundle)))
    _note_recovered(attribution, load_doc(name), bundle, cfg)
    _add_intake_gaps(attribution, bundle.get("intake_gaps") or [])
    del bundle["counters"]
    return {
        "scenario": name, "title": bundle.get("title"), "reading": reading, "status": "DETECTED", "source": FORMAT,
        "fixture": name, "service": find_entry_service(load_doc(name), cfg["slo"]["service"]), "scenario_now": bundle["context"]["decision_time"],
        "observed_minutes": None, "groups": [], "bundle": bundle, "edits": applied, "approvals": [], "executions": [],
        "verification": None, "verification_failures": 0, "closure": None, "corrections": [], "attribution": attribution,
    }


def find_entry_service(doc: dict, configured: str) -> str:
    """Return the user-facing service the SLO is measured on: the configured name when the counters carry it, else the
    service that receives traffic but is never called by another workload (the data names it, so renamed fixtures work)."""
    destinations: set[str] = set()
    called: set[str] = set()
    for series in doc.get("counters") or []:
        labels = series.get("labels") or {}
        target = labels.get("destination_service")
        if not target:
            continue
        if labels.get("reporter") == "destination":
            destinations.add(target)
        if labels.get("source_workload") and labels["source_workload"] != target:
            called.add(target)
    if configured in destinations:
        return configured
    entries = sorted(destinations - called)
    if entries:
        return entries[0]
    return configured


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
                later = common.instant(c["at"]) > common.instant(finding["at"])
                if same_place and later and f["current_value"] == cause_field["previous_value"] and not _is_reapplied(att, c, cause_field):
                    return c
    return None


def _is_reapplied(att: dict, revert: dict, cause_field: dict) -> bool:
    """True when a change after the revert sets the field away from the restored value again (the cause is live)."""
    for c in att.get("candidates", []):
        if c is revert or c.get("object") != revert["object"] or common.instant(c["at"]) <= common.instant(revert["at"]):
            continue
        for f in c["fields"]:
            if f["field"] == cause_field["field"] and f["current_value"] != cause_field["previous_value"]:
                return True
    return False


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


def _note_recovered(att: dict, doc: dict, bundle: dict, cfg: dict) -> None:
    """R12: when the revert removed the cause AND the errors stopped by the end of the hold, the incident must not
    say "symptom persists"; the statement and gaps say the symptom resolved (no load shedding is proposed)."""
    finding = att.get("finding") or {}
    if finding.get("kind") != "cause_removed_symptom_persists":
        return
    service = find_entry_service(doc, cfg["slo"]["service"])
    check = recovery.verify_after_revert(doc, bundle, finding, service, cfg["slo"]["objective"],
                                         cfg["recovery"]["hold_minutes"])
    if check.get("verdict") != "recovered":
        return
    finding["symptom_resolved"] = True
    finding["statement"] = (f'{finding["change_event"]} was already reverted by {finding["already_reverted_by"]}; '
                            f'the cause is removed and the symptom resolved ({check["symptom_reason"]}). Close after review.')
    att["gaps"] = [g for g in att.get("gaps", []) if "symptom persists" not in g]


COMMIT_ID = re.compile(r"[0-9a-f]{7,40}")


def _add_intake_gaps(att: dict, intake: list[str]) -> None:
    """Show what the loader could not read, and send the incident to review when it concerns the blamed change or the
    blamed git change has no commit id (it cannot be reverted by id)."""
    finding = att.get("finding") or {}
    concerns: list[str] = []
    if finding.get("source") == "git" and not COMMIT_ID.fullmatch(str(finding.get("change_event") or "")):
        concerns.append("the git record has no commit id; it cannot be reverted by id, manual review")
    keys = [str(finding.get(k)) for k in ("change_event", "change_id", "at") if finding.get(k)]
    keys += [str(f.get("field")) for f in finding.get("fields") or [] if f.get("field")]
    for text in intake:
        att.setdefault("missing", []).append({"kind": "intake", "detail": text})
        if any(k in text for k in keys):
            concerns.append(f"intake problem on the blamed change: {text}")
    att["gaps"] = att.get("gaps", []) + [g for g in intake if g not in concerns] + concerns
    if concerns and att.get("status") == "attributed":
        att["status"], att["confidence"] = "correlated", "low"


def _blind_spots(att: dict) -> list[str]:
    """The missing evidence that leaves an attribution unconfirmed: a scrape gap over the change-to-onset period, or
    neither traces nor logs to corroborate the failing call."""
    missing = att.get("missing") or []
    kinds = {m.get("kind") for m in missing}
    found: list[str] = []
    for m in missing:
        if m.get("kind") == "scrape_gap" and m.get("covers_change_or_onset"):
            found.append(m["detail"])
    if {"traces", "logs"} <= kinds:
        found.append("no traces and no logs: nothing corroborates the failing call")
    return found


def _calibrate(att: dict) -> dict:
    """Statement 21 row P: when evidence is missing over the change, the change may still be named, but not
    confidently; the incident goes to review with the missing items shown."""
    spots = _blind_spots(att)
    if not spots or att.get("status") != "attributed":
        return att
    att["status"], att["confidence"] = "correlated", "low"
    att["gaps"] = att.get("gaps", []) + [f"needs review, evidence missing: {s}" for s in spots]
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
        "sli_summary": _summarise_slis(inc, result, firing),
    }


def _summarise_slis(inc: dict, result: dict, firing: list[dict]) -> str:
    """One sentence for severity: whether the latency SLI fires (with its burn and threshold) and whether
    availability fires (statement 21 row N: latency fires, availability does not)."""
    finding = (inc.get("attribution") or {}).get("finding") or {}
    parts = [_describe_latency_sli(result.get("latency") or {}, finding.get("routes") or [])]
    if firing:
        parts.append(f"availability fires (tier {firing[0]['tier']}, long burn {firing[0]['long_burn']:.1f}x)")
    else:
        parts.append("availability does not fire (below every tier)")
    return "; ".join(p for p in parts if p)


def _describe_latency_sli(lat: dict, routes: list[str]) -> str:
    """The latency SLI on the same four-tier ladder as availability: the highest tier that fires, or, when no pair
    fires, any short window already at its factor. Never 'does not fire' while a window is at a factor."""
    if not lat.get("available"):
        return ""
    where = f" on {', '.join(routes)}" if routes else ""
    rows = lat.get("tiers") or []
    firing = [t for t in rows if t.get("firing_now")]
    if firing:
        t = firing[0]
        return (f"latency SLI fires (tier {t['tier']}: {t['long_window']} burn {t['long_burn']:.1f}x and "
                f"{t['short_window']} burn {t['short_burn']:.1f}x >= {t['factor']:g}x; threshold "
                f"{lat['threshold_ms']:g} ms){where}")
    first = rows[0] if rows else {}
    short, long = first.get("short_burn") or 0.0, first.get("long_burn") or 0.0
    if short > 1.0 and long > 1.0:
        # Out of its objective on both the short and the long window now: the latency SLI fires (statement row N),
        # even before a paging pair is reached (an incident 30 minutes old cannot fill a 1 h window at 14.4x).
        paired = next((t for t in rows if (t.get("short_burn") or 0) >= t["factor"]), None)
        page = (f"; no paging tier has paired yet (tier {paired['tier']} needs {paired['factor']:g}x over "
                f"{paired['long_window']}, now {paired.get('long_burn') or 0:.1f}x)") if paired else "; below every paging tier"
        return (f"latency SLI fires (out of its objective now: burn {short:.1f}x over {first['short_window']} and "
                f"{long:.1f}x over {first['long_window']}; threshold {lat['threshold_ms']:g} ms){where}{page}")
    return f"latency SLI does not fire (threshold {lat['threshold_ms']:g} ms, every window below its factor){where}"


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
        "blast_radius": {"scope": finding.get("scope") or ("routes" if routes else "service"), "call_path": path, "routes": routes,
                         "user_visible_requests": 0, "user_visible_errors": 0, "pod": finding.get("pod"),
                         "not_affected": "only services on the evidence path are counted"},
        "retries": {"attempts": 0, "requests": 0, "retries": 0, "failed_attempts": 0, "failed_requests": 0,
                    "internal_error_rate": 0.0, "user_visible_error_rate": 0.0, "rate_ratio": None,
                    "attempts_per_failed_request": None, "load_amplification": None, "counters": {},
                    "note": "the 72 h counters carry no retry series; amplification cannot be measured here"},
    }
