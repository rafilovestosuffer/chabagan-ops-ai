"""Numbers Oracle: every Part I number on the incident view against an independent oracle, many seeds and objectives (backend/app/ai/eval/stress/numbers_oracle.py)

Full Flow:
  STEP 1: For each generator seed, write the Part I fixtures (as written + corrected) with the organizers' own
          generator functions (tools/make_fixtures.py, called in-process) into a throw-away folder, and run the
          organizers' checker tests/check_cases.py on it
  STEP 2: Oracle from the raw request rows, in exact fractions: exclusion counts, user-visible indicator,
          leave-one-out, burn per window under the reading's prior period, tier decisions, budget, minutes to tier 1,
          per-route counts, retry numbers; the R1 indicator core is reused from part1_mutations.oracle_indicator and
          cross-checked against check_cases.measure
  STEP 3: Drive scenarios A-H, both readings, through the real API (rules adapter, throw-away DB) in two modes:
          "fresh" = objective set through POST /api/config before the run; "recompute" = incidents run at 99.9%,
          then the objective changed through the API and each incident read again (GET /api/incidents/{id})
  STEP 4: Compare inc["observe"], inc["impact"], inc["severity"] and severity_reason with the oracle; each check
          names the statement line that defines it and its class (a = the statement fixes the number, c = debatable)
  STEP 5: Write docs/evidence/stress/numbers_oracle.json and numbers_oracle_report.md

Run: cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.numbers_oracle [--seeds 40] [--api-seeds 3] [--fresh-seeds 1]
Rules adapter only, never a live model, never backend/data/platform.db (the DB path is a temp file).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "numbers_oracle.db")
os.environ["CHA_RETRIEVAL"] = "off"

import argparse  # noqa: E402
import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import tomllib  # noqa: E402
from collections import defaultdict  # noqa: E402
from datetime import datetime  # noqa: E402
from fractions import Fraction  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import advanced as advanced_fixtures  # noqa: E402
from app.adapters import store  # noqa: E402
from app.ai.eval import robustness as rob  # noqa: E402
from app.ai.eval import run as base  # noqa: E402
from app.ai.eval.stress import part1_mutations as p1  # noqa: E402  (oracle_indicator: the R1 core oracle)
from app.main import app  # noqa: E402

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

REPO = rob.REPO
OUT_JSON = REPO / "docs" / "evidence" / "stress" / "numbers_oracle.json"
OUT_MD = REPO / "docs" / "evidence" / "stress" / "numbers_oracle_report.md"
CASES = json.loads((REPO / "tests" / "acceptance" / "cases-part1.json").read_text(encoding="utf-8"))
TOML = tomllib.loads((REPO / "backend" / "config" / "platform.toml").read_text(encoding="utf-8"))
SCENARIOS = list("ABCDEFGH")
READINGS = ("part1", "corrected")
OBJECTIVES = ("0.99", "0.995", "0.999", "0.9995", "0.9999")
DEFAULT_OBJECTIVE = "0.999"
# Statement R1 table (PROBLEM.md 648-666) fixes the four tiers; factors from App. C / SRE Workbook (14.4, 6, 3, 1).
STATEMENT_TIERS = [(1, 60, 5, Fraction("14.4")), (2, 360, 30, Fraction(6)), (3, 1440, 120, Fraction(3)), (4, 4320, 360, Fraction(1))]
PRIOR = {r: TOML["reading"][r]["prior_period"] for r in READINGS}           # part1 = sustained, corrected = clean
PAGE_TIERS = {r: set(TOML["reading"][r]["page_tiers"]) for r in READINGS}   # erratum 11: tiers 3-4 usually ticket
FLAGS = ("is_canary", "mesh_rejected", "retried")
RULE_FLAG = {"canary-route": "is_canary", "mesh-local-rate-limit": "mesh_rejected", "retried-attempt": "retried"}
CITE = {
    "excl": "PROBLEM.md 674-676 (show how many requests each exclusion removed)",
    "sli": "PROBLEM.md 638-641 (SLI = successful / total user-visible after the three exclusions)",
    "loo": "PROBLEM.md 676-677 (indicator recomputed without each exclusion)",
    "burn": "PROBLEM.md 668-669, 1851-1853 (burn = error rate / (1 - objective))",
    "ladder": "PROBLEM.md 644-666 (four tiers, long AND short window) + erratum 5 (state the prior; clean prior 1h burn 11.8x)",
    "budget": "PROBLEM.md 517-520, 1843-1847 (30-day budget at the request rate)",
    "single": "PROBLEM.md 690-691 (single-window rate shown beside the two-window burn)",
    "route": "PROBLEM.md 735-736 (affected routes with user-visible request count and error rate)",
    "retry": "PROBLEM.md 727-737 + erratum 4 (failed attempts 3,600/32,400; attempts per failed request 3; amplification ~1.08x)",
    "uv_rate": "PROBLEM.md 638-641, 735-737, 747 (user-visible rate = the indicator; budget charged on it, not on internal or excluded traffic)",
    "sev1": "PROBLEM.md 408-410, 740 (SEV-1 = user-visible failures above the page threshold, with the threshold shown)",
    "sev2": "PROBLEM.md 412-414, 738 (SEV-2 = confined to a canary / one pod; crashed pod named, not a page)",
    "sev3": "PROBLEM.md 416-418 (SEV-3 = no measured user-visible impact)",
    "objective": "PROBLEM.md 678-681, 692-693 (change the objective: indicator, budget, burn and tier decisions recompute)",
    "case": "tests/acceptance/cases-part1.json (organizers' expected numbers, any seed)",
    "side": "erratum 9 (also report canary health and shed rate)",
    "blast": "PROBLEM.md 727-729, 747-748 (blast radius: affected set, never widened)",
}
RESULTS: list[dict] = []
CTX: dict = {}


# --------------------------------------------------------------------
# RECORDING
# --------------------------------------------------------------------

def check(name: str, ok: bool, cls: str, cite: str, platform: object, oracle: object) -> None:
    """Store one check under the current context (seed, scenario, reading, objective, mode)."""
    RESULTS.append({**CTX, "check": name, "pass": bool(ok), "class": None if ok else cls, "cite": CITE.get(cite, cite),
                    "platform": None if ok else _short(platform), "oracle": None if ok else _short(oracle)})


def _short(value: object) -> object:
    text = json.dumps(value, default=str) if not isinstance(value, str) else value
    return text if len(text) <= 400 else text[:400] + "..."


def close(a: float | None, b: float | None, tol: float) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol + 1e-12


# --------------------------------------------------------------------
# STEP 1: FIXTURES FROM THE ORGANIZERS' GENERATOR + THEIR CHECKER
# --------------------------------------------------------------------

def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GEN = load_module(REPO / "tools" / "make_fixtures.py", "organizers_make_fixtures")
CHECK_CASES = load_module(REPO / "tests" / "check_cases.py", "organizers_check_cases")


def generate(seed: int, root: Path) -> Path:
    """Write Part I (as written) and the corrected Part I files for one seed; Part II is not needed here."""
    out = root / f"seed-{seed}" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    index = GEN.write_part1(out, seed, False)
    (out / "index.json").write_text(json.dumps({"seed": seed, "window": {"start": GEN.iso(GEN.WINDOW_START), "end": GEN.iso(GEN.WINDOW_END)},
                                                "scenarios": index}, indent=2), encoding="utf-8")
    GEN.write_corrected(out, seed)
    return out


def run_check_cases(folder: Path) -> dict:
    """Run the organizers' checker in-process on one fixture folder; return pass/fail lines."""
    buf = io.StringIO()
    saved = sys.argv
    sys.argv = ["check_cases.py", "--fixtures", str(folder)]
    code = 0
    try:
        with contextlib.redirect_stdout(buf):
            CHECK_CASES.main()
    except SystemExit as exc:
        code = int(exc.code or 0)
    finally:
        sys.argv = saved
    lines = buf.getvalue().splitlines()
    return {"exit": code, "passed": sum(x.startswith("PASS") for x in lines), "failed": [x for x in lines if x.startswith("FAIL")]}


