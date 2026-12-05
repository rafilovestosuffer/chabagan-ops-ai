"""Candidate ranking (backend/app/domain/changes/ranking.py): every change event assessed by mechanism, ranked,
given a verdict, and every source listed as searched (R10: rank multiple candidates, never by recency).

Flow:
  STEP 1: Assess each event (mechanism.assess_change), add its identity, emergency, delivery and undo notes, and
          place it before or after the onset
  STEP 2: Rank: mechanism match, then before-onset over after-onset, then the earlier change
  STEP 3: Build the candidate list, the ruled-out list and the per-source counts
"""

from __future__ import annotations

import re

from app.domain.changes import common, events, mechanism

# --------------------------------------------------------------------
# ASSESS AND RANK
# --------------------------------------------------------------------


def collect_event_notes(group: dict, ctx: dict, ranked: bool) -> list[str]:
    """Return the facts about one event that the mechanism does not decide but a reader needs: emergency change
    record, who made it (author, merger, bot, service account) and, for ranked events on the failing path, when it
    reached the cluster and whether GitOps undid it."""
    texts = [events.describe_emergency(group), events.describe_identity(group)]
    if ranked:
        texts.append(events.describe_delivery(group, ctx["groups"], ctx["onset"]))
        texts.append(events.describe_undo(group, ctx["groups"]))
    notes: list[str] = []
    for text in texts:
        if text:
            notes.append(text)
    return notes


def assess_changes(groups: list[dict], ctx: dict) -> list[dict]:
    """Return every change event with its assessment, its notes and its timing relative to the onset."""
    assessed: list[dict] = []
    for group in groups:
        verdict = dict(mechanism.assess_change(group, ctx))
        verdict = rule_out_undone(verdict, group, groups, ctx)
        verdict = rule_out_overwritten(verdict, group, groups, ctx)
        verdict = rule_out_future(verdict, group, ctx)
        verdict = rule_out_elsewhere(verdict, group, ctx)
        verdict = add_mechanism_exclusion(verdict, group, ctx)
        notes = collect_event_notes(group, ctx, verdict["match"] in mechanism.MATCH_SCORE)
        if notes:
            verdict["reason"] += "; " + "; ".join(notes)
        verdict["notes"] = notes
        offset = None
        if ctx["onset"] is not None and group["minute"] is not None:
            offset = group["minute"] - ctx["onset"]
        assessed.append({"group": group, "groups": groups, "verdict": verdict, "minutes_from_onset": offset,
                         "precedes_onset": offset is None or offset <= 0})
    return assessed


def rule_out_undone(verdict: dict, group: dict, groups: list[dict], ctx: dict) -> dict:
    """Return the verdict ruled out when the change and its own undo both happened before the onset."""
    pair = events.find_undo_pair(group, groups, ctx["onset"])
    if pair is None:
        return verdict
    how, other = pair
    when = common.format_time_of_day(other.get("at"))
    if how == "undone":
        reason = f"undone by {other['change_event']} at {when}, before the onset: it was not live when requests failed"
    else:
        reason = f"sets back what {other['change_event']} changed at {when}, before the onset: net, nothing changed"
    return {"match": "contradicted", "reason": reason, "mechanism_field": None, "field_verdicts": []}


def rule_out_overwritten(verdict: dict, group: dict, groups: list[dict], ctx: dict) -> dict:
    """Return the verdict ruled out when a later change set every one of its fields again by the onset minute.

    The value a change set was replaced before requests failed, so it was not live then: the later change is the
    one to judge (two cuts to one pool: 1024 -> 512 ran with no overflow, 512 -> 10 aligns with the onset)."""
    names = events.collect_field_names(group)
    if verdict["match"] not in mechanism.MATCH_SCORE or ctx["onset"] is None or not names or group["source"] == "gitops":
        return verdict
    for other in groups:
        if other is group or other["source"] == "gitops" or other.get("object") != group.get("object"):
            continue
        if other["minute"] is None or other["minute"] > ctx["onset"]:
            continue
        if common.instant(other.get("at")) <= common.instant(group.get("at")) or not names <= events.collect_field_names(other):
            continue
        when = common.format_time_of_day(other.get("at"))
        reason = (f"overwritten by {other['change_event']} at {when}, by the onset: the value it set was not live when "
                  "requests failed")
        return {"match": "contradicted", "reason": reason, "mechanism_field": None, "field_verdicts": []}
    return verdict


