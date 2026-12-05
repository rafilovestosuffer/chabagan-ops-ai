"""Findings and status (backend/app/domain/changes/findings.py): turn the top candidate or the mechanism into one
finding, decide how sure we are, and say plainly what the evidence cannot show (R10, R9 gaps).

Flow:
  STEP 1: Choose the finding: change event, latent limit, upstream dependency, latency or insufficient evidence
  STEP 2: Decide status and confidence (attributed needs an exact mechanism match plus trace or log corroboration)
  STEP 3: Judge the mesh, rule out non-change alternatives (and, at a waypoint, scaling a caller), list the gaps:
          counters with no series (unknown, never 0), exact-match ties, pods that cannot be named
"""

from __future__ import annotations

from app.domain import classify
from app.domain.changes import common, edge, events, signals, telemetry

# --------------------------------------------------------------------
# FINDINGS
# --------------------------------------------------------------------


def describe_restore(group: dict) -> str:
    """Return 'restore DestinationRule/x directly (maxConnections 200, the value before this change)'."""
    values: list[str] = []
    for entry in group["fields"]:
        if entry["previous_value"] is None:
            continue
        leaf = entry["field"].split(".")[-1] + " " if entry["field"] else ""
        values.append(f"{leaf}{entry['previous_value']}")
    if not values:
        return f"restore {group.get('object')} directly"
    return f"restore {group.get('object')} directly ({', '.join(values)}, the value before this change)"


def describe_later_changes(group: dict, later: list[dict]) -> str:
    """Return the sentence that keeps a later change on the same object (an emergency change) out of the fix."""
    parts: list[str] = []
    for change in later:
        fields: list[str] = []
        for entry in change["fields"]:
            fields.append(f"{entry['field'].split('.')[-1]} {entry['previous_value']} -> {entry['current_value']}")
        record = f", emergency change tied to change record {change['change_record']}" if change["is_emergency"] else ""
        parts.append(f"{change['change_event']} ({change['source']}{record}) set {', '.join(fields)}")
    own: list[str] = []
    for entry in group["fields"]:
        own.append(str(entry["field"]).split(".")[-1])
    return (f" A later change on the same object, {'; '.join(parts)}: a whole-file revert of {group['change_event']} "
            f"would undo it too, so restore only {', '.join(own)}.")


def build_change_finding(group: dict, candidate: dict, groups: list[dict]) -> dict:
    """Return a Part I shaped finding for a change event (git commit, flag flip, audit patch or sync)."""
    out_of_band = group["source"] in ("k8s_audit", "feature_flag")
    kind = "out_of_band_change" if out_of_band else "config_change"
    later = events.find_later_changes(group, groups)
    statement = f"{group['source']} change {group['change_event']} on {group.get('object')}: {candidate['reason']}."
    if out_of_band:
        statement += f" There is no Git commit to revert; the fix is to {describe_restore(group)}."
    if later:
        statement += describe_later_changes(group, later)
    return {
        "later_changes": later, "identity": events.describe_identity(group), "notes": candidate.get("notes", []),
        "kind": kind, "object": group.get("object"), "fields": events.strip_record_ids(group["fields"]),
        "change_event": group["change_event"], "change_id": group["ids"][0], "revision_ids": list(group["ids"]),
        "source": group["source"], "at": group.get("at"), "author": group.get("author"),
        "author_type": group.get("principal_type"), "merged_by": group.get("merged_by"),
        "merger_type": group.get("merger_type"), "committed_at": group.get("committed_at"),
        "merged_at": group.get("merged_at"), "synced_at": group.get("synced_at"), "message": group.get("message"),
        "is_emergency": group.get("is_emergency", False), "change_record": group.get("change_record"),
        "signed": group.get("signed"), "repository": group.get("repository"), "path": group.get("path"),
        "mechanism_match": candidate["mechanism_match"], "mechanism_field": candidate["mechanism_field"],
        "out_of_band": out_of_band, "revertable_in_git": group["source"] == "git", "statement": statement,
    }


