"""72-hour SLO evaluator (backend/app/domain/slo72.py)

Evaluates SLOs over 72 h of 1-minute cumulative counters for R8: the four burn tiers, the no-data gap,
a low-traffic guard, per-merchant and per-route SLIs, a latency SLI, Occurrences vs Timeslices, and exports.

Full Flow (evaluate):
  STEP 1: Build the availability SLI from label-selected series (R8: counter resets, scrape gap)
  STEP 2: Burn per window at the last minute; four-tier ladder at every minute with the low-traffic guard
  STEP 3: No-data alert for the scrape gap
  STEP 4: Occurrences vs Timeslices, and the 30-day budget consumed
  STEP 5: Per-merchant and per-route SLIs (R8: M-1007 inside a healthy aggregate; low-traffic payout route)
  STEP 6: Latency SLI and when it degrades compared with the first 503 / overflow
  STEP 7: OpenSLO and Prometheus-rule exports from the same arguments
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain import counters, slo

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

REQUESTS_METRIC = "istio_requests_total"
MERCHANT_METRIC = "payments_requests_total"
LATENCY_BUCKET_METRIC = "istio_request_duration_milliseconds_bucket"
OVERFLOW_METRICS = (
    "envoy_cluster_upstream_cx_overflow",
    "envoy_cluster_upstream_rq_pending_overflow",
    "envoy_cluster_upstream_rq_active_overflow",
)
GOOD_MERCHANT_OUTCOME = "success"
INFINITE_BUCKET = "+Inf"
STEP_SECONDS = 60

# Histogram buckets are scraped separately and are not monotone per minute (le=300 > +Inf in 675 minutes of
# scenario I), so a latency ratio is only meaningful over at least 5 minutes.
LATENCY_MIN_WINDOW_MINUTES = 5
AVAILABILITY_MIN_WINDOW_MINUTES = 1

EDGE_ASSUMPTION = (
    "No gateway-edge series exists: good = payments-api destination-reported non-5xx (no pod/route label); "
    "bad = its destination-reported 5xx plus 5xx of its own calls to dependencies (reporter=source). "
    "One failed dependency call = one failed user request (no retries are visible in the counters)."
)


@dataclass(frozen=True)
class Sli:
    """One indicator as running totals per minute: `good` and `total` only ever grow (reset-safe)."""

    name: str
    good: list[float]
    total: list[float]
    gaps: set[int]
    series_used: list[dict]
    min_window_minutes: int


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------


def minute_to_iso(doc: dict, minute: int) -> str:
    """Return the ISO timestamp of a minute index: window.start + minute * step_seconds."""
    start = datetime.fromisoformat(doc["window"]["start"])
    step = doc["window"]["step_seconds"]
    return (start + timedelta(seconds=minute * step)).isoformat()


def format_window(minutes: int) -> str:
    """Return a window length as 5m / 1h / 3d."""
    if minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def is_server_error(series: dict) -> bool:
    """Return True when the series counts 5xx responses."""
    return series["labels"].get("response_code", "").startswith("5")


def describe_series(series_list: list[dict], role: str) -> list[dict]:
    """Return name, labels, role and 72 h reset-safe increase of each series (what the UI shows as summed)."""
    described: list[dict] = []
    for series in series_list:
        totals, _ = counters.running_total(series["values"])
        described.append({
            "role": role,
            "name": series["name"],
            "labels": dict(series["labels"]),
            "increase": totals[-1] if totals else 0.0,
        })
    return described


def build_sli(name: str, good_series: list[dict], bad_series: list[dict], points: int) -> Sli:
    """Return an SLI whose total = good + bad, from two lists of counter series."""
    good, good_gaps = counters.totals_of(good_series, points)
    bad, bad_gaps = counters.totals_of(bad_series, points)
    total = counters.add_totals(good, bad)
    used = describe_series(good_series, "good") + describe_series(bad_series, "bad")
    return Sli(name, good, total, good_gaps | bad_gaps, used, AVAILABILITY_MIN_WINDOW_MINUTES)


def last_valid_minute(sli: Sli) -> int:
    """Return the newest minute that is not inside a scrape gap."""
    minute = len(sli.total) - 1
    while minute in sli.gaps and minute > 0:
        minute -= 1
    return minute


def count_sli_totals(sli: Sli, now: int) -> dict:
    """Return good, bad and total from sample 0 to `now`, with the error ratio and availability."""
    total = sli.total[now] - sli.total[0]
    good = sli.good[now] - sli.good[0]
    bad = total - good
    return {
        "good": good,
        "bad": bad,
        "total": total,
        "error_ratio": bad / total if total else 0.0,
        "availability": good / total if total else 1.0,
    }


def check_one_minute_steps(doc: dict) -> None:
    """Refuse a file whose samples are not 1 minute apart: every window here is counted in samples."""
    step = doc["window"]["step_seconds"]
    if step != STEP_SECONDS:
        raise ValueError(f"expected {STEP_SECONDS}-second samples, got {step}")


# --------------------------------------------------------------------
# SLI BUILDERS (which series go into good and bad)
# --------------------------------------------------------------------


def collect_availability_series(doc: dict, service: str) -> tuple[list[dict], list[dict]]:
    """Return (good, bad) series of the user-visible availability SLI of a service."""
    # pod and route series are breakdowns of the same requests: adding them would count requests twice.
    own = counters.select(
        doc["counters"],
        REQUESTS_METRIC,
        {"reporter": "destination", "destination_service": service},
        without=("pod", "route"),
    )
    # Requests that fail with 503 UO never reach the service's destination series, so they are only visible
    # as the service's own failed calls (reporter=source). The dependency's destination-reported 5xx are never
    # added: a real upstream 503 appears there too and would be counted twice.
    calls = counters.select(
        doc["counters"],
        REQUESTS_METRIC,
        {"reporter": "source", "source_workload": service},
    )
    good: list[dict] = []
    bad: list[dict] = []
    for series in own:
        if is_server_error(series):
            bad.append(series)
        else:
            good.append(series)
    for series in calls:
        if is_server_error(series):
            bad.append(series)
    return good, bad


def build_availability_sli(doc: dict, service: str) -> Sli:
    """Return the availability SLI of a service (the reference SLI of the research doc, section 3.2)."""
    good, bad = collect_availability_series(doc, service)
    return build_sli(f"{service} availability", good, bad, doc["window"]["points"])


def build_route_slis(doc: dict, service: str) -> list[Sli]:
    """Return one availability SLI per `route` label value of the service's destination-reported requests."""
    route_series = counters.select(
        doc["counters"],
        REQUESTS_METRIC,
        {"reporter": "destination", "destination_service": service},
    )
    by_route: dict[str, tuple[list[dict], list[dict]]] = {}
    for series in route_series:
        route = series["labels"].get("route")
        if route is None:
            continue
        good, bad = by_route.setdefault(route, ([], []))
        if is_server_error(series):
            bad.append(series)
        else:
            good.append(series)
    slis: list[Sli] = []
    for route, (good, bad) in sorted(by_route.items()):
        slis.append(build_sli(route, good, bad, doc["window"]["points"]))
    return slis


