"""Mechanism match (backend/app/domain/changes/mechanism.py): which changed field can cause the observed failure
mode, judged from the counters and never from recency or message text (R10).

Flow:
  STEP 1: Drop events no mechanism can reach (reads, no-ops, deliveries of a commit, objects off the call path)
  STEP 2: A proxy refused or ejected (UO overflow, UH no healthy upstream, partial ejection): only a mesh setting
          on the failing pool can match, judged field by field against the counter that field's limit moves
  STEP 3: Destination answered 5xx itself or became slow: only a change inside the destination can match
  STEP 4: Nothing failed: a lowered pool limit that has not met peak load yet is a latent risk
"""

from __future__ import annotations

from app.domain.changes import common, events, signals

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# Kubernetes audit verbs that read and change nothing (trap in K: the audit 'get' is not a change).
READ_VERBS = {"get", "list", "watch"}
# Match levels that are ranked as candidates, strongest first; other levels are ruled out before ranking.
MATCH_SCORE = {"exact": 4, "latent": 3, "object": 3, "unverifiable": 2, "contradicted": 1}
# The settings family that can cause each proxy-side failure mode.
FAMILY = {"pool_overflow": "connectionPool", "no_healthy_upstream": "outlierDetection",
          "partial_ejection": "outlierDetection"}
# Overflow counters that count rejected requests (the 503s); upstream_cx_overflow counts queued requests only.
REJECTION_COUNTERS = ("upstream_rq_pending_overflow", "upstream_rq_active_overflow")


# --------------------------------------------------------------------
# EVENTS NO MECHANISM CAN REACH
# --------------------------------------------------------------------


def assess_delivery(group: dict, revision: str) -> dict:
    """Return the verdict of a GitOps event that applied a commit: it is judged together with that commit."""
    if events.is_undo_sync(group):
        result = (group.get("detail") or {}).get("result")
        return {"match": "delivery",
                "reason": f"puts commit {revision} back ({result}), undoing any live change made since; judged "
                          f"together with that commit"}
    return {"match": "delivery", "reason": f"applies commit {revision}; judged together with that commit"}


def assess_generic(group: dict, ctx: dict) -> dict | None:
    """Return the verdict for events that no mechanism can reach (reads, no-ops, deliveries, off-path), or None."""
    if group["source"] == "k8s_audit" and str(group.get("verb") or "").lower() in READ_VERBS:
        return {"match": "unrelated", "reason": f"read-only audit verb '{group['verb']}': it changes nothing"}
    if events.is_no_op(group):
        return {"match": "unrelated", "reason": "no value changed (previous equals current)"}
    revision = (group.get("detail") or {}).get("revision")
    if group["source"] == "gitops" and revision in ctx["commits"]:
        return assess_delivery(group, revision)
    if group["source"] == "gitops" and "skip" in events.read_result(group):
        why = str((group.get("detail") or {}).get("reason") or "no reason recorded")[: events.QUOTE_LIMIT]
        return {"match": "unrelated", "reason": f"sync skipped ({why}): it applied nothing"}
    if group.get("object") is None:
        missing = ", ".join(events.describe_unknown_content(group))
        return {"match": "unverifiable",
                "reason": f"what this change did is not recorded ({missing}); it can be neither confirmed nor "
                          f"ruled out"}
    if not events.find_touched(group, ctx["path"]):
        reason = f"{group['object']} is not on the observed call path ({', '.join(sorted(ctx['path']))})"
        if ctx["onset"] is None or (group["minute"] is not None and group["minute"] > ctx["onset"]):
            reason += "; no error or overflow series stepped up after it"
        return {"match": "unrelated", "reason": reason}
    return None