def build_dependency_finding(ctx: dict, dependency: dict | None) -> dict:
    """Return the finding for genuine 5xx from the destination with no change event: the dependency named."""
    destination = ctx["destination"]
    answered = common.format_count(ctx["signatures"]["app_destination"])
    statement = f"{destination} answers 5xx itself ({answered} counted at reporter=destination); mesh "
    statement += "configuration is exonerated and no change event in any source explains it."
    named = None
    if dependency:
        named = f"{dependency['system']} ({dependency['attribute']})"
        log = dependency["log"]
        statement += (f" Its {named} dependency is the named upstream: {log['service']} {log['level'].upper()} "
                      f"at {log['timestamp']} ({log['id']}).")
    return {"kind": "upstream_dependency", "service": destination, "dependency": named,
            "evidence_log": dependency["log"]["id"] if dependency else None,
            "evidence_log_trace_id": dependency["log"].get("trace_id") if dependency else None, "change_event": None,
            "statement": statement}


def build_latency_finding(ctx: dict, spans: list[dict]) -> dict:
    """Return the finding for a latency-only failure (availability unchanged), with the routes it touches."""
    routes: list[str] = []
    labels = ctx["latency"]["labels"]
    if labels.get("route"):
        routes.append(labels["route"])
    for span in telemetry.find_slow_server_spans(spans, common.to_number(ctx["latency"]["le"]) or 0.0):
        route = (span.get("attributes") or {}).get("http.route") or span.get("name")
        if route and route not in routes:
            routes.append(route)
    return {"kind": "latency_degradation", "service": ctx["destination"], "routes": routes, "change_event": None,
            "statement": edge.build_latency_sentence(ctx) + f" The slow spans are in {ctx['destination']}; "
                         f"no change event in any source explains it."}


def build_latent_finding(group: dict, top: dict, groups: list[dict]) -> dict:
    """Return the 'no incident, latent limit' finding of a lowered limit that has not met peak load (J)."""
    finding = build_change_finding(group, top, groups)
    finding["kind"] = "latent_limit"
    finding["statement"] = f"No incident: {top['reason']}."
    return finding


# --------------------------------------------------------------------
# INSUFFICIENT EVIDENCE (P)
# --------------------------------------------------------------------


def describe_gap(gap: dict, ctx: dict, unverifiable: list[dict]) -> dict:
    """Return one scrape gap with its real time and whether it covers the change or the onset."""
    first = ctx["onset"] if ctx["onset"] is not None else gap["to_minute"]
    for group in unverifiable:
        if group["minute"] is not None:
            first = min(first, group["minute"])
    # A gap that ends the minute before the detected onset may hide the real onset, so it counts as covering it.
    covers = gap["from_minute"] <= (ctx["onset"] or 0) and gap["to_minute"] >= min(first, ctx["onset"] or first) - 1
    place = "lies over" if covers else "is not over"
    return {"kind": "scrape_gap", "from": gap["from"], "to": gap["to"], "minutes": gap["minutes"],
            "points": [gap["from_minute"], gap["to_minute"]], "covers_change_or_onset": covers,
            "detail": f"no samples {gap['from']} to {gap['to']} ({gap['minutes']} min); it {place} the period "
                      f"from the change to the onset ({common.format_minute(ctx['window'], first)} to "
                      f"{ctx['onset_at']})"}


def describe_missing_change(group: dict) -> dict:
    """Return the missing-evidence entry of a change whose content is not recorded."""
    fields = events.describe_unknown_content(group)
    return {"kind": "change_content", "change_id": group["ids"][0], "at": group.get("at"),
            "repository": group.get("repository"), "unknown": fields,
            "detail": f"{group['source']} change in {group.get('repository')} at {group.get('at')}: "
                      f"{', '.join(fields)} not recorded"}


def list_missing_evidence(bundle: dict, ctx: dict, unverifiable: list[dict], gap_ranges: list[dict]) -> list[dict]:
    """Return every kind of evidence that is absent: traces, logs, change content, scrape gaps (with real times)."""
    missing: list[dict] = []
    if not bundle.get("trace_spans"):
        missing.append({"kind": "traces", "count": 0, "detail": "0 spans: no trace can confirm the failing call"})
    if not bundle.get("log_lines"):
        missing.append({"kind": "logs", "count": 0, "detail": "0 log records"})
    for group in unverifiable:
        missing.append(describe_missing_change(group))
    for gap in gap_ranges:
        missing.append(describe_gap(gap, ctx, unverifiable))
    return missing