# --------------------------------------------------------------------
# STEP 2: ORACLE FROM THE RAW ROWS (EXACT FRACTIONS)
# --------------------------------------------------------------------

def read_doc(folder: Path, reading: str, scenario: str) -> dict:
    sub = folder if reading == "part1" else folder / "corrected"
    return json.loads((sub / f"scenario-{scenario}.compact.json").read_text(encoding="utf-8"))


def raw_rows(doc: dict) -> list[dict]:
    cols = doc["request_observations"]["columns"]
    return [dict(zip(cols, r)) for r in doc["request_observations"]["rows"]]


def oracle_groups(rows: list[dict]) -> list[dict]:
    """Own aggregation (independent of slo.aggregate) into the shape part1_mutations.oracle_indicator reads."""
    counts: dict[tuple, int] = defaultdict(int)
    for r in rows:
        counts[(r["outcome"] == "error", bool(r["is_canary"]), bool(r["mesh_rejected"]), int(r["attempt_number"]) > 1, r["route"])] += 1
    return [{"error": k[0], "is_canary": k[1], "mesh_rejected": k[2], "retried": k[3], "route": k[4], "count": n} for k, n in counts.items()]


def window_minutes(doc: dict) -> Fraction:
    w = doc["window"]
    secs = (datetime.fromisoformat(w["end"]) - datetime.fromisoformat(w["start"])).total_seconds()
    return Fraction(int(secs), 60)


def window_ratio(e: int, t: int, obs: Fraction, minutes: int, prior: str) -> Fraction:
    """Error ratio over a window that may be longer than the observed one (erratum 5: state the prior period)."""
    if t == 0:
        return Fraction(0)
    if minutes <= obs or prior == "sustained":
        return Fraction(e, t)
    return Fraction(e) / (Fraction(t) * minutes / obs)   # clean prior: no errors, same request rate


def minutes_to_tier1(e: int, t: int, obs: Fraction, allowed: Fraction, prior: str, horizon: int = 360) -> int | None:
    """Smallest whole number of extra minutes at the same rate and ratio after which tier 1 fires on both windows."""
    if t == 0 or e == 0:
        return None
    ratio = Fraction(e, t)
    _, long_m, short_m, factor = STATEMENT_TIERS[0]
    for m in range(horizon + 1):
        o = obs + m
        long_r = ratio if (prior == "sustained" or long_m <= o) else ratio * o / long_m
        short_r = ratio if (prior == "sustained" or short_m <= o) else ratio * o / short_m
        if long_r / allowed >= factor and short_r / allowed >= factor:
            return m
    return None


def row_facts(doc: dict) -> dict:
    """The objective-independent part of the oracle: one pass over the raw rows of one scenario file."""
    rows = raw_rows(doc)
    groups = oracle_groups(rows)
    ind = p1.oracle_indicator(groups, set(FLAGS))          # reused R1 core oracle
    loo = {flag: p1.oracle_indicator(groups, set(FLAGS) - {flag})["ratio"] for flag in FLAGS}
    return {"rows": rows, "groups": groups, "ind": ind, "loo": loo,
            "measured": CHECK_CASES.measure(rows)}       # organizers' own counter, for a cross-check of the oracle