def assess_change(group: dict, ctx: dict) -> dict:
    """Return how one change event relates to the failure: match level, field and a one-sentence reason."""
    early = assess_generic(group, ctx)
    if early:
        return early
    edge = [ctx["destination"], ctx["caller"]] if ctx["destination"] else sorted(ctx["path"])
    named: list[str] = []
    for service in edge:
        if service:
            named.append(service)
    if not events.find_touched(group, named):
        return {"match": "contradicted",
                "reason": f"{group['object']} is on the call path but not on the failing edge "
                          f"{ctx['caller']} -> {ctx['destination']}"}
    if ctx["mechanism"] is None:
        return assess_for_latent(group, ctx)
    if ctx["mechanism"] in FAMILY:
        return assess_for_proxy(group, ctx)
    return assess_for_application(group, ctx)


# --------------------------------------------------------------------
# A PROXY REFUSED OR EJECTED (UO overflow, UH no healthy upstream, partial ejection)
# --------------------------------------------------------------------


def describe_pool(ctx: dict) -> str:
    """Return which pool binds: the caller's own sidecar pool, or the destination's pool at a shared waypoint."""
    if ctx["enforcer"]:
        return (f"the {ctx['destination']} pool at the shared waypoint {ctx['enforcer']} "
                f"(callers {', '.join(ctx['callers'])})")
    return f"the {ctx['caller']} -> {ctx['destination']} pool"


def describe_application_mismatch(group: dict, ctx: dict) -> dict:
    """Return the verdict for a non-mesh change when the proxy, not the application, acted."""
    sig = ctx["signatures"]
    if ctx["mechanism"] == "partial_ejection":
        ejections = signals.read_overflow(ctx["overflow"], signals.EJECTIONS_GAUGE)
        return {"match": "contradicted",
                "reason": f"an application change to {group['object']} does not eject hosts: "
                          f"outlier_detection_ejections_active rose to {common.format_count(ejections['value'])} "
                          f"on {describe_pool(ctx)} while no 5xx stepped up"}
    return {"match": "contradicted",
            "reason": f"an application change to {group['object']} would show application 5xx at both "
                      f"reporters (response_flags=-): {common.format_count(sig['app_source'])} at source and "
                      f"{common.format_count(sig['app_destination'])} at destination; the 503s carry "
                      f"{ctx['flag']} at the caller's proxy instead"}


def read_field_order(verdict: dict) -> tuple[int, int]:
    """Return how strongly a field matches: match level, then whether its counter counts the rejected requests."""
    counts_rejections = 1 if verdict.get("counter") in REJECTION_COUNTERS else 0
    return (MATCH_SCORE.get(verdict["match"], 0), counts_rejections)


def describe_other_fields(verdicts: list[dict], best: dict) -> str:
    """Return '; same change, ruled out: ...' for the other fields of one change event (HTTP/2 red herring)."""
    labels = {"exact": "also", "contradicted": "ruled out"}
    parts: list[str] = []
    for verdict in verdicts:
        if verdict is best or not verdict.get("detail"):
            continue
        parts.append(f"{labels.get(verdict['match'], 'unconfirmed')}: {verdict['detail']}")
    if not parts:
        return ""
    return "; same change, " + "; ".join(parts)


def summarise_field_verdicts(verdicts: list[dict]) -> list[dict]:
    """Return {field, match, reason} for every field of a change, so each field is ranked on its own."""
    summary: list[dict] = []
    for verdict in verdicts:
        summary.append({"field": verdict.get("mechanism_field") or verdict.get("field"), "match": verdict["match"],
                        "reason": verdict.get("detail") or verdict["reason"]})
    return summary


def assess_for_proxy(group: dict, ctx: dict) -> dict:
    """Return the verdict for a change when a proxy refused or ejected: the best of its fields, the others named."""
    destination = ctx["destination"]
    on_pool = events.read_kind(group) in events.MESH_KINDS
    if not on_pool or destination not in events.find_touched(group, [destination]):
        return describe_application_mismatch(group, ctx)
    verdicts: list[dict] = []
    for entry in group["fields"]:
        verdicts.append(assess_proxy_field(entry, group, ctx))
    if not verdicts:
        return {"match": "object", "reason": f"targets {group['object']}; no field recorded"}
    best = verdicts[0]
    for verdict in verdicts[1:]:
        if read_field_order(verdict) > read_field_order(best):
            best = verdict
    result = dict(best)
    result["reason"] = best["reason"] + describe_other_fields(verdicts, best)
    result["field_verdicts"] = summarise_field_verdicts(verdicts)
    return result