def build_merchant_slis(doc: dict) -> list[Sli]:
    """Return one SLI per distinct `merchant` label: outcome=success is good, any other outcome is bad."""
    by_merchant: dict[str, tuple[list[dict], list[dict]]] = {}
    for series in counters.select(doc["counters"], MERCHANT_METRIC):
        merchant = series["labels"].get("merchant")
        if merchant is None:
            continue
        good, bad = by_merchant.setdefault(merchant, ([], []))
        if series["labels"].get("outcome") == GOOD_MERCHANT_OUTCOME:
            good.append(series)
        else:
            bad.append(series)
    slis: list[Sli] = []
    for merchant, (good, bad) in sorted(by_merchant.items()):
        slis.append(build_sli(merchant, good, bad, doc["window"]["points"]))
    return slis


def format_bucket_bound(threshold_ms: float) -> str:
    """Return the `le` label text of a threshold: 300 -> "300", 2.5 -> "2.5"."""
    if float(threshold_ms).is_integer():
        return str(int(threshold_ms))
    return str(threshold_ms)


def choose_bucket_bound(doc: dict, service: str, threshold_ms: float) -> float | None:
    """Return the threshold itself when it is a bucket bound, else the nearest lower bound (else the lowest one)."""
    bounds = sorted(b for b in (counters_to_float(x) for x in list_latency_thresholds(doc, service)) if b is not None)
    if not bounds or threshold_ms in bounds:
        return threshold_ms if bounds else None
    lower = [b for b in bounds if b <= threshold_ms]
    return lower[-1] if lower else bounds[0]


