"""Timing notes (backend/app/domain/changes/notes.py): the sentences that place the failure in time, so nobody
closes an incident on a quiet minute or puts the onset at the first error when latency moved first.

Flow:
  STEP 1: Phases: the first failure class stopped and another carried on (cause removed, symptom persists, M)
  STEP 2: Latency lead: latency degraded before the first error (queueing before overflow, latency-queueing)
  STEP 3: Pauses: errors stopped and came back, with the change events at both edges (gitops-flux-slow)
  STEP 4: Data quality: scrape gaps, and how increases across them are read
"""

from __future__ import annotations

from app.domain.changes import common, signals

MAX_PAUSE_NOTES = 3  # more pauses are one counted line, so a noisy class cannot flood the console

# --------------------------------------------------------------------
# PHASES AND LATENCY LEAD
# --------------------------------------------------------------------


def describe_phases(ctx: dict) -> list[str]:
    """Return a note when the first failure class stopped and a different one carried on (cause removed, symptom
    persists), so the caller does not loop on the original cause."""
    notes: list[str] = []
    classes = ctx["classes"]
    if len(classes) < 2 or ctx["phase"][1] == ctx["window"]["points"] - 1:
        return notes
    primary = classes[0]
    later = classes[1]
    notes.append(f"response_flags={primary['flag']} stopped at "
                 f"{common.format_minute(ctx['window'], primary['last_growth'])} and response_flags={later['flag']} "
                 f"{later['code']} started at {common.format_minute(ctx['window'], later['onset'])}: cause removed, "
                 f"symptom persists")
    return notes


def read_first_minute(item: dict) -> int:
    """Return the sort key of a measured counter: the minute it first stepped up."""
    return item["first_minute"]


def describe_counter_starts(ctx: dict) -> str:
    """Return 'upstream_cx_overflow from 01:25, upstream_rq_pending_overflow from 01:35' (counters that stepped)."""
    started: list[dict] = []
    for item in ctx["overflow"]:
        if item["present"] and item.get("first_minute") is not None:
            started.append(item)
    started.sort(key=read_first_minute)
    parts: list[str] = []
    for item in started:
        at = common.format_time_of_day(common.format_minute(ctx["window"], item["first_minute"]))
        parts.append(f"{item['counter']} from {at}")
    return ", ".join(parts)


def describe_latency_lead(ctx: dict) -> str | None:
    """Return a note when latency degraded before the first error (queueing before overflow, latency-queueing)."""
    latency = ctx["latency"]
    if not ctx["classes"] or not latency or latency.get("onset") is None:
        return None
    primary = ctx["classes"][0]
    lead = primary["onset"] - latency["onset"]
    if lead <= 0:
        return None
    slow_at = common.format_time_of_day(common.format_minute(ctx["window"], latency["onset"]))
    error_at = common.format_time_of_day(common.format_minute(ctx["window"], primary["onset"]))
    text = (f"latency degraded from {slow_at} (share within {latency['le']} ms {latency['baseline_share']:.2f} -> "
            f"{latency['recent_share']:.2f}), {lead} min before the first {primary['code']} {primary['flag']} at "
            f"{error_at}")
    starts = describe_counter_starts(ctx)
    if starts:
        text += f"; overflow counters first rose: {starts}"
    if "upstream_cx_overflow" in starts and "upstream_rq_pending_overflow" in starts:
        text += " (upstream_cx_overflow only queues requests; upstream_rq_pending_overflow counts the rejected ones)"
    return text


# --------------------------------------------------------------------
# PAUSES (errors that stop and come back)
# --------------------------------------------------------------------


def list_events_near(groups: list[dict], minute: int) -> str:
    """Return the change events recorded in a minute or the minute before it, as 'id (source)'."""
    names: list[str] = []
    for group in groups:
        if group["minute"] is not None and minute - 1 <= group["minute"] <= minute:
            names.append(f"{group['change_event']} ({group['source']})")
    return ", ".join(names) or "no change event"


def describe_controller_interval(ctx: dict) -> str:
    """Return ' (the flux controller reconciles every 10m)' when a GitOps controller states its interval."""
    for controller in ctx["context"].get("controllers") or []:
        if controller.get("interval"):
            return f" (the {controller.get('name')} controller reconciles every {controller['interval']})"
    return ""


def describe_pauses(ctx: dict) -> list[str]:
    """Return a note for each pause in the primary failure class: errors that stop and come back are one incident,
    so a quiet period is not proof of a fix (gitops-flux-slow: an out-of-band fix undone by the next reconcile)."""
    if not ctx["classes"]:
        return []
    primary = ctx["classes"][0]
    totals = signals.sum_class_totals(ctx["table"], primary)
    notes: list[str] = []
    for start, end in signals.find_quiet_stretches(totals, primary["onset"], ctx["phase"][1]):
        stop_at = common.format_time_of_day(common.format_minute(ctx["window"], start))
        back_at = common.format_time_of_day(common.format_minute(ctx["window"], end + 1))
        notes.append(f"response_flags={primary['flag']} paused from {stop_at} and resumed at {back_at}: "
                     f"{list_events_near(ctx['groups'], start)} at the pause, "
                     f"{list_events_near(ctx['groups'], end + 1)} at the return{describe_controller_interval(ctx)}; "
                     f"errors that stop and come back are one incident, so a quiet period is not proof of a fix")
    if len(notes) > MAX_PAUSE_NOTES:
        extra = len(notes) - MAX_PAUSE_NOTES
        notes = notes[:MAX_PAUSE_NOTES] + [f"response_flags={primary['flag']} paused {extra} more time(s) after these"]
    return notes


# --------------------------------------------------------------------
# ALL NOTES AND DATA QUALITY
# --------------------------------------------------------------------


def describe_notes(ctx: dict) -> list[str]:
    """Return every timing note: phases (cause removed, symptom persists), latency lead, pauses."""
    notes = describe_phases(ctx)
    lead = describe_latency_lead(ctx)
    if lead:
        notes.append(lead)
    return notes + describe_pauses(ctx)


def describe_data_quality(gap_ranges: list[dict]) -> list[str]:
    """Return the scrape gaps as notes: increases across them come from the neighbouring samples."""
    notes: list[str] = []
    for gap in gap_ranges:
        notes.append(f"scrape gap {gap['from']} to {gap['to']} ({gap['minutes']} min): increases across it are "
                     f"taken from the samples on either side")
    return notes