def fill_previous_value(entry: dict, group: dict, ctx: dict) -> dict:
    """Return the field entry with the value it replaced taken from the last earlier change, when not recorded."""
    if entry["previous_value"] is not None or not entry["field"]:
        return entry
    found = events.find_previous_value(group, entry["field"], ctx["groups"])
    if found is None:
        return entry
    filled = dict(entry)
    filled["previous_value"], filled["previous_from"] = found
    return filled


def format_change(entry: dict) -> str:
    """Return 'maxConnections 200 -> 20' (with where the old value came from when the event did not record it)."""
    leaf = entry["field"].split(".")[-1]
    previous = entry["previous_value"]
    if entry.get("previous_from"):
        previous = f"{previous} (set by {entry['previous_from']})"
    return f"{leaf} {previous} -> {entry['current_value']}"


def judge_other_family(field: str, ctx: dict, family: str) -> dict:
    """Return the verdict for a mesh field outside the family that can cause this failure mode."""
    leaf = field.split(".")[-1]
    reason = f"{field} is not a {family} setting"
    if "timeout" in leaf.lower() and ctx["mechanism"] == "pool_overflow":
        reason = (f"{field} is a route timeout: an expired timeout ends the call with 504 (response_flags UT), "
                  f"not 503 {ctx['flag']}")
    return {"match": "contradicted", "field": field, "reason": reason, "detail": reason}


def assess_proxy_field(entry: dict, group: dict, ctx: dict) -> dict:
    """Return the verdict for one field of a mesh change on the destination's pool."""
    field = entry["field"]
    if field is None:
        return {"match": "object", "mechanism_field": None,
                "reason": f"targets {group['object']}, the pool the {ctx['mechanism']} points at; "
                          f"the field and values are not recorded in the {group['source']} event"}
    family = FAMILY[ctx["mechanism"]]
    if family not in field:
        return judge_other_family(field, ctx, family)
    entry = fill_previous_value(entry, group, ctx)
    change_text = format_change(entry)
    if family == "outlierDetection":
        return judge_outlier_field(entry, group, ctx, change_text)
    previous = common.to_number(entry["previous_value"])
    current = common.to_number(entry["current_value"])
    if previous is None or current is None:
        reason = f"{change_text}: values are not numeric"
        return {"match": "object", "mechanism_field": field, "reason": reason, "detail": reason}
    if current >= previous:
        reason = f"raised {change_text}; a higher limit cannot cause overflow{find_reverted(group, entry, ctx)}"
        return {"match": "contradicted", "field": field, "reason": reason, "detail": reason}
    return judge_lowered_limit(entry, group, ctx, change_text)


def judge_outlier_field(entry: dict, group: dict, ctx: dict, change_text: str) -> dict:
    """Return exact when the ejection gauge shows hosts held out; ejection decides UH and partial ejection alike."""
    field = entry["field"]
    ejections = signals.read_overflow(ctx["overflow"], signals.EJECTIONS_GAUGE)
    if not ejections or not ejections["present"]:
        detail = (f"changed {change_text}: {signals.EJECTIONS_GAUGE} has no series, so the ejection cannot be "
                  f"confirmed by counter")
        return {"match": "exact", "mechanism_field": field, "confirmed": False, "detail": detail,
                "reason": f"{detail} on {group['object']}"}
    count = common.format_count(ejections["value"])
    if ejections["value"] == 0:
        reason = f"changed {change_text} but outlier detection ejected no host ({signals.EJECTIONS_GAUGE} max 0)"
        return {"match": "contradicted", "field": field, "reason": reason, "detail": reason}
    scope = "every host ejected, so no healthy upstream was left"
    if ctx["mechanism"] == "partial_ejection":
        scope = f"{count} hosts ejected (partial ejection): the remaining hosts carry their load and latency rose"
    detail = f"changed {change_text}: {signals.EJECTIONS_GAUGE} max {count}"
    return {"match": "exact", "mechanism_field": field, "confirmed": True, "counter": signals.EJECTIONS_GAUGE,
            "detail": detail,
            "reason": f"changed {change_text} on {group['object']}: outlier detection decides ejection; "
                      f"{signals.EJECTIONS_GAUGE} max {count} on {describe_pool(ctx)}, {scope}"}