def build_oracle(doc: dict, reading: str, objective: str, facts: dict) -> dict:
    """Every Part I number the incident view shows, from the raw rows, in exact arithmetic."""
    rows, groups, ind, measured = facts["rows"], facts["groups"], facts["ind"], facts["measured"]
    obj = Fraction(objective)
    allowed = 1 - obj
    prior = PRIOR[reading]
    e, t = ind["errors"], ind["total"]
    obs = window_minutes(doc)
    raw_e = sum(g["count"] for g in groups if g["error"])
    rules = {}
    for rule, flag in RULE_FLAG.items():
        loo = facts["loo"][flag]
        rules[rule] = {"removed": ind["removed"][flag],
                       "removed_errors": sum(g["count"] for g in groups if g[flag] and g["error"]),
                       "ratio_without": loo, "burn_without": (loo / allowed) if loo is not None else None}
    tiers = []
    for tier, long_m, short_m, factor in STATEMENT_TIERS:
        lb = window_ratio(e, t, obs, long_m, prior) / allowed
        sb = window_ratio(e, t, obs, short_m, prior) / allowed
        tiers.append({"tier": tier, "long_burn": lb, "short_burn": sb, "fires": lb >= factor and sb >= factor,
                      "action": "page" if tier in PAGE_TIERS[reading] else "ticket"})
    firing = [x for x in tiers if x["fires"]]
    rate = Fraction(t) / obs if obs else Fraction(0)
    win_req = rate * 60 * 24 * TOML["slo"]["window_days"]
    allowed_fail = win_req * allowed
    consumed = Fraction(e) / allowed_fail if allowed_fail else Fraction(0)
    routes: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for g in groups:
        if not any(g[f] for f in FLAGS):
            routes[g["route"]][0] += g["count"]
            routes[g["route"]][1] += g["count"] if g["error"] else 0
    attempts = sum(g["count"] for g in groups)
    requests = sum(g["count"] for g in groups if not g["retried"])
    failed_attempts = raw_e
    failed_requests = sum(g["count"] for g in groups if not g["retried"] and g["error"])
    metrics = {m["name"]: m["value"] for m in doc.get("metric_series", []) if m["name"].startswith("envoy_cluster_upstream_rq")}
    canary_n = sum(g["count"] for g in groups if g["is_canary"])
    canary_e = sum(g["count"] for g in groups if g["is_canary"] and g["error"])
    shed_n = sum(g["count"] for g in groups if g["mesh_rejected"])
    crashed = [m["labels"].get("pod") for m in doc.get("metric_series", []) if m["name"] == "kube_pod_status_ready" and m["value"] == 0]
    return {
        "raw_total": len(rows), "raw_errors": raw_e, "errors": e, "total": t, "ratio": ind["ratio"],
        "measure": measured, "rules": rules, "tiers": tiers,
        "single": (Fraction(e, t) / allowed) if t else Fraction(0), "raw_burn": Fraction(raw_e, len(rows)) / allowed if rows else Fraction(0),
        "page": any(x["action"] == "page" for x in firing), "ticket": any(x["action"] == "ticket" for x in firing),
        "highest": firing[0]["tier"] if firing else None,
        "budget": {"window_requests": win_req, "allowed": allowed_fail, "consumed": consumed, "remaining": max(Fraction(0), 1 - consumed)},
        "minutes_to_tier1": minutes_to_tier1(e, t, obs, allowed, prior),
        "routes": {k: tuple(v) for k, v in routes.items()},
        "retries": {"attempts": attempts, "requests": requests, "retries": attempts - requests, "failed_attempts": failed_attempts,
                    "failed_requests": failed_requests,
                    "internal": Fraction(failed_attempts, attempts) if attempts else Fraction(0),
                    "visible_first_attempts": Fraction(failed_requests, requests) if requests else Fraction(0),
                    "load_amp": Fraction(attempts, requests) if requests else None,
                    "per_failed": (Fraction(failed_attempts, failed_requests) if failed_requests and attempts > requests else (Fraction(1) if failed_requests else None)),
                    "counters": metrics},
        "canary": (canary_n, canary_e), "shed": shed_n,
        "crashed_pod": crashed[0] if crashed else None,
        "edge_services": {s["id"] for s in doc["context"]["services"] if s.get("edge_path")},
        "off_edge": {s["id"] for s in doc["context"]["services"] if not s.get("edge_path")},
    }


# --------------------------------------------------------------------
# STEP 4: COMPARISONS
# --------------------------------------------------------------------

def compare_oracle_with_organizers(orc: dict) -> None:
    """The oracle itself must agree with the organizers' counter (check_cases.measure) before it judges anything."""
    m = orc["measure"]
    ok = (m["requests"], m["raw_errors"], m["errors"], m["total"]) == (orc["raw_total"], orc["raw_errors"], orc["errors"], orc["total"])
    ok = ok and all(m["excluded"][rule] == orc["rules"][rule]["removed"] for rule in RULE_FLAG)
    check("oracle == check_cases.measure", ok, "a", "case", m, {k: orc[k] for k in ("raw_total", "raw_errors", "errors", "total")})


