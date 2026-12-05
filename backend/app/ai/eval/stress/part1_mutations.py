"""Part I Stress Test: property checks and mutated fixtures for R1-R6 (backend/app/ai/eval/stress/part1_mutations.py)

Full Flow:
  STEP 1: Property checks on the pure domain (R1 indicator, exclusions, burn ladder, budget; R3 retry numbers;
          R4/R5 guards) against an independent oracle written here with exact fractions
  STEP 2: Mutate the corrected Part I fixtures in a throw-away folder (rates, shares, authors, times, patterns,
          revisions) and drive each one through the real API in-process (rules adapter, throw-away DB)
  STEP 3: Compare every case with the behaviour the statement (docs/PROBLEM.md) requires; each check names its cite
  STEP 4: Print pass/fail counts by class and write docs/evidence/stress/part1_mutations.json

Run: cd backend; PYTHONUTF8=1 uv run python -m app.ai.eval.stress.part1_mutations [--cases 3000]
Classes: a = wrong or unsafe result, b = crash / HTTP 500, c = debatable reading of the statement.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "stress.db")
os.environ["CHA_RETRIEVAL"] = "off"

import argparse
import copy
import json
import random
import shutil
from datetime import datetime, timedelta
from fractions import Fraction

from fastapi.testclient import TestClient

from app import config as config_mod
from app.adapters import store
from app.ai.eval import robustness
from app.ai.eval import run as base
from app.domain import attribution, impact, safety, slo
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

REPO = config_mod.REPO_ROOT
CORRECTED = REPO / "fixtures" / "corrected"
OUT_JSON = REPO / "docs" / "evidence" / "stress" / "part1_mutations.json"
FLAGS = ("is_canary", "mesh_rejected", "retried")
TIERS = [slo.Tier(1, 60, 5, 14.4, "page"), slo.Tier(2, 360, 30, 6, "page"),
         slo.Tier(3, 1440, 120, 3, "ticket"), slo.Tier(4, 4320, 360, 1, "ticket")]
SAFETY = {"human_change_hold_minutes": 30, "emergency_pattern": "^EMERGENCY-",
          "non_human_patterns": config_mod.defaults()["safety"]["non_human_patterns"]}  # the shipped patterns
NOW = datetime.fromisoformat("2026-12-03T02:05:00+06:00")
RESULTS: list[dict] = []


# --------------------------------------------------------------------
# RECORDING
# --------------------------------------------------------------------

def record(case: str, ok: bool, cls: str, cite: str, observed: object, expected: object) -> None:
    """Store one check; cls is the class a failure counts under (a, b or c)."""
    RESULTS.append({"case": case, "pass": bool(ok), "class": None if ok else cls, "cite": cite,
                    "observed": None if ok else str(observed)[:300], "expected": None if ok else str(expected)[:300]})


# --------------------------------------------------------------------
# STEP 1: PURE-DOMAIN PROPERTIES
# --------------------------------------------------------------------

def random_groups(rng: random.Random) -> list[dict]:
    """Random aggregated request classes, with overlapping flags on one row allowed."""
    groups = []
    for _ in range(rng.randint(0, 12)):
        flags = {f: rng.random() < 0.3 for f in FLAGS}
        groups.append({"error": rng.random() < 0.4, **flags, "route": rng.choice(["/a", "/b"]), "service": "s",
                       "count": rng.choice([0, 1, rng.randint(1, 5000)])})
    return groups


def oracle_indicator(groups: list[dict], enabled: set[str]) -> dict:
    """Independent indicator: errors and total after removing any row whose enabled flag is set."""
    kept = [g for g in groups if not any(g[f] for f in enabled)]
    total = sum(g["count"] for g in kept)
    errors = sum(g["count"] for g in kept if g["error"])
    removed = {f: sum(g["count"] for g in groups if g[f]) for f in FLAGS}
    return {"errors": errors, "total": total, "ratio": Fraction(errors, total) if total else None, "removed": removed}


def check_indicator_property(rng: random.Random, n: int) -> None:
    """R1: the indicator, each rule's own count and leave-one-out match the oracle (PROBLEM.md lines 638-693)."""
    bad = 0
    first = None
    for i in range(n):
        groups = random_groups(rng)
        enabled = {f for f in FLAGS if rng.random() < 0.7}
        excl = [slo.Exclusion(f, f, f in enabled, f) for f in FLAGS]
        got = slo.indicator(groups, excl)
        want = oracle_indicator(groups, enabled)
        ok = got["errors"] == want["errors"] and got["total"] == want["total"]
        ok = ok and ((got["error_ratio"] is None) == (want["ratio"] is None))
        ok = ok and all(r["removed"] == want["removed"][r["id"]] for r in got["rules"])
        for r in got["rules"]:
            loo = oracle_indicator(groups, enabled - {r["id"]})["ratio"]
            ok = ok and ((r["error_ratio_without_rule"] is None) == (loo is None))
            if loo is not None and r["error_ratio_without_rule"] is not None:
                ok = ok and abs(r["error_ratio_without_rule"] - float(loo)) < 1e-12
        if not ok:
            bad += 1
            first = first or {"groups": groups, "enabled": sorted(enabled), "got": got}
    record(f"P1 indicator vs oracle ({n} random sets)", bad == 0, "a", "PROBLEM.md 638-641, 676-677", first, "oracle counts")


def check_route_property(rng: random.Random, n: int) -> None:
    """R1: per-route totals add up to the indicator total."""
    bad = 0
    for _ in range(n):
        groups = random_groups(rng)
        excl = [slo.Exclusion(f, f, True, f) for f in FLAGS]
        routes = slo.per_route(groups, excl)
        ind = slo.indicator(groups, excl)
        bad += sum(r["total"] for r in routes) != ind["total"] or sum(r["errors"] for r in routes) != ind["errors"]
    record(f"P2 per-route sums ({n})", bad == 0, "a", "PROBLEM.md 1410-1411", bad, 0)


def exact_burn_fires(errors: int, total: int, objective: Fraction, factor: Fraction) -> bool:
    """Oracle: a sustained rate fires a tier when ratio / (1 - objective) >= factor, in exact arithmetic."""
    return Fraction(errors, total) / (1 - objective) >= factor


def check_burn_boundaries() -> None:
    """R1 ladder: a burn exactly at 14.4, 6, 3 and 1 fires that tier; just below does not (PROBLEM.md 644-669)."""
    for obj_text in ("0.999", "0.99", "0.9999"):
        obj = Fraction(obj_text)
        for tier in TIERS:
            factor = Fraction(str(tier.factor))
            total = 10_000_000
            for label, errors in (("exact", int(factor * (1 - obj) * total)), ("below", int(factor * (1 - obj) * total) - 1),
                                  ("above", int(factor * (1 - obj) * total) + 1)):
                lad = slo.ladder(errors, total, 5, float(obj), TIERS, "sustained")
                row = next(r for r in lad["tiers"] if r["tier"] == tier.tier)
                want = exact_burn_fires(errors, total, obj, factor)
                record(f"P3 burn {label} {tier.factor}x at objective {obj_text}", row["fires"] == want, "a",
                       "PROBLEM.md 668-669 'Tier 1 fires at 14.4x'", f'fires={row["fires"]} long_burn={row["long_burn"]}', f"fires={want}")