SERVICE_HOST = re.compile(r"\.([a-z0-9-]+)\.svc\.cluster\.local")


def find_namespaces(ctx: dict) -> set[str]:
    """Return the namespaces the failing workloads run in, read from the proxy cluster names in the counters."""
    found: set[str] = set()
    for series in ctx["table"]:
        for value in (series.get("labels") or {}).values():
            match = SERVICE_HOST.search(str(value))
            if match:
                found.add(match.group(1))
    return found


def rule_out_elsewhere(verdict: dict, group: dict, ctx: dict) -> dict:
    """Return the verdict ruled out when the event says it changed another namespace than the failing one: the same
    object name in another namespace or cluster is a different object."""
    detail = group.get("detail") or {}
    namespace = detail.get("namespace")
    known = find_namespaces(ctx)
    if not namespace or not known or namespace in known:
        return verdict
    where = f"namespace {namespace}" + (f" of cluster {detail['cluster']}" if detail.get("cluster") else "")
    return {"match": "unrelated", "mechanism_field": None, "field_verdicts": [],
            "reason": f"changed {group.get('object')} in {where}; the failing workloads run in "
                      f"{', '.join(sorted(known))}, so it is a different object"}


def rule_out_future(verdict: dict, group: dict, ctx: dict) -> dict:
    """Return the verdict ruled out when the change is dated after the decision time (the window end)."""
    if group["minute"] is None or group["minute"] < ctx["window"]["points"]:
        return verdict
    return {"match": "unrelated", "mechanism_field": None, "field_verdicts": [],
            "reason": f"dated {group.get('at')}, after the decision time: it cannot have caused a failure seen before it"}


def add_mechanism_exclusion(verdict: dict, group: dict, ctx: dict) -> dict:
    """Add, to an off-path change, why what it changed cannot produce the failure mode (R10: by mechanism)."""
    if verdict["match"] != "unrelated" or group.get("object") is None:
        return verdict
    mode = ctx["mechanism"] or "pool_overflow"
    family = mechanism.FAMILY.get(mode)
    names = [entry["field"] for entry in group["fields"] if entry["field"]]
    if family and any(family in name for name in names):
        return verdict
    changed = ", ".join(name.split(".")[-1] for name in names) or "no proxy setting"
    setting = f"a {family} setting" if family else "a setting on the failing edge"
    text = f"by mechanism: it changed {changed} on {group['object']}, not {setting}, so it cannot produce {mode}"
    return dict(verdict, reason=f"{verdict['reason']}; {text}")


def read_rank_order(item: dict) -> tuple:
    """Return the ranking key: mechanism match, then before-onset over after-onset (a cause cannot follow its
    effect), then the earlier change (the first that introduced the mechanism). Recency is never a key."""
    score = mechanism.MATCH_SCORE.get(item["verdict"]["match"], 0)
    return (-score, 0 if item["precedes_onset"] else 1, common.instant(item["group"].get("at")), item["group"]["change_event"])


def rank_candidates(assessed: list[dict]) -> list[dict]:
    """Return the ranked candidates (every event on the failing path, or unverifiable) with a verdict each."""
    ranked: list[dict] = []
    for item in assessed:
        if item["verdict"]["match"] in mechanism.MATCH_SCORE:
            ranked.append(item)
    ranked.sort(key=read_rank_order)
    candidates: list[dict] = []
    for position, item in enumerate(ranked, start=1):
        candidates.append(build_candidate(item, position))
    return candidates