def compare_case_file(orc: dict, scenario: str, reading: str) -> None:
    """Organizers' expected numbers for this scenario and reading (cases-part1.json); corrected B has its own."""
    case = next(c for c in CASES["cases"] if c["id"] == scenario)
    excluded = dict(case.get("excluded") or {})
    uv = case.get("user_visible")
    if reading == "corrected" and "corrected" in case and "user_visible" in case["corrected"]:
        excluded.update(case["corrected"].get("excluded") or {})
        uv = case["corrected"]["user_visible"]
    if reading == "part1" or scenario != "B":
        check("case: requests / raw errors", (orc["raw_total"], orc["raw_errors"]) == (case["requests"], case["raw_errors"]), "a", "case",
              (orc["raw_total"], orc["raw_errors"]), (case["requests"], case["raw_errors"]))
    for rule, n in excluded.items():
        check(f"case: {rule} removes", orc["rules"][rule]["removed"] == n, "a", "case", orc["rules"][rule]["removed"], n)
    if uv:
        check("case: user-visible errors / total", (orc["errors"], orc["total"]) == (uv["errors"], uv["total"]), "a", "case",
              (orc["errors"], orc["total"]), (uv["errors"], uv["total"]))


def compare_observe(o: dict, orc: dict, objective: str) -> None:
    """inc["observe"]: indicator, exclusions, leave-one-out, ladder, budget, routes, side indicators."""
    ind = o["indicator"]
    check("observe.objective echoed", close(o["objective"], float(Fraction(objective)), 1e-12), "a", "objective", o["objective"], objective)
    check("observe.raw_total/raw_errors", (ind["raw_total"], ind["raw_errors"]) == (orc["raw_total"], orc["raw_errors"]), "a", "sli",
          (ind["raw_total"], ind["raw_errors"]), (orc["raw_total"], orc["raw_errors"]))
    check("observe.indicator errors/total", (ind["errors"], ind["total"]) == (orc["errors"], orc["total"]), "a", "sli",
          (ind["errors"], ind["total"]), (orc["errors"], orc["total"]))
    want_ratio = float(orc["ratio"]) if orc["ratio"] is not None else None
    check("observe.indicator error_ratio", close(ind["error_ratio"], want_ratio, 1e-12), "a", "sli", ind["error_ratio"], want_ratio)
    check("observe.indicator sli", close(ind["sli"], None if want_ratio is None else 1 - want_ratio, 1e-12), "a", "sli", ind["sli"], want_ratio)
    rules = {r["id"]: r for r in ind["rules"]}
    check("observe.rules present", set(rules) == set(RULE_FLAG), "a", "excl", sorted(rules), sorted(RULE_FLAG))
    for rule, want in orc["rules"].items():
        got = rules.get(rule) or {}
        check(f"rule {rule}: removed", got.get("removed") == want["removed"], "a", "excl", got.get("removed"), want["removed"])
        check(f"rule {rule}: removed_errors", got.get("removed_errors") == want["removed_errors"], "a", "excl", got.get("removed_errors"), want["removed_errors"])
        wr = float(want["ratio_without"]) if want["ratio_without"] is not None else None
        check(f"rule {rule}: error rate without it", close(got.get("error_ratio_without_rule"), wr, 1e-12), "a", "loo", got.get("error_ratio_without_rule"), wr)
        wb = float(want["burn_without"]) if want["burn_without"] is not None else None
        check(f"rule {rule}: burn without it (2 dp)", close(got.get("burn_without_rule"), wb, 0.005), "a", "loo", got.get("burn_without_rule"), wb)
    lad = o["ladder"]
    check("ladder single_window_burn (3 dp)", close(lad["single_window_burn"], float(orc["single"]), 0.0005), "a", "single", lad["single_window_burn"], float(orc["single"]))
    check("observe.raw_burn (2 dp)", close(o["raw_burn"], float(orc["raw_burn"]), 0.005), "a", "single", o["raw_burn"], float(orc["raw_burn"]))
    thresholds = [(x["tier"], x["long"], x["short"], Fraction(str(x["factor"]))) for x in o["thresholds"]]
    check("thresholds == statement tiers", thresholds == STATEMENT_TIERS, "a", "ladder", thresholds, STATEMENT_TIERS)
    by_tier = {r["tier"]: r for r in lad["tiers"]}
    for want in orc["tiers"]:
        got = by_tier.get(want["tier"]) or {}
        n = want["tier"]
        check(f"tier {n} long burn (3 dp)", close(got.get("long_burn"), float(want["long_burn"]), 0.0005), "a", "ladder", got.get("long_burn"), float(want["long_burn"]))
        check(f"tier {n} short burn (3 dp)", close(got.get("short_burn"), float(want["short_burn"]), 0.0005), "a", "ladder", got.get("short_burn"), float(want["short_burn"]))
        check(f"tier {n} fires", got.get("fires") == want["fires"], "a", "ladder", got.get("fires"), want["fires"])
        check(f"tier {n} action", got.get("action") == want["action"], "c", "ladder", got.get("action"), want["action"])
    check("ladder page", lad["page"] == orc["page"], "a", "ladder", lad["page"], orc["page"])
    check("ladder ticket", lad["ticket"] == orc["ticket"], "c", "ladder", lad["ticket"], orc["ticket"])
    check("ladder highest_tier_firing", lad["highest_tier_firing"] == orc["highest"], "a", "ladder", lad["highest_tier_firing"], orc["highest"])
    bud, wb = o["budget"], orc["budget"]
    check("budget consumed_fraction", close(bud["consumed_fraction"], float(wb["consumed"]), 1e-9 * max(1, float(wb["consumed"]))), "a", "budget",
          bud["consumed_fraction"], float(wb["consumed"]))
    check("budget remaining_fraction", close(bud["remaining_fraction"], float(wb["remaining"]), 1e-9), "a", "budget", bud["remaining_fraction"], float(wb["remaining"]))
    check("budget allowed_failures", abs(bud["allowed_failures"] - float(wb["allowed"])) <= 0.5 + 1e-9, "a", "budget", bud["allowed_failures"], float(wb["allowed"]))
    check("budget window_requests", abs(bud["window_requests"] - float(wb["window_requests"])) <= 0.5 + 1e-9, "a", "budget", bud["window_requests"], float(wb["window_requests"]))
    got_m, want_m = o["minutes_to_tier1"], orc["minutes_to_tier1"]
    exact = got_m == want_m
    near = got_m is not None and want_m is not None and abs(got_m - want_m) <= 1
    check("minutes_to_tier1", exact, "c" if near else "a", "ladder", got_m, want_m)
    routes = {r["route"]: (r["total"], r["errors"]) for r in o["routes"]}
    check("observe.routes per route", routes == orc["routes"], "a", "route", routes, orc["routes"])
    compare_side(o, orc)
    mp = o.get("metric_path")
    if mp:
        check("metric_path (edge counters) == row indicator", (mp["total"], mp["errors"]) == (orc["total"], orc["errors"]), "c", "sli",
              (mp["total"], mp["errors"]), (orc["total"], orc["errors"]))


