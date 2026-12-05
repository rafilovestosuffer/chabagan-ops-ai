"""Verify after a revert (backend/app/domain/recovery.py): cause removed and symptom resolved recorded separately,
measured with the R8 evaluator's own SLI on the fixture points after the revert (R12, scenario M).

Full Flow (verify_after_revert):
  STEP 1: Find the revert of the cause (a later commit that puts back the value the cause replaced) and its minute
  STEP 2: Cause removed — every failure series that the cause started is flat after the revert
  STEP 3: Symptom resolved — the evaluator's availability SLI over the post-revert points burns below 1x
  STEP 4: Next step — cause removed but symptom persisting gets ONE held load-shedding action (L2), never a
          second revert and never a loop; anything else gets no automatic step
"""

from __future__ import annotations

from app.domain import changes, counters, safety, slo, slo72
from app.domain.changes import common

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

MEASURED_LABEL = "measured on fixture"
SHED_ACTION = "shed_load"
REQUESTS_METRIC = slo72.REQUESTS_METRIC


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def increase_over(series: dict, first: int, last: int) -> float:
    """Return a counter's reset-safe increase over points first..last (inclusive)."""
    totals, _ = counters.running_total(series["values"])
    return totals[last] - totals[max(0, first - 1)]


def describe_labels(series: dict) -> str:
    """Return name{k=v,...} for a reason sentence."""
    parts: list[str] = []
    for key in sorted(series["labels"]):
        parts.append(f'{key}={series["labels"][key]}')
    return f'{series["name"]}{{{",".join(parts)}}}'


def is_failure_series(series: dict) -> bool:
    """Return True for a 5xx request counter or an Envoy overflow counter."""
    if series.get("type") == "gauge":
        return False
    if series["name"] in slo72.OVERFLOW_METRICS:
        return True
    return series["name"] == REQUESTS_METRIC and slo72.is_server_error(series)


def select_failure_series(doc: dict) -> list[dict]:
    """Return every 5xx request series and every Envoy overflow counter: the failure signals of the mesh."""
    found: list[dict] = []
    for series in doc["counters"]:
        if is_failure_series(series):
            found.append(series)
    return found


# --------------------------------------------------------------------
# STEP 1: THE REVERT
# --------------------------------------------------------------------

def find_revert(revisions: list[dict], finding: dict) -> dict | None:
    """Return the first later git change on the cause's object and field that restores the cause's old value."""
    for cause in finding.get("fields") or []:
        for record in revisions:
            same_place = record.get("object") == finding.get("object") and record.get("field") == cause["field"]
            later = common.instant(record.get("at")) > common.instant(finding.get("at"))
            if record.get("source") == "git" and same_place and later and record.get("current") == cause["previous_value"]                     and not is_reapplied(revisions, record, cause["field"], cause["previous_value"]):
                return record
    return None


def is_reapplied(revisions: list[dict], revert: dict, field: str, restored: object) -> bool:
    """Return True when a change after the revert sets the field away from the restored value (the cause is live
    again, so the revert did not remove it)."""
    for record in revisions:
        if record is revert or record.get("object") != revert.get("object") or record.get("field") != field:
            continue
        if common.instant(record.get("at")) > common.instant(revert.get("at")) and record.get("current") != restored:
            return True
    return False


# --------------------------------------------------------------------
# STEP 2: CAUSE REMOVED
# --------------------------------------------------------------------

def classify_signals(doc: dict, onset: int, revert: int, end: int, baseline_minutes: int) -> dict:
    """Split failure series into the cause's signals (flat before onset, rising onset..revert) and new signals
    (flat until the revert, rising after it). Series already rising before onset are background (baseline 500s)."""
    cause: list[dict] = []
    new: list[dict] = []
    for series in select_failure_series(doc):
        baseline = increase_over(series, max(1, onset - baseline_minutes), onset - 1)
        during = increase_over(series, onset, revert - 1)
        after = increase_over(series, revert, end)
        known_after = sum(1 for value in series["values"][revert : end + 1] if counters.is_readable(value))
        row = {"series": describe_labels(series), "labels": dict(series["labels"]), "before_onset": baseline,
               "onset_to_revert": during, "after_revert": after, "samples_after_revert": known_after}
        if baseline == 0 and during > 0:
            cause.append(row)
        elif baseline == 0 and during == 0 and after > 0:
            new.append(row)
    return {"cause": cause, "new": new}