def find_unverifiable(assessed: list[dict]) -> list[dict]:
    """Return the change events whose content is not recorded, before or at the onset."""
    found: list[dict] = []
    for item in assessed:
        if item["verdict"]["match"] == "unverifiable" and item["precedes_onset"]:
            found.append(item["group"])
    return found


# --------------------------------------------------------------------
# CANDIDATES AND RULED-OUT ENTRIES
# --------------------------------------------------------------------


def name_verdict(match: str, position: int) -> str:
    """Return the verdict word of a ranked candidate."""
    if match == "contradicted":
        return "ruled_out"
    if match in ("latent", "unverifiable"):
        return match
    return "cause" if position == 1 else "candidate"


def describe_timing(offset: int | None) -> str:
    """Return ' (5 min before the onset)' style timing for a ranked candidate."""
    if offset is None:
        return ""
    if offset == 0:
        return " (in the onset minute)"
    if offset < 0:
        return f" ({-offset} min before the onset)"
    return f" ({offset} min after the onset)"


def describe_principals(group: dict) -> dict:
    """Return the identity keys kept apart for every event: author, merger, their types, signature, squash."""
    return {"author": group.get("author"), "author_type": group.get("principal_type"),
            "merged_by": group.get("merged_by"), "merger_type": group.get("merger_type"),
            "signed": group.get("signed"), "squash": group.get("squash")}


def build_candidate(item: dict, position: int) -> dict:
    """Return one ranked candidate entry."""
    group = item["group"]
    verdict = item["verdict"]
    undo = events.find_undoing_sync(group, item["groups"])
    candidate = {
        "rank": position, "change_id": group["ids"][0], "change_ids": list(group["ids"]),
        "change_event": group["change_event"], "source": group["source"], "at": group.get("at"),
        "repository": group.get("repository"), "path": group.get("path"), "object": group.get("object"),
        "fields": events.strip_record_ids(group["fields"]), "mechanism_match": verdict["match"],
        "mechanism_field": verdict.get("mechanism_field"), "counter_confirmed": verdict.get("confirmed"),
        "field_verdicts": verdict.get("field_verdicts", []), "precedes_onset": item["precedes_onset"],
        "minutes_from_onset": item["minutes_from_onset"], "verdict": name_verdict(verdict["match"], position),
        "is_emergency": bool(group.get("is_emergency")), "change_record": group.get("change_record"),
        "undone_by": undo["change_event"] if undo else None, "notes": verdict.get("notes", []),
        "reason_type": "mechanism", "reason": verdict["reason"] + describe_timing(item["minutes_from_onset"]),
    }
    candidate.update(describe_principals(group))
    return candidate


def build_ruled_out_changes(assessed: list[dict]) -> list[dict]:
    """Return every change event that is not a cause, each with the reason it was ruled out."""
    ruled: list[dict] = []
    for item in assessed:
        if item["verdict"]["match"] not in ("unrelated", "delivery", "contradicted"):
            continue
        group = item["group"]
        entry = {
            "alternative": f"change {group['change_event']} ({group['source']} {group.get('object')})",
            "change_id": group["ids"][0], "change_event": group["change_event"], "source": group["source"],
            "repository": group.get("repository"), "path": group.get("path"), "object": group.get("object"),
            "at": group.get("at"), "is_emergency": bool(group.get("is_emergency")),
            "change_record": group.get("change_record"), "reason": item["verdict"]["reason"],
        }
        entry.update(describe_principals(group))
        ruled.append(entry)
    return ruled


def count_sources(groups: list[dict], candidates: list[dict]) -> list[dict]:
    """Return every change source searched, with its event count and how many events were ranked."""
    names = list(events.SOURCES)
    for group in groups:
        if group["source"] not in names:
            names.append(group["source"])
    searched: list[dict] = []
    for name in names:
        records = 0
        ranked = 0
        for group in groups:
            records += 1 if group["source"] == name else 0
        for candidate in candidates:
            ranked += 1 if candidate["source"] == name else 0
        searched.append({"source": name, "searched": True, "records": records, "candidates": ranked})
    return searched