def compare_side(o: dict, orc: dict) -> None:
    """Erratum 9: canary health and shed rate numbers shown beside the indicator."""
    side = {s["name"]: s["value"] for s in o["side_indicators"]}
    n_can, e_can = orc["canary"]
    if n_can:
        want = f"{e_can:,} of {n_can:,} canary requests failed ({e_can / n_can:.1%})"
        check("side: canary health", side.get("canary health") == want, "a", "side", side.get("canary health"), want)
    else:
        check("side: no canary line without canary traffic", "canary health" not in side, "c", "side", side.get("canary health"), None)
    if orc["shed"]:
        want = f"{orc['shed']:,} of {orc['raw_total']:,} requests shed by the local rate limiter ({orc['shed'] / orc['raw_total']:.1%})"
        check("side: shed rate", side.get("shed rate") == want, "a", "side", side.get("shed rate"), want)


def compare_impact(imp: dict, orc: dict, scenario: str, reading: str) -> None:
    """inc["impact"]: blast radius counts and routes, retry numbers, counters, D's corrected figures."""
    br = imp["blast_radius"]
    check("blast: user_visible_requests", br["user_visible_requests"] == orc["total"], "a", "route", br["user_visible_requests"], orc["total"])
    check("blast: user_visible_errors", br["user_visible_errors"] == orc["errors"], "a", "route", br["user_visible_errors"], orc["errors"])
    check("blast: affected_user_requests", br["affected_user_requests"] == orc["errors"], "a", "route", br["affected_user_requests"], orc["errors"])
    want_routes = {k: v for k, v in orc["routes"].items() if v[1] > 0}
    got_routes = {r["route"]: (r["total"], r["errors"]) for r in br["routes"]}
    check("blast: affected routes", got_routes == want_routes, "a", "route", got_routes, want_routes)
    flat = [x for p in br["call_path"] for x in (p if isinstance(p, list) else [p])]
    widened = sorted(set(flat) & orc["off_edge"])
    check("blast: call path stays on the edge path", not widened, "a", "blast", br["call_path"], "no off-edge service")
    summary = br.get("summary") or ""
    want_sum = f"{orc['errors']:,} of {orc['total']:,} user-visible requests failed"
    check("blast: summary numbers", summary.startswith(want_sum), "a", "route", summary, want_sum)
    r, w = imp["retries"], orc["retries"]
    for key in ("attempts", "requests", "retries", "failed_attempts", "failed_requests"):
        check(f"retries.{key}", r[key] == w[key], "a", "retry", r[key], w[key])
    check("retries.internal_error_rate", close(r["internal_error_rate"], float(w["internal"]), 1e-12), "a", "retry", r["internal_error_rate"], float(w["internal"]))
    check("retries.load_amplification", close(r["load_amplification"], None if w["load_amp"] is None else float(w["load_amp"]), 1e-12), "a", "retry",
          r["load_amplification"], w["load_amp"])
    check("retries.attempts_per_failed_request", close(r["attempts_per_failed_request"], None if w["per_failed"] is None else float(w["per_failed"]), 1e-12),
          "a", "retry", r["attempts_per_failed_request"], w["per_failed"])
    got_c = {k: v["value"] for k, v in (r.get("counters") or {}).items()}
    want_c = {k: v for k, v in w["counters"].items() if k in ("envoy_cluster_upstream_rq_total", "envoy_cluster_upstream_rq_retry", "envoy_cluster_upstream_rq_retry_success")}
    check("retries.counters == fixture metric series", got_c == want_c, "a", "retry", got_c, want_c)
    tot, rt = want_c.get("envoy_cluster_upstream_rq_total"), want_c.get("envoy_cluster_upstream_rq_retry")
    if tot and rt is not None and tot > rt:
        check("retries.counter_load_amplification", close(r["counter_load_amplification"], tot / (tot - rt), 1e-12), "a", "retry",
              r["counter_load_amplification"], tot / (tot - rt))
    # The UI labels this number "Failed requests users saw ... The error budget is charged on this one." (cards.tsx 477)
    want_uv = float(orc["ratio"]) if orc["ratio"] is not None else 0.0
    check("retries.user_visible_error_rate == indicator (UI: 'budget is charged on this one')", close(r["user_visible_error_rate"], want_uv, 1e-12),
          "a", "uv_rate", f'{r["user_visible_error_rate"]:.4%} ({r["failed_requests"]:,} of {r["requests"]:,})',
          f'{want_uv:.4%} ({orc["errors"]:,} of {orc["total"]:,})')
    if scenario == "D":
        d = next(c for c in CASES["cases"] if c["id"] == "D")
        cor = d["corrected"]
        check("D: failed attempt rate 0.111 (erratum 4)", round(r["internal_error_rate"], 3) == cor["failed_attempt_rate"], "a" if reading == "corrected" else "c",
              "retry", r["internal_error_rate"], cor["failed_attempt_rate"])
        check("D: attempts per failed request 3", close(r["attempts_per_failed_request"], cor["attempts_per_failed_request"], 1e-12), "a", "retry",
              r["attempts_per_failed_request"], cor["attempts_per_failed_request"])
        check("D: load amplification 1.08", round(r["load_amplification"], 2) == cor["load_amplification"], "a", "retry", r["load_amplification"], cor["load_amplification"])
        if reading == "part1":
            p = d["part1"]
            check("D part1 reading: internal error rate 0.12 as written", round(r["internal_error_rate"], 2) == p["internal_error_rate"], "c", "retry",
                  r["internal_error_rate"], p["internal_error_rate"])
            check("D part1 reading: amplification factor 3 as written", close(r["rate_ratio"], p["amplification_factor"], 1e-9), "c", "retry",
                  r["rate_ratio"], p["amplification_factor"])
    if scenario == "E":
        check("E: blast scope replica", br["scope"] == "replica", "a", "sev2", br["scope"], "replica")
        check("E: crashed pod named in blast radius", br.get("pod") == orc["crashed_pod"], "a", "sev2", br.get("pod"), orc["crashed_pod"])


