"""R1 core: the user-visible indicator with configurable exclusions, the error budget and the multi-window burn ladder.
Pure standard library. Works on aggregated observation counts, so a changed objective recomputes from stored data."""

from __future__ import annotations

import math
from dataclasses import dataclass

FLAG_FIELDS = ("is_canary", "mesh_rejected", "retried")


@dataclass(frozen=True)
class Exclusion:
    """Specification: one rule that removes requests matching a flag, and explains what it removed."""

    id: str
    field: str
    enabled: bool
    description: str

    def matches(self, key: dict) -> bool:
        return bool(key[self.field])

    def explain(self, removed: int) -> str:
        return f"removed {removed:,} requests: {self.description}"


@dataclass(frozen=True)
class Tier:
    tier: int
    long_minutes: int
    short_minutes: int
    factor: float
    action: str


def group_key(row: dict) -> tuple:
    """The few fields the indicator needs from one request observation."""
    return (row["outcome"] == "error", bool(row["is_canary"]), bool(row["mesh_rejected"]),
            int(row["attempt_number"]) > 1, row["route"], row["service"])


def aggregate(rows: list[dict]) -> list[dict]:
    """Count observations per (error, canary, rejected, retried, route, service) class. This is what gets stored:
    raw counts, so any objective or exclusion setting can be recomputed later without re-reading telemetry."""
    counts: dict[tuple, int] = {}
    for r in rows:
        k = group_key(r)
        counts[k] = counts.get(k, 0) + 1
    return [
        {"error": k[0], "is_canary": k[1], "mesh_rejected": k[2], "retried": k[3], "route": k[4], "service": k[5], "count": n}
        for k, n in sorted(counts.items())
    ]


def per_route(groups: list[dict], exclusions: list[Exclusion]) -> list[dict]:
    """User-visible requests and errors per route after the enabled exclusions."""
    active = [e for e in exclusions if e.enabled]
    routes: dict[str, dict] = {}
    for g in groups:
        if any(e.matches(g) for e in active):
            continue
        r = routes.setdefault(g["route"], {"route": g["route"], "service": g["service"], "total": 0, "errors": 0})
        r["total"] += g["count"]
        r["errors"] += g["count"] if g["error"] else 0
    for r in routes.values():
        r["error_ratio"] = r["errors"] / r["total"] if r["total"] else None
    return sorted(routes.values(), key=lambda r: -r["errors"])


def _ratio(groups: list[dict], rules: list[Exclusion]) -> tuple[int, int]:
    kept = [g for g in groups if not any(r.matches(g) for r in rules)]
    total = sum(g["count"] for g in kept)
    errors = sum(g["count"] for g in kept if g["error"])
    return errors, total


def indicator(groups: list[dict], exclusions: list[Exclusion]) -> dict:
    """SLI = successful / total user-visible requests after the enabled exclusions, plus each rule's own count
    and the indicator recomputed with that rule switched off (leave-one-out), so a reviewer sees the consequence."""
    active = [e for e in exclusions if e.enabled]
    raw_errors, raw_total = _ratio(groups, [])
    errors, total = _ratio(groups, active)
    rules = []
    for e in exclusions:
        removed = sum(g["count"] for g in groups if e.matches(g))
        removed_errors = sum(g["count"] for g in groups if e.matches(g) and g["error"])
        without = [x for x in active if x.id != e.id]
        we, wt = _ratio(groups, without)
        rules.append({
            "id": e.id,
            "enabled": e.enabled,
            "removed": removed,
            "removed_errors": removed_errors,
            "explain": e.explain(removed),
            "error_ratio_without_rule": we / wt if wt else None,
        })
    return {
        "raw_errors": raw_errors,
        "raw_total": raw_total,
        "raw_error_ratio": raw_errors / raw_total if raw_total else None,
        "errors": errors,
        "total": total,
        "error_ratio": errors / total if total else None,
        "sli": 1 - errors / total if total else None,
        "rules": rules,
    }


# Binary floating point makes 1 - 0.999 slightly more than 0.001, so a burn of exactly 14.4 computes as 14.399999...
# A tier fires at its factor ("fires at 14.4x"), so the comparison allows this much rounding error.
BURN_TOLERANCE = 1e-9


def check_objective(objective: float) -> None:
    """An objective of 100% or more leaves no error budget, so burn and budget are undefined: say so instead of
    dividing by zero or reporting 0% consumed."""
    if objective >= 1:
        raise ValueError(f"objective {objective} leaves no error budget; it must be below 1 (e.g. 0.999)")


def burn_factor(error_ratio: float, objective: float) -> float:
    check_objective(objective)
    return error_ratio / (1 - objective)


def minimum_requests(tier: Tier, objective: float) -> int:
    """Fewest requests a tier needs so that one failure alone cannot reach its factor (same rule as slo72)."""
    check_objective(objective)
    return math.ceil(round(1 / (tier.factor * (1 - objective)), 6))