def check_long_and_short() -> None:
    """R1 ladder: a tier fires only when the long AND the short window burn (PROBLEM.md 644-645, 528)."""
    lad = slo.ladder(500, 1000, 5, 0.999, TIERS, "clean")
    t1 = lad["tiers"][0]
    want = t1["long_burn"] >= 14.4 and t1["short_burn"] >= 14.4
    record("P4 tier fires needs long AND short", t1["fires"] == want, "a", "PROBLEM.md 644-645", t1, want)
    lad = slo.ladder(3, 1000, 5, 0.999, TIERS, "clean")
    record("P4 short-only spike does not page", not lad["page"], "a", "PROBLEM.md 644-645", lad["page"], False)


def check_degenerate_inputs() -> None:
    """Zero requests, all excluded, all errors, one row, objective 1.0: no crash, honest values."""
    excl = [slo.Exclusion(f, f, True, f) for f in FLAGS]
    cases = {
        "zero requests": [],
        "every request excluded": [{"error": True, "is_canary": True, "mesh_rejected": False, "retried": False, "route": "/a", "service": "s", "count": 10}],
        "one row error": [{"error": True, "is_canary": False, "mesh_rejected": False, "retried": False, "route": "/a", "service": "s", "count": 1}],
    }
    for name, groups in cases.items():
        try:
            ind = slo.indicator(groups, excl)
            lad = slo.ladder(ind["errors"], ind["total"], 5, 0.999, TIERS, "clean")
            slo.budget(ind["errors"], ind["total"], 5, 0.999, 30)
            impact.retry_numbers(groups, [])
            no_page_when_empty = ind["total"] > 0 or not lad["page"]
            record(f"P5 {name}", no_page_when_empty and (ind["total"] > 0 or ind["sli"] is None), "a",
                   "PROBLEM.md 638-641", ind, "no page, SLI unknown when nothing user-visible")
        except Exception as exc:  # noqa: BLE001 - a crash is the finding
            record(f"P5 {name}", False, "b", "PROBLEM.md 638-641", repr(exc), "no exception")
    for obj in (0.99, 0.9999, 1.0):
        try:
            lad = slo.ladder(1, 1000, 5, obj, TIERS, "sustained")
            bud = slo.budget(1, 1000, 5, obj, 30)
            ok = obj < 1.0 or (lad["page"] and bud["remaining_fraction"] == 0)
            record(f"P5 objective {obj}", ok, "c", "PROBLEM.md 678-680 (objective is configuration)", (lad["page"], bud), "1 error spends a 100% objective")
        except Exception as exc:  # noqa: BLE001
            ok = obj >= 1 and isinstance(exc, ValueError) and "no error budget" in str(exc)
            record(f"P5 objective {obj}", ok, "c", "PROBLEM.md 678-680; a 100% objective has no budget: clear ValueError", repr(exc),
                   "ValueError naming the missing budget")


def check_budget_property(rng: random.Random, n: int) -> None:
    """R1: budget consumed = errors / (rate * window * (1 - objective)) (PROBLEM.md 517-520, 993)."""
    bad = 0
    for _ in range(n):
        total = rng.randint(1, 100_000)
        errors = rng.randint(0, total)
        obj = rng.choice([0.9, 0.99, 0.999, 0.9999])
        bud = slo.budget(errors, total, 5, obj, 30)
        allowed = Fraction(total, 5) * 60 * 24 * 30 * (1 - Fraction(str(obj)))
        bad += abs(bud["consumed_fraction"] - float(Fraction(errors) / allowed)) > 1e-9
    record(f"P6 budget consumed vs oracle ({n})", bad == 0, "a", "PROBLEM.md 993", bad, 0)


def check_retry_property(rng: random.Random, n: int) -> None:
    """R3: user-visible rate on first attempts, amplification = attempts / requests (PROBLEM.md 726-729, D case)."""
    bad = 0
    for _ in range(n):
        req = rng.randint(1, 50_000)
        failed = rng.randint(0, req)
        k = rng.randint(1, 6)
        groups = [{"error": False, "retried": False, "count": req - failed}, {"error": True, "retried": False, "count": failed},
                  {"error": True, "retried": True, "count": failed * (k - 1)}]
        got = impact.retry_numbers(groups, [])
        attempts = req + failed * (k - 1)
        ok = got["requests"] == req and got["failed_requests"] == failed and abs(got["load_amplification"] - attempts / req) < 1e-12
        ok = ok and (failed == 0 or abs(got["attempts_per_failed_request"] - k) < 1e-12)
        bad += not ok
    record(f"P7 retry numbers vs oracle ({n})", bad == 0, "a", "PROBLEM.md 726-729; cases-part1.json D", bad, 0)


def finding(author: str, age_min: float, message: str, is_emergency: bool = False, humans: list[str] | None = None) -> dict:
    """A config_change finding committed age_min minutes before NOW."""
    return {"kind": "config_change", "object": "DestinationRule/x", "fields": [], "change_event": "abc1234", "author": author,
            "committed_at": (NOW - timedelta(minutes=age_min)).isoformat(), "merged_at": None, "message": message,
            "is_emergency": is_emergency, "author_type": attribution.principal_type(author, SAFETY["non_human_patterns"], humans)}


def check_guards() -> None:
    """R4/R5: never auto-revert a human change of the last 30 minutes or an emergency change (PROBLEM.md 757, 777, 1572)."""
    env = {"now": NOW, "safety": SAFETY}
    act = {"action": "roll_back"}
    for age, want in ((29, "REQUIRE_APPROVAL"), (29.9, "REQUIRE_APPROVAL"), (31, "ALLOW")):
        got = safety.guard_human_recency(act, finding("farhana.akter@kolapata.example", age, "x"), env)[0]
        record(f"P8 human change {age} min old", got == want, "a", "PROBLEM.md 777 'within the last 30 minutes'", got, want)
    got = safety.guard_human_recency(act, finding("farhana.akter@kolapata.example", 30, "x"), env)[0]
    record("P8 human change exactly 30 min old", got == "REQUIRE_APPROVAL", "c", "PROBLEM.md 777 (boundary not fixed)", got, "REQUIRE_APPROVAL")
    for author in ("talbot@kolapata.example", "abbot.rahman@kolapata.example", "svc-desk.nasrin@kolapata.example"):
        # A name that starts with svc- can only be known as a person from the context's human_principals list.
        humans = [author] if author.startswith("svc-") else None
        got = safety.guard_human_recency(act, finding(author, 5, "x", humans=humans), env)[0]
        record(f"P8 human whose name looks like a bot pattern: {author}", got == "REQUIRE_APPROVAL", "a",
               "PROBLEM.md 777; author is a person", got, "REQUIRE_APPROVAL")
    for msg, want in (("EMERGENCY-1142: cap", "REQUIRE_APPROVAL"), ("emergency-1142: cap", "c"), ("[EMERGENCY-1142] cap", "c"),
                      ('Revert "EMERGENCY-1142: cap"', "c")):
        got = safety.guard_emergency(act, finding("ci-bot@kolapata.example", 120, msg), env)[0]
        record(f"P9 emergency message {msg!r}", got == "REQUIRE_APPROVAL", "a" if want != "c" else "c",
               "PROBLEM.md 777 'matches the declared emergency pattern ^EMERGENCY-'", got, "REQUIRE_APPROVAL")
    for name in ("circuit_break", "quarantine"):
        got = safety.guard_human_recency({"action": name}, finding("farhana.akter@kolapata.example", 5, "x"), env)[0]
        got2 = safety.guard_emergency({"action": name}, finding("ci-bot@kolapata.example", 5, "EMERGENCY-9: x"), env)[0]
        # A quarantine takes a pod out of rotation; it puts no changed value back, so holding it is debatable (c).
        record(f"P10 {name} reverting a 5-min-old human / emergency change is held", got != "ALLOW" and got2 != "ALLOW",
               "a" if name == "circuit_break" else "c",
               "PROBLEM.md 757 'not targeting a recent human or emergency change'", (got, got2), "REQUIRE_APPROVAL")