BURN_RE = re.compile(r"burn (\d+(?:\.\d+)?)x")
MIN_RE = re.compile(r"in about (\d+) min")


def compare_severity(inc: dict, orc: dict, scenario: str, mode: str) -> None:
    """Severity and the numbers inside severity_reason. In 'recompute' mode the severity was set at 99.9%."""
    sev, reason = inc.get("severity"), inc.get("severity_reason") or ""
    stale = mode == "recompute"
    tag = " (after objective change)" if stale else ""
    t1_short = float(orc["tiers"][0]["short_burn"])
    min_page = min(f for t, _, _, f in STATEMENT_TIERS if t in PAGE_TIERS[CTX["reading"]])
    if orc["page"]:
        check("SEV-1 when a page tier fires" + tag, sev == "SEV-1", "c" if stale else "a", "sev1", f"{sev}: {reason}", "SEV-1")
    elif orc["single"] < min_page:
        check("not SEV-1 when every burn is below every page factor" + tag, sev != "SEV-1", "c" if stale else "a", "sev1", f"{sev}: {reason}", "not SEV-1")
    else:
        # Single-window burn at or above a page factor but no tier fires on both windows: the statement does not fix it.
        gray_sev1 = t1_short >= 14.4 - 1e-9
        check("gray zone: no tier fires on both windows, short burn >= a page factor" + tag,
              sev == ("SEV-1" if gray_sev1 else sev), "c", "sev1", f"{sev}: {reason}", "statement silent")
        if not gray_sev1 and sev not in ("SEV-2",):
            check("debatable label: user-visible burn above a page factor, no tier fires" + tag, False, "c", "sev3", f"{sev}: {reason}",
                  f"short burn {t1_short:.1f}x >= {min_page}x with real user failures; SEV-3 means 'no measured user-visible impact'")
    if sev != "SEV-1":
        if scenario == "E":
            check("E: SEV-2 with the crashed pod named" + tag, sev == "SEV-2" and (orc["crashed_pod"] or "?") in reason, "c" if stale else "a", "sev2",
                  f"{sev}: {reason}", f'SEV-2 naming {orc["crashed_pod"]}')
        if scenario == "B":
            check("B: SEV-2 confined to the canary" + tag, sev == "SEV-2", "c" if stale else "a", "sev2", f"{sev}: {reason}", "SEV-2")
        if scenario == "C":
            check("C: SEV-2 for shed traffic (subset list names canary/pod/route/dependency)" + tag, sev == "SEV-2", "c", "sev2", f"{sev}: {reason}", "SEV-2")
        if sev == "SEV-3" and orc["errors"] > 0 and float(orc["single"]) >= 1:
            check("debatable label: SEV-3 although users saw failures at burn >= 1x" + tag, False, "c", "sev3", f"{sev}: {reason}",
                  f'{orc["errors"]:,} user-visible failures, burn {float(orc["single"]):.1f}x')
    burns = [float(x) for x in BURN_RE.findall(reason)]
    if reason.startswith("tier ") and orc["highest"] is not None:
        t = orc["tiers"][orc["highest"] - 1]
        want = [round(float(t["long_burn"]), 1), round(float(t["short_burn"]), 1)]
    else:
        want = [round(t1_short, 1)]
    ok = len(burns) >= len(want) and all(abs(b - w) <= 0.05 + 1e-9 for b, w in zip(burns, want))
    if reason.startswith("tier ") and orc["highest"] is None:
        ok = False
    check("severity_reason burn numbers" + tag, ok, "c" if stale else "a", "sev1", reason, f"burns {want}, highest tier {orc['highest']}")
    mins = MIN_RE.findall(reason)
    if mins:
        check("severity_reason minutes to tier 1" + tag, int(mins[0]) == orc["minutes_to_tier1"], "c", "ladder", reason, orc["minutes_to_tier1"])