def build_insufficient_finding(ctx: dict, missing: list[dict], unverifiable: list[dict]) -> dict:
    """Return the calibrated 'insufficient evidence' finding: mechanism stated, gaps listed, one question asked."""
    question = f"Which change made the {ctx['caller']} -> {ctx['destination']} pool overflow?"
    if unverifiable:
        group = unverifiable[0]
        question = (f"What did the {group['source']} change to {group.get('repository')} at {group.get('at')} "
                    f"change? Its {', '.join(events.describe_unknown_content(group))} are not recorded.")
    kinds: list[str] = []
    for item in missing:
        kinds.append(item["kind"])
    return {"kind": "insufficient_evidence", "change_event": None,
            "candidate": unverifiable[0]["ids"][0] if unverifiable else None,
            "mechanism": classify.mode_of(ctx["flag"])["mode"] if ctx["flag"] else ctx["mechanism"],
            "missing": missing, "question": question,
            "statement": f"The mechanism is known ({ctx['mechanism']} on {ctx['caller']} -> {ctx['destination']}) "
                         f"but no change can be tied to it; missing: {', '.join(kinds)}."}


def choose_finding(bundle: dict, ctx: dict, groups: list[dict], top: dict | None, unverifiable: list[dict],
                   gap_ranges: list[dict]) -> tuple[dict, list[dict]]:
    """Return (finding, missing evidence): change finding, latent risk, dependency, latency or insufficient.
    Missing evidence (no traces, no logs, unrecorded change content, scrape gaps) is listed on every path."""
    missing = list_missing_evidence(bundle, ctx, unverifiable, gap_ranges)
    if top and top["verdict"] == "latent":
        return build_latent_finding(events.find_group(groups, top["change_event"]), top, groups), missing
    if top and ctx["mechanism"] is not None:
        return build_change_finding(events.find_group(groups, top["change_event"]), top, groups), missing
    if ctx["mechanism"] is None:
        return {"kind": "declined", "change_event": None, "reason": "no failure signal and no latent limit"}, missing
    if ctx["mechanism"] == "upstream_application_error":
        dependency = telemetry.find_dependency(bundle["log_lines"], ctx["destination"])
        return build_dependency_finding(ctx, dependency), missing
    if ctx["latency_only"]:
        return build_latency_finding(ctx, bundle["trace_spans"]), missing
    return build_insufficient_finding(ctx, missing, unverifiable), missing


# --------------------------------------------------------------------
# STATUS
# --------------------------------------------------------------------


def find_exact_candidates(candidates: list[dict]) -> list[dict]:
    """Return the candidates whose mechanism matches exactly (more than one means the counters cannot choose)."""
    exact: list[dict] = []
    for candidate in candidates:
        if candidate["mechanism_match"] == "exact":
            exact.append(candidate)
    return exact


def decide_status(kind: str, match: str | None, corroborated: bool, certain: bool) -> tuple[str, str]:
    """Return (status, confidence): attributed needs an exact mechanism match plus trace or log corroboration;
    confidence is high only when the field's own counter confirms it and no other change matches as well."""
    if kind in ("config_change", "out_of_band_change"):
        if match == "exact" and corroborated:
            return "attributed", "high" if certain else "medium"
        return "correlated", "medium"
    if kind in ("upstream_dependency", "latency_degradation"):
        return "correlated", "medium"
    if kind == "latent_limit":
        return "correlated", "medium"  # attributed by mechanism (a lowered limit not yet at peak); waits for review
    return "declined", "none"


# --------------------------------------------------------------------
# MESH, ALTERNATIVES AND GAPS
# --------------------------------------------------------------------