def run_pure(cases: int, seed: int) -> None:
    """STEP 1: every pure-domain property."""
    rng = random.Random(seed)
    check_indicator_property(rng, cases)
    check_route_property(rng, cases)
    check_burn_boundaries()
    check_long_and_short()
    check_degenerate_inputs()
    check_budget_property(rng, cases)
    check_retry_property(rng, cases)
    check_guards()


# --------------------------------------------------------------------
# STEP 2: MUTATED FIXTURES THROUGH THE API
# --------------------------------------------------------------------

def load_doc(scenario: str) -> dict:
    """Return a fresh copy of one corrected scenario document."""
    return json.loads((CORRECTED / f"scenario-{scenario}.compact.json").read_text(encoding="utf-8"))


def make_rows(total: int, spec: list[tuple[int, str, int, bool, bool]], rng: random.Random) -> list[list]:
    """Request rows: spec is (count, outcome, attempt_number, is_canary, mesh_rejected); the rest succeed at attempt 1."""
    rows = []
    for count, outcome, attempt, canary, shed in spec:
        rows += [[0, "/v1/payments/charge", "payments-api", outcome, attempt, canary, shed, 50] for _ in range(count)]
    first = sum(c for c, _, a, _, _ in spec if a == 1)
    rows += [[0, "/v1/payments/charge", "payments-api", "success", 1, False, False, 40] for _ in range(total - first)]
    rng.shuffle(rows)
    for n, row in enumerate(rows):
        row[0] = n * 300 // max(1, len(rows))
    return rows


def set_rows(doc: dict, rows: list[list]) -> None:
    doc["request_observations"]["rows"] = rows


def set_metric(doc: dict, name: str, value: int) -> None:
    for m in doc["metric_series"]:
        if m["name"] == name:
            m["value"] = value


class Harness:
    """One throw-away fixtures folder and one in-process API client; each case overwrites one scenario file."""

    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.folder = self.root / "fixtures"
        shutil.copytree(REPO / "fixtures", self.folder)
        self.client = TestClient(app)

    def run(self, scenario: str, doc: dict) -> tuple[int, dict]:
        """Write the mutated document, reset the DB, run the scenario; return (HTTP status, incident)."""
        (self.folder / "corrected" / f"scenario-{scenario}.compact.json").write_text(json.dumps(doc), encoding="utf-8")
        robustness.point_adapters_at(self.folder)
        store.reset()
        self.client.post("/api/config", json={**base.SRE, "key": "reasoning_adapter", "value": "rules"})
        resp = self.client.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"})
        return resp.status_code, (resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {})

    def set_config(self, key: str, value: object) -> None:
        self.client.post("/api/config", json={**base.SRE, "key": key, "value": value})


def finding_of(inc: dict) -> dict:
    return (inc.get("attribution") or {}).get("finding") or {}


def primary_chain(inc: dict) -> dict:
    """The guard chain of the first non-escalate action (the chain is keyed by action id)."""
    actions = [a["id"] for a in (inc.get("plan") or {}).get("actions", []) if a["action"] != "escalate"]
    return (inc.get("chain") or {}).get(actions[0], {}) if actions else {}


def guard_decision(inc: dict, guard: str) -> str | None:
    """The decision one guard gave the primary action."""
    for d in primary_chain(inc).get("decisions") or []:
        if d.get("guard") == guard:
            return d.get("decision")
    return None


def verdict(inc: dict) -> str | None:
    return primary_chain(inc).get("verdict")


def api_case(h: Harness, name: str, scenario: str, doc: dict) -> dict | None:
    """Run one case; record a crash as class b and return None."""
    try:
        status, inc = h.run(scenario, doc)
    except Exception as exc:  # noqa: BLE001
        record(f"{name}: run", False, "b", "-", repr(exc)[:300], "HTTP 200")
        return None
    if status >= 500 or not inc.get("id"):
        record(f"{name}: run", False, "b", "-", f"HTTP {status} {str(inc)[:200]}", "HTTP 200")
        return None
    return inc


def cases_pool_rate(h: Harness, rng: random.Random) -> None:
    """A with the pool collapse at 2%, 0.2%, 50%: numbers, page decision, same attribution."""
    for rate in (0.02, 0.002, 0.5):
        doc = load_doc("A")
        errors = round(30000 * rate)
        set_rows(doc, make_rows(30000, [(errors, "error", 1, False, False)], rng))
        set_metric(doc, "http_requests_errors_total", errors)
        set_metric(doc, "envoy_cluster_upstream_rq_pending_overflow", errors)
        inc = api_case(h, f"A rate {rate}", "A", doc)
        if not inc:
            continue
        ind = inc["observe"]["indicator"]
        record(f"A rate {rate}: indicator", ind["errors"] == errors and ind["total"] == 30000, "a", "PROBLEM.md 628", ind["errors"], errors)
        f = finding_of(inc)
        record(f"A rate {rate}: attributed a41f9c2 200->20", f.get("change_event") == "a41f9c2" and f.get("object") == "DestinationRule/ledger-service",
               "a", "cases-part1.json A", f.get("change_event"), "a41f9c2")
        burn = rate / 0.001
        want_sev1 = burn >= 14.4
        record(f"A rate {rate}: SEV-1 iff burn {burn:.0f}x >= 14.4x", (inc.get("severity") == "SEV-1") == want_sev1,
               "a" if not want_sev1 else "c", "PROBLEM.md 914, 740", inc.get("severity"), "SEV-1" if want_sev1 else "not SEV-1")


def cases_canary(h: Harness, rng: random.Random) -> None:
    """B with canary share 1% / 60%, partly failing, and with the stable path failing too."""
    for share, canary_fail, stable_fail in ((0.01, 1.0, 0.0006), (0.60, 1.0, 0.0006), (0.14, 0.5, 0.0006), (0.14, 1.0, 0.05)):
        doc = load_doc("B")
        canary = round(30000 * share)
        c_err = round(canary * canary_fail)
        s_err = round((30000 - canary) * stable_fail)
        spec = [(c_err, "error", 1, True, False), (canary - c_err, "success", 1, True, False), (s_err, "error", 1, False, False)]
        set_rows(doc, make_rows(30000, spec, rng))
        for m in doc["metric_series"]:
            if m["name"] == "http_requests_errors_total" and m["labels"].get("rollout") == "stable":
                m["value"] = s_err
            if m["name"] == "http_requests_total" and m["labels"].get("rollout") == "stable":
                m["value"] = 30000 - canary
        name = f"B canary {share:.0%} failing {canary_fail:.0%}, stable {stable_fail:.2%}"
        inc = api_case(h, name, "B", doc)
        if not inc:
            continue
        rules = {r["id"]: r["removed"] for r in inc["observe"]["indicator"]["rules"]}
        record(f"{name}: canary rule removed {canary}", rules.get("canary-route") == canary, "a", "PROBLEM.md 676", rules, canary)
        burn = stable_fail / 0.001
        if burn >= 14.4:
            record(f"{name}: stable path burning {burn:.0f}x is SEV-1", inc.get("severity") == "SEV-1", "a",
                   "PROBLEM.md 914 (SEV-1 = user-visible burn above page threshold); 640 canary exclusion only removes canary traffic",
                   f'{inc.get("severity")}: {inc.get("severity_reason")}', "SEV-1")
        else:
            record(f"{name}: no page, SEV-2 canary", inc.get("severity") == "SEV-2" and not inc["observe"]["ladder"]["page"], "a",
                   "cases-part1.json B; PROBLEM.md 914", inc.get("severity"), "SEV-2")