def describe_protocol(leaf: str, ctx: dict) -> str:
    """Return why a connection limit does not bind under HTTP/2 (one connection multiplexes many requests)."""
    protocol = str(ctx["context"].get("protocol") or "").upper()
    if leaf == "maxConnections" and protocol.startswith("HTTP/2"):
        return (": with HTTP/2 one connection carries many requests, so the connection limit does not bind "
                "(a red herring)")
    return ""


def describe_counter_evidence(counter: str | None, measured: dict | None) -> tuple[str, bool]:
    """Return (evidence phrase, confirmed?) for the overflow counter of one lowered limit."""
    if measured and measured["present"]:
        return f"{counter} +{common.format_count(measured['value'])} since the onset", True
    if measured is None:
        return "no overflow counter reports this limit, so the field cannot be confirmed by counter", False
    return f"{signals.describe_absent(measured)}, so the field cannot be confirmed by its counter", False


def judge_lowered_limit(entry: dict, group: dict, ctx: dict, change_text: str) -> dict:
    """Return exact when the counter of this limit rose, contradicted when only another limit's counter did.

    A counter with no series is never read as 0: the match stays exact but unconfirmed (lower confidence)."""
    leaf = entry["field"].split(".")[-1]
    counter = signals.FIELD_COUNTER.get(leaf)
    measured = signals.read_overflow(ctx["overflow"], counter) if counter else None
    others_rose = False
    for item in ctx["overflow"]:
        if item["counter"] != signals.EJECTIONS_GAUGE and item["counter"] != counter and item["value"] > 0:
            others_rose = True
    if measured and measured["present"] and measured["value"] == 0 and others_rose:
        reason = (f"lowered {change_text} but {counter} did not move (0); another limit is the one binding"
                  f"{describe_protocol(leaf, ctx)}")
        return {"match": "contradicted", "field": entry["field"], "counter": counter, "reason": reason,
                "detail": reason}
    evidence, confirmed = describe_counter_evidence(counter, measured)
    return {"match": "exact", "mechanism_field": entry["field"], "confirmed": confirmed, "counter": counter,
            "detail": f"lowered {change_text}: {evidence}",
            "reason": f"lowered {change_text} on {group['object']}, {describe_pool(ctx)}; {evidence}"}


def find_reverted(group: dict, entry: dict, ctx: dict) -> str:
    """Return '; it reverts <event>' when this field change undoes an earlier one on the same object."""
    for other in ctx["groups"]:
        if other is group or other.get("object") != group.get("object"):
            continue
        for old in other["fields"]:
            same_field = old["field"] == entry["field"]
            same_values = old["current_value"] == entry["previous_value"]
            swapped = same_values and old["previous_value"] == entry["current_value"]
            if same_field and swapped and common.instant(other.get("at")) < common.instant(group.get("at")):
                return f"; it reverts {other['change_event']}"
    return ""


# --------------------------------------------------------------------
# DESTINATION ANSWERED 5xx ITSELF (or became slow)
# --------------------------------------------------------------------


def describe_application_change(group: dict) -> tuple[str | None, str]:
    """Return (field, 'field previous -> current') of an application change, or a note that it is unrecorded."""
    empty = {"field": None, "previous_value": None, "current_value": None}
    entry = group["fields"][0] if group["fields"] else empty
    if entry["previous_value"] is None and entry["current_value"] is None and entry["field"] is None:
        return None, f"the field and values are not recorded in the {group['source']} event"
    return entry["field"], f"{entry['field'] or 'state'} {entry['previous_value']} -> {entry['current_value']}"


