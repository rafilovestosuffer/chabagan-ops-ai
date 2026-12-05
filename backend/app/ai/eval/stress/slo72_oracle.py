"""R8 72 h SLO evaluator vs an independent oracle (backend/app/ai/eval/stress/slo72_oracle.py)

The oracle is written from the statement (docs/PROBLEM.md section 5 R1 ladder, FAQ line ~1557, R8/R12 rows on page 42)
and the research note docs/research/fixtures-72h-counters.md, not from app/domain code:
  - exact arithmetic (fractions.Fraction): objective, factor and every count are exact; "fires at 14.4x" means >= 14.4
  - a tier fires only when the long AND the short window both reach the factor
  - counter resets use Prometheus increase() semantics: any decrease between two consecutive valid samples is a
    restart, and the post-reset sample value is the increase since the restart
  - a missing / unreadable / negative sample is UNKNOWN, never 0; a window ending on an unknown sample is unknown (no
    data); a window whose start sample is missing uses the samples that exist inside the window (Prometheus range)
  - 0 requests / 0 requests is "no traffic" (burn undefined; nothing fires)
  - the low-traffic guard is the team's documented rule (research note section 6): a tier may fire only when the long
    window holds >= ceil(1 / (factor * (1 - objective))) requests; the oracle applies it exactly
  - R12: "cause removed" and "symptom resolved" need data after the revert; no data means unknown, never resolved

Full Flow:
  STEP 1: Build synthetic 1-minute counter files (fictional service) for each hard case: boundaries of all four tiers
          at three objectives, the AND condition, resets, gaps, zero / low / diurnal traffic, lengths, garbage values
  STEP 2: For every case run the platform's pure functions (slo72.build_availability_sli, check_tier_at at every
          minute, slo72.evaluate) and the oracle; compare tier states minute by minute, burns and counts at "now",
          no-data minutes, Occurrences and the 30-day budget share
  STEP 3: R12 cases through recovery.verify_after_revert against the oracle's cause-removed / symptom-resolved
  STEP 4: Part II scenario I through the real API on a throw-away fixtures copy (rules adapter, throw-away DB)
  STEP 5: Write docs/evidence/stress/slo72_oracle.json and slo72_oracle_report.md

Run: cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.slo72_oracle [--no-api]
Never calls a live model and never touches backend/data/platform.db (run.py sets a throw-away CHA_DB_PATH on import).
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import shutil
import tempfile
import time
import tomllib
import traceback
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path

os.environ.setdefault("CHA_RETRIEVAL", "off")
# A throw-away DB before ANY app import (store.py reads CHA_DB_PATH once at import): never backend/data/platform.db.
os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="slo72_oracle_")) / "oracle.db")

from app.ai.eval import run as base
from app.domain import recovery, slo, slo72

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

BACKEND = Path(__file__).resolve().parents[4]
REPO = BACKEND.parent
OUT_JSON = REPO / "docs" / "evidence" / "stress" / "slo72_oracle.json"
OUT_MD = REPO / "docs" / "evidence" / "stress" / "slo72_oracle_report.md"
CONFIG = BACKEND / "config" / "platform.toml"

SVC = "orders-api"          # fictional: no fixture literal, the evaluator must work on any service name
DEP = "stock-service"
START = datetime.fromisoformat("2026-11-30T02:05:00+06:00")
N = 4320
TRAFFIC = 100_000            # requests per minute in the boundary cases (makes every threshold an integer)

# Statement section 5 (R1) and FAQ: "page at 14.4x ... 1-hour and 5-minute ..., 6x over 6-hour and 30-minute, 3x over
# 1-day and 2-hour, or 1x over 3-day and 6-hour windows".
STATEMENT_LADDER = [(1, 60, 5, Fraction("14.4")), (2, 360, 30, Fraction(6)), (3, 1440, 120, Fraction(3)),
                    (4, 4320, 360, Fraction(1))]
BURN_WINDOWS = [5, 30, 60, 120, 360, 1440, 4320]
REAL_PAIRS = {("firing", "quiet"), ("quiet", "firing"), ("firing", "suppressed"), ("suppressed", "firing"),
              ("suppressed", "quiet"), ("quiet", "suppressed"), ("no_data", "firing"), ("no_data", "quiet"),
              ("no_data", "suppressed"), ("firing", "no_data"), ("quiet", "no_data"), ("suppressed", "no_data")}

STATEMENT = {
    "ladder": "PROBLEM.md ~l.1557 FAQ: 'page at 14.4x sustained over a 1-hour and a 5-minute window together, 6x ... "
              "3x ... or 1x'; section 5 R1 table + 'Tier 1 fires at 14.4x'",
    "and": "PROBLEM.md section 5 R1: 'a burn is only acted on when a long window and a short window are burning together'",
    "reset": "PROBLEM.md l.1987 R8: 'Evaluate SLOs over 72 h of 1-minute counters: all four tiers, counter resets, a scrape gap'",
    "gap": "PROBLEM.md l.1987-1989 R8 'a scrape gap' / judges see 'No-data alert during the gap'",
    "objective": "PROBLEM.md section 5 R1: 'change the objective from 99.9% to 99% and see ... the burn rate and the tier decisions recompute'",
    "guard": "PROBLEM.md l.1987 R8 'a low-traffic guard' (rule itself: research note section 6) + FAQ 'a burn at any of the four "
             "tiers produces a visible, recorded decision rather than silence'",
    "occurrences": "PROBLEM.md l.1988 R8 'Occurrences vs Timeslices'",
    "r12": "PROBLEM.md l.2016 R12: 'Record cause removed and symptom resolved separately, using the R8 evaluator with a hold period'",
}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def iso(minute: int) -> str:
    """Return the ISO time of a minute index of the synthetic window."""
    return (START + timedelta(minutes=minute)).isoformat()


def make_doc(counters: list[dict], points: int = N) -> dict:
    """Return a Part II-shaped document holding only counters."""
    return {"window": {"start": iso(0), "end": iso(points), "step_seconds": 60, "points": points},
            "counters": counters, "change_events": [], "context": {}}


def good_labels(code: str = "200") -> dict:
    return {"reporter": "destination", "destination_service": SVC, "response_code": code, "response_flags": "-"}


def bad_labels(code: str = "500") -> dict:
    return {"reporter": "destination", "destination_service": SVC, "response_code": code, "response_flags": "-"}


def uo_labels() -> dict:
    return {"reporter": "source", "source_workload": SVC, "destination_service": DEP, "response_code": "503",
            "response_flags": "UO"}


def series(labels: dict, values: list, name: str = "istio_requests_total", kind: str = "counter") -> dict:
    return {"name": name, "labels": labels, "values": values, "type": kind}


def cumulate(incs: list, resets: dict | None = None) -> list:
    """Cumulative samples from per-minute increases; at a reset minute r the counter restarted, so the sample is
    resets[r] + incs[r] (resets[r] = 0 is a clean restart from 0; > 0 is a restart to a non-zero value)."""
    resets = resets or {}
    out: list = []
    value = 0
    for minute, inc in enumerate(incs):
        value = (resets[minute] + inc) if minute in resets else value + inc
        out.append(value)
    return out


def split_integer(total: int, parts: int) -> list[int]:
    """Spread an integer over parts as evenly as possible (exact sum)."""
    base_part, extra = divmod(total, parts)
    return [base_part + (1 if i < extra else 0) for i in range(parts)]


def config_ladder() -> list[slo.Tier]:
    """The platform's tiers, read from backend/config/platform.toml (not from the statement)."""
    cfg = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    return [slo.Tier(t["tier"], t["long_minutes"], t["short_minutes"], t["factor"], t["action"]) for t in cfg["ladder"]]


def locate(relative: str, pattern: str) -> str:
    """Return file:line of the first line matching pattern (files are being edited right now: no fixed numbers)."""
    path = BACKEND / relative
    try:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(pattern, line):
                return f"backend/{relative}:{number}"
    except OSError:
        pass
    return f"backend/{relative}:?"


def close(a: float | None, b: Fraction | None, rel: float = 1e-9) -> bool:
    """True when a platform float equals an exact oracle value within a relative tolerance."""
    if a is None or b is None:
        return a is None and b is None
    exact = float(b)
    return abs(a - exact) <= rel * max(1.0, abs(exact))