def judge_cause_removed(signals: dict) -> tuple[bool, str]:
    """Return (removed, reason): removed when every signal the cause started is flat after the revert."""
    if not signals["cause"]:
        return False, "no failure series rose with the cause, so its removal cannot be measured"
    still: list[str] = []
    for row in signals["cause"]:
        if row["after_revert"] > 0:
            still.append(f'{row["series"]} +{row["after_revert"]:g}')
    if still:
        return False, "the cause's signals still rise after the revert: " + "; ".join(still)
    return True, f'all {len(signals["cause"])} series the cause started are flat after the revert'


# --------------------------------------------------------------------
# STEP 3: SYMPTOM RESOLVED
# --------------------------------------------------------------------

def measure_post_window(doc: dict, service: str, revert: int, end: int, objective: float) -> dict:
    """Return the availability SLI (the R8 evaluator's own) over points revert..end, with its burn."""
    sli = slo72.build_availability_sli(doc, service)
    bad, total = slo72.window_counts(sli, end, end - revert + 1)
    ratio = bad / total if total else 0.0
    return {"first_point": revert, "last_point": end, "minutes": end - revert + 1,
            "from": slo72.minute_to_iso(doc, revert), "to": slo72.minute_to_iso(doc, end),
            "bad": bad, "total": total, "error_ratio": ratio, "burn": slo.burn_factor(ratio, objective),
            "label": MEASURED_LABEL}


def find_hold_start(window: dict, revert: dict, end: int, hold_minutes: int) -> int:
    """Return the first point of the symptom check: the minute after the revert synced (its commit time when no
    sync is recorded), and never earlier than the last hold_minutes points."""
    synced = changes.minute_of(window, revert.get("synced_at") or revert["at"])
    return min(end, max(synced + 1, end - hold_minutes + 1))


# --------------------------------------------------------------------
# STEP 4: ONE HELD NEXT STEP
# --------------------------------------------------------------------

def find_overloaded_upstream(signals: dict, service: str) -> str | None:
    """Return the dependency whose own 5xx (reporter=destination) started after the revert, named by the data."""
    for row in signals["new"]:
        labels = row["labels"]
        if labels.get("reporter") == "destination" and labels.get("destination_service") != service:
            return labels.get("destination_service")
    return None


def name_verdict(removed: bool, resolved: bool) -> str:
    """Return the verification verdict name the UI shows."""
    if removed and resolved:
        return "recovered"
    if removed:
        return "cause_removed_symptom_persists"
    return "cause_present"


def propose_load_shedding(service: str, upstream: str | None, post: dict, channel: str) -> dict:
    """Return ONE load-shedding action, held for a named human (autonomy shed_load = L2). The shed fraction is the
    measured post-revert error ratio: the share of calls the upstream is failing anyway."""
    target = f"{service} -> {upstream or 'upstream'}"
    shed = round(post["error_ratio"], 4)
    action = {
        "id": "ACT-SHED-1", "ladder_level": "circuit_break", "ladder_position": safety.LADDER.index("circuit_break") + 1,
        "action": SHED_ACTION, "target": target,
        "args": {"local_rate_limit": {"route": target, "shed_fraction": shed,
                                      "basis": f'measured post-revert error ratio {post["error_ratio"]:.2%} ({MEASURED_LABEL})'}},
        "idempotency_class": "idempotent", "reversibility": "reversible: remove the rate limit",
        "blast_radius": f"1 call path: {target}", "channel": channel, "held": True,
        "rationale": (f"cause removed, symptom persists: {upstream or 'the upstream'} stays overloaded after the revert "
                      f"(metastable). Shed about {shed:.1%} of {target} calls so it can drain, instead of a second revert"),
    }
    action["hash"] = safety.action_hash(action)
    return action