def counters_to_float(text: str) -> float | None:
    """Return a bucket bound as a number, or None when it is not one."""
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def build_latency_sli(doc: dict, service: str, threshold_ms: float) -> Sli | None:
    """Return the latency SLI (good = bucket le=threshold, total = le=+Inf). When the threshold is not a bucket
    bound the nearest lower bound is used and named; None only when the service has no latency buckets at all."""
    selector = {"reporter": "destination", "destination_service": service}
    bound = choose_bucket_bound(doc, service, threshold_ms)
    if bound is None:
        return None
    under = counters.select(
        doc["counters"], LATENCY_BUCKET_METRIC, {**selector, "le": format_bucket_bound(bound)}
    )
    everything = counters.select(doc["counters"], LATENCY_BUCKET_METRIC, {**selector, "le": INFINITE_BUCKET})
    if not under or not everything:
        return None
    points = doc["window"]["points"]
    good, good_gaps = counters.totals_of(under, points)
    total, total_gaps = counters.totals_of(everything, points)
    used = describe_series(under, "good") + describe_series(everything, "total")
    name = f"{service} latency under {format_bucket_bound(bound)} ms"
    if bound != threshold_ms:
        name += (f" (no bucket at the configured {format_bucket_bound(threshold_ms)} ms; nearest available bound "
                 f"used; bounds: {', '.join(list_latency_thresholds(doc, service))})")
    return Sli(name, good, total, good_gaps | total_gaps, used, LATENCY_MIN_WINDOW_MINUTES)


def list_latency_thresholds(doc: dict, service: str) -> list[str]:
    """Return the `le` values present for the service: the only thresholds a latency SLI can use."""
    selector = {"reporter": "destination", "destination_service": service}
    bounds: list[str] = []
    for series in counters.select(doc["counters"], LATENCY_BUCKET_METRIC, selector):
        bound = series["labels"].get("le")
        if bound not in bounds and bound != INFINITE_BUCKET:
            bounds.append(bound)
    return bounds


# --------------------------------------------------------------------
# WINDOWS AND BURN
# --------------------------------------------------------------------


def window_counts(sli: Sli, minute: int, window_minutes: int) -> tuple[float, float]:
    """Return (bad, total) in the window ending at `minute`, read from the reset-safe running totals."""
    total = counters.increase(sli.total, minute, window_minutes, sli.gaps)
    good = counters.increase(sli.good, minute, window_minutes, sli.gaps)
    # Latency buckets can show more requests under a threshold than in +Inf: clamp the ratio to [0, 1].
    bad = max(0.0, total - good)
    return bad, total


def window_touches_gap(sli: Sli, minute: int, window_minutes: int) -> bool:
    """Return True when any minute of the window is a missed scrape (the result is real but spans the gap)."""
    start = max(0, minute - window_minutes)
    for gap in sli.gaps:
        if start <= gap <= minute:
            return True
    return False


def burn_at(sli: Sli, minute: int, window_minutes: int, objective: float) -> float | None:
    """Return the burn factor of the window ending at `minute`, or None when it cannot be evaluated.

    None at a gap minute (no data: never evaluate on stale values) and when the data inside the window is
    shorter than the SLI allows. A window longer than the data so far uses what exists since sample 0, so near
    the start a 3d window may hold only a few minutes: the minimum applies to those minutes, not the name."""
    if minute in sli.gaps:
        return None
    covered_minutes = min(window_minutes, minute)
    if covered_minutes < sli.min_window_minutes:
        return None
    bad, total = window_counts(sli, minute, window_minutes)
    if total == 0:
        return 0.0
    return slo.burn_factor(bad / total, objective)


def build_burn_record(sli: Sli, minute: int, window_minutes: int, objective: float) -> dict:
    """Return one window's burn with the counts behind it and a flag when the window spans a scrape gap."""
    bad, total = window_counts(sli, minute, window_minutes)
    return {
        "window": format_window(window_minutes),
        "minutes": window_minutes,
        "burn": burn_at(sli, minute, window_minutes, objective),
        "bad": bad,
        "total": total,
        "spans_gap": window_touches_gap(sli, minute, window_minutes),
    }


def list_tier_windows(tiers: list[slo.Tier]) -> list[int]:
    """Return every distinct long and short window of the ladder, shortest first (5m .. 3d in our config)."""
    windows: list[int] = []
    for tier in tiers:
        for minutes in (tier.short_minutes, tier.long_minutes):
            if minutes not in windows:
                windows.append(minutes)
    return sorted(windows)


def build_burn_table(sli: Sli, minute: int, objective: float, tiers: list[slo.Tier]) -> list[dict]:
    """Return the burn of every ladder window ending at `minute`."""
    table: list[dict] = []
    for window_minutes in list_tier_windows(tiers):
        table.append(build_burn_record(sli, minute, window_minutes, objective))
    return table


# --------------------------------------------------------------------
# LADDER AND LOW-TRAFFIC GUARD
# --------------------------------------------------------------------


def minimum_requests(tier: slo.Tier, objective: float) -> int:
    """Return the fewest requests the long window needs so that one failure alone cannot reach the factor."""
    # Rounded before ceil: 1 / (1 * (1 - 0.999)) is 999.9999999999991 in floating point, not 1000.
    needed = round(1 / (tier.factor * (1 - objective)), 6)
    return math.ceil(needed)