def assess_for_application(group: dict, ctx: dict) -> dict:
    """Return the verdict for a change when the destination answered 5xx itself or became slow."""
    destination = ctx["destination"]
    sig = ctx["signatures"]
    if events.read_kind(group) in events.MESH_KINDS:
        return {"match": "contradicted",
                "reason": f"mesh configuration on {group['object']} cannot make {destination} answer 5xx or slow "
                          f"down its own handler: reporter=destination counted "
                          f"{common.format_count(sig['app_destination'])} 5xx and the overflow counters stayed at 0"}
    if destination not in events.find_touched(group, [destination]):
        return {"match": "contradicted",
                "reason": f"{ctx['caller']} is the caller; the failure is inside {destination} "
                          f"(reporter=destination counted {common.format_count(sig['app_destination'])})"}
    field, what = describe_application_change(group)
    outside = " outside Git" if group["source"] in ("k8s_audit", "feature_flag") else ""
    return {"match": "object", "mechanism_field": field,
            "reason": f"changes {group['object']} of {destination}{outside} ({what}); {destination} answered the "
                      f"5xx itself, so a change inside it fits the mechanism"}


# --------------------------------------------------------------------
# NOTHING FAILED (latent limit, J)
# --------------------------------------------------------------------


def assess_for_latent(group: dict, ctx: dict) -> dict:
    """Return the verdict for a change when no failure happened: a lowered pool limit is a latent risk (J)."""
    targets = events.find_touched(group, ctx["path"])
    if events.read_kind(group) not in events.MESH_KINDS or not targets:
        return {"match": "contradicted",
                "reason": f"no 5xx or 429 stepped up in the window and {group['object']} sets no connection-pool "
                          f"limit, so it carries no latent overflow risk"}
    for entry in group["fields"]:
        previous = common.to_number(entry["previous_value"])
        current = common.to_number(entry["current_value"])
        if not entry["field"] or "connectionPool" not in entry["field"] or previous is None or current is None:
            continue
        if current < previous:
            return judge_latent_limit(group, entry, targets[0], ctx)
    return {"match": "contradicted", "reason": "no connection-pool limit was lowered"}


def judge_latent_limit(group: dict, entry: dict, destination: str, ctx: dict) -> dict:
    """Return latent when a lowered limit has not met peak load yet, contradicted when it survived one."""
    leaf = entry["field"].split(".")[-1]
    change_text = f"{leaf} {entry['previous_value']} -> {entry['current_value']}"
    caller = signals.find_caller(ctx["table"], destination)
    minute = max(group["minute"] or 0, 0)
    peaks = signals.measure_load_peaks(ctx["table"], caller, minute)
    when = group.get("at")
    if peaks is None:
        return {"match": "latent", "mechanism_field": entry["field"],
                "reason": f"lowered {change_text} on {group['object']} at {when}; no load series for the caller"}
    before = common.format_count(peaks["before"])
    since = common.format_count(peaks["since"])
    if peaks["since"] >= peaks["before"]:
        return {"match": "contradicted",
                "reason": f"lowered {change_text} at {when}, but {caller}'s load since then reached {since}/min "
                          f"(earlier peak {before}/min) with no overflow, so this limit does not bind"}
    peak_at = common.format_minute(ctx["window"], peaks["before_minute"])
    return {"match": "latent", "mechanism_field": entry["field"],
            "reason": f"lowered {change_text} on {group['object']} at {when}; no overflow since then "
                      f"({signals.format_overflow(ctx['overflow'])}); {caller}'s load since the change peaked at "
                      f"{since}/min, below the earlier peak of {before}/min at {peak_at}: the limit has not met "
                      f"peak load yet and is expected to bind when load returns to that level"}