def find_data_problem(errors: int, total: int, observed_minutes: float) -> str | None:
    """Name counts no real window can have (direct callers only; the intake step already cleans rows)."""
    if observed_minutes is None or observed_minutes <= 0:
        return f"observed window is {observed_minutes} minutes: no data to evaluate"
    if errors < 0 or total < 0:
        return f"negative counts (errors {errors}, total {total})"
    if errors > total:
        return f"more errors ({errors}) than requests ({total})"
    return None


def reaches(burn: float, factor: float) -> bool:
    """True when a burn rate is at or above a tier factor, ignoring floating-point rounding error."""
    return burn >= factor - BURN_TOLERANCE


def window_ratio(errors: int, total: int, observed_minutes: float, window_minutes: float, prior_period: str) -> float:
    """Error ratio over a window that may be longer than the observed fixture window.
    The time before the observation is filled at the observed request rate, with either no errors
    ("clean") or the observed error ratio ("sustained"). The assumption is stated on screen."""
    if total <= 0 or not observed_minutes or observed_minutes <= 0:
        return 0.0
    if window_minutes <= observed_minutes:
        return errors / total
    prior_total = total / observed_minutes * (window_minutes - observed_minutes)
    prior_errors = 0.0 if prior_period == "clean" else errors / total * prior_total
    return (errors + prior_errors) / (total + prior_total)


def ladder(errors: int, total: int, observed_minutes: float, objective: float, tiers: list[Tier], prior_period: str) -> dict:
    """Evaluate every tier on its long and short windows together, with the single-window rate beside it. A tier
    does not fire on too few requests (one failure must not reach its factor) or on impossible counts."""
    check_objective(objective)
    problem = find_data_problem(errors, total, observed_minutes)
    if problem:
        errors, total = 0, 0
    rows = []
    for t in tiers:
        long_b = burn_factor(window_ratio(errors, total, observed_minutes, t.long_minutes, prior_period), objective)
        short_b = burn_factor(window_ratio(errors, total, observed_minutes, t.short_minutes, prior_period), objective)
        needed = minimum_requests(t, objective)
        enough = total >= needed
        rows.append({
            "tier": t.tier,
            "long_window": _fmt_minutes(t.long_minutes),
            "short_window": _fmt_minutes(t.short_minutes),
            "factor": t.factor,
            "long_burn": round(long_b, 3),
            "short_burn": round(short_b, 3),
            "fires": enough and reaches(long_b, t.factor) and reaches(short_b, t.factor),
            "action": t.action,
            "minimum_requests": needed,
            "note": None if enough else f"too few requests to evaluate ({total} < {needed})",
        })
    single = burn_factor(errors / total, objective) if total else 0.0
    firing = [r for r in rows if r["fires"]]
    return {
        "tiers": rows,
        "single_window_burn": round(single, 3),
        "single_window": _fmt_minutes(observed_minutes),
        "highest_tier_firing": firing[0]["tier"] if firing else None,
        "page": any(r["action"] == "page" for r in firing),
        "ticket": any(r["action"] == "ticket" for r in firing),
        "prior_period": prior_period,
        "data_problem": problem,
    }


def minutes_to_tier(errors: int, total: int, observed_minutes: float, objective: float, tier: Tier, prior_period: str, horizon: int = 360) -> int | None:
    """If the observed failure rate continues, how many minutes until this tier fires (None if not within the horizon)."""
    if total <= 0 or errors <= 0 or errors > total or not observed_minutes or observed_minutes <= 0:
        return None
    rate = total / observed_minutes
    ratio = errors / total
    for m in range(horizon + 1):
        e = errors + ratio * rate * m
        t = total + rate * m
        obs = observed_minutes + m
        long_b = burn_factor(window_ratio(round(e), round(t), obs, tier.long_minutes, prior_period), objective)
        short_b = burn_factor(window_ratio(round(e), round(t), obs, tier.short_minutes, prior_period), objective)
        if round(t) >= minimum_requests(tier, objective) and reaches(long_b, tier.factor) and reaches(short_b, tier.factor):
            return m
    return None


def budget(errors: int, total: int, observed_minutes: float, objective: float, window_days: int) -> dict:
    """30-day error budget at the observed request rate, and the share this window consumed."""
    check_objective(objective)
    rate_per_minute = total / observed_minutes if observed_minutes else 0
    window_requests = rate_per_minute * 60 * 24 * window_days
    allowed = window_requests * (1 - objective)
    consumed = errors / allowed if allowed else 0.0
    return {
        "window_days": window_days,
        "window_requests": round(window_requests),
        "allowed_failures": round(allowed),
        "consumed_failures": errors,
        "consumed_fraction": consumed,
        "remaining_fraction": max(0.0, 1 - consumed),
    }


def _fmt_minutes(m: float) -> str:
    m = int(m)
    if m % 1440 == 0:
        return f"{m // 1440}d"
    if m % 60 == 0:
        return f"{m // 60}h"
    return f"{m}m"
