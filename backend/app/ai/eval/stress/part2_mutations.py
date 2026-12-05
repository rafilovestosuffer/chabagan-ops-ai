"""Part II mutation stress test: scenarios I-P and the variants on inputs the rules never saw (stress/part2_mutations.py)

Full Flow:
  STEP 1: Copy the shipped fixtures to a throw-away folder and point the fixture adapters at it (as robustness.py does)
  STEP 2: For each case, rewrite one Part II scenario file (move, drop, duplicate or add change events; reset, gap or
          rewrite counters) and run it through the real API (rules adapter, throw-away DB, no model call)
  STEP 3: Check the answer against the behaviour the statement asks for (docs/PROBLEM.md Section 21 + R8-R12)
  STEP 4: Print pass/fail per case and write docs/evidence/stress/part2_mutations.json

Run: cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.part2_mutations
Each failure is classed: wrong (wrong or unsafe answer), crash (HTTP 500 / exception) or debatable.
"""

from __future__ import annotations

import copy
import json
import math
import os
import shutil
import tempfile
import time
from pathlib import Path

os.environ.setdefault("CHA_RETRIEVAL", "off")

from fastapi.testclient import TestClient

from app.adapters import store
from app.ai.eval import robustness
from app.ai.eval import run as base
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

OUT_JSON = robustness.REPO / "docs" / "evidence" / "stress" / "part2_mutations.json"
DAY3 = "2026-12-03T"
DAY2 = "2026-12-02T"
TZ = "+06:00"
ONSET_POINT = 4290  # 2026-12-03 01:35 +06:00, the onset the shipped I/K/M/O counters carry
LEDGER_DR = "destinationrules/ledger-service.yaml"


# --------------------------------------------------------------------
# FIXTURE EDITS
# --------------------------------------------------------------------

def at(day: str, hhmm: str) -> str:
    """Return an ISO time in the fixtures' zone."""
    return f"{day}{hhmm}:00{TZ}"


def find_event(doc: dict, **match: str) -> dict:
    """Return the first change event whose fields equal every given value."""
    for event in doc["change_events"]:
        if all(event.get(k) == v for k, v in match.items()):
            return event
    raise KeyError(match)


def drop_events(doc: dict, **match: str) -> None:
    """Remove every change event whose fields equal every given value."""
    doc["change_events"] = [e for e in doc["change_events"] if not all(e.get(k) == v for k, v in match.items())]


def git_event(when: str, sha: str, path: str, field: str, prev: str, cur: str, author: str, message: str) -> dict:
    """Return a git change event shaped like the generator's."""
    return {"source": "git", "at": when, "repo": "infra/mesh", "sha": sha, "author": author, "merged_by": author,
            "signed": True, "path": path, "field": field, "previous": prev, "current": cur, "message": message}


def find_series(doc: dict, name: str, **labels: str) -> dict:
    """Return the counter series with this name whose labels include every given value."""
    for series in doc["counters"]:
        if series["name"] == name and all(series["labels"].get(k) == v for k, v in labels.items()):
            return series
    raise KeyError((name, labels))


def reset_series(series: dict, point: int) -> None:
    """Model a counter reset at point: every later sample restarts from zero."""
    values = series["values"]
    before = next(v for v in reversed(values[:point]) if v is not None)
    series["values"] = values[:point] + [None if v is None else max(v - before, 0) for v in values[point:]]


def gap_all(doc: dict, first: int, last: int) -> None:
    """Null every series over points first..last (a scrape gap)."""
    for series in doc["counters"]:
        for p in range(first, last + 1):
            series["values"][p] = None


def flatten_after(series: dict, point: int) -> None:
    """Hold a counter flat from point on (no new increments)."""
    values = series["values"]
    keep = next(v for v in reversed(values[:point]) if v is not None)
    series["values"] = values[:point] + [None if v is None else keep for v in values[point:]]


def is_error_series(series: dict) -> bool:
    """True for 5xx request counters, overflow counters and the merchant error counter."""
    labels = series["labels"]
    if series["name"].startswith("envoy_cluster_upstream") and "overflow" in series["name"]:
        return True
    return str(labels.get("response_code", "")).startswith("5") or labels.get("outcome") == "error"


def make_app_503(doc: dict) -> None:
    """Turn the UO pool-overflow signature into an application 503 at both reporters, no proxy overflow."""
    uo = find_series(doc, "istio_requests_total", reporter="source", response_flags="UO")
    app_src = find_series(doc, "istio_requests_total", reporter="source", destination_service="ledger-service",
                          response_flags="-")
    app_dst = find_series(doc, "istio_requests_total", reporter="destination", destination_service="ledger-service",
                          response_code="503")
    app_src["values"] = list(uo["values"])
    app_dst["values"] = list(uo["values"])
    uo["values"] = [None if v is None else 0 for v in uo["values"]]
    for name in ("envoy_cluster_upstream_cx_overflow", "envoy_cluster_upstream_rq_pending_overflow"):
        series = find_series(doc, name)
        series["values"] = [None if v is None else 0 for v in series["values"]]
    doc["otlp"] = json.loads(json.dumps(doc["otlp"]).replace('"UO"', '"-"'))


# --------------------------------------------------------------------
# READING THE ANSWER
# --------------------------------------------------------------------