def fmt(value) -> str:
    if value is None:
        return "None"
    if isinstance(value, Fraction):
        return f"{float(value):.10g}"
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


# --------------------------------------------------------------------
# THE ORACLE (statement semantics, exact arithmetic)
# --------------------------------------------------------------------

def read_sample(value) -> Fraction | None:
    """A counter sample, or None when it is unknown: missing, not a number, a bool, NaN/inf, or negative."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value < 0:
        return None
    return value if isinstance(value, int) else Fraction(value)   # ints stay ints (exact and fast)


class OracleSeries:
    """One counter series: exact reset-safe cumulative increase at every valid sample, and the next valid index."""

    def __init__(self, values: list, horizon: int) -> None:
        samples = [read_sample(v) for v in values[:horizon]] + [None] * max(0, horizon - len(values))
        self.valid = [s is not None for s in samples]
        self.cum: list[Fraction | None] = [None] * horizon
        running = 0
        previous = None
        for i, s in enumerate(samples):
            if s is None:
                continue
            if previous is not None:
                running += (s - previous) if s >= previous else s   # Prometheus: a decrease is a restart
            previous = s
            self.cum[i] = running
        self.next_valid = [horizon] * (horizon + 1)
        for i in range(horizon - 1, -1, -1):
            self.next_valid[i] = i if self.valid[i] else self.next_valid[i + 1]

    def increase(self, t: int, window: int) -> Fraction | None:
        """Increase over [t - window, t] from the samples inside it; None when the end sample is unknown or fewer
        than two samples exist in the window."""
        if not self.valid[t]:
            return None
        first = self.next_valid[max(0, t - window)]
        if first >= t:
            return None
        return self.cum[t] - self.cum[first]


class OracleSli:
    """good / bad counter series of one availability SLI."""

    def __init__(self, good: list[dict], bad: list[dict], horizon: int) -> None:
        self.good = [OracleSeries(s["values"], horizon) for s in good]
        self.bad = [OracleSeries(s["values"], horizon) for s in bad]
        self.horizon = horizon
        # A window must start on a sample every series has, or good and bad would cover different minutes.
        both = self.good + self.bad
        self.all_valid = [all(s.valid[i] for s in both) for i in range(horizon)]
        self.next_all = [horizon] * (horizon + 1)
        for i in range(horizon - 1, -1, -1):
            self.next_all[i] = i if self.all_valid[i] else self.next_all[i + 1]

    def known(self, t: int) -> bool:
        return self.all_valid[t]

    def counts(self, t: int, window: int) -> tuple[Fraction, Fraction] | None:
        """(bad, total) over the window from the first sample inside it that every series has (Prometheus range:
        only samples inside the window count); None when the end sample is unknown or fewer than two samples."""
        if not self.all_valid[t]:
            return None
        first = self.next_all[max(0, t - window)]
        if first >= t:
            return None
        good = sum(s.cum[t] - s.cum[first] for s in self.good)
        bad = sum(s.cum[t] - s.cum[first] for s in self.bad)
        return bad, good + bad

    def burn(self, t: int, window: int, objective: Fraction) -> tuple[str, Fraction | None]:
        """("ok", burn) | ("no_data", None) | ("no_traffic", None)."""
        c = self.counts(t, window)
        if c is None:
            return "no_data", None
        bad, total = c
        if total == 0:
            return "no_traffic", None
        return "ok", (Fraction(bad) / total) / (1 - objective)

    def reaches(self, t: int, window: int, threshold: Fraction) -> str:
        """"yes" / "no" / "no_data" / "no_traffic": error ratio >= threshold, by exact cross-multiplication."""
        c = self.counts(t, window)
        if c is None:
            return "no_data"
        bad, total = c
        if total == 0:
            return "no_traffic"
        return "yes" if bad * threshold.denominator >= threshold.numerator * total else "no"


def oracle_min_requests(factor: Fraction, objective: Fraction) -> int:
    return math.ceil(1 / (factor * (1 - objective)))


def oracle_tier_state(sli: OracleSli, t: int, tier: tuple, objective: Fraction) -> str:
    """firing / suppressed / quiet / no_data at minute t (statement ladder + documented guard, exact)."""
    _, long_w, short_w, factor = tier
    threshold = factor * (1 - objective)
    long_r = sli.reaches(t, long_w, threshold)
    short_r = sli.reaches(t, short_w, threshold)
    if "no_data" in (long_r, short_r):
        return "no_data"
    if "no_traffic" in (long_r, short_r) or "no" in (long_r, short_r):
        return "quiet"
    _, total = sli.counts(t, long_w)
    return "firing" if total >= oracle_min_requests(factor, objective) else "suppressed"


# --------------------------------------------------------------------
# STEP 2: COMPARE ONE CASE
# --------------------------------------------------------------------

def sli_series(doc: dict, service: str) -> tuple[list[dict], list[dict]]:
    """Which series form the SLI. This is the team's reading of the edge SLI (research note 3.2), which the oracle
    takes as given: the subject here is the arithmetic, not the series selection."""
    good, bad = [], []
    for s in doc["counters"]:
        labels = s.get("labels") or {}
        if s.get("name") != "istio_requests_total":
            continue
        code = str(labels.get("response_code", ""))
        if labels.get("reporter") == "destination" and labels.get("destination_service") == service \
                and "pod" not in labels and "route" not in labels:
            (bad if code.startswith("5") else good).append(s)
        elif labels.get("reporter") == "source" and labels.get("source_workload") == service and code.startswith("5"):
            bad.append(s)
    return good, bad


def compare_case(case: dict, tiers: list[slo.Tier]) -> dict:
    """Run the platform and the oracle on one case; return every disagreement."""
    doc = case["doc"]
    obj_f = case.get("objective", 0.999)
    obj = Fraction(str(obj_f))
    service = case.get("service", SVC)
    declared = doc["window"]["points"]
    lengths = [len(s["values"]) for s in doc["counters"]]
    horizon = max([declared] + lengths)
    good, bad = sli_series(doc, service)
    oracle = OracleSli(good, bad, horizon)
    oracle_now = horizon - 1
    out: dict = {"id": case["id"], "group": case["group"], "description": case["description"],
                 "objective": obj_f, "statement": STATEMENT[case.get("cite", "ladder")], "mismatches": [],
                 "debatable": [], "crash": None}

    # Oracle self-check against the generator's intent (catches a wrong oracle, not a wrong platform)
    expect = case.get("expect_now")
    oracle_firing_now = [t[0] for t in STATEMENT_LADDER if oracle_tier_state(oracle, case.get("expect_at", oracle_now),
                                                                             t, obj) == "firing"]
    out["oracle_firing_at_check_minute"] = oracle_firing_now
    if expect is not None and sorted(expect) != oracle_firing_now:
        out["oracle_self_check"] = f"oracle fires {oracle_firing_now}, generator intended {sorted(expect)}"

    # Platform, pure functions
    try:
        sli = slo72.build_availability_sli(copy.deepcopy(doc), service)
        plat_len = len(sli.total)
    except Exception as exc:  # noqa: BLE001 - a crash on a hard input is the finding
        out["crash"] = f"build_availability_sli: {type(exc).__name__}: {exc}"
        out["traceback"] = traceback.format_exc()[-1500:]
        return out

    # Per-minute tier states
    pair_counts: dict[str, int] = {}
    examples: dict[str, dict] = {}
    limit = min(plat_len, horizon)
    focus = set(range(0, limit, 7)) | set(range(max(0, limit - 480), limit)) | set(range(min(limit, 30)))
    for first, last in case.get("focus", []):
        focus |= set(range(max(0, first), min(limit, last + 1)))
    span = sorted(focus)
    out["minutes_compared"] = len(span)
    for idx, tier in enumerate(tiers):
        st = STATEMENT_LADDER[idx]
        for t in span:
            try:
                p = slo72.check_tier_at(sli, t, tier, obj_f)
            except Exception as exc:  # noqa: BLE001
                out["crash"] = f"check_tier_at(t={t}, tier={tier.tier}): {type(exc).__name__}: {exc}"
                out["traceback"] = traceback.format_exc()[-1500:]
                return out
            o = oracle_tier_state(oracle, t, st, obj)
            if p == o:
                continue
            key = f"tier{tier.tier}:{o}->{p}"
            pair_counts[key] = pair_counts.get(key, 0) + 1
            if key not in examples:
                lk, lb = oracle.burn(t, st[1], obj)
                sk, sb = oracle.burn(t, st[2], obj)
                examples[key] = {
                    "minute": t, "tier": tier.tier, "oracle": o, "platform": p, "oracle_sli_known": oracle.known(t),
                    "oracle_long_burn": fmt(lb) if lk == "ok" else lk, "oracle_short_burn": fmt(sb) if sk == "ok" else sk,
                    "platform_long_burn": fmt(slo72.burn_at(sli, t, tier.long_minutes, obj_f)),
                    "platform_short_burn": fmt(slo72.burn_at(sli, t, tier.short_minutes, obj_f)),
                    "oracle_long_counts": [fmt(x) for x in (oracle.counts(t, st[1]) or (None, None))],
                    "platform_long_counts": [fmt(x) for x in slo72.window_counts(sli, t, tier.long_minutes)],
                }
    for key, n in sorted(pair_counts.items()):
        ex = examples[key]
        pair = (ex["oracle"], ex["platform"])
        row = {"kind": "tier_state", "what": key, "minutes": n, "example": ex}
        if "warming_up" in pair:
            out["warmup_minutes"] = out.get("warmup_minutes", 0) + n     # statement silent; summarised once
        elif pair[0] == "no_data" and ex["oracle_sli_known"]:
            out["debatable"].append({**row, "why": "the window holds one sample (first scrape after a gap): Prometheus "
                                                   "returns nothing, the platform reaches back across the gap"})
        elif pair not in REAL_PAIRS:
            out["debatable"].append({**row, "why": "unclassified state pair"})
        else:
            out["mismatches"].append(row)

    # Full evaluate() at "now"
    try:
        result = slo72.evaluate(copy.deepcopy(doc), service, obj_f, tiers, 300, 0.985, "occurrences", 0.01)
    except Exception as exc:  # noqa: BLE001
        out["crash"] = f"evaluate: {type(exc).__name__}: {exc}"
        out["traceback"] = traceback.format_exc()[-1500:]
        return out
    now = result["evaluated_minute"]
    out["platform_evaluated_minute"] = now
    out["oracle_now"] = oracle_now
    out["platform_firing_now"] = [t["tier"] for t in result["tiers"] if t["firing_now"]]
    out["platform_suppressed_now"] = [t["tier"] for t in result["tiers"] if t["suppressed_now"]]
    out["oracle_states_now"] = {st[0]: oracle_tier_state(oracle, oracle_now, st, obj) for st in STATEMENT_LADDER}

    # No-data minutes the oracle sees in the SLI (unknown samples up to oracle_now)
    unknown = [t for t in range(horizon) if not oracle.known(t)]
    alerted: set[int] = set()
    for alert in result["no_data_alerts"]:
        alerted.update(range(alert["start_minute"], alert["end_minute"] + 1))
    missing_alert = sorted(set(unknown) - alerted)
    extra_alert = sorted(alerted - set(unknown))
    if missing_alert:
        out["mismatches"].append({"kind": "no_data_alert_missing", "what": "SLI unknown but no no-data alert",
                                  "minutes": len(missing_alert), "example": {"first": missing_alert[0],
                                                                             "last": missing_alert[-1]}})
    if extra_alert:
        out["debatable"].append({"kind": "no_data_alert_extra", "what": "no-data alert where every SLI series has data",
                                 "minutes": len(extra_alert), "example": {"first": extra_alert[0], "last": extra_alert[-1]},
                                 "why": "a gap in a series outside the SLI; one alert per scrape is the research note's rule"})

    # Evaluation minute: the oracle's "now" is the last minute of the data window
    if now != oracle_now:
        states = out["oracle_states_now"]
        row = {"kind": "evaluated_minute", "what": f"platform evaluates at minute {now}, data window ends at {oracle_now}",
               "minutes": oracle_now - now, "example": {"platform_firing_now": out["platform_firing_now"],
                                                         "oracle_states_at_window_end": states,
                                                         "no_data_alert_covers_end": oracle_now in alerted}}
        if oracle_now in alerted:
            out["debatable"].append({**row, "why": "stale tiers shown as 'now' while a no-data alert is up"})
        else:
            out["mismatches"].append(row)

    # Burns and counts at the platform's own 'now' (same minute for both)
    if now < horizon:
        for rec in result["burns"]:
            kind, exact = oracle.burn(now, rec["minutes"], obj)
            if kind == "no_traffic":
                if rec["burn"] not in (None,):
                    out["debatable"].append({"kind": "burn_value", "what": f"{rec['window']} burn on 0/0 traffic",
                                             "minutes": 1, "example": {"platform": rec["burn"], "oracle": "undefined (0/0)"},
                                             "why": "0 requests shown as burn 0.0, not 'no traffic'"})
                continue
            if not close(rec["burn"], exact):
                c = oracle.counts(now, rec["minutes"])
                out["mismatches"].append({"kind": "burn_value", "what": f"{rec['window']} burn at minute {now}",
                                          "minutes": 1, "example": {
                                              "platform": fmt(rec["burn"]), "oracle": fmt(exact),
                                              "platform_bad_total": [fmt(rec["bad"]), fmt(rec["total"])],
                                              "oracle_bad_total": [fmt(x) for x in (c or (None, None))],
                                              "spans_gap": rec["spans_gap"]}})
        c = oracle.counts(now, now)
        if c is not None:
            bad_o, total_o = c
            sli_p = result["sli"]
            if not (close(sli_p["bad"], bad_o) and close(sli_p["total"], total_o)):
                out["mismatches"].append({"kind": "occurrences_counts", "what": "bad/total from sample 0 to now",
                                          "minutes": 1, "example": {"platform": [sli_p["bad"], sli_p["total"]],
                                                                    "oracle": [fmt(bad_o), fmt(total_o)]}})
            # 30-day budget share, research note 3.1: bad_0..now / ((1-obj) * (30d / data length) * total of the file)
            whole = oracle.counts(horizon - 1, horizon - 1) if oracle.known(horizon - 1) else None
            if whole is not None and whole[1] > 0:
                scale = Fraction(30 * 1440, declared)
                share = bad_o / ((1 - obj) * scale * whole[1])
                got = result["budget"]["consumed_fraction"]
                if not close(got, share, 1e-6):
                    out["mismatches"].append({"kind": "budget_share", "what": "30-day budget consumed", "minutes": 1,
                                              "example": {"platform": got, "oracle": fmt(share),
                                                          "assumption": result["budget"]["assumption"]}})
            if total_o == 0:
                occ = result["budgeting"]["occurrences"]
                out["debatable"].append({"kind": "occurrences_zero_traffic", "what": "Occurrences SLI with 0 requests",
                                         "minutes": 1, "example": {"platform_sli": occ["sli"], "platform_burn": occ["burn"],
                                                                   "oracle": "undefined (0/0)"},
                                         "why": "0 requests reported as 100% availability"})
    # Guard: a suppressed burn that is clearly not "one failure alone"
    for st in STATEMENT_LADDER:
        if out["oracle_states_now"][st[0]] == "suppressed":
            bad_l, total_l = oracle.counts(oracle_now, st[1])
            if bad_l >= 2:
                out["debatable"].append({"kind": "guard_suppresses_real_burn", "what": f"tier {st[0]} suppressed at the end",
                                         "minutes": 1, "example": {"long_window_bad": fmt(bad_l), "long_window_total": fmt(total_l),
                                                                   "min_requests": oracle_min_requests(st[3], obj)},
                                         "why": "the guard counts requests, not failures: many failures still held back "
                                                "(recorded as 'suppressed', so not silence)"})
    for extra in case.get("extra_checks", []):
        extra(result, out, oracle, obj)
    if case.get("debatable_case"):
        for m in out["mismatches"]:
            out["debatable"].append({**m, "why": case["debatable_case"]})
        out["mismatches"] = []
    return out


# --------------------------------------------------------------------
# STEP 1: CASES
# --------------------------------------------------------------------

def constant_case(cid: str, group: str, objective: float, bad_per_min: int, desc: str, expect: list[int] | None,
                  cite: str = "ladder") -> dict:
    """TRAFFIC requests/min from minute 0, bad_per_min of them fail (destination 500)."""
    bad = [bad_per_min] * N
    good = [TRAFFIC - b for b in bad]
    doc = make_doc([series(good_labels(), cumulate(good)), series(bad_labels(), cumulate(bad))])
    return {"id": cid, "group": group, "objective": objective, "doc": doc, "description": desc,
            "expect_now": expect, "cite": cite}


def boundary_cases() -> list[dict]:
    """Each tier exactly at and one error below its factor, at 99%, 99.9% and 99.99% (constant ratio, 72 h)."""
    cases = []
    for objective in (0.99, 0.999, 0.9999):
        allowed = Fraction(str(objective))
        for tier, _, _, factor in STATEMENT_LADDER:
            at = factor * (1 - allowed) * TRAFFIC
            assert at.denominator == 1
            at = int(at)
            fire = [t for t, _, _, f in STATEMENT_LADDER if f <= factor]
            cases.append(constant_case(f"A-obj{objective}-t{tier}-at", "A boundary", objective, at,
                                       f"constant {at}/{TRAFFIC} errors per minute = exactly {float(factor):g}x at {objective}",
                                       fire, "ladder"))
            below = [t for t, _, _, f in STATEMENT_LADDER if f < factor]
            cases.append(constant_case(f"A-obj{objective}-t{tier}-below", "A boundary", objective, at - 1,
                                       f"constant {at - 1}/{TRAFFIC} errors per minute = just below {float(factor):g}x",
                                       below, "ladder"))
    return cases


def and_case(tier_idx: int, variant: str) -> dict:
    """Errors only inside the tier's long window ending at the last minute; shape the short and long ratios.
    variant: short_at (short exactly at factor, long 2x), short_below, long_at (long exactly at, short 2x), long_below."""
    tier, long_w, short_w, factor = STATEMENT_LADDER[tier_idx]
    objective = Fraction("0.999")
    end = N - 1
    long_eff = min(long_w, end)          # 72 h of data: the 3d window at the last minute holds 4319 intervals
    per_min_at = factor * (1 - objective) * TRAFFIC
    assert per_min_at.denominator == 1
    per_min_at = int(per_min_at)
    bad = [0] * N
    short_minutes = list(range(end - short_w + 1, end + 1))
    rest_minutes = list(range(end - long_eff + 1, end - short_w + 1))
    if variant in ("short_at", "short_below"):
        for m in short_minutes:
            bad[m] = per_min_at
        for m in rest_minutes:
            bad[m] = 2 * per_min_at
        if variant == "short_below":
            bad[short_minutes[0]] -= 1
        expect = [tier] if variant == "short_at" else []
    else:
        for m in short_minutes:
            bad[m] = 2 * per_min_at
        rest_total = per_min_at * long_eff - 2 * per_min_at * short_w
        if variant == "long_below":
            rest_total -= 1
        for m, v in zip(rest_minutes, split_integer(rest_total, len(rest_minutes))):
            bad[m] = v
        expect = [tier] if variant == "long_at" else []
    good = [TRAFFIC - b for b in bad]
    doc = make_doc([series(good_labels(), cumulate(good)), series(bad_labels(), cumulate(bad))])
    return {"id": f"B-t{tier}-{variant}", "group": "B AND condition", "objective": 0.999, "doc": doc, "cite": "and",
            "description": f"tier {tier}: {variant.replace('_', ' ')} (errors only inside the last {long_eff} min)",
            "expect_now": None, "expect_tier_at_end": (tier, bool(expect))}


def incident_counters(onset: int = N - 60, ratio_bad: int = 2_000, traffic: int = TRAFFIC) -> tuple[list, list]:
    """Per-minute good/bad increases: a 20x incident (2% errors at 99.9%) over the last hour."""
    bad = [0] * N
    for m in range(onset, N):
        bad[m] = ratio_bad
    good = [traffic - b for b in bad]
    return good, bad


def reset_cases() -> list[dict]:
    """Single, multiple and awkward counter resets (Prometheus increase semantics)."""
    cases = []
    good, bad = incident_counters()

    def mk(cid, desc, good_vals, bad_vals, extra_series=(), expect=None, uo_vals=None):
        counters = [series(good_labels(), good_vals), series(bad_labels(), bad_vals), *extra_series]
        if uo_vals is not None:
            counters.append(series(uo_labels(), uo_vals))
        return {"id": cid, "group": "C resets", "objective": 0.999, "doc": make_doc(counters), "description": desc,
                "expect_now": expect, "cite": "reset"}

    cases.append(mk("C-good-reset-in-5m", "good counter restarts from 0 two minutes before the end (inside every burn window)",
                    cumulate(good, {N - 2: 0}), cumulate(bad), expect=[1]))
    cases.append(mk("C-bad-reset-in-burn", "error counter restarts 30 min before the end, inside the 1h burn window",
                    cumulate(good), cumulate(bad, {N - 30: 0})))
    cases.append(mk("C-reset-nonzero", "good counter restarts to a non-zero value (5,000 + the minute's increase)",
                    cumulate(good, {N - 10: 5_000}), cumulate(bad)))
    cases.append(mk("C-multi-reset", "good counter restarts every 500 minutes, error counter twice inside the incident",
                    cumulate(good, {m: 0 for m in range(500, N, 500)}), cumulate(bad, {N - 40: 0, N - 7: 0})))
    cases.append(mk("C-total-resets-error-not", "the good (bulk of total) counter restarts at 4300 while the error counter "
                    "does not: error cumulative > good cumulative afterwards", cumulate(good, {4300: 0}), cumulate(bad)))
    cases.append(mk("C-reset-at-window-start", "error counter restarts exactly at the 1h and 5m window start samples",
                    cumulate(good), cumulate(bad, {N - 1 - 60: 0, N - 1 - 5: 0})))
    vals = cumulate(good, {N - 20: 0})
    vals[N - 22] = None
    vals[N - 21] = None
    cases.append(mk("C-reset-inside-gap", "good counter restarts while the scrape is missing (2 nulls, restart in between)",
                    vals, cumulate(bad)))
    vals = cumulate(good, {N - 15: 0})
    vals[N - 15] = 0       # restart exactly to 0: that minute's requests are lost (Prometheus counts 0)
    cases.append(mk("C-reset-to-zero", "good counter restarts to exactly 0, then grows", vals, cumulate(bad)))
    # Latency: +Inf restarts, le=300 does not; afterwards le=300 cumulative > +Inf cumulative
    inf = [1000] * N
    under = [990] * N
    for m in range(N - 30, N):
        under[m] = 500
    lat = [series({"reporter": "destination", "destination_service": SVC, "route": "/v1/x", "le": "300"},
                  cumulate(under), "istio_request_duration_milliseconds_bucket"),
           series({"reporter": "destination", "destination_service": SVC, "route": "/v1/x", "le": "+Inf"},
                  cumulate(inf, {N - 100: 0}), "istio_request_duration_milliseconds_bucket")]
    case = mk("C-latency-inf-resets", "latency histogram: the +Inf bucket restarts, le=300 does not (le=300 > +Inf after)",
              cumulate(good), cumulate(bad), extra_series=lat)

    def check_latency(result, out, _oracle, _obj):
        lat_o = OracleSeries(lat[0]["values"], N)
        inf_o = OracleSeries(lat[1]["values"], N)
        good_l = lat_o.increase(N - 1, N - 1)
        total_l = inf_o.increase(N - 1, N - 1)
        want = min(Fraction(1), good_l / total_l)
        got = result["latency"].get("fraction_under_threshold")
        if not close(got, want):
            out["mismatches"].append({"kind": "latency_fraction", "what": "72 h fraction under 300 ms", "minutes": 1,
                                      "example": {"platform": got, "oracle": fmt(want)}})
        for rec in result["latency"].get("burns", []):
            if rec["minutes"] < 5:
                continue
            g = lat_o.increase(N - 1, rec["minutes"])
            tt = inf_o.increase(N - 1, rec["minutes"])
            exact = (max(Fraction(0), tt - g) / tt) / (1 - Fraction("0.985"))
            if not close(rec["burn"], exact):
                out["mismatches"].append({"kind": "latency_burn", "what": f"latency {rec['window']} burn", "minutes": 1,
                                          "example": {"platform": rec["burn"], "oracle": fmt(exact)}})
    case["extra_checks"] = [check_latency]
    cases.append(case)
    return cases


def null_out(values: list, minutes) -> list:
    values = list(values)
    for m in minutes:
        if 0 <= m < len(values):
            values[m] = None
    return values


def gap_cases() -> list[dict]:
    """Missed scrapes at the edges, over the onset, long gaps, gaps in one series only."""
    good, bad = incident_counters()
    g, b = cumulate(good), cumulate(bad)

    def mk(cid, desc, gv, bv, extra=(), cite="gap", expect=None, expect_at=None):
        c = {"id": cid, "group": "D gaps", "objective": 0.999, "cite": cite, "description": desc,
             "doc": make_doc([series(good_labels(), gv), series(bad_labels(), bv), *extra]), "expect_now": expect}
        if expect_at is not None:
            c["expect_at"] = expect_at
        return c

    end = N - 1
    out = [
        mk("D-trailing-gap", "incident firing, then the last 3 scrapes of every series are missing",
           null_out(g, range(end - 2, N)), null_out(b, range(end - 2, N))),
        mk("D-last-sample-null", "only the very last sample of the error series is missing", g, null_out(b, [end])),
        mk("D-leading-gap", "the first 10 scrapes of every series are missing", null_out(g, range(10)), null_out(b, range(10))),
        mk("D-gap-over-onset", "scrape gap 4258-4263 covers the incident onset (4260)",
           null_out(g, range(4258, 4264)), null_out(b, range(4258, 4264))),
        mk("D-gap-bad-only", "only the error series misses minutes 4300-4304 (good present)", g, null_out(b, range(4300, 4305))),
        mk("D-gap-unrelated", "a series of another service misses 2 scrapes; the SLI's own series are complete", g, b,
           extra=[series({"reporter": "destination", "destination_service": "other-svc", "response_code": "200"},
                         null_out(cumulate([10] * N), [1000, 1001]))]),
        mk("D-half-scrapes", "every other scrape missing over the last 6 hours", null_out(g, range(end - 360, N, 2)),
           null_out(b, range(end - 360, N, 2))),
    ]
    # Long gap whose end falls inside the windows: errors only after the gap
    bad2 = [0] * N
    for m in range(4000, N):
        bad2[m] = 2_000
    good2 = [TRAFFIC - x for x in bad2]
    gl, bl = null_out(cumulate(good2), range(3000, 4000)), null_out(cumulate(bad2), range(3000, 4000))
    out.append(mk("D-long-gap-window-start", "1000-minute scrape gap 3000-3999; 20x errors from 4000 on; at 4004 the "
                  "1h/6h/1d windows start inside the gap", gl, bl, expect=[1, 2], expect_at=4004))
    out[-1]["focus"] = [(2990, 4010)]
    return out


def diurnal(minute: int) -> int:
    """Requests per minute with a daily cycle between ~600 and ~6000 (a multiple of 1000 for exact ratios)."""
    return 1000 * (1 + round(2.5 * (1 + math.sin(2 * math.pi * (minute - 800) / 1440))))


def traffic_cases() -> list[dict]:
    """0/0, very low traffic, diurnal traffic, objective changes on the same data."""
    out = []
    flat = [0] * N
    out.append({"id": "E-flat-zero", "group": "E traffic", "objective": 0.999, "cite": "ladder",
                "description": "no traffic at all for 72 h (every counter flat at 0)", "expect_now": [],
                "doc": make_doc([series(good_labels(), cumulate(flat)), series(bad_labels(), cumulate(flat))])})
    one = [0] * N
    one[N - 3] = 1
    out.append({"id": "E-one-failed-request", "group": "E traffic", "objective": 0.999, "cite": "guard",
                "description": "no traffic except one failed request 3 minutes before the end", "expect_now": [],
                "doc": make_doc([series(good_labels(), cumulate(flat)), series(bad_labels(), cumulate(one))])})
    for objective in (0.999, 0.9999):
        bad = [0] * N
        for m in range(N - 120, N):
            bad[m] = 1
        good = [1 - x for x in bad]
        out.append({"id": f"E-low-traffic-outage-{objective}", "group": "E traffic", "objective": objective, "cite": "guard",
                    "description": f"1 request/min, every request fails for the last 2 h (120 of 120), objective {objective}",
                    "expect_now": None,
                    "doc": make_doc([series(good_labels(), cumulate(good)), series(bad_labels(), cumulate(bad))])})
    traffic = [diurnal(m) for m in range(N)]
    bad = [6 * t // 1000 for t in traffic]                                 # exactly 6x at 99.9% every minute
    out.append({"id": "E-diurnal-tier2-exact", "group": "E traffic", "objective": 0.999, "cite": "ladder",
                "description": "diurnal traffic 1,000-6,000/min, errors exactly 0.6% every minute (= 6x at 99.9%)",
                "expect_now": [2, 3, 4],
                "doc": make_doc([series(good_labels(), cumulate([t - x for t, x in zip(traffic, bad)])),
                                 series(bad_labels(), cumulate(bad))])})
    bad = [3 * t // 10_000 for t in traffic]
    out.append({"id": "E-diurnal-baseline", "group": "E traffic", "objective": 0.999, "cite": "ladder",
                "description": "diurnal traffic, 0.03% errors (0.3x): nothing may fire", "expect_now": [],
                "doc": make_doc([series(good_labels(), cumulate([t - x for t, x in zip(traffic, bad)])),
                                 series(bad_labels(), cumulate(bad))])})
    good, badv = incident_counters(onset=N - 400, ratio_bad=800)                # 0.8% for 400 min
    for objective in (0.99, 0.999, 0.9999):
        out.append({"id": f"F-same-data-{objective}", "group": "F objective", "objective": objective, "cite": "objective",
                    "description": f"0.8% errors for the last 400 minutes, objective {objective} (same data each time)",
                    "expect_now": None,
                    "doc": make_doc([series(good_labels(), cumulate(good)), series(bad_labels(), cumulate(badv))])})
    # Incident visible only in the source-reported dependency calls (503 UO), like scenario I
    uo = [0] * N
    for m in range(N - 30, N):
        uo[m] = 3_000
    good = [TRAFFIC - 3_000 if m >= N - 30 else TRAFFIC for m in range(N)]
    base500 = [3] * N
    out.append({"id": "E-uo-only-incident", "group": "E traffic", "objective": 0.999, "cite": "ladder",
                "description": "failures only as reporter=source 503 UO (3% for 30 min) plus a 0.003% 500 baseline",
                "expect_now": [1],
                "doc": make_doc([series(good_labels(), cumulate(good)), series(bad_labels(), cumulate(base500)),
                                 series(uo_labels(), cumulate(uo))])})
    return out


def length_cases() -> list[dict]:
    """Series shorter or longer than the declared 4320 points, mismatched lengths, an empty series, a tiny file."""
    good, bad = incident_counters()
    g, b = cumulate(good), cumulate(bad)
    out = []

    def mk(cid, desc, gv, bv, points=N):
        return {"id": cid, "group": "G length", "objective": 0.999, "cite": "gap", "description": desc,
                "doc": make_doc([series(good_labels(), gv), series(bad_labels(), bv)], points), "expect_now": None}

    out.append(mk("G-all-short-3000", "every series stops at 3000 samples, window says 4320", g[:3000], b[:3000]))
    out.append(mk("G-all-long-5000", "every series has 5000 samples, window says 4320",
                  cumulate(good + [TRAFFIC] * 680), cumulate(bad + [0] * 680)))
    out.append(mk("G-bad-short-by-20", "the error series lacks its last 20 samples (incident minutes)", g, b[:N - 20]))
    out.append(mk("G-good-short-by-20", "the good series lacks its last 20 samples", g[:N - 20], b))
    out.append(mk("G-empty-series", "the error series has an empty values list", g, []))
    tiny_good, tiny_bad = [100] * 30, [50] * 30
    out.append(mk("G-tiny-30-points", "a 30-minute file (points=30), 50% errors", cumulate(tiny_good), cumulate(tiny_bad), 30))
    return out


def garbage_cases() -> list[dict]:
    """Unreadable or impossible sample values during the incident."""
    good, bad = incident_counters()
    g, b = cumulate(good), cumulate(bad)
    end = N - 1
    out = []

    def mk(cid, desc, gv, bv):
        return {"id": cid, "group": "H garbage", "objective": 0.999, "cite": "gap", "description": desc,
                "doc": make_doc([series(good_labels(), gv), series(bad_labels(), bv)]), "expect_now": None}

    def put(values, minutes, value):
        values = list(values)
        for m in minutes:
            values[m] = value
        return values

    out.append(mk("H-nan-in-bad", "error series NaN at minutes 4300-4304", g, put(b, range(4300, 4305), float("nan"))))
    out.append(mk("H-string-in-bad", "error series holds strings ('123') at 4300-4304", g,
                  [str(v) if 4300 <= i <= 4304 else v for i, v in enumerate(b)]))
    out.append(mk("H-inf-in-good", "good series +inf at minute 4310", put(g, [4310], float("inf")), b))
    out.append(mk("H-bool-in-good", "good series True at minute 4310", put(g, [4310], True), b))
    out.append(mk("H-negative-in-good", "good series -5 at minute 4310 (impossible for a counter)", put(g, [4310], -5), b))
    out.append(mk("H-nan-last", "NaN as the very last error sample", g, put(b, [end], float("nan"))))
    floats_g = [x * 0.5 for x in g]
    floats_b = [x * 0.5 for x in b]
    out.append(mk("H-float-counters", "float counters (every sample x0.5: 49000.0, 1000.0 per minute)", floats_g, floats_b))
    big = 2 ** 60
    out.append(mk("H-huge-ints", "counters start at 2^60 (int increments stay exact in JSON)",
                  [big + v for v in g], [big + v for v in b]))
    # Tier-2 exact boundary with float counters: 0.6 bad and 99.4 good per minute (not exact in binary)
    fb = cumulate([0.6] * N)
    fg = cumulate([99.4] * N)
    out.append(mk("H-float-tier2-boundary", "float increments 99.4 good / 0.6 bad per minute (decimal 6x at 99.9%)", fg, fb))
    out[-1]["debatable_case"] = ("binary floats make the exact ratio a hair below 6x; the platform's 1e-9 tolerance "
                                 "(slo.reaches) returns the decimal answer the data intends")
    return out


# --------------------------------------------------------------------
# STEP 3: R12 RECOVERY CASES
# --------------------------------------------------------------------

ONSET, REVERT, HOLD = 4200, 4260, 10


def recovery_doc(variant: str) -> dict:
    """Cause signal = dependency 503 UO rising from ONSET; revert at REVERT (synced the next minute)."""
    end = N - 1
    uo = [0] * N
    for m in range(ONSET, REVERT):
        uo[m] = 2_000
    if variant == "persists":
        for m in range(REVERT, N):
            uo[m] = 5_000
    good = [TRAFFIC - x for x in uo]
    base500 = [3] * N
    if variant == "zero_traffic_after":
        for m in range(REVERT, N):
            good[m] = 0
            base500[m] = 0
    if variant == "hold_exactly_1x":
        # hold window = points end-9..end: error ratio exactly 0.1% (burn exactly 1.0 at 99.9%)
        for m in range(end - HOLD + 1, N):
            base500[m] = 100
            good[m] = TRAFFIC - 100
    gv, bv, uv = cumulate(good), cumulate(base500), cumulate(uo)
    if variant == "uo_reset_nonzero":
        uv = cumulate(uo, {REVERT + 5: 0})
        uv[REVERT + 5] = 5          # restarted and already counted 5 failures
        for m in range(REVERT + 6, N):
            uv[m] = 5
    if variant == "uo_reset_zero":
        uv = cumulate(uo, {REVERT + 5: 0})
    if variant == "all_null_after":
        gv, bv, uv = (null_out(v, range(REVERT + 2, N)) for v in (gv, bv, uv))
    if variant == "cause_null_after":
        uv = null_out(uv, range(REVERT + 1, N))
    if variant == "hold_null":
        gv, bv, uv = (null_out(v, range(end - HOLD + 1, N)) for v in (gv, bv, uv))
    return make_doc([series(good_labels(), gv), series(bad_labels(), bv), series(uo_labels(), uv)])


def recovery_bundle() -> tuple[dict, dict]:
    window = {"start": iso(0), "end": iso(N), "step_seconds": 60}
    revert = {"id": "REV-2", "source": "git", "object": "destinationrule/stock", "field": "pool.max",
              "at": iso(REVERT), "synced_at": iso(REVERT + 1), "current": "100", "change_event": "abc1234",
              "author": "a@example.test", "merged_by": "b@example.test"}
    finding = {"object": "destinationrule/stock", "at": iso(ONSET), "change_event": "bad0001",
               "fields": [{"field": "pool.max", "previous_value": "100"}]}
    return {"window": window, "config_revisions": [revert]}, finding


def oracle_recovery(doc: dict) -> dict:
    """Cause removed / symptom resolved from the statement: both need data after the revert; unknown otherwise."""
    end = N - 1
    uo = OracleSeries(next(s for s in doc["counters"] if s["labels"].get("response_flags") == "UO")["values"], N)
    before = uo.increase(ONSET - 1, HOLD)          # points ONSET-HOLD..ONSET-1
    during = uo.increase(REVERT - 1, REVERT - ONSET)
    after = uo.increase(end, end - REVERT + 1) if uo.valid[REVERT - 1] else None
    if before == 0 and during and during > 0:
        removed = None if after is None else (after == 0)
    else:
        removed = None
    good, bad = sli_series(doc, SVC)
    sli = OracleSli(good, bad, N)
    first = max(REVERT + 1 + 1, end - HOLD + 1)
    kind, burn = sli.burn(end, end - first + 1, Fraction("0.999"))
    resolved = None if kind != "ok" else burn < 1
    if removed and resolved:
        verdict = "recovered"
    elif removed is None or resolved is None:
        verdict = "unknown"
    elif removed:
        verdict = "cause_removed_symptom_persists"
    else:
        verdict = "cause_present"
    return {"cause_removed": removed, "symptom_resolved": resolved, "verdict": verdict,
            "hold_burn": fmt(burn) if burn is not None else kind}


def run_recovery_cases() -> list[dict]:
    """R12 verify-after-revert on synthetic data, against the oracle."""
    rows = []
    variants = {
        "clean": "errors stop at the revert, traffic normal",
        "persists": "dependency 503s continue (2.5x more) after the revert",
        "all_null_after": "every series stops being scraped 2 minutes after the revert (to the end)",
        "cause_null_after": "only the cause series (503 UO) stops being scraped right after the revert",
        "zero_traffic_after": "all traffic stops after the revert (counters flat, no requests at all)",
        "hold_exactly_1x": "hold window error ratio exactly 0.1% = burn exactly 1.0 at 99.9%",
        "hold_null": "every series is missing for the whole 10-minute hold window",
        "uo_reset_nonzero": "the UO counter restarts after the revert and already counts 5 new failures",
        "uo_reset_zero": "the UO counter restarts to 0 after the revert and stays flat",
    }
    bundle, finding = recovery_bundle()
    for variant, desc in variants.items():
        doc = recovery_doc(variant)
        want = oracle_recovery(doc)
        row = {"id": f"R-{variant}", "group": "R recovery (R12)", "description": desc, "statement": STATEMENT["r12"],
               "oracle": want, "mismatches": [], "debatable": [], "crash": None}
        try:
            got = recovery.verify_after_revert(copy.deepcopy(doc), copy.deepcopy(bundle), copy.deepcopy(finding), SVC,
                                               0.999, HOLD)
        except Exception as exc:  # noqa: BLE001
            row["crash"] = f"verify_after_revert: {type(exc).__name__}: {exc}"
            row["traceback"] = traceback.format_exc()[-1500:]
            rows.append(row)
            continue
        row["platform"] = {"verdict": got.get("verdict"), "cause_removed": got.get("cause_removed"),
                           "symptom_resolved": got.get("symptom_resolved"),
                           "hold_burn": (got.get("hold_window") or {}).get("burn"),
                           "next_step": (got.get("next_step") or {}).get("action"),
                           "symptom_reason": got.get("symptom_reason")}
        for key in ("cause_removed", "symptom_resolved", "verdict"):
            if want[key] != got.get(key):
                entry = {"kind": f"r12_{key}", "what": key, "minutes": 1,
                         "example": {"platform": got.get(key), "oracle": want[key]}}
                if want[key] is None and key != "verdict":
                    entry["what"] = f"{key}: platform decided on missing / no data (oracle: unknown)"
                row["mismatches"].append(entry)
        rows.append(row)
    return rows


# --------------------------------------------------------------------
# STEP 4: PART II SCENARIO I THROUGH THE API
# --------------------------------------------------------------------

def run_api_cases(tiers: list[slo.Tier]) -> list[dict]:
    """Scenario I on a throw-away fixtures copy, mutated, through POST /api/scenarios/I/run (rules adapter)."""
    from fastapi.testclient import TestClient

    from app.adapters import store
    from app.ai.eval import robustness
    from app.main import app

    root = Path(tempfile.mkdtemp())
    folder = root / "fixtures"
    shutil.copytree(robustness.SHIPPED, folder)
    path = folder / "advanced" / "scenario-I.json"
    original = path.read_text(encoding="utf-8")
    client = TestClient(app, raise_server_exceptions=False)
    uo_sel = {"reporter": "source", "response_flags": "UO"}

    def find(doc, **labels):
        for s in doc["counters"]:
            if all(s["labels"].get(k) == v for k, v in labels.items()):
                return s
        raise KeyError(labels)

    def nan_uo(doc):
        s = find(doc, **uo_sel)
        for m in range(4300, 4303):
            s["values"][m] = float("nan")

    def short_uo(doc):
        s = find(doc, **uo_sel)
        s["values"] = s["values"][:N - 15]

    def empty_uo(doc):
        find(doc, **uo_sel)["values"] = []

    def trailing_gap(doc):
        for s in doc["counters"]:
            for m in range(N - 5, N):
                s["values"][m] = None

    mutations = [
        ("API-I-unchanged", "shipped scenario I", lambda d: None, 0.999),
        ("API-I-objective-99.99", "shipped scenario I, objective set to 0.9999 through /api/config", lambda d: None, 0.9999),
        ("API-I-objective-99", "shipped scenario I, objective set to 0.99 through /api/config", lambda d: None, 0.99),
        ("API-I-nan-uo", "503 UO series NaN at 4300-4302 (incident minutes)", nan_uo, 0.999),
        ("API-I-short-uo", "503 UO series lacks its last 15 samples", short_uo, 0.999),
        ("API-I-trailing-gap", "last 5 scrapes of every series missing", trailing_gap, 0.999),
        ("API-I-empty-uo", "503 UO series has an empty values list", empty_uo, 0.999),
    ]
    rows = []
    try:
        for cid, desc, mutate, objective in mutations:
            doc = json.loads(original)
            mutate(doc)
            path.write_text(json.dumps(doc), encoding="utf-8")
            robustness.point_adapters_at(folder)
            store.reset()
            client.post("/api/config", json={**base.SRE, "key": "reasoning_adapter", "value": "rules"})
            client.post("/api/config", json={**base.SRE, "key": "objective", "value": objective})
            row = {"id": cid, "group": "API scenario I", "description": desc, "objective": objective,
                   "statement": STATEMENT["gap"] if "gap" in cid or "nan" in cid or "short" in cid else STATEMENT["objective"],
                   "mismatches": [], "debatable": [], "crash": None}
            t0 = time.perf_counter()
            resp = client.post("/api/scenarios/I/run", json={"reading": "corrected"})
            row["ms"] = round((time.perf_counter() - t0) * 1000)
            try:
                inc = resp.json()
            except ValueError:
                inc = {}
            adv = ((inc.get("observe") or {}).get("advanced")) if isinstance(inc, dict) else None
            if resp.status_code == 422:
                row["debatable"].append({"kind": "refused_input", "what": "whole scenario refused (422, manual review)",
                                         "minutes": 0, "example": {"body": str(inc)[:300]},
                                         "why": "statement l.863: input that cannot be interpreted is preserved and routed "
                                                "to manual review; refusing all 20 series for one empty one is strict"})
                rows.append(row)
                continue
            if resp.status_code >= 500 or not adv:
                row["crash"] = f"HTTP {resp.status_code}: {str(inc)[:300]}"
                rows.append(row)
                continue
            obj = Fraction(str(objective))
            good, bad = sli_series(doc, "payments-api")
            lengths = [len(s["values"]) for s in doc["counters"]]
            horizon = max([doc["window"]["points"]] + lengths)
            oracle = OracleSli(good, bad, horizon)
            firsts = {}
            for st in STATEMENT_LADDER:
                firsts[st[0]] = next((t for t in range(horizon) if oracle_tier_state(oracle, t, st, obj) == "firing"), None)
            now = horizon - 1
            row["oracle"] = {"first_fired": firsts,
                             "states_at_window_end": {st[0]: oracle_tier_state(oracle, now, st, obj) for st in STATEMENT_LADDER},
                             "unknown_minutes": [t for t in range(horizon) if not oracle.known(t)][:20]}
            row["platform"] = {"evaluated_minute": adv["evaluated_minute"],
                               "first_fired": {t["tier"]: t["first_fired_minute"] for t in adv["tiers"]},
                               "firing_now": [t["tier"] for t in adv["tiers"] if t["firing_now"]],
                               "no_data_alerts": [(a["start_minute"], a["end_minute"]) for a in adv["no_data_alerts"]],
                               "status": inc.get("status")}
            for tier_no, first in firsts.items():
                got = row["platform"]["first_fired"].get(tier_no)
                if got != first:
                    entry = {"kind": "first_fired", "what": f"tier {tier_no} first firing minute",
                             "minutes": 1, "example": {"platform": got, "oracle": first}}
                    short_w = STATEMENT_LADDER[tier_no - 1][2]
                    if first is not None and got == max(first, short_w):
                        row["debatable"].append({**entry, "why": "platform warm-up: no tier before its short window is full"})
                    else:
                        row["mismatches"].append(entry)
            alerted = set()
            for a, z in row["platform"]["no_data_alerts"]:
                alerted.update(range(a, z + 1))
            missing = [t for t in range(horizon) if not oracle.known(t) and t not in alerted]
            if missing:
                row["mismatches"].append({"kind": "no_data_alert_missing", "what": "SLI unknown but no no-data alert",
                                          "minutes": len(missing), "example": {"first": missing[0], "last": missing[-1]}})
            if adv["evaluated_minute"] != now:
                entry = {"kind": "evaluated_minute", "what": f"platform evaluates at {adv['evaluated_minute']}, data ends {now}",
                         "minutes": now - adv["evaluated_minute"], "example": {"no_data_alert_covers_end": now in alerted}}
                (row["debatable"] if now in alerted else row["mismatches"]).append(entry)
            rows.append(row)
    finally:
        path.write_text(original, encoding="utf-8")
        client.post("/api/config", json={**base.SRE, "key": "objective", "value": 0.999})
        shutil.rmtree(root, ignore_errors=True)
    return rows


# --------------------------------------------------------------------
# STEP 5: REPORT
# --------------------------------------------------------------------

ZIP_LINE = locate("app/domain/counters.py", r"zip\(\*series_totals\)")
CAUSE_LINE = locate("app/domain/recovery.py", r"def judge_cause_removed")

SUSPECTS = {
    "boundary": (locate("app/domain/slo72.py", r"slo\.reaches\(long_burn, tier\.factor\)"),
                 "exact-factor boundary: all 24 A cases pass on the working copy because check_tier_at now uses "
                 "slo.reaches(); HEAD (c00fc12) still has the bare `<`, which reads exactly 14.4x as 14.3999... (quiet) "
                 "at 99.9% and 99%: the fix must be committed"),
    "no_data_alert_missing": (locate("app/domain/slo72.py", r"def find_gap_minutes"),
                              "find_gap_minutes only treats `value is None` as a gap; counters.running_total also turns "
                              "NaN/inf/str/bool into gaps, and a series shorter than the others is cut by zip in "
                              f"add_totals ({ZIP_LINE}) "
                              "with no gap at all"),
    "evaluated_minute": (locate("app/domain/counters.py", r"zip\(\*series_totals\)"),
                         "add_totals zips running totals, so the SLI silently ends at the shortest series; "
                         "last_valid_minute then reports that minute as 'now'"),
    "burn_value": (locate("app/domain/counters.py", r"start = max\(0, minute - window_minutes\)"),
                   "increase() reads totals[start] even when the start sample is a missed scrape (forward-filled), so the "
                   "window silently reaches back to the last sample before the gap"),
    "r12": (locate("app/domain/recovery.py", r'resolved = hold\["burn"\] < 1\.0'),
            "symptom_resolved = burn < 1.0 on a window whose total may be 0 (no samples, or no traffic): ratio 0 -> "
            "burn 0 -> resolved; and cause_removed treats a missing post-revert sample as 'flat' "
            f"({CAUSE_LINE})"),
    "crash": ("see traceback", ""),
}


def classify(row: dict) -> list[str]:
    """Return the finding classes of a row's real mismatches."""
    classes = []
    for m in row["mismatches"]:
        kind = m["kind"]
        if kind == "tier_state":
            ex = m["example"]
            if ex["oracle"] == "no_data" or ex["platform"] == "no_data":
                classes.append("tier on missing data")
            else:
                classes.append("wrong tier")
        elif kind.startswith("r12"):
            classes.append("R12 verdict")
        elif kind in ("burn_value", "latency_burn", "latency_fraction"):
            classes.append("wrong burn")
        elif kind in ("budget_share", "occurrences_counts"):
            classes.append("wrong budget/counts")
        else:
            classes.append(kind)
    if row.get("crash"):
        classes.append("crash")
    return sorted(set(classes))