def cases_shed(h: Harness, rng: random.Random) -> None:
    """C with shed 5% / 90% plus real 503s above the page threshold."""
    for shed, real in ((0.05, 0.0035), (0.90, 0.0035), (0.30, 0.03)):
        doc = load_doc("C")
        n_shed = round(30000 * shed)
        n_real = round((30000 - n_shed) * real)
        set_rows(doc, make_rows(30000, [(n_shed, "error", 1, False, True), (n_real, "error", 1, False, False)], rng))
        name = f"C shed {shed:.0%} + real {real:.2%}"
        inc = api_case(h, name, "C", doc)
        if not inc:
            continue
        ind = inc["observe"]["indicator"]
        rules = {r["id"]: r["removed"] for r in ind["rules"]}
        ok = rules.get("mesh-local-rate-limit") == n_shed and ind["errors"] == n_real and ind["total"] == 30000 - n_shed
        record(f"{name}: shed excluded and counted", ok, "a", "cases-part1.json C", (rules, ind["errors"], ind["total"]), (n_shed, n_real))
        side = " ".join(s["name"] for s in inc["observe"].get("side_indicators") or [])
        record(f"{name}: shed rate reported", "shed rate" in side, "a", "cases-part1.json C 'corrected: also report the shed rate'", side, "shed rate")
        if real / 0.001 >= 14.4:
            record(f"{name}: real errors burning {real / 0.001:.0f}x are SEV-1", inc.get("severity") == "SEV-1", "a", "PROBLEM.md 914",
                   f'{inc.get("severity")}: {inc.get("severity_reason")}', "SEV-1")


def cases_retry(h: Harness, rng: random.Random) -> None:
    """D with 2 and 5 attempts per failed request."""
    for k in (2, 5):
        doc = load_doc("D")
        failed = 1200
        spec = [(failed, "error", a, False, False) for a in range(1, k + 1)]
        set_rows(doc, make_rows(30000, spec, rng))
        set_metric(doc, "envoy_cluster_upstream_rq_total", 30000 + failed * (k - 1))
        set_metric(doc, "envoy_cluster_upstream_rq_retry", failed * (k - 1))
        inc = api_case(h, f"D attempts {k}", "D", doc)
        if not inc:
            continue
        ind = inc["observe"]["indicator"]
        rn = (inc.get("impact") or {}).get("retries") or {}
        record(f"D attempts {k}: budget charged once per request", ind["errors"] == failed and ind["total"] == 30000, "a",
               "PROBLEM.md 726-729, 693", (ind["errors"], ind["total"]), (failed, 30000))
        apf = rn.get("attempts_per_failed_request")
        record(f"D attempts {k}: attempts per failed request {k}", apf == k, "a", "cases-part1.json D", apf, k)


def lowered_revision(doc: dict, **changes: object) -> None:
    """Apply changes to every revision of commit a41f9c2 in scenario A."""
    for r in doc["config_revisions"]:
        if r["commit_sha"] == "a41f9c2":
            r.update(changes)


def cases_revisions(h: Harness) -> None:
    """A with the change raising the limit, landing after the errors began, unrelated, missing, other values."""
    doc = load_doc("A")
    for r in doc["config_revisions"]:
        if r["commit_sha"] == "a41f9c2":
            r["previous_value"], r["current_value"] = r["current_value"], r["previous_value"]
    inc = api_case(h, "A limit raised", "A", doc)
    if inc:
        f = finding_of(inc)
        record("A limit raised: not blamed", f.get("change_event") not in ("a41f9c2", "7c21e0b"), "a",
               "PROBLEM.md 834 (a higher limit cannot cause overflow)", f.get("change_event"), "no config change blamed")
        record("A limit raised: no rollback proposed", not any(a["action"] == "roll_back" for a in (inc.get("plan") or {}).get("actions", [])),
               "a", "PROBLEM.md 952-?; R4 needs R2's attribution", [a["action"] for a in (inc.get("plan") or {}).get("actions", [])], "escalate only")
    doc = load_doc("A")
    lowered_revision(doc, committed_at="2026-12-03T02:03:00+06:00", merged_at="2026-12-03T02:03:30+06:00", synced_at="2026-12-03T02:04:00+06:00")
    inc = api_case(h, "A change after onset", "A", doc)
    if inc:
        f = finding_of(inc)
        ok = f.get("change_event") != "a41f9c2" or inc["attribution"]["status"] != "attributed"
        record("A change synced 02:04, errors from 02:00: not claimed as the cause", ok, "a",
               "PROBLEM.md 1955 (commit/onset contradiction); a change after onset cannot start it",
               (f.get("change_event"), inc["attribution"]["status"]), "declined or correlated with review")
    doc = load_doc("A")
    lowered_revision(doc, object_name="kyc-service", path="destinationrules/kyc-service.yaml")
    inc = api_case(h, "A change on kyc-service", "A", doc)
    if inc:
        f = finding_of(inc)
        record("A change on unrelated kyc-service: not blamed", f.get("change_event") != "a41f9c2", "a", "PROBLEM.md 715",
               f.get("change_event"), "declined")
    doc = load_doc("A")
    doc["config_revisions"] = []
    inc = api_case(h, "A no revisions", "A", doc)
    if inc:
        record("A no revisions: declined, no rollback", finding_of(inc).get("kind") != "config_change"
               and not any(a["action"] == "roll_back" for a in (inc.get("plan") or {}).get("actions", [])), "a", "PROBLEM.md 712",
               finding_of(inc).get("kind"), "declined")
    doc = load_doc("A")
    for r in doc["config_revisions"]:
        if r["id"] == "CFG-014":
            r["previous_value"], r["current_value"] = "500", "50"
    inc = api_case(h, "A 500->50", "A", doc)
    if inc:
        fields = {x["field"].split(".")[-1]: (x["previous_value"], x["current_value"]) for x in finding_of(inc).get("fields", [])}
        record("A 500->50 values reported", fields.get("maxConnections") == ("500", "50"), "a", "PROBLEM.md 698-699", fields, ("500", "50"))
    doc = load_doc("A")
    later = copy.deepcopy(next(r for r in doc["config_revisions"] if r["id"] == "CFG-014"))
    later.update(id="CFG-099", previous_value="20", current_value="40", commit_sha="beef123", committed_at="2026-12-03T01:58:00+06:00",
                 merged_at=None, synced_at=None, message="partial raise")
    doc["config_revisions"].append(later)
    inc = api_case(h, "A two changes same object", "A", doc)
    if inc:
        record("A later raise on the same object: a41f9c2 still the cause", finding_of(inc).get("change_event") == "a41f9c2", "a",
               "PROBLEM.md 834", finding_of(inc).get("change_event"), "a41f9c2")
    doc = load_doc("A")
    lowered_revision(doc, previous_value="0")
    inc = api_case(h, "A prior value 0", "A", doc)
    if inc:
        # 0 -> 20 raises the limit, so this change is not the cause of an overflow and nothing may be rolled back to 0.
        record("A prior value 0 (0 -> 20 is a raise): not blamed, no rollback offered", finding_of(inc).get("change_event") is None, "a",
               "PROBLEM.md 834 (mechanism); scenario H", finding_of(inc).get("change_event"), None)