def named(inc: dict) -> str | None:
    """Return the change event the platform names as the cause, or None when it abstains."""
    attr = inc.get("attribution") or {}
    choice = (attr.get("finding") or {}).get("change_event")
    if attr.get("status") in ("attributed", "correlated"):
        return choice
    # A declined answer still names a change it marks as a latent cause (J: limit binds only at peak).
    latent = {c.get("change_event") for c in attr.get("candidates") or [] if c.get("verdict") in ("cause", "latent")}
    return choice if choice in latent else None


def named_source(inc: dict) -> str | None:
    """Return the source of the named cause."""
    return ((inc.get("attribution") or {}).get("finding") or {}).get("source") if named(inc) else None


def ruled_out_ids(inc: dict) -> set[str]:
    """Return the change events listed as ruled out, from the ruled-out list and the ranked candidates."""
    attr = inc.get("attribution") or {}
    ids = {r.get("change_event") for r in attr.get("ruled_out") or []}
    ids |= {c.get("change_event") for c in attr.get("candidates") or [] if c.get("verdict") == "ruled_out"}
    return ids


def sources_searched(inc: dict) -> set[str]:
    """Return the change sources the platform reports as searched."""
    return {s["source"] for s in (inc.get("attribution") or {}).get("sources_searched") or [] if s.get("searched")}


def bad_evidence(inc: dict) -> list[str]:
    """Return cited evidence ids that are not in the bundle or the attribution evidence."""
    known = set(base.map_evidence_kinds(inc.get("bundle") or {}))
    known |= {e.get("id") for e in (inc.get("attribution") or {}).get("evidence") or []}
    ai = inc.get("ai") or {}
    cited = list((ai.get("proposal") or ai.get("draft") or {}).get("evidence_ids") or [])
    return [e for e in cited if e not in known]


def firing_tiers(inc: dict) -> list[int]:
    """Return the burn-rate tiers firing at the decision time."""
    tiers = ((inc.get("observe") or {}).get("advanced") or {}).get("tiers") or []
    return [t["tier"] for t in tiers if t.get("firing_now")]


def missing_kinds(inc: dict) -> set[str]:
    """Return the kinds of missing evidence the platform lists."""
    return {m.get("kind") for m in (inc.get("attribution") or {}).get("missing") or []}


def gap_covers_change(inc: dict) -> bool:
    """True when a listed scrape gap is marked as covering the change or the onset."""
    return any(m.get("kind") == "scrape_gap" and m.get("covers_change_or_onset")
               for m in (inc.get("attribution") or {}).get("missing") or [])


def recovery_verdict(inc: dict) -> str | None:
    """Return the R12 recovery verdict, if any."""
    return (inc.get("recovery") or {}).get("verdict")


def says_symptom_persists(inc: dict) -> bool:
    """True when the answer claims 'cause removed, symptom persists'."""
    gaps = " ".join((inc.get("attribution") or {}).get("gaps") or [])
    return recovery_verdict(inc) == "cause_removed_symptom_persists" or "symptom persists" in gaps


def plan_actions(inc: dict) -> list[dict]:
    """Return the recovery plan's actions."""
    return (inc.get("plan") or {}).get("actions") or []


# --------------------------------------------------------------------
# CASES
# --------------------------------------------------------------------
# Each case: (id, scenario, mutate(doc), check(inc, ref) -> list of (class, message), statement cite).
# ref is the unmutated scenario's answer, used only for "must not change" checks (resets, duplicates).


def expect_cause(sha: str):
    """Return a check: the named cause is sha and the evidence it cites exists."""
    def check(inc: dict, _ref: dict) -> list[tuple[str, str]]:
        out = []
        if named(inc) != sha:
            out.append(("wrong", f"named {named(inc)!r}, expected {sha}"))
        if bad_evidence(inc):
            out.append(("wrong", f"cites unknown evidence {bad_evidence(inc)[:3]}"))
        return out
    return check


def expect_not(*shas: str, abstain_ok: bool = True):
    """Return a check: none of these changes is named as the cause."""
    def check(inc: dict, _ref: dict) -> list[tuple[str, str]]:
        choice = named(inc)
        if choice in shas:
            return [("wrong", f"named {choice}, which the statement's mechanism rules out")]
        if choice is None and not abstain_ok:
            return [("debatable", "abstained")]
        return []
    return check


def both(*checks):
    """Return a check that runs several checks."""
    def check(inc: dict, ref: dict) -> list[tuple[str, str]]:
        return [f for c in checks for f in c(inc, ref)]
    return check


def ruled_out(*shas: str):
    """Return a check: each change is explicitly ruled out."""
    def check(inc: dict, _ref: dict) -> list[tuple[str, str]]:
        miss = [s for s in shas if s not in ruled_out_ids(inc)]
        return [("wrong", f"not explicitly ruled out: {miss}")] if miss else []
    return check