def write_report(rows: list[dict], started: str, seconds: float) -> dict:
    """Write the JSON and the Markdown report; return the counts."""
    counts = {"cases": len(rows), "pass": sum(1 for r in rows if not r["mismatches"] and not r.get("crash")),
              "with_real_mismatch": sum(1 for r in rows if r["mismatches"]), "crash": sum(1 for r in rows if r.get("crash")),
              "with_debatable_only": sum(1 for r in rows if r["debatable"] and not r["mismatches"] and not r.get("crash")),
              "oracle_self_check_failed": sum(1 for r in rows if r.get("oracle_self_check"))}
    by_class: dict[str, list[str]] = {}
    for r in rows:
        for c in classify(r):
            by_class.setdefault(c, []).append(r["id"])
    counts["by_class"] = {k: len(v) for k, v in sorted(by_class.items())}
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    slim = [{k: v for k, v in r.items() if k != "doc"} for r in rows]
    OUT_JSON.write_text(json.dumps({"started": started, "seconds": round(seconds, 1), "counts": counts,
                                    "suspects": SUSPECTS, "rows": slim}, indent=1, default=str), encoding="utf-8")
    lines = [
        "# R8 72 h evaluator vs an independent oracle",
        "",
        f"Generated by `backend/app/ai/eval/stress/slo72_oracle.py` at {started} (Asia/Dhaka), {seconds:.0f} s. "
        "Rules adapter only, no live model, throw-away DB.",
        "",
        "Oracle: written from the statement (exact fractions, `>=` factor, long AND short, Prometheus reset semantics, "
        "missing/unreadable/negative sample = unknown, 0/0 = no traffic, the team's documented low-traffic guard applied "
        "exactly). The SLI series selection is the team's reading (research note 3.2) and is not under test.",
        "",
        "## Counts",
        "",
        "| cases | pass | real mismatch | crash | debatable only | oracle self-check failed |",
        "|---|---|---|---|---|---|",
        f"| {counts['cases']} | {counts['pass']} | {counts['with_real_mismatch']} | {counts['crash']} | "
        f"{counts['with_debatable_only']} | {counts['oracle_self_check_failed']} |",
        "",
        "By class (cases): " + ", ".join(f"{k} {v}" for k, v in counts["by_class"].items()),
        "",
        "## Real mismatches",
        "",
    ]
    for r in rows:
        if not r["mismatches"] and not r.get("crash"):
            continue
        lines.append(f"### {r['id']} ({r['group']})")
        lines.append(f"- Input: {r['description']}" + (f"; objective {r['objective']}" if r.get("objective") else ""))
        lines.append(f"- Statement: {r.get('statement', '')}")
        if r.get("crash"):
            lines.append(f"- CRASH: `{r['crash']}`")
        for m in r["mismatches"]:
            lines.append(f"- {m['kind']}: {m['what']} ({m['minutes']} minute(s)); example `{json.dumps(m['example'], default=str)}`")
        if r.get("platform") and r.get("oracle") and r["group"].startswith("R"):
            lines.append(f"- Platform: `{json.dumps(r['platform'], default=str)}`")
            lines.append(f"- Oracle: `{json.dumps(r['oracle'], default=str)}`")
        lines.append("")
    lines += ["## Debatable", ""]
    for r in rows:
        for d in r["debatable"]:
            lines.append(f"- **{r['id']}** {d['kind']}: {d['what']} ({d['minutes']} min) - {d.get('why', '')}; "
                         f"`{json.dumps(d['example'], default=str)[:300]}`")
    lines += ["", "## Oracle self-checks", ""]
    for r in rows:
        if r.get("oracle_self_check"):
            lines.append(f"- {r['id']}: {r['oracle_self_check']}")
    lines += ["", "## Suspected code (located at run time; files are being edited)", ""]
    for key, (where, why) in SUSPECTS.items():
        if why:
            lines.append(f"- **{key}** `{where}`: {why}")
    lines += ["", "## Passing cases", "", ", ".join(r["id"] for r in rows if not r["mismatches"] and not r.get("crash"))]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return counts