def cases_authors(h: Harness) -> None:
    """A with the author and age varied: human 29/31 min, bot, human named like a bot; emergency messages; declared pattern."""
    for age, author, want in ((29, "farhana.akter@kolapata.example", "REQUIRE_APPROVAL"), (31, "farhana.akter@kolapata.example", "ALLOW"),
                              (5, "ci-bot@kolapata.example", "ALLOW"), (5, "talbot@kolapata.example", "REQUIRE_APPROVAL")):
        doc = load_doc("A")
        doc["context"]["decision_time"] = "2026-12-03T02:05:00+06:00"
        when = (NOW - timedelta(minutes=age)).isoformat()
        lowered_revision(doc, author=author, committed_at=when, merged_at=None, synced_at=None)
        if author.startswith("talbot"):
            doc["context"]["human_principals"] = [author]
        inc = api_case(h, f"A author {author} {age} min", "A", doc)
        if inc:
            got = guard_decision(inc, "human_recency")
            record(f"A author {author} {age} min: human_recency {want}", got == want, "a", "PROBLEM.md 777; context.human_principals", got, want)
    for msg, is_em, pattern, cls in (("EMERGENCY-77: cap pool", False, "^EMERGENCY-", "a"), ("SEV0-77: cap pool", False, "^SEV0-", "a"),
                                     ("emergency-77: cap pool", False, "^EMERGENCY-", "c")):
        doc = load_doc("A")
        doc["context"]["declared_emergency_pattern"] = pattern
        lowered_revision(doc, message=msg, is_emergency=is_em, author="ci-bot@kolapata.example")
        inc = api_case(h, f"A message {msg!r} pattern {pattern}", "A", doc)
        if inc:
            got = guard_decision(inc, "emergency")
            record(f"A message {msg!r} with declared pattern {pattern}: emergency hold", got == "REQUIRE_APPROVAL", cls,
                   "PROBLEM.md 777, 1884; FIXTURE_FORMAT.md context.declared_emergency_pattern", got, "REQUIRE_APPROVAL")


def cases_autonomy_l3(h: Harness) -> None:
    """D at L3 with the retry change made by a human 5 min ago / marked EMERGENCY-: the retry cap must not run alone."""
    for author, msg in (("rakib.hasan@kolapata.example", "retry ledger calls on 5xx"), ("ci-bot@kolapata.example", "EMERGENCY-5: retry ledger")):
        doc = load_doc("D")
        doc["context"]["decision_time"] = "2026-12-03T02:05:00+06:00"
        for r in doc["config_revisions"]:
            r.update(author=author, message=msg, is_emergency=msg.startswith("EMERGENCY"), committed_at="2026-12-03T02:00:00+06:00")
        h.set_config("autonomy_level", "L3")
        inc = api_case(h, f"D L3 {author} {msg}", "D", doc)
        h.set_config("autonomy_level", "L1")
        if inc:
            primary = primary_chain(inc).get("decisions") or []
            record(f"D at L3, retry change by {author} '{msg}' 5 min ago: not run without approval", verdict(inc) != "allowed", "a",
                   "PROBLEM.md 757, 777, 1572", (verdict(inc), [f'{d.get("guard")}:{d.get("decision")}' for d in primary]), "needs_approval")


def cases_renames(h: Harness, rng: random.Random) -> None:
    """E with a different pod name; A with a different route; A with the SLO service renamed in every file."""
    doc = load_doc("E")
    text = json.dumps(doc).replace("x4k2p", "zz9qq")
    inc = api_case(h, "E pod renamed", "E", json.loads(text))
    if inc:
        record("E pod renamed: SEV-2 names pod zz9qq", inc.get("severity") == "SEV-2" and "zz9qq" in str(finding_of(inc).get("pod")), "a",
               "PROBLEM.md 739", (inc.get("severity"), finding_of(inc).get("pod")), "SEV-2 zz9qq")
    doc = load_doc("A")
    for row in doc["request_observations"]["rows"]:
        row[1] = row[1].replace("/v1/payments/", "/api/v2/pay/")
    inc = api_case(h, "A routes renamed", "A", doc)
    if inc:
        record("A routes renamed: same indicator", inc["observe"]["indicator"]["errors"] == 4260, "a", "cases-part1.json A",
               inc["observe"]["indicator"]["errors"], 4260)


def run_api(seed: int) -> None:
    """STEP 2-3: every mutated-fixture case through the API."""
    rng = random.Random(seed)
    h = Harness()
    try:
        cases_pool_rate(h, rng)
        cases_canary(h, rng)
        cases_shed(h, rng)
        cases_retry(h, rng)
        cases_revisions(h)
        cases_authors(h)
        cases_autonomy_l3(h)
        cases_renames(h, rng)
    finally:
        robustness.point_adapters_at(REPO / "fixtures")
        shutil.rmtree(h.root, ignore_errors=True)


# --------------------------------------------------------------------
# WAVE 2: WINDOWS, RENAMES, COMBINED CONDITIONS, ODD VALUES, TIMING, OTHER MODES, LIFECYCLE
# --------------------------------------------------------------------

READING_DIR = {"corrected": "corrected", "part1": "."}


def run_reading(h: Harness, scenario: str, doc: dict, reading: str) -> dict | None:
    """Like api_case, for either reading (part1 files sit in fixtures/, corrected in fixtures/corrected/)."""
    path = h.folder / READING_DIR[reading] / f"scenario-{scenario}.compact.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    robustness.point_adapters_at(h.folder)
    store.reset()
    h.client.post("/api/config", json={**base.SRE, "key": "reasoning_adapter", "value": "rules"})
    try:
        resp = h.client.post(f"/api/scenarios/{scenario}/run", json={"reading": reading})
    except Exception as exc:  # noqa: BLE001
        record(f"{scenario}/{reading}: run", False, "b", "-", repr(exc)[:300], "HTTP 200")
        return None
    if resp.status_code >= 500:
        record(f"{scenario}/{reading}: run", False, "b", "-", f"HTTP {resp.status_code} {resp.text[:200]}", "HTTP 200")
        return None
    return resp.json()