def decide_next_step(removed: bool, resolved: bool, service: str, upstream: str | None, post: dict,
                     channel: str) -> tuple[dict | None, str]:
    """Return (next step, reason). Only "removed and not resolved" gets an automatic proposal, and only one."""
    if removed and resolved:
        return None, "cause removed and symptom resolved: nothing more to do"
    if not removed:
        return None, "cause not removed: check that the revert synced; no second revert is proposed automatically"
    if upstream is None:
        return None, ("a different symptom: no dependency of the reverted edge fails after the revert, so shedding load "
                      "on it would not help; open a new incident for the new errors")
    action = propose_load_shedding(service, upstream, post, channel)
    return action, f'one held load-shedding step on {action["target"]} (L2, needs a named approval); no second revert'


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def verify_after_revert(doc: dict, bundle: dict, finding: dict, service: str, objective: float, hold_minutes: int,
                        channel: str = "direct_apply") -> dict:
    """Return cause_removed, symptom_resolved, the measurement behind each, and at most one held next step."""
    window = bundle["window"]
    end = len(doc["counters"][0]["values"]) - 1

    # STEP 1: Find the revert of the cause and its minute
    revert = find_revert(bundle.get("config_revisions") or [], finding)
    if revert is None:
        return {"applies": False, "reason": f'no later commit restores {finding.get("object")}: not a post-revert check'}
    revert_minute = changes.minute_of(window, revert["at"])
    onset_minute = changes.minute_of(window, finding.get("at"))
    if end - revert_minute + 1 < hold_minutes:
        return {"applies": True, "verdict": "hold_incomplete", "cause_removed": None, "symptom_resolved": None,
                "reason": f"only {end - revert_minute + 1} minutes after the revert; the hold needs {hold_minutes}"}

    # STEP 2: Cause removed
    signals = classify_signals(doc, onset_minute, revert_minute, end, hold_minutes)
    removed, cause_reason = judge_cause_removed(signals)

    # STEP 3: Symptom resolved, judged on the end of the hold period after the revert synced (not on an average
    #         that still holds the minutes of the old outage before the sync)
    post = measure_post_window(doc, service, revert_minute, end, objective)
    first = find_hold_start(window, revert, end, hold_minutes)
    hold = measure_post_window(doc, service, first, end, objective)
    blind = [row["series"] for row in signals["cause"] if row["samples_after_revert"] == 0]
    if hold["total"] == 0 or blind:
        # No scrape (or no traffic) after the revert is unknown, never "recovered": flat totals over a gap read as 0.
        missing = f'no samples after the revert for {", ".join(blind)}' if blind else "no requests counted in the hold window"
        return {"applies": True, "verdict": "no_data", "cause_removed": None if blind else removed, "symptom_resolved": None,
                "reason": f"{missing}: cause removal and recovery cannot be judged; keep the incident open"}
    resolved = not slo.reaches(hold["burn"], 1.0)
    symptom_reason = (f'{service} availability at the end of the hold, points {first}-{end} ({hold["minutes"]} min '
                      f'after the sync): {hold["error_ratio"]:.2%} errors, burn {hold["burn"]:.1f}x ({MEASURED_LABEL})')

    # STEP 4: One held next step, never a second revert
    upstream = find_overloaded_upstream(signals, service)
    next_step, step_reason = decide_next_step(removed, resolved, service, upstream, post, channel)
    return {
        "applies": True, "verdict": name_verdict(removed, resolved), "cause_removed": removed, "symptom_resolved": resolved,
        "revert": {"id": revert["id"], "commit": revert["change_event"], "at": revert["at"],
                   "synced_at": revert.get("synced_at"), "author": revert.get("author"), "merged_by": revert.get("merged_by")},
        "cause_reason": cause_reason, "symptom_reason": symptom_reason, "signals": signals, "post_window": post,
        "hold_window": hold,
        "second_revert": {"proposed": False, "why": f'{revert["change_event"]} already restored the field; a second revert changes nothing'},
        "next_step": next_step, "reason": f"{cause_reason}; {symptom_reason}; {step_reason}",
    }