# --------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------

def check_and_end(case: dict, row: dict, tiers: list[slo.Tier]) -> None:
    """B cases: the oracle must agree with the generator's intended state of the shaped tier at the last minute."""
    want = case.get("expect_tier_at_end")
    if not want:
        return
    tier_no, should_fire = want
    good, bad = sli_series(case["doc"], SVC)
    oracle = OracleSli(good, bad, N)
    state = oracle_tier_state(oracle, N - 1, STATEMENT_LADDER[tier_no - 1], Fraction("0.999"))
    if (state == "firing") != should_fire:
        row["oracle_self_check"] = f"tier {tier_no} oracle {state}, generator intended fire={should_fire}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-api", action="store_true")
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    started = datetime.now(START.tzinfo).strftime("%Y-%m-%d %H:%M")
    t0 = time.perf_counter()
    tiers = config_ladder()
    ladder_ok = [(t.tier, t.long_minutes, t.short_minutes, Fraction(str(t.factor))) for t in tiers] == STATEMENT_LADDER
    print(f"config ladder == statement ladder: {ladder_ok}", flush=True)
    cases = (boundary_cases() + [and_case(i, v) for i in range(4) for v in ("short_at", "short_below", "long_at", "long_below")]
             + reset_cases() + gap_cases() + traffic_cases() + length_cases() + garbage_cases())
    if args.only:
        cases = [c for c in cases if c["id"].startswith(tuple(args.only.split(",")))]
    rows = []
    for case in cases:
        c0 = time.perf_counter()
        row = compare_case(case, tiers)
        check_and_end(case, row, tiers)
        row["ms"] = round((time.perf_counter() - c0) * 1000)
        rows.append(row)
        flag = "CRASH" if row.get("crash") else ("FAIL" if row["mismatches"] else "ok")
        print(f"{flag:5} {row['id']:<32} {row['ms']:>6} ms  " + "; ".join(
            f"{m['kind']}:{m['what']}" for m in row["mismatches"])[:220], flush=True)
    if not args.only or args.only.startswith("R"):
        for row in run_recovery_cases():
            rows.append(row)
            flag = "CRASH" if row.get("crash") else ("FAIL" if row["mismatches"] else "ok")
            print(f"{flag:5} {row['id']:<32} " + "; ".join(f"{m['what']}" for m in row["mismatches"])[:220], flush=True)
    if not args.no_api and not args.only:
        for row in run_api_cases(tiers):
            rows.append(row)
            flag = "CRASH" if row.get("crash") else ("FAIL" if row["mismatches"] else "ok")
            print(f"{flag:5} {row['id']:<32} {row.get('ms', 0):>6} ms  " + "; ".join(
                f"{m['kind']}:{m['what']}" for m in row["mismatches"])[:220], flush=True)
    counts = write_report(rows, started, time.perf_counter() - t0)
    counts["config_ladder_matches_statement"] = ladder_ok
    print(json.dumps(counts), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