def judge_mesh(ctx: dict, assessed: list[dict]) -> dict:
    """Return whether the mesh is exonerated, with one reason per checked signal."""
    sig = ctx["signatures"]
    reasons = [f"UO {common.format_count(sig['uo'])}", f"UH {common.format_count(sig['uh'])}",
               signals.format_overflow(ctx["overflow"])]
    clean = sig["uo"] == 0 and sig["uh"] == 0
    for item in ctx["overflow"]:
        # A counter with no series is unknown, not 0: it neither clears nor convicts the mesh.
        if item["present"]:
            clean = clean and item["value"] == 0
    mesh_changes = 0
    for item in assessed:
        group = item["group"]
        on_destination = ctx["destination"] in events.find_touched(group, [ctx["destination"] or ""])
        if events.read_kind(group) in events.MESH_KINDS and on_destination:
            mesh_changes += 1
    reasons.append(f"{mesh_changes} mesh change events on {ctx['destination']} in any source")
    reasons.append(f"reporter=destination counted {common.format_count(sig['app_destination'])} 5xx: "
                   f"requests reached it")
    return {"exonerated": clean and mesh_changes == 0, "reasons": reasons}


def build_caller_alternatives(ctx: dict) -> list[dict]:
    """Return the caller-side alternatives: the caller's own fault, and (ambient) a per-caller sidecar limit."""
    caller = ctx["caller"]
    if not ctx["enforcer"]:
        return [{"alternative": f"{caller} application fault",
                 "reason": f"the 503s carry {ctx['flag']} at {caller}'s own proxy; it is the victim"}]
    at_waypoint = common.format_count(ctx["classes"][0]["by_reporter"].get("waypoint"))
    return [
        {"alternative": f"{', '.join(ctx['callers'])} application fault",
         "reason": f"the 503s carry {ctx['flag']} at the shared waypoint {ctx['enforcer']}; the callers are victims"},
        {"alternative": f"a per-caller pool limit in {caller}'s sidecar (scale {caller} out)",
         "reason": f"the 503s are counted at reporter=waypoint ({at_waypoint}) and the overflow counters belong to "
                   f"{ctx['enforcer']}, which every caller shares: more {caller} pods share the same limit"},
    ]


def build_alternatives(ctx: dict, alerts: dict | None) -> list[dict]:
    """Return the non-change alternatives ruled out by the counters (and the alerting services in a storm)."""
    sig = ctx["signatures"]
    destination = ctx["destination"]
    ruled: list[dict] = []
    if ctx["flag"] in ("UO", "UH"):
        ruled.append({"alternative": f"{destination} is failing",
                      "reason": f"reporter=destination counted {common.format_count(sig['app_destination'])} "
                                f"application 5xx: {destination} never saw the rejected requests"})
        ruled.extend(build_caller_alternatives(ctx))
    if alerts and ctx["onset_at"]:
        services = ", ".join(alerts["services"])
        ruled.append({"alternative": f"one of the {alerts['count']} alerting services ({services})",
                      "reason": f"they alerted from {alerts['first_at']}, after the onset at {ctx['onset_at']}, and "
                                f"no metric or span of theirs carries a failure mechanism"})
    return ruled


def count_object_candidates(candidates: list[dict]) -> int:
    """Return how many candidates match only by the object they change (no counter separates them)."""
    objects = 0
    for candidate in candidates:
        objects += 1 if candidate["mechanism_match"] == "object" else 0
    return objects


def describe_missing_counters(ctx: dict) -> str | None:
    """Return the sentence for overflow counters with no series: why they are missing and what that hides.

    A missing series is unknown, never 0 (stats-missing: proxyStatsMatcher trims the Envoy cluster stats)."""
    names: list[str] = []
    for item in ctx["overflow"]:
        if not item["present"]:
            names.append(item["counter"])
    if not names:
        return None
    patterns = signals.read_matcher_patterns(ctx["context"])
    verb = "is" if len(names) == 1 else "are"
    why = f"{verb} not in the data"
    if patterns is not None:
        why = f"{verb} not exported (proxyStatsMatcher only includes {', '.join(patterns)})"
    text = f"{', '.join(names)} {why}; a missing series is read as unknown, never as 0"
    rejection = "upstream_rq_pending_overflow" in names or "upstream_rq_active_overflow" in names
    if ctx["flag"] == "UO" and rejection:
        text += ("; which breaker rejected the requests (pending queue or active requests) cannot be confirmed "
                 "by counter")
    if signals.EJECTIONS_GAUGE in names:
        text += "; ejection cannot be ruled out from Envoy stats"
    return text