def check_tier_at(sli: Sli, minute: int, tier: slo.Tier, objective: float) -> str:
    """Return the tier's state at one minute: warming_up, no_data, quiet, firing or suppressed."""
    # Until the short window is full, both windows hold only a few minutes of data and the tier would judge
    # noise (latency tier 4 fired at minute 6 of scenario N). The long window may stay partial: 72 h of data
    # can never fill tier 4's 3d window.
    if minute < tier.short_minutes:
        return "warming_up"
    long_burn = burn_at(sli, minute, tier.long_minutes, objective)
    short_burn = burn_at(sli, minute, tier.short_minutes, objective)
    if long_burn is None or short_burn is None:
        return "no_data"
    # A tier fires only when the long AND the short window burn at the factor together (statement R1).
    if not slo.reaches(long_burn, tier.factor) or not slo.reaches(short_burn, tier.factor):
        return "quiet"
    _, long_total = window_counts(sli, minute, tier.long_minutes)
    if long_total < minimum_requests(tier, objective):
        return "suppressed"
    return "firing"


def scan_tier(sli: Sli, tier: slo.Tier, objective: float) -> dict[str, int | None]:
    """Return the first minute the tier fired and the first minute the guard suppressed it."""
    first: dict[str, int | None] = {"firing": None, "suppressed": None}
    for minute in range(len(sli.total)):
        state = check_tier_at(sli, minute, tier, objective)
        if state in first and first[state] is None:
            first[state] = minute
    return first


def first_firing_minute(sli: Sli, tier: slo.Tier, objective: float) -> int | None:
    """Return the first minute at which the tier fires (guard applied), or None."""
    return scan_tier(sli, tier, objective)["firing"]


def explain_suppression(sli: Sli, minute: int, tier: slo.Tier, objective: float) -> str:
    """Return the sentence that says why the guard held a page back."""
    bad, total = window_counts(sli, minute, tier.long_minutes)
    needed = minimum_requests(tier, objective)
    return (
        f"{total:,.0f} requests in {format_window(tier.long_minutes)}, {bad:,.0f} failed: "
        f"below the minimum sample of {needed:,} for tier {tier.tier}"
    )


def evaluate_tier(doc: dict, sli: Sli, tier: slo.Tier, objective: float, now: int) -> dict:
    """Return one tier's burns at `now`, whether it fires now, when it first fired, and any suppression."""
    first = scan_tier(sli, tier, objective)
    state_now = check_tier_at(sli, now, tier, objective)
    suppressed_at = first["suppressed"]
    reason = None
    if suppressed_at is not None:
        reason = explain_suppression(sli, suppressed_at, tier, objective)
    fired_at = first["firing"]
    return {
        "tier": tier.tier,
        "long_window": format_window(tier.long_minutes),
        "short_window": format_window(tier.short_minutes),
        "factor": tier.factor,
        "action": tier.action,
        "long_burn": burn_at(sli, now, tier.long_minutes, objective),
        "short_burn": burn_at(sli, now, tier.short_minutes, objective),
        "min_requests": minimum_requests(tier, objective),
        "firing_now": state_now == "firing",
        "first_fired_minute": fired_at,
        "first_fired_at": minute_to_iso(doc, fired_at) if fired_at is not None else None,
        "suppressed_now": state_now == "suppressed",
        "first_suppressed_minute": suppressed_at,
        "suppressed_reason": reason,
    }


def evaluate_ladder(doc: dict, sli: Sli, tiers: list[slo.Tier], objective: float) -> list[dict]:
    """Return every tier of the ladder evaluated on one SLI at its newest valid minute."""
    now = last_valid_minute(sli)
    rows: list[dict] = []
    for tier in tiers:
        rows.append(evaluate_tier(doc, sli, tier, objective, now))
    return rows


# --------------------------------------------------------------------
# NO-DATA ALERT
# --------------------------------------------------------------------


def find_gap_minutes(doc: dict) -> set[int]:
    """Return every minute at which any counter series has a missed scrape: a null or unreadable sample (the same
    rule as counters.running_total), or a sample missing because the series ends before the window does."""
    gaps: set[int] = set()
    points = doc["window"].get("points") or 0
    for series in doc["counters"]:
        values = list(series.get("values") or [])
        values += [None] * (points - len(values))
        for minute, value in enumerate(values):
            if not counters.is_readable(value):
                gaps.add(minute)
    return gaps


def group_minute_ranges(minutes: set[int]) -> list[tuple[int, int]]:
    """Return consecutive minutes as (first, last) ranges: {3920, 3921} -> [(3920, 3921)]."""
    ranges: list[tuple[int, int]] = []
    for minute in sorted(minutes):
        if ranges and ranges[-1][1] == minute - 1:
            ranges[-1] = (ranges[-1][0], minute)
        else:
            ranges.append((minute, minute))
    return ranges