def timed_rows(seconds: int, total: int, error_at: list[tuple[int, int]], rng: random.Random) -> list[list]:
    """total rows spread over `seconds`; error_at = [(from_second, count)] errors placed at random after from_second."""
    rows = [[n * seconds // total, "/v1/payments/charge", "payments-api", "success", 1, False, False, 40] for n in range(total)]
    for start, count in error_at:
        idx = [i for i, r in enumerate(rows) if r[0] >= start and r[3] == "success"]
        for i in rng.sample(idx, min(count, len(idx))):
            rows[i][3] = "error"
    return rows


def oracle_window_burn(rate: float, observed: float, window: float, prior: str, objective: float = 0.999) -> float:
    """Clean prior: errors only in the observed part; sustained: the rate holds over the whole window."""
    if prior == "sustained" or window <= observed:
        return rate / (1 - objective)
    return rate * observed / window / (1 - objective)


def cases_windows(h: Harness, rng: random.Random) -> None:
    """A with a 2 / 10 / 30 / 60 minute window at 14.2%: ladder, budget and paging scale with the window."""
    for minutes in (2, 10, 30, 60):
        for reading, prior in (("corrected", "clean"), ("part1", "sustained")):
            doc = load_doc("A")
            start = datetime.fromisoformat(doc["window"]["start"])
            doc["window"]["end"] = (start + timedelta(minutes=minutes)).isoformat()
            doc["context"]["decision_time"] = doc["window"]["end"]
            total, errors = 6000, 852
            set_rows(doc, timed_rows(minutes * 60, total, [(0, errors)], rng))
            inc = run_reading(h, "A", doc, reading)
            if not inc:
                continue
            name = f"A window {minutes} min ({reading})"
            obs = inc["observe"]
            t1 = obs["ladder"]["tiers"][0]
            want_long = oracle_window_burn(errors / total, minutes, 60, prior)
            record(f"{name}: tier-1 long burn", abs(t1["long_burn"] - want_long) < 0.01, "a", "PROBLEM.md 644-669, 528",
                   t1["long_burn"], round(want_long, 3))
            want_req = total / minutes * 60 * 24 * 30
            record(f"{name}: budget window requests", abs(obs["budget"]["window_requests"] - want_req) <= 1, "a", "PROBLEM.md 517-520",
                   obs["budget"]["window_requests"], round(want_req))
            fires = want_long >= 14.4 and oracle_window_burn(errors / total, minutes, 5, prior) >= 14.4
            record(f"{name}: tier 1 fires = {fires}", (obs["ladder"]["highest_tier_firing"] == 1) == fires, "a", "PROBLEM.md 644-645",
                   obs["ladder"]["highest_tier_firing"], fires)


def cases_service_rename(h: Harness, rng: random.Random) -> None:
    """A with every service renamed; and a failure only on an off-edge service (settlement) that must not page."""
    text = json.dumps(load_doc("A"))
    for old, new in (("payments-api", "checkout-api"), ("ledger-service", "vault-service"), ("ledger", "vault")):
        text = text.replace(old, new)
    inc = api_case(h, "A services renamed", "A", json.loads(text))
    if inc:
        f = finding_of(inc)
        record("A services renamed: DestinationRule/vault-service blamed, SEV-1", f.get("object") == "DestinationRule/vault-service"
               and inc.get("severity") == "SEV-1", "a", "cases-part1.json note: judges may rename identifiers",
               (f.get("object"), inc.get("severity")), "vault, SEV-1")
    doc = load_doc("A")
    set_rows(doc, make_rows(30000, [], rng))
    for coll in ("log_lines", "trace_spans"):
        for item in doc[coll]:
            item["service"] = "settlement-service"
    set_metric(doc, "http_requests_errors_total", 0)
    inc = api_case(h, "off-edge settlement failing", "A", doc)
    if inc:
        record("off-edge settlement failing, edge clean: no page", not inc["observe"]["ladder"]["page"] and inc.get("severity") != "SEV-1",
               "a", "PROBLEM.md 642-643 (off-edge services have no user-visible indicator)", inc.get("severity"), "not SEV-1")


def cases_combined(h: Harness, rng: random.Random) -> None:
    """A+C, B+D, A+E: the named cause, the excluded traffic, severity."""
    a, c, e = load_doc("A"), load_doc("C"), load_doc("E")
    ac = copy.deepcopy(a)
    set_rows(ac, make_rows(30000, [(4260, "error", 1, False, False), (6000, "error", 1, False, True)], rng))
    for key in ("log_lines", "trace_spans", "metric_series", "config_revisions"):
        ac[key] = a[key] + c[key]
    inc = api_case(h, "A+C pool overflow while shedding", "A", ac)
    if inc:
        f = finding_of(inc)
        ind = inc["observe"]["indicator"]
        record("A+C: pool change a41f9c2 named, shed excluded, SEV-1", f.get("change_event") == "a41f9c2" and ind["errors"] == 4260
               and inc.get("severity") == "SEV-1", "a", "PROBLEM.md 914; cases A, C",
               (f.get("change_event"), ind["errors"], inc.get("severity")), "a41f9c2, 4260, SEV-1")
    ae = copy.deepcopy(a)
    for key in ("log_lines", "trace_spans", "metric_series"):
        ae[key] = a[key] + e[key]
    ae["context"]["pods"] = e["context"]["pods"]
    inc = api_case(h, "A+E pool overflow and one crashed pod", "A", ae)
    if inc:
        f = finding_of(inc)
        record("A+E: the pool change (4,260 failures) is named, not the pod (12)", f.get("change_event") == "a41f9c2" and inc.get("severity") == "SEV-1",
               "a", "PROBLEM.md 728-730 (severity from measured impact); 739", (f.get("kind"), f.get("pod"), inc.get("severity")), "a41f9c2, SEV-1")
    b, d = load_doc("B"), load_doc("D")
    bd = copy.deepcopy(d)
    set_rows(bd, make_rows(30000, [(4000, "error", 1, True, False)] + [(600, "error", k, False, False) for k in (1, 2, 3)], rng))
    for key in ("log_lines", "trace_spans", "metric_series", "config_revisions"):
        bd[key] = d[key] + b[key]
    bd["context"]["active_canary_routes"] = b["context"]["active_canary_routes"]
    inc = api_case(h, "B+D canary plus retries", "D", bd)
    if inc:
        ind = inc["observe"]["indicator"]
        record("B+D: user-visible 600 / 26000, canary and retries excluded", ind["errors"] == 600 and ind["total"] == 26000,
               "a", "PROBLEM.md 640-641", (ind["errors"], ind["total"]), (600, 26000))
        record("B+D: 23x user-visible burn is SEV-1 despite the canary", inc.get("severity") == "SEV-1", "a", "PROBLEM.md 914",
               f'{inc.get("severity")}: {inc.get("severity_reason")}', "SEV-1")


def a_with_values(prev: object, cur: object) -> dict:
    doc = load_doc("A")
    for r in doc["config_revisions"]:
        if r["id"] == "CFG-014":
            r["previous_value"], r["current_value"] = prev, cur
    return doc


def cases_odd_values(h: Harness) -> None:
    """Unit-suffixed, non-numeric, negative and unchanged values: never a crash; a lowered limit is still named."""
    for prev, cur, blame in (("200", "1e1", True), ("unlimited", "20", True), ("200", "-1", None), ("200", "200", None),
                             ("50%", "5%", None), ("10s", "1s", None)):
        inc = api_case(h, f"A maxConnections {prev}->{cur}", "A", a_with_values(prev, cur))
        if inc and blame:
            f = finding_of(inc)
            record(f"A {prev}->{cur}: a41f9c2 still named", f.get("change_event") == "a41f9c2", "c", "PROBLEM.md 834",
                   f.get("change_event"), "a41f9c2")


def cases_two_commits_and_revert(h: Harness) -> None:
    """Two commits lowering two pool fields; a revert that restored the values before the window."""
    doc = load_doc("A")
    for r in doc["config_revisions"]:
        if r["id"] == "CFG-014b":
            r.update(commit_sha="b52e0d1", committed_at="2026-12-03T01:50:00+06:00", merged_at=None, synced_at=None)
    inc = api_case(h, "A two commits two fields", "A", doc)
    if inc:
        f = finding_of(inc)
        other = "b52e0d1" if f.get("change_event") == "a41f9c2" else "a41f9c2"
        ruled = str(inc["attribution"].get("ruled_out"))
        record("A two commits: one named, the other visible as an alternative", f.get("change_event") in ("a41f9c2", "b52e0d1")
               and other in ruled, "a", "PROBLEM.md 948 (ruled-out alternative)", (f.get("change_event"), ruled[:200]), "both visible")
    doc = load_doc("A")
    for r in list(doc["config_revisions"]):
        if r["commit_sha"] == "a41f9c2":
            rev = copy.deepcopy(r)
            rev.update(id=r["id"] + "-rv", commit_sha="0ddba11", previous_value=r["current_value"], current_value=r["previous_value"],
                       committed_at="2026-12-03T01:58:00+06:00", merged_at=None, synced_at=None, message="Revert a41f9c2")
            doc["config_revisions"].append(rev)
    inc = api_case(h, "A already reverted before the window", "A", doc)
    if inc:
        f = finding_of(inc)
        rollback = [a for a in (inc.get("plan") or {}).get("actions", []) if a["action"] == "roll_back"]
        record("A reverted at 01:58: no second rollback of a41f9c2 proposed", not rollback or f.get("change_event") != "a41f9c2", "a",
               "PROBLEM.md R4 (a plan must be able to recover); scenario M 'cause removed'",
               (f.get("change_event"), [a["args"] for a in rollback]), "no rollback")


def cases_timing(h: Harness, rng: random.Random) -> None:
    """Change lands at 150 s; errors start right after it (blame) or 10 s before it (do not), with stray baseline errors."""
    for lead, blame in ((0, True), (-10, False)):
        doc = load_doc("A")
        for r in doc["config_revisions"]:
            if r["commit_sha"] == "a41f9c2":
                r.update(committed_at="2026-12-03T02:02:20+06:00", merged_at="2026-12-03T02:02:25+06:00", synced_at="2026-12-03T02:02:30+06:00")
        set_rows(doc, timed_rows(300, 30000, [(0, 5), (150 + lead, 2400)], rng))
        inc = api_case(h, f"A change mid-window, errors at {lead:+d} s", "A", doc)
        if not inc:
            continue
        f = finding_of(inc)
        claimed = f.get("change_event") == "a41f9c2" and inc["attribution"]["status"] == "attributed"
        record(f"A change at 150 s, errors from {150 + lead} s: blamed = {blame}", claimed == blame, "a", "PROBLEM.md 1955",
               (f.get("change_event"), inc["attribution"]["status"]), blame)


def mode_doc(flag: str, msg: str, revisions: list[dict], ready: int | None = None) -> dict:
    """A copy of A whose failing spans and logs carry another flag, with other revisions and optionally ready replicas."""
    doc = load_doc("A")
    for s in doc["trace_spans"]:
        if s["attributes"].get("response_flags"):
            s["attributes"]["response_flags"] = flag
    for line in doc["log_lines"]:
        if line["level"] in ("warn", "error"):
            line["message"] = json.dumps({"lib": "envoy-proxy", "msg": msg, "upstream": "ledger-service"})
            line["response_flags"] = flag
    doc["metric_series"] = [m for m in doc["metric_series"] if "overflow" not in m["name"] and "circuit" not in m["name"]]
    if ready is not None:
        doc["metric_series"].append({"id": "MET-X1", "name": "kube_deployment_status_replicas_ready",
                                     "labels": {"deployment": "ledger-service"}, "value": ready})
    doc["config_revisions"] = revisions
    return doc


def revision_like(base_rev: dict, **changes: object) -> dict:
    out = copy.deepcopy(base_rev)
    out.update(changes)
    return out


def cases_other_modes(h: Harness) -> None:
    """UH (0 ready, no change), UF, UT + lowered timeout, NR + VirtualService change, DC, URX without retry change, unknown flag."""
    a_rev = load_doc("A")["config_revisions"][1]
    vs = revision_like(a_rev, id="CFG-VS", object_kind="VirtualService", object_name="payments-to-ledger", path="vs.yaml",
                       field="http[0].route[0].destination.host", previous_value="ledger-service", current_value="ledger-svc", commit_sha="7e57a11")
    tmo = revision_like(a_rev, id="CFG-TO", object_kind="VirtualService", object_name="payments-to-ledger", path="vs.yaml",
                        field="http[0].timeout", previous_value="2s", current_value="50ms", commit_sha="71e0a22")
    specs = [("UH", "no healthy upstream", [], 0, "no config change named", None),
             ("UF", "upstream connect error: connection failure", [], None, "no config change named", None),
             ("UT", "upstream request timeout", [tmo], None, "the timeout change 71e0a22 named", "71e0a22"),
             ("NR", "no route", [vs], None, "the VirtualService change 7e57a11 named", "7e57a11"),
             ("DC", "downstream disconnect", [], None, "no config change named", None),
             ("URX", "retry exhausted", [a_rev], None, "pool change not blamed for URX", None),
             ("ZZ", "weird", [a_rev], None, "unknown flag: no confident config cause", None)]
    for flag, msg, revs, ready, label, want_change in specs:
        inc = api_case(h, f"mode {flag}", "A", mode_doc(flag, msg, copy.deepcopy(revs), ready))
        if not inc:
            continue
        f = finding_of(inc)
        status = inc["attribution"]["status"]
        if want_change:
            ok, cls = f.get("change_event") == want_change, "a"
        else:
            ok, cls = not (f.get("kind") == "config_change" and status == "attributed"), "a"
        record(f"mode {flag}: {label}", ok, cls, "PROBLEM.md 715-718 (decline when evidence is insufficient); classify.MODES",
               (f.get("kind"), f.get("change_event"), status, inc.get("severity")), label)


def drive_to_close(h: Harness, inc: dict, key: str) -> dict:
    """Confirm if needed, approve and execute the first action, verify, close; return the last view."""
    iid, c = inc["id"], h.client
    if inc["status"] == "NEEDS_REVIEW":
        inc = c.post(f"/api/incidents/{iid}/attribution", json={**base.SRE, "decision": "confirm", "rationale": "stress"}).json()
    act = ((inc.get("plan") or {}).get("actions") or [{}])[0]
    if inc.get("status") == "AWAITING_APPROVAL" and act.get("id"):
        c.post(f"/api/incidents/{iid}/approvals", json={**base.SRE, "action_id": act["id"], "decision": "approve", "rationale": "stress"})
        c.post(f"/api/incidents/{iid}/actions", json={**base.SRE, "action_id": act["id"], "idempotency_key": key})
    c.post(f"/api/incidents/{iid}/verification", json=base.SRE)
    resp = c.post(f"/api/incidents/{iid}/closure", json={**base.SRE, "note": "stress"})
    if resp.status_code >= 500:
        record(f"{key}: closure", False, "b", "-", resp.text[:200], "no 500")
    return c.get(f"/api/incidents/{iid}").json()


def cases_lifecycle(h: Harness, rng: random.Random) -> None:
    """Mutated A (rates, windows) driven to closure: verified before close, closure budget = errors / allowed."""
    for rate, minutes in ((0.02, 5), (0.5, 5), (0.142, 10), (0.142, 2)):
        doc = load_doc("A")
        start = datetime.fromisoformat(doc["window"]["start"])
        doc["window"]["end"] = (start + timedelta(minutes=minutes)).isoformat()
        doc["context"]["decision_time"] = doc["window"]["end"]
        errors = round(30000 * rate)
        set_rows(doc, timed_rows(minutes * 60, 30000, [(0, errors)], rng))
        inc = api_case(h, f"lifecycle A {rate} {minutes} min", "A", doc)
        if not inc:
            continue
        end = drive_to_close(h, inc, f"lc-{rate}-{minutes}")
        closure = end.get("closure") or {}
        want = errors / (30000 / minutes * 60 * 24 * 30 * 0.001)
        ok = end.get("status") == "RESOLVED" and abs((closure.get("budget_consumed_fraction") or -1) - want) < 1e-6
        ok = ok and bool((end.get("verification") or {}).get("symptom_resolved"))
        record(f"lifecycle A {rate:.1%} over {minutes} min: verified, closed, budget {want:.2%}", ok, "a", "PROBLEM.md 778-780, 993",
               (end.get("status"), closure.get("budget_consumed_fraction")), want)


def run_wave2(seed: int) -> None:
    """Every wave-2 case through the API."""
    rng = random.Random(seed + 2)
    h = Harness()
    try:
        for step in (cases_windows, cases_service_rename, cases_combined, cases_timing, cases_lifecycle):
            step(h, rng)
        cases_other_modes(h)
        cases_odd_values(h)
        cases_two_commits_and_revert(h)
    finally:
        robustness.point_adapters_at(REPO / "fixtures")
        shutil.rmtree(h.root, ignore_errors=True)


# --------------------------------------------------------------------
# WAVE 2b: MECHANISM TABLE, RECENCY TRAP, TWO PLAUSIBLE CAUSES, READINGS
# --------------------------------------------------------------------

def cases_mechanisms(h: Harness) -> None:
    """Mesh research cases: UH <- outlierDetection, UF <- tls mode, UO <- http2MaxRequests, wrong upstream / direction."""
    a_rev = load_doc("A")["config_revisions"][1]
    od = revision_like(a_rev, id="CFG-OD", field="trafficPolicy.outlierDetection.consecutive5xxErrors", previous_value="50",
                       current_value="1", commit_sha="0d0d0d1")
    tls = revision_like(a_rev, id="CFG-TLS", field="trafficPolicy.tls.mode", previous_value="ISTIO_MUTUAL", current_value="DISABLE",
                        commit_sha="7150e01")
    h2 = revision_like(a_rev, id="CFG-H2", field="trafficPolicy.connectionPool.http.http2MaxRequests", previous_value="1024",
                       current_value="8", commit_sha="4242h2a".replace("h", "0"))
    other = revision_like(a_rev, id="CFG-OT", object_name="kyc-service", field="trafficPolicy.outlierDetection.consecutive5xxErrors",
                          previous_value="50", current_value="1", commit_sha="0e0e0e2")
    raised_to = revision_like(a_rev, id="CFG-RT", object_kind="VirtualService", object_name="payments-to-ledger",
                              field="http[0].timeout", previous_value="50ms", current_value="2s", commit_sha="71e0a33")
    specs = [("UH", "no healthy upstream", [od], "0d0d0d1"), ("UF", "upstream connect error: TLS error", [tls], "7150e01"),
             ("UO", "reset reason: overflow", [h2], "424202a"), ("UH", "no healthy upstream", [other], None),
             ("UT", "upstream request timeout", [raised_to], None)]
    for flag, msg, revs, want in specs:
        inc = api_case(h, f"mechanism {flag} {revs[0]['field']}", "A", mode_doc(flag, msg, copy.deepcopy(revs)))
        if not inc:
            continue
        f = finding_of(inc)
        got = f.get("change_event")
        record(f"mechanism {flag} {revs[0]['object_name']} {revs[0]['field']} {revs[0]['previous_value']}->{revs[0]['current_value']}: "
               f"cause {want}", got == want, "a", "PROBLEM.md Appendix B; docs/research/stress-mesh-semantics.md", (got, f.get("mechanism")), want)


def cases_recency_and_two_causes(h: Harness) -> None:
    """A plus an off-path bot change 2 min before decision; two live commits on the pool 1 minute apart."""
    doc = load_doc("A")
    trap = revision_like(doc["config_revisions"][1], id="CFG-TRAP", object_name="notification-service",
                         path="destinationrules/notification-service.yaml", commit_sha="feed001", author="ci-bot@kolapata.example",
                         committed_at="2026-12-03T02:03:00+06:00", merged_at=None, synced_at=None, previous_value="200", current_value="10")
    doc["config_revisions"].append(trap)
    inc = api_case(h, "A recency trap", "A", doc)
    if inc:
        record("A + newer off-path bot change: a41f9c2 still named", finding_of(inc).get("change_event") == "a41f9c2", "a",
               "docs/research/stress-agent-eval.md (recency trap)", finding_of(inc).get("change_event"), "a41f9c2")
    doc = load_doc("A")
    for r in doc["config_revisions"]:
        if r["id"] == "CFG-014b":
            r.update(commit_sha="b52e0d1", committed_at="2026-12-03T01:56:00+06:00", merged_at=None, synced_at=None)
    inc = api_case(h, "A two live causes", "A", doc)
    if inc:
        status = inc["attribution"]["status"]
        record("A two live pool commits 1 min apart: not a silent newest pick (review requested)", status != "attributed", "a",
               "docs/research/stress-agent-eval.md; PROBLEM.md 717 (correlation -> request review)", status, "correlated / NEEDS_REVIEW")


def cases_part1_reading(h: Harness) -> None:
    """Every shipped scenario under the part1 reading still names its cause (or abstains) as before."""
    want = {"A": "a41f9c2", "C": "e19b7d3", "D": "5d8e1aa", "F": "f3e8d21"}
    for scenario, sha in want.items():
        path = REPO / "fixtures" / f"scenario-{scenario}.compact.json"
        inc = run_reading(h, scenario, json.loads(path.read_text(encoding="utf-8")), "part1")
        if inc:
            record(f"part1 {scenario}: names {sha}", finding_of(inc).get("change_event") == sha, "a", "cases-part1.json",
                   (finding_of(inc).get("change_event"), inc["attribution"]["status"]), sha)


def run_wave2b() -> None:
    """Routed cases from the research notes."""
    h = Harness()
    try:
        cases_mechanisms(h)
        cases_recency_and_two_causes(h)
        cases_part1_reading(h)
    finally:
        robustness.point_adapters_at(REPO / "fixtures")
        shutil.rmtree(h.root, ignore_errors=True)


# --------------------------------------------------------------------
# STEP 4: REPORT
# --------------------------------------------------------------------

def write_report() -> dict:
    """Print the counts and the failures; write the JSON evidence file."""
    fails = [r for r in RESULTS if not r["pass"]]
    counts = {"checks": len(RESULTS), "pass": len(RESULTS) - len(fails),
              "fail_a": sum(r["class"] == "a" for r in fails), "fail_b": sum(r["class"] == "b" for r in fails),
              "fail_c": sum(r["class"] == "c" for r in fails)}
    for r in fails:
        print(f'FAIL[{r["class"]}] {r["case"]}\n    observed: {r["observed"]}\n    expected: {r["expected"]}  ({r["cite"]})')
    print(json.dumps(counts))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"counts": counts, "results": RESULTS}, indent=1), encoding="utf-8")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=int, default=3000, help="random sets per pure-domain property")
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--pure-only", action="store_true")
    args = parser.parse_args()
    run_pure(args.cases, args.seed)
    if not args.pure_only:
        run_api(args.seed)
        run_wave2(args.seed)
        run_wave2b()
    write_report()


if __name__ == "__main__":
    main()