def describe_tie(exact: list[dict]) -> str | None:
    """Return the gap sentence when more than one change matches exactly and the counters cannot choose."""
    if len(exact) < 2:
        return None
    names: list[str] = []
    for candidate in exact:
        names.append(candidate["change_event"])
    text = (f"{' and '.join(names)} each lower a limit whose overflow counter rose; the counters cannot separate "
            f"them. {names[0]} ranks first as the earlier change")
    for candidate in exact[1:]:
        if candidate["is_emergency"]:
            record = candidate["change_record"] or "no change record"
            text += f"; {candidate['change_event']} is an emergency change ({record}), a deliberate recorded change"
    return text


def describe_pod_gap(ctx: dict, spans: list[dict]) -> str | None:
    """Return the gap sentence when a latency-only failure cannot be narrowed to pods (gray failure, N)."""
    if not ctx["latency_only"] or "pod" in ctx["latency"]["labels"]:
        return None
    threshold = common.to_number(ctx["latency"]["le"]) or 0.0
    for span in telemetry.find_slow_server_spans(spans, threshold):
        for key in span.get("attributes") or {}:
            if "pod" in key:
                return None
    return (f"no pod label on the latency histogram or the slow spans: which {ctx['destination']} pods are slow "
            f"cannot be named")


def list_gaps(ctx: dict, kinds: set[str], candidates: list[dict], finding: dict, spans: list[dict]) -> list[str]:
    """Return what the evidence cannot show, in plain sentences."""
    gaps: list[str] = []
    if ctx["mechanism"] is None:
        return gaps
    for kind, label in (("trace_span", "traces"), ("log_line", "logs")):
        if kind not in kinds:
            gaps.append(f"no {label} on the failing edge")
    objects = count_object_candidates(candidates)
    if objects > 1:
        gaps.append(f"{objects} candidates change {ctx['destination']} outside the mesh; no per-flag or per-config "
                    f"series exists to separate them further")
    if finding.get("evidence_log") and not finding.get("evidence_log_trace_id"):
        gaps.append("the dependency log line has no trace_id: joined to the incident by service and time only")
    for text in (describe_missing_counters(ctx), describe_tie(find_exact_candidates(candidates)),
                 describe_pod_gap(ctx, spans)):
        if text:
            gaps.append(text)
    return gaps


# --------------------------------------------------------------------
# DESCRIPTIONS FOR THE RESULT
# --------------------------------------------------------------------


def describe_mode(ctx: dict) -> dict | None:
    """Return the failure-mode row (mode, owner, first response): from the flag, or for a partial ejection, which
    carries no flag because no request failed."""
    if ctx["flag"]:
        return classify.mode_of(ctx["flag"])
    if ctx["mechanism"] == "partial_ejection":
        return {"flag": None, "mode": "partial_ejection", "owner": "owner of the DestinationRule change",
                "first_response": "find the outlierDetection diff and revert it; availability is unchanged, the "
                                  "remaining hosts carry the load"}
    return None


def describe_classes(ctx: dict) -> list[dict]:
    """Return each failing class with its counts by reporter, onset, last growth and mode."""
    described: list[dict] = []
    for entry in ctx["classes"]:
        described.append({
            "code": entry["code"], "flag": entry["flag"], "mode": classify.mode_of(entry["flag"])["mode"],
            "destination": entry["destination"], "by_reporter": dict(entry["by_reporter"]),
            "onset_at": common.format_minute(ctx["window"], entry["onset"]),
            "last_growth_at": common.format_minute(ctx["window"], entry["last_growth"]),
            "series_ids": entry["series_ids"],
        })
    return described


def describe_alerts(alerts: dict | None) -> dict | None:
    """Return the alert storm summary without the raw records."""
    if alerts is None:
        return None
    return {"count": alerts["count"], "services": alerts["services"], "alertnames": alerts["alertnames"],
            "first_at": alerts["first_at"], "last_at": alerts["last_at"], "incidents": 1}


def list_symptoms(alerts: dict | None) -> list[dict]:
    """Return one symptom record per alert in the storm (they belong to the one incident)."""
    symptoms: list[dict] = []
    for line in (alerts or {}).get("records", []):
        symptoms.append({"id": line["id"], "kind": "alert", "service": line.get("service"),
                         "at": line.get("timestamp"), "backend": line.get("backend"), "query": line.get("query")})
    return symptoms