def build_no_data_alerts(doc: dict) -> list[dict]:
    """Return one no-data alert per scrape gap (one alert for the scrape, not one per series)."""
    alerts: list[dict] = []
    for first, last in group_minute_ranges(find_gap_minutes(doc)):
        alerts.append({
            "alert": "no_data",
            "start_minute": first,
            "end_minute": last,
            "start": minute_to_iso(doc, first),
            "end": minute_to_iso(doc, last),
            "data_back_at": minute_to_iso(doc, last + 1),
            "minutes": last - first + 1,
            "note": "SLI unknown: burn tiers neither fire nor resolve on stale values; "
                    "the next sample carries the whole increase of the gap",
        })
    return alerts


# --------------------------------------------------------------------
# BUDGETING METHODS (Strategy: Occurrences or Timeslices, chosen by name)
# --------------------------------------------------------------------


class Occurrences:
    """Budget counted in requests: SLI = good requests / all requests."""

    name = "Occurrences"

    def measure(self, sli: Sli, objective: float, now: int) -> dict:
        """Return good and valid requests from sample 0 to `now`, the SLI and its burn."""
        total = sli.total[now] - sli.total[0]
        good = sli.good[now] - sli.good[0]
        ratio = good / total if total else 1.0
        return {
            "method": self.name,
            "good": good,
            "valid": total,
            "sli": ratio,
            "burn": slo.burn_factor(1 - ratio, objective),
        }


class Timeslices:
    """Budget counted in 1-minute slices: a slice is good when its error ratio is <= `slice_threshold`."""

    name = "Timeslices"

    def __init__(self, slice_threshold: float) -> None:
        self.slice_threshold = slice_threshold

    def is_good_slice(self, sli: Sli, minute: int) -> bool:
        """Return True when the minute's error ratio is within the slice threshold (no traffic = good)."""
        bad, total = window_counts(sli, minute, 1)
        if total == 0:
            return True
        return bad / total <= self.slice_threshold

    def measure(self, sli: Sli, objective: float, now: int) -> dict:
        """Return good and valid slices from minute 1 to `now`, the SLI and its burn."""
        good = 0
        valid = 0
        # Slice t is the increase from t-1 to t, so minute 0 is not a slice. Gap minutes have no data and are
        # left out of the denominator; the minute after a gap is one slice holding the whole gap's increase.
        for minute in range(1, now + 1):
            if minute in sli.gaps:
                continue
            valid += 1
            if self.is_good_slice(sli, minute):
                good += 1
        ratio = good / valid if valid else 1.0
        return {
            "method": self.name,
            "good": good,
            "valid": valid,
            "sli": ratio,
            "burn": slo.burn_factor(1 - ratio, objective),
            "slice_threshold": self.slice_threshold,
        }


def choose_budgeting_method(name: str, slice_threshold: float) -> Occurrences | Timeslices:
    """Return the budgeting strategy for a name: Occurrences or Timeslices (case-insensitive)."""
    if name.lower() == "occurrences":
        return Occurrences()
    if name.lower() == "timeslices":
        return Timeslices(slice_threshold)
    raise ValueError(f"unknown budgeting method {name!r}: use Occurrences or Timeslices")


def compare_budgeting_methods(sli: Sli, objective: float, now: int, slice_threshold: float) -> dict:
    """Return both methods on the same data: they can give opposite verdicts (research doc section 5)."""
    return {
        "occurrences": Occurrences().measure(sli, objective, now),
        "timeslices": Timeslices(slice_threshold).measure(sli, objective, now),
    }


def compute_budget_consumed(doc: dict, sli: Sli, objective: float, now: int, budget_days: int) -> dict:
    """Return the share of a rolling budget window's error budget that the data consumed."""
    window_minutes = doc["window"]["points"] * doc["window"]["step_seconds"] / 60
    scale = budget_days * 1440 / window_minutes
    data_length = format_window(int(window_minutes))
    total = sli.total[now] - sli.total[0]  # traffic and errors up to the same last valid minute
    bad = (sli.total[now] - sli.total[0]) - (sli.good[now] - sli.good[0])
    allowed = (1 - objective) * scale * total
    return {
        "budget_days": budget_days,
        "bad": bad,
        "allowed_bad": allowed,
        "consumed_fraction": bad / allowed if allowed else 0.0,
        "assumption": f"the {budget_days}-day request volume is {scale:g} x the volume of these "
                      f"{data_length} (only {data_length} of data exist)",
    }


# --------------------------------------------------------------------
# PER-MERCHANT AND PER-ROUTE SLIs
# --------------------------------------------------------------------