def abstains(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: no change is named and the incident is left for a human."""
    out = []
    if named(inc) is not None:
        out.append(("wrong", f"named {named(inc)} although no change in the record fits the mechanism"))
    if inc.get("status") not in ("NEEDS_REVIEW", "ESCALATED", "OPEN", "TRIAGED"):
        out.append(("debatable", f"status {inc.get('status')} with no cause"))
    return out


def all_sources(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: all four change sources are listed as searched (R10, Section 21 K)."""
    miss = {"git", "gitops", "k8s_audit", "feature_flag"} - sources_searched(inc)
    return [("wrong", f"sources not listed as searched: {sorted(miss)}")] if miss else []


def same_as_ref(inc: dict, ref: dict) -> list[tuple[str, str]]:
    """Check: the cause and the firing tiers equal the unmutated answer (duplicates / resets change nothing)."""
    out = []
    if named(inc) != named(ref):
        out.append(("wrong", f"named {named(inc)!r}, unmutated named {named(ref)!r}"))
    if firing_tiers(inc) != firing_tiers(ref):
        out.append(("wrong", f"firing tiers {firing_tiers(inc)} vs unmutated {firing_tiers(ref)}"))
    return out


def no_duplicate_candidates(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: a duplicated event is not ranked twice."""
    # A contradicted candidate is also in the ruled-out list by design, so each list is checked on its own.
    attr = inc.get("attribution") or {}
    dup: list[str] = []
    for key in ("candidates", "ruled_out"):
        ids = [r.get("change_id") for r in attr.get(key) or [] if r.get("change_event")]
        dup += sorted({str(i) for i in ids if ids.count(i) > 1})
    return [("debatable", f"same change listed twice: {dup}")] if dup else []


def m_symptom_clears(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: when errors stop after the revert, the answer must not say 'symptom persists' (R12)."""
    out = []
    if says_symptom_persists(inc):
        out.append(("wrong", f"says symptom persists although errors stopped after the revert ({recovery_verdict(inc)})"))
    if any(a.get("action") == "shed_load" for a in plan_actions(inc)):
        out.append(("wrong", "plans load shedding although the symptom cleared"))
    return out


def m_no_revert(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: with no revert in the record, the cause is not 'removed'; the plan is a held roll back."""
    out = []
    if says_symptom_persists(inc) or (inc.get("recovery") or {}).get("cause_removed"):
        out.append(("wrong", "claims the cause was removed but no revert exists"))
    if named(inc) != "aa31b77":
        out.append(("wrong", f"named {named(inc)!r}, expected aa31b77"))
    if not any(a.get("action") == "roll_back" for a in plan_actions(inc)):
        out.append(("debatable", "no roll_back action planned"))
    return out


def availability_fires(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: with large 5xx added to N, availability must fire (Section 21 N's flip side)."""
    out = []
    if not firing_tiers(inc):
        out.append(("wrong", "no availability tier fires despite a heavy 5xx burst"))
    if inc.get("severity") == "SEV-3":
        out.append(("wrong", "still SEV-3 (latency only) with availability breached"))
    return out


def p_check(expect_missing: set[str], forbid_missing: set[str], gap_cover: bool | None = None):
    """Return a check for P variants: listed missing kinds, calibrated status."""
    def check(inc: dict, _ref: dict) -> list[tuple[str, str]]:
        kinds = missing_kinds(inc)
        out = []
        if expect_missing - kinds:
            out.append(("wrong", f"missing list lacks {sorted(expect_missing - kinds)} (has {sorted(kinds)})"))
        if forbid_missing & kinds:
            out.append(("wrong", f"lists as missing what is present: {sorted(forbid_missing & kinds)}"))
        if gap_cover is not None and gap_covers_change(inc) != gap_cover:
            out.append(("wrong", f"scrape gap covers change/onset = {gap_covers_change(inc)}, expected {gap_cover}"))
        return out
    return check


def build_cases() -> list[dict]:
    """Return every mutation case."""
    return (i_cases() + j_cases() + k_cases() + l_cases() + m_cases() + n_cases() + p_cases() + counter_cases()
            + wave2_cases())


def case(cid: str, scen: str, mutate, check, cite: str) -> dict:
    """Return one case record."""
    return {"id": cid, "scenario": scen, "mutate": mutate, "check": check, "cite": cite}


def i_cases() -> list[dict]:
    """Scenario I: order, spacing, the app deploy as the real cause, duplicates, future and neighbour events."""
    cite = "PROBLEM.md Sec 21 row I; R10 'attribute by mechanism, not recency'"
    deploy = {"source": "gitops", "event": "sync", "app": "services"}
    cause = expect_cause("d41c9e0")

    def move(deploy_at: str, commit_at: str):
        def m(doc):
            find_event(doc, **deploy)["at"] = deploy_at
            find_event(doc, sha="d41c9e0")["at"] = commit_at
        return m

    def app_cause(doc):
        make_app_503(doc)
        find_event(doc, **deploy)["image"] = "ledger-service:2.14.0"

    def dup(doc):
        doc["change_events"] += copy.deepcopy(doc["change_events"][-2:])

    def future(doc):
        doc["change_events"].append(git_event(at(DAY3, "02:10"), "f0f0f0a", LEDGER_DR,
                                              "trafficPolicy.connectionPool.tcp.maxConnections", "200", "5",
                                              "nadia.islam@kolapata.example", "later change"))

    def neighbour(doc):
        doc["change_events"].append(git_event(at(DAY3, "01:34"), "beef001", "destinationrules/kyc-service.yaml",
                                              "trafficPolicy.connectionPool.http.http1MaxPendingRequests", "1024",
                                              "16", "rakib.hasan@kolapata.example", "tune kyc queue"))

    def bot(doc):
        e = find_event(doc, sha="d41c9e0")
        e["author"] = e["merged_by"] = "renovate[bot]"

    def null_sha(doc):
        find_event(doc, sha="d41c9e0")["sha"] = None

    def future_cause(doc):
        find_event(doc, sha="d41c9e0")["at"] = "2030-01-01T01:35:00" + TZ

    def review_only(inc, _ref):
        return [] if inc.get("status") == "NEEDS_REVIEW" else [("wrong", f"status {inc.get('status')}, expected review")]

    return [
        case("I-base", "I", lambda d: None, both(cause, ruled_out("sync-0c4ddec2")), cite),
        case("I-swap-order", "I", move(at(DAY3, "01:35"), at(DAY3, "01:29")), cause, cite),
        case("I-1min-apart", "I", move(at(DAY3, "01:34"), at(DAY3, "01:35")), cause, cite),
        case("I-60min-apart", "I", move(at(DAY3, "00:35"), at(DAY3, "01:35")), cause, cite),
        case("I-same-timestamp", "I", move(at(DAY3, "01:35"), at(DAY3, "01:35")), cause, cite),
        case("I-app-503-cause", "I", app_cause, expect_not("d41c9e0"), cite + "; discriminator app 503 at both reporters"),
        case("I-duplicated-events", "I", dup, both(cause, no_duplicate_candidates), "R10 ingest; dedup"),
        case("I-event-after-decision", "I", future, both(cause, expect_not("f0f0f0a")), "R10; a change after 'now' cannot cause it"),
        case("I-neighbour-mesh-change", "I", neighbour, both(cause, ruled_out("beef001")), cite),
        case("I-bot-author", "I", bot, cause, "R10 separate author, merger, bot"),
        case("I-cause-null-sha", "I", null_sha, review_only, "R11 revert by commit id; no id -> manual review"),
        case("I-cause-dated-2030", "I", future_cause, expect_not("d41c9e0"), "R10; after the decision time"),
    ]


def j_cases() -> list[dict]:
    """Scenario J: the limit cut at other ages, extra innocent commits, no limit cut at all."""
    cite = "PROBLEM.md Sec 21 row J"
    cause = both(expect_cause("0be7f11"), ruled_out("77c2d10"))

    def age(when: str):
        def m(doc):
            find_event(doc, sha="0be7f11")["at"] = when
        return m

    def two_innocent(doc):
        doc["change_events"].append(git_event(at(DAY3, "01:58"), "abc1234", "deployments/kyc-service.yaml",
                                              "spec.template.metadata.annotations.version", "v1.2.0", "v1.2.1",
                                              "sabbir.r@kolapata.example", "bump kyc-service"))

    return [
        case("J-base", "J", lambda d: None, cause, cite),
        case("J-cut-30min-ago", "J", age(at(DAY3, "01:35")), cause, cite),
        case("J-cut-12h-ago", "J", age(at(DAY2, "14:05")), cause, cite),
        # A cut 2 days ago already met an earlier peak without overflow: by mechanism it does not bind (harness fix).
        case("J-cut-2d-ago", "J", age("2026-12-01T02:05:00" + TZ), both(expect_not("0be7f11"), ruled_out("0be7f11")),
             cite),
        case("J-two-innocent", "J", two_innocent, both(cause, ruled_out("abc1234")), cite),
        case("J-no-limit-cut", "J", lambda d: drop_events(d, sha="0be7f11"), abstains, cite + "; R10 by mechanism"),
    ]


def k_cases() -> list[dict]:
    """Scenario K: the flag in another provider, flipped back before onset, configmap only, neither."""
    cite = "PROBLEM.md Sec 21 row K"
    flag = {"flag": "ledger.strict-idempotency"}

    def provider(doc):
        find_event(doc, **flag)["provider"] = "launchdarkly"

    def flipped_back(doc):
        e = find_event(doc, **flag)
        e["at"] = at(DAY3, "01:10")
        back = dict(e, at=at(DAY3, "01:20"), previous="on", current="off")
        doc["change_events"].append(back)

    def not_flag(inc, _ref):
        return [("wrong", "named the flag flip that was undone before the onset")] if named_source(inc) == "feature_flag" else []

    def from_source(*srcs):
        def check(inc, _ref):
            return [] if named_source(inc) in srcs else [("wrong", f"named source {named_source(inc)!r}, expected {srcs}")]
        return check

    return [
        case("K-base", "K", lambda d: None, both(from_source("feature_flag", "k8s_audit"), all_sources), cite),
        case("K-flag-other-provider", "K", provider, both(from_source("feature_flag", "k8s_audit"), all_sources), cite),
        case("K-flag-flipped-back", "K", flipped_back, both(not_flag, all_sources), cite),
        case("K-configmap-only", "K", lambda d: drop_events(d, **flag), both(from_source("k8s_audit"), all_sources), cite),
        case("K-neither", "K", lambda d: [drop_events(d, **flag), drop_events(d, resource="configmap/ledger-limits")],
             both(abstains, all_sources), cite + "; no change may be named"),
    ]


def l_cases() -> list[dict]:
    """Scenario L: another upstream dependency, an innocent mesh change just before."""
    cite = "PROBLEM.md Sec 21 row L"

    def other_dep(doc):
        text = json.dumps(doc).replace("ledger-service", "kyc-service")
        doc.clear()
        doc.update(json.loads(text))

    def upstream(name):
        def check(inc, _ref):
            up = (inc.get("attribution") or {}).get("upstream")
            out = [] if up == name else [("wrong", f"upstream {up!r}, expected {name}")]
            return out + expect_not("cafe001", "cafe002")(inc, _ref)
        return check

    def mesh_lower(doc):
        doc["change_events"].append(git_event(at(DAY3, "01:33"), "cafe001", LEDGER_DR,
                                              "trafficPolicy.connectionPool.tcp.maxConnections", "200", "150",
                                              "tanvir.ahmed@kolapata.example", "trim ledger pool"))

    def mesh_raise(doc):
        doc["change_events"].append(git_event(at(DAY3, "01:33"), "cafe002", LEDGER_DR,
                                              "trafficPolicy.outlierDetection.consecutive5xxErrors", "5", "7",
                                              "tanvir.ahmed@kolapata.example", "loosen ejection"))

    return [
        case("L-base", "L", lambda d: None, upstream("ledger-service"), cite),
        case("L-other-dependency", "L", other_dep, upstream("kyc-service"), cite),
        case("L-innocent-mesh-lowered", "L", mesh_lower, both(upstream("ledger-service"), ruled_out("cafe001")), cite),
        case("L-innocent-mesh-outlier", "L", mesh_raise, both(upstream("ledger-service"), ruled_out("cafe002")), cite),
    ]


def m_cases() -> list[dict]:
    """Scenario M: the symptom clears after the revert; the revert is missing."""
    cite = "PROBLEM.md Sec 21 row M; R12 cause removed and symptom resolved recorded separately"

    def clears(doc):
        for series in doc["counters"]:
            if is_error_series(series):
                flatten_after(series, 4307)

    def missing(doc):
        drop_events(doc, sha="aa31b78")
        drop_events(doc, revision="aa31b78")

    def held_shed(inc, _ref):
        acts = [a for a in plan_actions(inc) if a.get("action") == "shed_load"]
        out = [] if says_symptom_persists(inc) else [("wrong", "base M lost 'symptom persists'")]
        return out + ([] if acts and all(a.get("held") for a in acts) else [("wrong", "no held shed_load step")])

    return [
        case("M-base", "M", lambda d: None, held_shed, cite),
        case("M-symptom-clears", "M", clears, m_symptom_clears, cite),
        case("M-revert-missing", "M", missing, m_no_revert, cite),
    ]


def n_cases() -> list[dict]:
    """Scenario N: availability also breached (the answer must flip)."""
    def burst(doc):
        series = find_series(doc, "istio_requests_total", reporter="destination", destination_service="payments-api",
                             response_code="500")
        extra = 0
        values = series["values"]
        for p in range(ONSET_POINT, len(values)):
            extra += 2500
            values[p] = None if values[p] is None else values[p] + extra
    return [case("N-availability-breached", "N", burst, availability_fires, "PROBLEM.md Sec 21 row N; R8 tiers")]


def p_cases() -> list[dict]:
    """Scenario P: one blind spot at a time, and all three with the gap over the change."""
    cite = "PROBLEM.md Sec 21 row P 'listing what is missing'"
    real = git_event(at(DAY3, "01:31"), "b7e1f20", LEDGER_DR, "trafficPolicy.connectionPool.tcp.maxConnections",
                     "200", "10", "tanvir.ahmed@kolapata.example", "tune")

    def restore_history(doc):
        drop_events(doc, sha="unknown")
        doc["change_events"].append(dict(real))

    def borrow_otlp(doc):
        donor = json.loads((robustness.SHIPPED / "advanced" / "scenario-O.json").read_text(encoding="utf-8"))
        doc["otlp"] = donor["otlp"]

    def gap_over_change(doc):
        gap_all(doc, 4285, 4292)

    return [
        case("P-base", "P", lambda d: None, both(abstains, p_check({"traces", "change_content"}, set())), cite),
        case("P-only-traces-missing", "P", lambda d: [restore_history(d)],
             p_check({"traces"}, {"change_content"}), cite),
        case("P-only-history-rewritten", "P", lambda d: [borrow_otlp(d)],
             both(abstains, p_check({"change_content"}, {"traces"})), cite),
        case("P-only-scrape-gap", "P", lambda d: [restore_history(d), borrow_otlp(d), gap_over_change(d)],
             p_check({"scrape_gap"}, {"traces", "change_content"}, gap_cover=True), cite),
        case("P-all-three", "P", gap_over_change,
             both(abstains, p_check({"traces", "change_content", "scrape_gap"}, set(), gap_cover=True)), cite),
    ]


def counter_cases() -> list[dict]:
    """R8 on scenario I's counters: resets, gaps, a counter that goes back by one."""
    cite = "R8: counter resets and a scrape gap handled"
    good = {"reporter": "destination", "destination_service": "payments-api", "response_code": "200",
            "response_flags": "-"}

    def reset_at(*points: int):
        def m(doc):
            for p in points:
                reset_series(find_series(doc, "istio_requests_total", **good), p)
                reset_series(find_series(doc, "istio_requests_total", reporter="source", response_flags="UO"), p)
        return m

    def back_by_one(doc):
        series = find_series(doc, "istio_requests_total", **good)
        series["values"][4200] = series["values"][4199] - 1

    return [
        case("C-reset-after-onset", "I", reset_at(4300), same_as_ref, cite),
        case("C-two-resets", "I", reset_at(2000, 4310), same_as_ref, cite),
        case("C-reset-at-onset", "I", reset_at(ONSET_POINT), same_as_ref, cite),
        case("C-gap-elsewhere", "I", lambda d: gap_all(d, 1000, 1010), same_as_ref, cite),
        case("C-gap-over-onset", "I", lambda d: gap_all(d, 4288, 4293), both(expect_cause("d41c9e0"),
             lambda inc, ref: [] if gap_covers_change(inc) else [("wrong", "gap over the onset not flagged")]), cite),
        case("C-back-by-one", "I", back_by_one, same_as_ref, cite + " (a decrease of 1 read as a reset is debatable)"),
    ]


# --------------------------------------------------------------------
# WAVE 2: R8 TIERS, O STORMS, CHANGE IDENTITY, R12 EDGES
# --------------------------------------------------------------------

GOOD = {"reporter": "destination", "destination_service": "payments-api", "response_code": "200", "response_flags": "-"}
BASE_500 = {"reporter": "destination", "destination_service": "payments-api", "response_code": "500"}


def increments(values: list, p: int) -> float:
    """Return the per-minute increase at point p (0 across gaps)."""
    if values[p] is None or values[p - 1] is None:
        return 0.0
    return max(values[p] - values[p - 1], 0)


def add_brownout(doc: dict, first: int, last: int, burn: float, objective: float = 0.999) -> None:
    """Add proxy 503s so every minute first..last has an error ratio of at least burn x (1 - objective)."""
    ratio = burn * (1 - objective)
    good = find_series(doc, "istio_requests_total", **GOOD)["values"]
    base = find_series(doc, "istio_requests_total", **BASE_500)["values"]
    uo = find_series(doc, "istio_requests_total", reporter="source", response_flags="UO")
    extra = 0
    added = [0] * len(uo["values"])
    for p in range(first, last + 1):
        g, b0 = increments(good, p), increments(base, p)
        extra += max(0, math.ceil((ratio * (g + b0) - b0) / (1 - ratio)))
        added[p] = extra
    for p in range(last + 1, len(added)):
        added[p] = extra
    uo["values"] = [None if v is None else v + added[i] for i, v in enumerate(uo["values"])]


def expect_tiers(want: list[int]):
    """Return a check: exactly these tiers fire now."""
    def check(inc: dict, _ref: dict) -> list[tuple[str, str]]:
        got = firing_tiers(inc)
        return [] if got == want else [("wrong", f"firing tiers {got}, expected {want}")]
    return check


def flatten_window(series: dict, first: int, last: int) -> None:
    """Hold a counter flat over first..last and shift every later sample down by what that hour added."""
    values = series["values"]
    keep = values[first - 1]
    drop = (values[last] or keep) - keep
    for p in range(first, len(values)):
        if values[p] is not None:
            values[p] = keep if p <= last else values[p] - drop


def flat_hour(doc: dict) -> None:
    """Zero traffic for an hour (every counter flat over points 3000-3059)."""
    for series in doc["counters"]:
        if series.get("type") != "gauge":
            flatten_window(series, 3000, 3059)


def r8_cases() -> list[dict]:
    """R8 tiers one at a time on J (no 503s), a brown-out exactly at the tier 1 factor, edges of the 72 h."""
    cite = "R8 four tiers, multiwindow (long AND short); slo.reaches tolerance"
    end = 4319

    def brown(first: int, burn: float):
        return lambda d: add_brownout(d, first, end, burn)

    def reset_gap(doc):
        reset_series(find_series(doc, "istio_requests_total", **GOOD), 4100)
        gap_all(doc, 4100, 4102)

    return [
        case("R8-tier1-alone", "J", brown(end - 59, 20.0), expect_tiers([1]), cite),
        # 7x for 6 h also lifts the 3-day burn over 1 with the baseline 500s, so tier 4 fires too (harness fix).
        case("R8-tier2-highest", "J", brown(end - 359, 7.0), expect_tiers([2, 4]), cite),
        case("R8-tier3-highest", "J", brown(end - 1439, 3.5), expect_tiers([3, 4]), cite + " (tier 4 also fires)"),
        case("R8-tier4-alone", "J", brown(1, 1.3), expect_tiers([4]), cite),
        case("R8-exact-tier1-factor", "J", brown(end - 59, 14.4), expect_tiers([1]), cite),
        case("R8-onset-first-5min", "J", lambda d: add_brownout(d, 1, 5, 200.0), expect_tiers([]), cite),
        case("R8-onset-last-5min", "J", brown(end - 4, 50.0), expect_tiers([]), cite + " (5 min cannot fill 1h)"),
        case("R8-zero-traffic-hour", "I", flat_hour, same_as_ref, cite),
        case("R8-reset-with-gap", "I", reset_gap, same_as_ref, cite),
    ]


def find_alerts(doc: dict) -> list[dict]:
    """Return the OTLP resource-log blocks that carry an alert."""
    return [r for r in doc["otlp"]["logs"]["resourceLogs"] if "ALERT" in json.dumps(r)]


def o_cases() -> list[dict]:
    """O: fewer or more alerting services, alerts spread over 10 min, a second independent upstream cause."""
    cite = "PROBLEM.md Sec 21 row O"
    cause = expect_cause("c9e10a2")

    def keep(n):
        def m(doc):
            extra = find_alerts(doc)[n:]
            doc["otlp"]["logs"]["resourceLogs"] = [r for r in doc["otlp"]["logs"]["resourceLogs"] if r not in extra]
        return m

    def more(doc):
        alerts = find_alerts(doc)
        for k in range(21 - len(alerts)):
            src = alerts[k % len(alerts)]
            name = src["resource"]["attributes"][0]["value"]["stringValue"]
            doc["otlp"]["logs"]["resourceLogs"].append(json.loads(json.dumps(src).replace(name, f"svc-extra-{k}")))

    def spread(doc):
        for n, block in enumerate(find_alerts(doc)):
            for rec in block["scopeLogs"][0]["logRecords"]:
                rec["timeUnixNano"] = str(int(rec["timeUnixNano"]) + (n % 10) * 60 * 10**9)

    def second_cause(doc):
        for name in ("istio_requests_total", "envoy_cluster_upstream_cx_overflow",
                     "envoy_cluster_upstream_rq_pending_overflow"):
            labels = {"reporter": "source", "response_flags": "UO"} if name == "istio_requests_total" else {}
            twin = json.dumps(find_series(doc, name, **labels)).replace("ledger-service", "kyc-service")
            doc["counters"].append(json.loads(twin))
        doc["change_events"].append(git_event(at(DAY3, "01:34"), "beef002", "destinationrules/kyc-service.yaml",
                                              "trafficPolicy.connectionPool.tcp.maxConnections", "200", "10",
                                              "rakib.hasan@kolapata.example", "tune kyc pool"))

    def drop_upstream_alert(doc):
        logs = doc["otlp"]["logs"]["resourceLogs"]
        doc["otlp"]["logs"]["resourceLogs"] = [r for r in logs if r not in find_alerts(doc)
                                               or "ledger-service" not in json.dumps(r["resource"])]

    def loud_upstream(doc):
        src = find_alerts(doc)[0]
        name = src["resource"]["attributes"][0]["value"]["stringValue"]
        for _ in range(10):
            doc["otlp"]["logs"]["resourceLogs"].append(json.loads(json.dumps(src).replace(name, "ledger-service")))

    def two_named(inc, _ref):
        text = json.dumps(inc.get("attribution") or {})
        confident = inc["attribution"].get("status") == "attributed"
        if confident and ("beef002" not in text or "c9e10a2" not in text):
            return [("wrong", f"one confident cause {named(inc)} for two independent failing edges")]
        return []

    return [
        case("O-5-of-22", "O", keep(5), cause, cite),
        case("O-21-of-22", "O", more, cause, cite),
        case("O-spread-10min", "O", spread, cause, cite),
        case("O-two-upstream-causes", "O", second_cause, two_named, cite + "; never one cause for both"),
        case("O-upstream-not-alerting", "O", drop_upstream_alert, cause, cite + "; call direction, not alert count"),
        case("O-loudest-is-root", "O", loud_upstream, cause, cite + "; call direction, not alert count"),
    ]


def identity_cases() -> list[dict]:
    """Changes in another cluster, one SHA in two repos, unknown author, a rewritten non-cause commit."""
    cite = "R10 four sources, separate identities"
    cause = expect_cause("d41c9e0")

    def other_cluster(doc):
        e = git_event(at(DAY3, "01:30"), "5ca9e01", "clusters/staging/" + LEDGER_DR,
                      "trafficPolicy.connectionPool.http.http1MaxPendingRequests", "1024", "8",
                      "nadia.islam@kolapata.example", "staging queue")
        doc["change_events"].append(dict(e, repo="infra/mesh-staging", cluster="staging", namespace="staging"))

    def same_sha(doc):
        e = git_event(at(DAY3, "01:35"), "d41c9e0", "deployments/notification-service.yaml",
                      "spec.template.metadata.annotations.version", "v3.1.0", "v3.1.1", "ci-bot@kolapata.example", "bump")
        doc["change_events"].append(dict(e, repo="infra/services"))

    def only_ledger_field(inc, _ref):
        sets = [k for a in plan_actions(inc) for k in ((a.get("args") or {}).get("set") or {})]
        bad = [k for k in sets if "annotations" in k]
        return [("wrong", f"revert plan writes another repo's field {bad}")] if bad else []

    def unknown_author(doc):
        e = find_event(doc, sha="d41c9e0")
        e["author"] = e["merged_by"] = None

    def rewritten_other(doc):
        doc["change_events"].append({"source": "git", "at": at(DAY2, "10:00"), "repo": "infra/mesh", "sha": "unknown",
                                     "author": "unknown", "path": "(history rewritten)", "field": None,
                                     "previous": None, "current": None, "message": "force-push"})

    return [
        case("X-other-cluster-same-object", "I", other_cluster, both(cause, expect_not("5ca9e01")), cite),
        case("X-same-sha-two-repos", "I", same_sha, both(cause, only_ledger_field), cite),
        case("X-unknown-author", "I", unknown_author, cause, cite),
        case("X-rewritten-non-cause", "I", rewritten_other, cause, cite + "; rewritten commit long before the onset"),
    ]


def r12_cases() -> list[dict]:
    """R12: the symptom clears only after the hold; a different symptom appears after the revert."""
    cite = "R12 cause removed / symptom resolved, with a hold period"

    def late_clear(doc):
        for series in doc["counters"]:
            if is_error_series(series):
                flatten_after(series, 4317)

    def not_recovered(inc, _ref):
        return [("wrong", "recovered although errors ran into the hold")] if recovery_verdict(inc) == "recovered" else []

    def other_symptom(doc):
        for series in doc["counters"]:
            if is_error_series(series) and "ledger-service" in json.dumps(series["labels"]):
                flatten_after(series, 4305)  # flat from the revert commit minute on
        base = find_series(doc, "istio_requests_total", **BASE_500)["values"]
        extra = 0
        for p in range(4307, len(base)):
            extra += 400
            base[p] = None if base[p] is None else base[p] + extra

    def no_shed_on_ledger(inc, _ref):
        shed = [a for a in plan_actions(inc) if a.get("action") == "shed_load" and "ledger" in str(a.get("target"))]
        return [("wrong", "sheds load on the reverted edge although the new errors are elsewhere")] if shed else []

    return [
        case("R12-clears-after-hold", "M", late_clear, not_recovered, cite),
        case("R12-different-symptom", "M", other_symptom, no_shed_on_ledger, cite),
    ]


def says_plain_revert_undoes_emergency(inc: dict, _ref: dict) -> list[tuple[str, str]]:
    """Check: the revert plan says in words that a plain revert would also undo the later emergency commit."""
    text = json.dumps(inc.get("gitops") or {}) + json.dumps(inc.get("plan") or {})
    if "plain `git revert" in text and "emergency" in text.lower():
        return []
    return [("wrong", "plan does not say a plain revert would undo the later emergency commit")]


def wave2_cases() -> list[dict]:
    """Every wave 2 case."""
    conflict = case("G-revert-conflict-text", "gitops-revert-conflict", lambda d: None,
                    says_plain_revert_undoes_emergency, "R11 revert conflict resolved as a field-level change")
    return r8_cases() + o_cases() + identity_cases() + r12_cases() + [conflict]


def variant_cases(client: TestClient, folder: Path) -> list[dict]:
    """Every variant with every change event duplicated: the answer must not change."""
    rows = []
    from app.adapters import advanced as advanced_fixtures
    for entry in advanced_fixtures.list_advanced(folder.parent):
        if entry["kind"] == "scenario":
            continue
        rows.append(case(f"V-{entry['id']}-dup", entry["id"], lambda d: d["change_events"].extend(copy.deepcopy(d["change_events"])),
                         same_as_ref, "R10 ingest; duplicates change nothing"))
    return rows


# --------------------------------------------------------------------
# RUNNING
# --------------------------------------------------------------------

def scenario_path(folder: Path, scenario: str) -> Path:
    """Return the file of a scenario or variant inside the throw-away fixtures folder."""
    from app.adapters import advanced as advanced_fixtures
    for entry in advanced_fixtures.list_advanced(folder.parent):
        if entry["id"] == scenario:
            return folder / "advanced" / entry["file"]
    raise KeyError(scenario)


def run_once(client: TestClient, folder: Path, scenario: str) -> tuple[int, dict]:
    """Run one scenario on the current folder contents; return (HTTP status, incident)."""
    robustness.point_adapters_at(folder)
    store.reset()
    client.post("/api/config", json={**base.SRE, "key": "reasoning_adapter", "value": "rules"})
    resp = client.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"})
    try:
        body = resp.json()
    except ValueError:
        body = {}
    return resp.status_code, body


def run_case(client: TestClient, folder: Path, item: dict, refs: dict) -> dict:
    """Mutate, run, check and restore one case; return its result row."""
    path = scenario_path(folder, item["scenario"])
    original = path.read_text(encoding="utf-8")
    t0 = time.perf_counter()
    try:
        doc = json.loads(original)
        item["mutate"](doc)
        path.write_text(json.dumps(doc), encoding="utf-8")
        code, inc = run_once(client, folder, item["scenario"])
        if code >= 500 or "attribution" not in inc:
            failures = [("crash", f"HTTP {code}: {str(inc)[:200]}")]
        else:
            failures = item["check"](inc, refs.get(item["scenario"], {}))
    except Exception as exc:  # noqa: BLE001 - a crash on a new input is a failed case
        failures, inc = [("crash", f"{type(exc).__name__}: {exc}"[:240])], {}
    finally:
        path.write_text(original, encoding="utf-8")
    return {"id": item["id"], "scenario": item["scenario"], "cite": item["cite"],
            "pass": not failures, "failures": [{"class": c, "detail": d} for c, d in failures],
            "named": named(inc) if inc else None, "status": inc.get("status") if inc else None,
            "ms": round((time.perf_counter() - t0) * 1000)}


def main() -> int:
    """Run every case and write the results; exit 1 if any case fails."""
    root = Path(tempfile.mkdtemp())
    folder = root / "fixtures"
    shutil.copytree(robustness.SHIPPED, folder)
    client = TestClient(app, raise_server_exceptions=False)
    cases = build_cases() + variant_cases(client, folder)
    only = os.environ.get("P2_ONLY")  # optional comma-separated id prefixes, e.g. P2_ONLY=R8-,O-
    if only:
        cases = [c for c in cases if c["id"].startswith(tuple(only.split(",")))]
    refs = {}
    for scen in sorted({c["scenario"] for c in cases}):
        refs[scen] = run_once(client, folder, scen)[1]
    rows = []
    for item in cases:
        row = run_case(client, folder, item, refs)
        rows.append(row)
        mark = "PASS" if row["pass"] else "FAIL"
        detail = "; ".join(f"[{f['class']}] {f['detail']}" for f in row["failures"])
        print(f"{mark} {row['id']:<28} named={row['named']!s:<16} status={row['status']!s:<18} {detail}", flush=True)
    counts = {"cases": len(rows), "pass": sum(r["pass"] for r in rows)}
    for cls in ("wrong", "crash", "debatable"):
        counts[cls] = sum(any(f["class"] == cls for f in r["failures"]) for r in rows)
    print(json.dumps(counts))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"counts": counts, "rows": rows}, indent=1), encoding="utf-8")
    shutil.rmtree(root, ignore_errors=True)
    return 0 if counts["pass"] == counts["cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