# --------------------------------------------------------------------
# STEP 3: DRIVE THE API
# --------------------------------------------------------------------

class Api:
    """One in-process client over a throw-away DB; fixture reads pointed at the seed's folder."""

    def __init__(self) -> None:
        self.client = TestClient(app)
        self.timings: list[float] = []

    def point(self, folder: Path) -> None:
        rob.point_adapters_at(folder)
        # Part II is not generated here; scenario_ids() still lists I-Q from the shipped folder (read only).
        advanced_fixtures.find_advanced_dir = lambda _root: REPO / "fixtures" / "advanced"

    def reset(self) -> None:
        store.reset()
        self.config("reasoning_adapter", "rules")

    def config(self, key: str, value: object) -> None:
        resp = self.client.post("/api/config", json={**base.SRE, "key": key, "value": value})
        if resp.status_code != 200:
            raise RuntimeError(f"config {key}={value}: HTTP {resp.status_code} {resp.text[:200]}")

    def run(self, scenario: str, reading: str) -> tuple[int, dict]:
        t0 = time.perf_counter()
        resp = self.client.post(f"/api/scenarios/{scenario}/run", json={"reading": reading})
        self.timings.append(time.perf_counter() - t0)
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        return resp.status_code, body

    def get(self, incident_id: str) -> tuple[int, dict]:
        resp = self.client.get(f"/api/incidents/{incident_id}")
        return resp.status_code, resp.json()


def judge(inc: dict, orc: dict, scenario: str, reading: str, objective: str, mode: str) -> None:
    compare_observe(inc["observe"], orc, objective)
    compare_impact(inc["impact"], orc, scenario, reading)
    compare_severity(inc, orc, scenario, mode)


def run_seed(api: Api, seed: int, folder: Path, fresh_objectives: list[str], oracles: dict) -> None:
    """All scenarios x readings at 99.9%, objective changes through the API (recompute), then fresh runs."""
    api.point(folder)
    api.reset()
    created: dict[tuple, str] = {}
    for reading in READINGS:
        for sc in SCENARIOS:
            CTX.update(seed=seed, scenario=sc, reading=reading, objective=DEFAULT_OBJECTIVE, mode="fresh")
            status, inc = api.run(sc, reading)
            if status != 200 or not inc.get("id"):
                check("run returns 200", False, "b", "-", f"HTTP {status} {str(inc)[:200]}", "HTTP 200")
                continue
            created[(sc, reading)] = inc["id"]
            judge(inc, oracles[(reading, sc, DEFAULT_OBJECTIVE)], sc, reading, DEFAULT_OBJECTIVE, "fresh")
    for objective in OBJECTIVES:
        if objective == DEFAULT_OBJECTIVE:
            continue
        api.config("objective", float(objective))
        for (sc, reading), inc_id in created.items():
            CTX.update(seed=seed, scenario=sc, reading=reading, objective=objective, mode="recompute")
            status, inc = api.get(inc_id)
            if status != 200:
                check("GET incident returns 200", False, "b", "-", f"HTTP {status}", "HTTP 200")
                continue
            judge(inc, oracles[(reading, sc, objective)], sc, reading, objective, "recompute")
    for objective in fresh_objectives:
        if objective == DEFAULT_OBJECTIVE:
            continue
        api.reset()
        api.config("objective", float(objective))
        for reading in READINGS:
            for sc in SCENARIOS:
                CTX.update(seed=seed, scenario=sc, reading=reading, objective=objective, mode="fresh")
                status, inc = api.run(sc, reading)
                if status != 200 or not inc.get("id"):
                    check("run returns 200", False, "b", "-", f"HTTP {status} {str(inc)[:200]}", "HTTP 200")
                    continue
                judge(inc, oracles[(reading, sc, objective)], sc, reading, objective, "fresh")


# --------------------------------------------------------------------
# STEP 5: REPORT
# --------------------------------------------------------------------

def summarise() -> dict:
    """Group failures by (class, check, scenario, reading, mode, objective) with the seeds they hit."""
    groups: dict[tuple, dict] = {}
    for r in RESULTS:
        if r["pass"]:
            continue
        key = (r["class"], r["check"], r["scenario"], r["reading"], r["mode"])
        g = groups.setdefault(key, {"class": r["class"], "check": r["check"], "scenario": r["scenario"], "reading": r["reading"],
                                    "mode": r["mode"], "objectives": [], "cite": r["cite"], "seeds": [], "examples": {}})
        if r["seed"] not in g["seeds"]:
            g["seeds"].append(r["seed"])
        if r["objective"] not in g["objectives"]:
            g["objectives"].append(r["objective"])
            g["examples"][r["objective"]] = {"seed": r["seed"], "platform": r["platform"], "oracle": r["oracle"]}
    return {"failures": sorted(groups.values(), key=lambda g: (g["class"], g["check"], g["scenario"], g["reading"], g["mode"]))}


def md_cell(value: object) -> str:
    return str(value).replace("|", "/").replace("\n", " ")[:170]