def summarise_sli(doc: dict, sli: Sli, objective: float, tiers: list[slo.Tier]) -> dict:
    """Return a breakdown SLI's 72 h ratio, its ladder and the first minute any tier fired."""
    totals = count_sli_totals(sli, last_valid_minute(sli))
    ladder_rows = evaluate_ladder(doc, sli, tiers, objective)
    first_fired = None
    for row in ladder_rows:
        fired = row["first_fired_minute"]
        if fired is not None and (first_fired is None or fired < first_fired):
            first_fired = fired
    return {
        "name": sli.name,
        "good": totals["good"],
        "bad": totals["bad"],
        "error_ratio": totals["error_ratio"],
        "first_fired_minute": first_fired,
        "first_fired_at": minute_to_iso(doc, first_fired) if first_fired is not None else None,
        "tiers": ladder_rows,
        "series_used": sli.series_used,
    }


def compare_with_aggregate(service_sli: Sli, minute: int, objective: float, tier: slo.Tier) -> dict:
    """Return the service-wide burns at a breakdown's first firing minute (was the aggregate healthy?)."""
    return {
        "minute": minute,
        "aggregate_long_burn": burn_at(service_sli, minute, tier.long_minutes, objective),
        "aggregate_short_burn": burn_at(service_sli, minute, tier.short_minutes, objective),
        "aggregate_tier_state": check_tier_at(service_sli, minute, tier, objective),
    }


def evaluate_merchants(doc: dict, service_sli: Sli, objective: float, tiers: list[slo.Tier]) -> list[dict]:
    """Return every merchant's SLI and, at its first firing minute, what the aggregate showed."""
    merchants: list[dict] = []
    for sli in build_merchant_slis(doc):
        summary = summarise_sli(doc, sli, objective, tiers)
        summary["merchant"] = sli.name
        summary["aggregate_at_first_fire"] = None
        if summary["first_fired_minute"] is not None:
            minute = summary["first_fired_minute"]
            aggregate = compare_with_aggregate(service_sli, minute, objective, tiers[0])
            summary["aggregate_at_first_fire"] = aggregate
        merchants.append(summary)
    return merchants


def evaluate_routes(doc: dict, service: str, objective: float, tiers: list[slo.Tier]) -> list[dict]:
    """Return every route breakdown's SLI with its ladder (where the low-traffic guard shows up)."""
    routes: list[dict] = []
    for sli in build_route_slis(doc, service):
        summary = summarise_sli(doc, sli, objective, tiers)
        summary["route"] = sli.name
        routes.append(summary)
    return routes


# --------------------------------------------------------------------
# LATENCY SLI VS FIRST 503 / OVERFLOW
# --------------------------------------------------------------------


def find_first_dependency_error(doc: dict, service: str) -> int | None:
    """Return the first minute a 5xx appears on the service's own calls to its dependencies (e.g. 503 UO)."""
    selector = {"reporter": "source", "source_workload": service}
    calls = counters.select(doc["counters"], REQUESTS_METRIC, selector)
    errors: list[dict] = []
    for series in calls:
        if is_server_error(series):
            errors.append(series)
    totals, _ = counters.totals_of(errors, doc["window"]["points"])
    return counters.first_increase(totals)


def find_first_overflows(doc: dict, service: str) -> dict[str, int | None]:
    """Return, per Envoy overflow counter of the service's workload, the first minute it increased."""
    firsts: dict[str, int | None] = {}
    for name in OVERFLOW_METRICS:
        series = counters.select(doc["counters"], name, {"workload": service})
        if not series:
            continue
        totals, _ = counters.totals_of(series, doc["window"]["points"])
        firsts[name] = counters.first_increase(totals)
    return firsts


def find_latency_onset(sli: Sli, objective: float, tiers: list[slo.Tier]) -> int | None:
    """Return the first minute the fastest tier's short-window latency burn reaches that tier's factor."""
    # The short window alone reacts at once; the long window only adds significance (erratum 6). Onset is
    # about when latency moved, so the shortest window of the fastest tier is the right lens.
    fastest = tiers[0]
    for tier in tiers:
        if tier.short_minutes < fastest.short_minutes:
            fastest = tier
    window_minutes = max(fastest.short_minutes, sli.min_window_minutes)
    for minute in range(len(sli.total)):
        burn = burn_at(sli, minute, window_minutes, objective)
        if burn is not None and burn >= fastest.factor:
            return minute
    return None


def earliest_minute(minutes: list[int | None]) -> int | None:
    """Return the smallest minute of a list that may hold None, or None."""
    earliest = None
    for minute in minutes:
        if minute is not None and (earliest is None or minute < earliest):
            earliest = minute
    return earliest


