"""Change attribution for the 72 h scenarios (backend/app/domain/changes/): classify every 5xx/429 by
response_flags x reporter, search all four change sources and rank candidates by mechanism, never by recency (R10).

Full Flow:
  STEP 1: Counters -> failing classes and latency, reset- and gap-safe (signals, latency)
  STEP 2: Failing edge, mechanism, onset and the discriminator sentence (edge)
  STEP 3: Every change event of the four sources, assessed by mechanism and ranked (events, mechanism, ranking)
  STEP 4: Evidence from metrics, traces and logs; the alert storm grouped into one symptom set (evidence, telemetry)
  STEP 5: Finding, status, gaps (findings) and timing notes (notes)

Modules: common (time and numbers), events (the four sources, principals, delivery), signals (counters, failure
classes, overflow), latency (histograms), telemetry (spans, logs, alerts), edge (failing edge, enforcement point,
discriminator), mechanism (which field can cause which failure mode), ranking (candidates, verdicts), evidence (R9
links over the incident window), findings (finding, status, gaps), notes (phases, latency lead, pauses).
"""

from __future__ import annotations

from app.domain import classify
from app.domain.changes import edge, events, evidence, findings, latency, notes, ranking, signals, telemetry
from app.domain.changes.common import minute_of  # noqa: F401 - used by domain/recovery.py as changes.minute_of

# --------------------------------------------------------------------
# RESULT
# --------------------------------------------------------------------


def collect_kinds(items: list[dict]) -> set[str]:
    """Return the evidence kinds present (metric_series, trace_span, log_line, config_revision)."""
    kinds: set[str] = set()
    for item in items:
        kinds.add(item["kind"])
    return kinds


def choose_top(candidates: list[dict]) -> dict | None:
    """Return the first candidate when it is a cause or a latent limit, else None."""
    if candidates and candidates[0]["verdict"] in ("cause", "latent"):
        return candidates[0]
    return None


def is_certain(top: dict | None, candidates: list[dict]) -> bool:
    """Return True when the top change's own counter confirms it and no other change matches exactly as well."""
    if top is None or top.get("counter_confirmed") is False:
        return False
    return len(findings.find_exact_candidates(candidates)) < 2


def link_finding_record(bundle: dict, finding: dict, top: dict | None) -> list[dict]:
    """Return the change record of the finding as evidence (empty when the finding names no change)."""
    if not top or not finding.get("change_id"):
        return []
    record = evidence.index_records(bundle).get(finding["change_id"])
    item = evidence.link_evidence(record, "config_revision", finding["statement"])
    return [item] if item else []


def build_result(bundle: dict, ctx: dict, groups: list[dict], assessed: list[dict], candidates: list[dict],
                 linked: list[dict], alerts: dict | None) -> dict:
    """Return the full result: pick the finding from the top candidate or the mechanism, then status and gaps."""
    gap_ranges = signals.find_gap_ranges(ctx["table"], ctx["window"])
    unverifiable = ranking.find_unverifiable(assessed)
    top = choose_top(candidates)
    finding, missing = findings.choose_finding(bundle, ctx, groups, top, unverifiable, gap_ranges)
    kinds = collect_kinds(linked)
    corroborated = "trace_span" in kinds or "log_line" in kinds
    certain = is_certain(top, candidates)
    status, confidence = findings.decide_status(finding["kind"], top["mechanism_match"] if top else None,
                                                corroborated, certain)
    linked = linked + link_finding_record(bundle, finding, top)
    return {
        "status": status, "confidence": confidence, "finding": finding,
        "failure_mode": ctx["flag"], "mode_info": findings.describe_mode(ctx),
        "mechanism": ctx["mechanism"], "upstream": ctx["destination"], "caller": ctx["caller"],
        "onset": {"minute": ctx["onset"], "at": ctx["onset_at"]},
        "discriminator": edge.build_discriminator(ctx), "classes": findings.describe_classes(ctx),
        "candidates": candidates, "lookback_minutes": ctx["window"]["points"],
        "ruled_out": ranking.build_ruled_out_changes(assessed) + findings.build_alternatives(ctx, alerts),
        "sources_searched": ranking.count_sources(groups, candidates), "evidence": linked,
        "signals": classify.signals(bundle), "mesh": findings.judge_mesh(ctx, assessed),
        "alert_group": findings.describe_alerts(alerts), "symptoms": findings.list_symptoms(alerts),
        "incident_open": ctx["mechanism"] is not None, "missing": missing,
        "gaps": findings.list_gaps(ctx, kinds, candidates, finding, bundle["trace_spans"]),
        "data_quality": notes.describe_data_quality(gap_ranges), "notes": notes.describe_notes(ctx),
        "enforcement_point": ctx["enforcer"], "callers": ctx["callers"],
    }


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------


def analyse(bundle: dict) -> dict:
    """Return the attribution of a Part II bundle (adapters.advanced.to_bundle): Part I result keys plus
    `candidates`, `discriminator`, `classes`, `alert_group`, `mesh` and `missing`."""
    if "config_revisions" not in bundle or "counters" not in bundle:
        raise ValueError("analyse needs a bundle from adapters.advanced.to_bundle, not the raw fixture document")
    window = bundle["window"]
    # STEP 1: counters -> failing classes (code x flags x reporter) and latency, reset- and gap-safe
    table = signals.build_series_table(bundle)
    classes = signals.find_failure_classes(table)
    slow = latency.find_latency_degradation(table, window["points"])
    # STEP 2: failing edge, mechanism, onset and the discriminator sentence
    ctx = edge.build_edge_context(bundle, table, classes, slow)
    ctx["table"] = table
    # STEP 3: every change event of the four sources, assessed by mechanism and ranked
    groups = events.group_changes(bundle["config_revisions"], window)
    ctx["groups"] = groups
    ctx["commits"] = events.collect_commits(groups)
    assessed = ranking.assess_changes(groups, ctx)
    candidates = ranking.rank_candidates(assessed)
    # STEP 4: evidence from metrics, traces and logs; the alert storm grouped into one symptom set
    linked = evidence.collect_evidence(bundle, table, ctx)
    alerts = telemetry.group_alerts(bundle["log_lines"])
    # STEP 5: finding, status and gaps
    return build_result(bundle, ctx, groups, assessed, candidates, linked, alerts)