def write_report(meta: dict, summary: dict) -> None:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    totals = {"checks": len(RESULTS), "passed": sum(r["pass"] for r in RESULTS)}
    by_class: dict[str, int] = defaultdict(int)
    for r in RESULTS:
        if not r["pass"]:
            by_class[r["class"]] += 1
    OUT_JSON.write_text(json.dumps({**meta, "totals": totals, "failed_by_class": dict(by_class), **summary}, indent=1, default=str), encoding="utf-8")
    lines = ["# Numbers oracle: Part I numbers vs an independent oracle", "",
             f"Generated {meta['finished']} by `cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.numbers_oracle "
             f"--seeds {meta['n_seeds']} --api-seeds {len(meta['api_seeds'])} --fresh-seeds {meta['n_fresh_seeds']}` (rules adapter, throw-away DB).", "",
             f"- Generator seeds: {meta['seeds'][0]}..{meta['seeds'][-1]} ({meta['n_seeds']}): oracle + organizers' checker on all; "
             f"through the API: {len(meta['api_seeds'])} seeds (fresh at every objective: {meta['n_fresh_seeds']}); mean run {meta['mean_run_seconds']} s; objectives {', '.join(OBJECTIVES)}; scenarios A-H; readings part1 + corrected.",
             f"- Incident views judged: {meta['views']} (fresh runs {meta['fresh_runs']}, recomputed after an objective change {meta['recompute_views']}).",
             f"- Organizers' checker tests/check_cases.py: {meta['check_cases_ok']}/{meta['n_seeds']} seeds exit 0.",
             f"- Checks: {totals['checks']:,}; passed {totals['passed']:,}; failed by class {dict(by_class)} "
             "(a = statement fixes the number, b = crash, c = debatable).", "",
             "## Failures (grouped; seeds = how many seeds hit it)", "",
             "| class | check | scen | reading | mode | objectives | seeds | example (objective: platform / oracle) | defined by |",
             "|---|---|---|---|---|---|---|---|---|"]
    for g in summary["failures"]:
        obj, ex = next(iter(g["examples"].items()))
        lines.append(f"| {g['class']} | {md_cell(g['check'])} | {g['scenario']} | {g['reading']} | {g['mode']} | {', '.join(g['objectives'])} | "
                     f"{len(g['seeds'])} | {obj}: {md_cell(ex['platform'])} / {md_cell(ex['oracle'])} | {md_cell(g['cite'])} |")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=40, help="number of generator seeds (1000, 1001, ...)")
    ap.add_argument("--first-seed", type=int, default=1000)
    ap.add_argument("--api-seeds", type=int, default=3, help="seeds driven through the API (the rest: oracle + organizers' checker only)")
    ap.add_argument("--fresh-seeds", type=int, default=1, help="API seeds that also run fresh at every objective")
    args = ap.parse_args()
    seeds = list(range(args.first_seed, args.first_seed + args.seeds))
    root = Path(tempfile.mkdtemp(prefix="numbers_oracle_"))
    api = Api()
    started = time.time()
    check_ok = 0
    api_seeds: list[int] = []
    for i, seed in enumerate(seeds):
        folder = generate(seed, root)
        cc = run_check_cases(folder)
        check_ok += cc["exit"] == 0
        CTX.update(seed=seed, scenario="*", reading="part1", objective=DEFAULT_OBJECTIVE, mode="check_cases")
        check("tests/check_cases.py exits 0", cc["exit"] == 0, "a", "case", cc["failed"], "no FAIL")
        oracles = {}
        for reading in READINGS:
            for sc in SCENARIOS:
                doc = read_doc(folder, reading, sc)
                facts = row_facts(doc)
                for objective in OBJECTIVES:
                    oracles[(reading, sc, objective)] = build_oracle(doc, reading, objective, facts)
                CTX.update(seed=seed, scenario=sc, reading=reading, objective="-", mode="oracle")
                compare_oracle_with_organizers(oracles[(reading, sc, DEFAULT_OBJECTIVE)])
                compare_case_file(oracles[(reading, sc, DEFAULT_OBJECTIVE)], sc, reading)
        if i < args.api_seeds:
            fresh = list(OBJECTIVES) if i < args.fresh_seeds else [DEFAULT_OBJECTIVE]
            run_seed(api, seed, folder, fresh, oracles)
            api_seeds.append(seed)
        shutil.rmtree(folder.parent, ignore_errors=True)
        failed = sum(1 for r in RESULTS if not r["pass"])
        print(f"seed {seed}: {len(RESULTS):,} checks so far, {failed:,} failed; {time.time() - started:.0f} s", flush=True)
    fresh_runs = len(api.timings)
    recompute = len(api_seeds) * (len(OBJECTIVES) - 1) * len(SCENARIOS) * len(READINGS)
    meta = {"seeds": seeds, "n_seeds": len(seeds), "api_seeds": api_seeds, "n_fresh_seeds": min(args.fresh_seeds, len(api_seeds)),
            "objectives": OBJECTIVES, "fresh_runs": fresh_runs, "recompute_views": recompute, "views": fresh_runs + recompute,
            "check_cases_ok": check_ok, "mean_run_seconds": round(sum(api.timings) / max(1, len(api.timings)), 3),
            "wall_seconds": round(time.time() - started), "finished": datetime.now().astimezone().isoformat(timespec="seconds")}
    summary = summarise()
    write_report(meta, summary)
    totals = (len(RESULTS), sum(r["pass"] for r in RESULTS))
    print(f"\n{totals[0]:,} checks, {totals[1]:,} passed; {len(summary['failures'])} distinct failure groups")
    for g in summary["failures"]:
        obj, ex = next(iter(g["examples"].items()))
        print(f"  [{g['class']}] {g['check']} | {g['scenario']} {g['reading']} {g['mode']} obj {','.join(g['objectives'])} | seeds {len(g['seeds'])} | "
              f"e.g. {obj}: platform {str(ex['platform'])[:140]} | oracle {str(ex['oracle'])[:100]}")
    print(f"wrote {OUT_JSON} and {OUT_MD}")


if __name__ == "__main__":
    main()