def evaluate_latency(
    doc: dict, service: str, threshold_ms: float, objective: float, tiers: list[slo.Tier]
) -> dict:
    """Return the latency SLI, its ladder and burns, and when latency moved compared with the first 503."""
    sli = build_latency_sli(doc, service, threshold_ms)
    if sli is None:
        return {
            "available": False,
            "threshold_ms": threshold_ms,
            "reason": f"no histogram bucket le={format_bucket_bound(threshold_ms)} for {service}",
            "usable_thresholds_ms": list_latency_thresholds(doc, service),
        }
    now = last_valid_minute(sli)
    onset = find_latency_onset(sli, objective, tiers)
    first_error = find_first_dependency_error(doc, service)
    overflows = find_first_overflows(doc, service)
    before = onset is not None and (first_error is None or onset < first_error)
    good = sli.good[now] - sli.good[0]
    total = sli.total[now] - sli.total[0]
    return {
        "available": True,
        "threshold_ms": threshold_ms,
        "objective": objective,
        "fraction_under_threshold": min(1.0, good / total) if total else 1.0,
        "burns": build_burn_table(sli, now, objective, tiers),
        "tiers": evaluate_ladder(doc, sli, tiers, objective),
        "degradation_onset_minute": onset,
        "first_dependency_5xx_minute": first_error,
        "first_overflow_minute": earliest_minute(list(overflows.values())),
        "first_overflow_by_counter": overflows,
        "latency_before_first_5xx": before,
        "series_used": sli.series_used,
        "sli_name": sli.name,
    }


# --------------------------------------------------------------------
# EXPORTS (OpenSLO v1 and Sloth-style Prometheus rules)
# --------------------------------------------------------------------


def build_error_query(service: str, window: str) -> str:
    """Return the PromQL rate of failed user requests of the service (same selection as the evaluator)."""
    own = (
        f'sum(rate({REQUESTS_METRIC}{{reporter="destination",destination_service="{service}",'
        f'pod="",route="",response_code=~"5.."}}[{window}]))'
    )
    calls = (
        f'sum(rate({REQUESTS_METRIC}{{reporter="source",source_workload="{service}",'
        f'response_code=~"5.."}}[{window}]))'
    )
    return f"({own} or vector(0)) + ({calls} or vector(0))"


def build_total_query(service: str, window: str) -> str:
    """Return the PromQL rate of all user requests: own requests plus failed dependency calls."""
    own = (
        f'sum(rate({REQUESTS_METRIC}{{reporter="destination",destination_service="{service}",'
        f'pod="",route=""}}[{window}]))'
    )
    calls = (
        f'sum(rate({REQUESTS_METRIC}{{reporter="source",source_workload="{service}",'
        f'response_code=~"5.."}}[{window}]))'
    )
    return f"({own} or vector(0)) + ({calls} or vector(0))"


def build_openslo_objective(objective: float, budgeting: str, slice_threshold: float) -> dict:
    """Return the OpenSLO objective block; Timeslices also needs the slice target and slice length."""
    target = {"displayName": f"{objective:.3%} of requests succeed", "target": objective}
    if budgeting.lower() == "timeslices":
        target["timeSliceTarget"] = 1 - slice_threshold
        target["timeSliceWindow"] = "1m"
    return target


def openslo(service: str, objective: float, budgeting: str, slice_threshold: float, budget_days: int) -> dict:
    """Return an OpenSLO v1 SLO document for the service's availability SLI."""
    method = choose_budgeting_method(budgeting, slice_threshold).name
    return {
        "apiVersion": "openslo/v1",
        "kind": "SLO",
        "metadata": {"name": f"{service}-availability", "displayName": f"{service} availability"},
        "spec": {
            "description": EDGE_ASSUMPTION,
            "service": service,
            "indicator": {
                "metadata": {"name": f"{service}-availability-sli"},
                "spec": {
                    "ratioMetric": {
                        "counter": True,
                        "bad": {"metricSource": {"type": "Prometheus",
                                                 "spec": {"query": build_error_query(service, "1m")}}},
                        "total": {"metricSource": {"type": "Prometheus",
                                                   "spec": {"query": build_total_query(service, "1m")}}},
                    },
                },
            },
            "timeWindow": [{"duration": f"{budget_days}d", "isRolling": True}],
            "budgetingMethod": method,
            "objectives": [build_openslo_objective(objective, method, slice_threshold)],
        },
    }


def build_recording_rules(service: str, tiers: list[slo.Tier]) -> list[dict]:
    """Return one Sloth-style error-ratio recording rule per ladder window."""
    rules: list[dict] = []
    for window_minutes in list_tier_windows(tiers):
        window = format_window(window_minutes)
        rules.append({
            "record": f"slo:sli_error:ratio_rate{window}",
            "expr": f"({build_error_query(service, window)}) / ({build_total_query(service, window)})",
            "labels": {"sloth_service": service, "sloth_slo": "availability", "sloth_window": window},
        })
    return rules


def build_tier_alert(service: str, objective: float, tier: slo.Tier) -> dict:
    """Return one tier's alert rule: long AND short window over the factor, plus the low-traffic guard."""
    labels = f'{{sloth_service="{service}",sloth_slo="availability"}}'
    threshold = f"({tier.factor:g} * {1 - objective:.6g})"
    long_window = format_window(tier.long_minutes)
    short_window = format_window(tier.short_minutes)
    traffic = f"sum(increase({REQUESTS_METRIC}{{destination_service=\"{service}\"}}[{long_window}]))"
    expr = (
        f"(slo:sli_error:ratio_rate{long_window}{labels} > {threshold})"
        f" and (slo:sli_error:ratio_rate{short_window}{labels} > {threshold})"
        f" and on() ({traffic} >= {minimum_requests(tier, objective)})"
    )
    return {
        "alert": f"{service}-availability-tier{tier.tier}",
        "expr": expr,
        "labels": {"severity": tier.action, "tier": str(tier.tier)},
        "annotations": {
            "summary": f"{service} burns budget at {tier.factor:g}x over {long_window} and {short_window}",
        },
    }


def build_no_data_alert_rule(service: str) -> dict:
    """Return the alert that fires when the service's request counter stops being scraped."""
    selector = f'{REQUESTS_METRIC}{{reporter="destination",destination_service="{service}"}}'
    return {
        "alert": f"{service}-availability-no-data",
        "expr": f"absent_over_time({selector}[1m])",
        "labels": {"severity": "ticket"},
        "annotations": {"summary": f"no samples for {service}: SLI unknown, burn alerts frozen"},
    }


def prometheus_rules(service: str, objective: float, tiers: list[slo.Tier]) -> dict:
    """Return Sloth-style Prometheus rule groups: recordings per window, tier alerts and a no-data alert."""
    alerts: list[dict] = []
    for tier in tiers:
        alerts.append(build_tier_alert(service, objective, tier))
    alerts.append(build_no_data_alert_rule(service))
    recordings = build_recording_rules(service, tiers)
    return {
        "groups": [
            {"name": f"sloth-slo-sli-recordings-{service}-availability", "rules": recordings},
            {"name": f"sloth-slo-alerts-{service}-availability", "rules": alerts},
        ],
    }


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------


def evaluate(
    doc: dict,
    service: str,
    objective: float,
    tiers: list[slo.Tier],
    latency_threshold_ms: float,
    latency_objective: float,
    budgeting: str,
    slice_threshold: float,
    budget_days: int = 30,
) -> dict:
    """Evaluate every R8 SLO view of a 72 h counters file and return a plain dict the UI can render."""
    check_one_minute_steps(doc)

    # STEP 1: Build the availability SLI from label-selected series
    sli = build_availability_sli(doc, service)
    now = last_valid_minute(sli)
    sli_totals = count_sli_totals(sli, now)
    sli_totals["assumption"] = EDGE_ASSUMPTION

    # STEP 2: Burn per window at the last minute; four-tier ladder at every minute with the low-traffic guard
    burns = build_burn_table(sli, now, objective, tiers)
    ladder_rows = evaluate_ladder(doc, sli, tiers, objective)

    # STEP 3: No-data alert for the scrape gap
    no_data = build_no_data_alerts(doc)

    # STEP 4: Occurrences vs Timeslices, and the 30-day budget consumed
    chosen = choose_budgeting_method(budgeting, slice_threshold).measure(sli, objective, now)
    methods = compare_budgeting_methods(sli, objective, now, slice_threshold)
    budget = compute_budget_consumed(doc, sli, objective, now, budget_days)

    # STEP 5: Per-merchant and per-route SLIs
    merchants = evaluate_merchants(doc, sli, objective, tiers)
    routes = evaluate_routes(doc, service, objective, tiers)

    # STEP 6: Latency SLI and when it degrades compared with the first 503 / overflow
    latency = evaluate_latency(doc, service, latency_threshold_ms, latency_objective, tiers)

    # STEP 7: OpenSLO and Prometheus-rule exports from the same arguments
    exports = {
        "openslo": openslo(service, objective, budgeting, slice_threshold, budget_days),
        "prometheus_rules": prometheus_rules(service, objective, tiers),
    }
    return {
        "service": service,
        "objective": objective,
        "evaluated_minute": now,
        "evaluated_at": minute_to_iso(doc, now),
        "sli": sli_totals,
        "series_used": sli.series_used,
        "burns": burns,
        "tiers": ladder_rows,
        "no_data_alerts": no_data,
        "budgeting": {"chosen": chosen, **methods},
        "budget": budget,
        "merchants": merchants,
        "routes": routes,
        "latency": latency,
        "exports": exports,
    }
