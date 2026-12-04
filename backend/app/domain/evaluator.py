"""R8 SLO evaluator over 72 h of 1-minute cumulative counters (Part II fixtures).
Reset-safe increases, scrape gaps as no-data (never 0), the 4-tier burn ladder, latency SLI, per-merchant SLI,
low-traffic guard and Occurrences vs Timeslices. Series are picked by label content, never by position or ID."""

from __future__ import annotations

from datetime import datetime, timedelta

WINDOWS = {"5m": 5, "30m": 30, "1h": 60, "2h": 120, "6h": 360, "1d": 1440, "3d": 4320}
LADDER = [  # (tier, long, short, factor): long AND short must both burn at least `factor`
    (1, "1h", "5m", 14.4), (2, "6h", "30m", 6.0), (3, "1d", "2h", 3.0), (4, "3d", "6h", 1.0),
]
LATENCY_RULES = [(1, "1h", "5m", 14.4), ("fast", "30m", "5m", 14.4)]  # tier 4 flaps on latency noise (measured)
WARMUP = 360  # do not evaluate tiers before 6 h of data exists


# ---------- counters ----------

def cumulative(values: list) -> tuple[list[float], set[int]]:
    """Reset-safe cumulative increase from sample 0, forward-filled over nulls. Returns (adj, gap minutes)."""
    adj, gaps, total, prev = [], set(), 0.0, None
    for i, v in enumerate(values):
        if v is None:
            gaps.add(i)
        else:
            if prev is not None:
                total += v - prev if v >= prev else v  # a drop means the counter restarted from 0
            prev = v
        adj.append(total)
    return adj, gaps


def add(*series: list[float]) -> list[float]:
    if not series:
        return []
    return [sum(xs) for xs in zip(*series)]


def increase(adj: list[float], t: int, window: int) -> float:
    return adj[t] - adj[max(t - window, 0)]


def pick(counters: list[dict], name: str, where=lambda labels: True) -> list[dict]:
    return [c for c in counters if c["name"] == name and c.get("type") != "gauge" and where(c["labels"])]


def adj_sum(series: list[dict], n: int) -> list[float]:
    return add(*[cumulative(s["values"])[0] for s in series]) if series else [0.0] * n


def is_5xx(code: str) -> bool:
    return str(code).startswith("5")


def minute_time(window: dict, t: int) -> str:
    start = datetime.fromisoformat(window["start"])
    return (start + timedelta(seconds=window["step_seconds"] * t)).isoformat()


# ---------- SLIs ----------

def availability(counters: list[dict], service: str, n: int) -> dict:
    """good = destination-reported non-5xx of the service; bad = its own 5xx + its failed upstream calls (reporter=source).
    Upstream destination-reported 5xx are never added: the same failure is already counted at reporter=source."""
    aggregate = lambda lab: lab.get("reporter") == "destination" and lab.get("destination_service") == service and "pod" not in lab and "route" not in lab
    good = pick(counters, "istio_requests_total", lambda lab: aggregate(lab) and not is_5xx(lab.get("response_code")))
    bad_app = pick(counters, "istio_requests_total", lambda lab: aggregate(lab) and is_5xx(lab.get("response_code")))
    bad_dep = pick(counters, "istio_requests_total", lambda lab: lab.get("reporter") == "source" and lab.get("source_workload") == service and is_5xx(lab.get("response_code")))
    g, b = adj_sum(good, n), adj_sum(bad_app + bad_dep, n)
    return {"good": g, "bad": b, "selectors": {
        "good": f'istio_requests_total{{reporter="destination",destination_service="{service}",response_code!~"5.."}} (no pod/route label)',
        "bad": f'istio_requests_total{{reporter="destination",destination_service="{service}",response_code=~"5.."}} + '
               f'istio_requests_total{{reporter="source",source_workload="{service}",response_code=~"5.."}}'}}


def burn(good: list[float], bad: list[float], t: int, window: int, objective: float) -> tuple[float | None, float, float]:
    b, g = increase(bad, t, window), increase(good, t, window)
    total = b + g
    if total <= 0:
        return None, b, total
    return (b / total) / (1 - objective), b, total


def ladder_scan(good, bad, gaps, n, objective, rules, min_total=None) -> list[dict]:
    """First minute each tier fires (long AND short >= factor), skipping no-data minutes.
    min_total(factor) -> minimum requests in the long window (low-traffic guard)."""
    out = []
    for tier, long_w, short_w, factor in rules:
        first, suppressed = None, None
        for t in range(WARMUP, n):
            if t in gaps:
                continue
            lb, _, ltot = burn(good, bad, t, WINDOWS[long_w], objective)
            sb, _, _ = burn(good, bad, t, WINDOWS[short_w], objective)
            if lb is None or sb is None or lb < factor or sb < factor:
                continue
            if min_total and ltot < min_total(factor):
                suppressed = suppressed or {"minute": t, "requests_in_long_window": int(ltot), "minimum": round(min_total(factor))}
                continue
            first = t
            break
        lb_end, _, _ = burn(good, bad, n - 1, WINDOWS[long_w], objective)
        sb_end, _, _ = burn(good, bad, n - 1, WINDOWS[short_w], objective)
        out.append({"tier": tier, "long": long_w, "short": short_w, "factor": factor, "first_fired_minute": first,
                    "firing_now": lb_end is not None and sb_end is not None and lb_end >= factor and sb_end >= factor and not (min_total and increase(good, n - 1, WINDOWS[long_w]) + increase(bad, n - 1, WINDOWS[long_w]) < min_total(factor)),
                    "long_burn_now": round(lb_end, 3) if lb_end is not None else None, "short_burn_now": round(sb_end, 3) if sb_end is not None else None,
                    "suppressed_by_low_traffic": suppressed})
    return out


def gap_ranges(gaps: set[int]) -> list[tuple[int, int]]:
    ranges, start, prev = [], None, None
    for t in sorted(gaps):
        if start is None:
            start = prev = t
        elif t == prev + 1:
            prev = t
        else:
            ranges.append((start, prev))
            start = prev = t
    if start is not None:
        ranges.append((start, prev))
    return ranges


def timeslices(good, bad, gaps, n, objective, slice_threshold=0.01) -> dict:
    """Good minute = per-minute error ratio <= 1% (fixed per slice). No-data minutes leave the denominator."""
    valid = bad_minutes = 0
    for t in range(1, n):
        if t in gaps:
            continue
        tot = (good[t] - good[t - 1]) + (bad[t] - bad[t - 1])
        if tot <= 0:
            continue
        valid += 1
        if (bad[t] - bad[t - 1]) / tot > slice_threshold:
            bad_minutes += 1
    sli = (valid - bad_minutes) / valid if valid else None
    return {"valid_minutes": valid, "bad_minutes": bad_minutes, "sli": sli,
            "burn": round((1 - sli) / (1 - objective), 3) if sli is not None else None, "slice_threshold": slice_threshold}


def latency(counters: list[dict], service: str, n: int, gaps: set[int], threshold_ms: str, objective: float) -> dict | None:
    buckets = pick(counters, "istio_request_duration_milliseconds_bucket",
                   lambda lab: lab.get("destination_service") == service and lab.get("reporter") == "destination")
    routes = sorted({b["labels"].get("route", "") for b in buckets})
    if not buckets:
        return None
    out = []
    for route in routes:
        under = [b for b in buckets if b["labels"].get("route", "") == route and b["labels"]["le"] == threshold_ms]
        allb = [b for b in buckets if b["labels"].get("route", "") == route and b["labels"]["le"] == "+Inf"]
        if not under or not allb:
            continue
        u, a = adj_sum(under, n), adj_sum(allb, n)
        # good = under the threshold (clamped: buckets are noisy and can exceed +Inf per minute), bad = the rest
        bad = [max(a[t] - u[t], 0.0) for t in range(n)]
        good = [a[t] - bad[t] for t in range(n)]
        fired = ladder_scan(good, bad, gaps, n, objective, LATENCY_RULES)
        def frac(t, w, u=u, a=a):
            tot = increase(a, t, w)
            return min(increase(u, t, w) / tot, 1.0) if tot else None
        drop = next((t for t in range(WARMUP, n) if t not in gaps and (frac(t, 5) or 1) < objective - 0.05), None)
        out.append({"route": route, "threshold_ms": threshold_ms, "objective": objective, "rules": fired,
                    "fraction_last_30m": frac(n - 1, 30), "fraction_baseline_3d": frac(n - 1 - 120, 4320 - 120),
                    "degradation_onset_minute": drop,
                    "series": f'istio_request_duration_milliseconds_bucket{{destination_service="{service}",route="{route}",le="{threshold_ms}"}} / le="+Inf"'})
    return {"routes": out}


def merchants(counters: list[dict], n: int, gaps: set[int], objective: float) -> list[dict]:
    """One SLI per distinct merchant label (outcome=success good, anything else bad)."""
    series = pick(counters, "payments_requests_total", lambda lab: "merchant" in lab)
    out = []
    for m in sorted({s["labels"]["merchant"] for s in series}):
        good = adj_sum([s for s in series if s["labels"]["merchant"] == m and s["labels"].get("outcome") == "success"], n)
        bad = adj_sum([s for s in series if s["labels"]["merchant"] == m and s["labels"].get("outcome") != "success"], n)
        rules = ladder_scan(good, bad, gaps, n, objective, LADDER, min_total=lambda f: 1 / (f * (1 - objective)))
        b1h, bb, bt = burn(good, bad, n - 1, 60, objective)
        out.append({"merchant": m, "rules": rules, "last_1h": {"bad": int(bb), "total": int(bt), "burn": round(b1h, 1) if b1h is not None else None}})
    return out


def low_traffic_routes(counters: list[dict], service: str, n: int, gaps: set[int], objective: float) -> list[dict]:
    """Routes with their own request counters: tiers may fire only when the long window has enough requests
    that one failure alone cannot reach the factor (min = 1 / (factor x (1 - objective)))."""
    series = pick(counters, "istio_requests_total", lambda lab: lab.get("destination_service") == service and "route" in lab and lab.get("reporter") == "destination")
    out = []
    for route in sorted({s["labels"]["route"] for s in series}):
        good = adj_sum([s for s in series if s["labels"]["route"] == route and not is_5xx(s["labels"].get("response_code"))], n)
        bad = adj_sum([s for s in series if s["labels"]["route"] == route and is_5xx(s["labels"].get("response_code"))], n)
        guarded = ladder_scan(good, bad, gaps, n, objective, LADDER, min_total=lambda f: 1 / (f * (1 - objective)))
        unguarded = ladder_scan(good, bad, gaps, n, objective, LADDER)
        per_hour = increase(add(good, bad), n - 1, 4320) / 72
        out.append({"route": route, "requests_per_hour": round(per_hour, 1), "failures_3d": int(increase(bad, n - 1, 4320)),
                    "tiers_without_guard": [r["tier"] for r in unguarded if r["first_fired_minute"] is not None],
                    "tiers_with_guard": [r["tier"] for r in guarded if r["first_fired_minute"] is not None],
                    "suppressed": [r["suppressed_by_low_traffic"] | {"tier": r["tier"]} for r in guarded if r["suppressed_by_low_traffic"]]})
    return out


def evaluate(doc: dict, service: str, objective: float, latency_threshold_ms: str = "300", latency_objective: float = 0.99) -> dict:
    """Everything the console needs about one 72 h fixture: availability ladder, no-data alerts, latency, merchants, routes."""
    counters, window = doc["counters"], doc["window"]
    n = window["points"]
    gaps: set[int] = set()
    for c in counters:  # a minute is no-data when every series misses it (one alert per scrape, not per series)
        gaps |= cumulative(c["values"])[1]
    gaps = {t for t in gaps if all(c["values"][t] is None for c in counters)}
    resets = []
    for c in counters:
        if c.get("type") == "gauge":
            continue
        prev = None
        for t, v in enumerate(c["values"]):
            if v is not None and prev is not None and v < prev:
                resets.append({"minute": t, "at": minute_time(window, t), "series": c["name"], "labels": c["labels"], "before": prev, "after": v})
            if v is not None:
                prev = v
    av = availability(counters, service, n)
    good, bad = av["good"], av["bad"]
    tiers = ladder_scan(good, bad, gaps, n, objective, LADDER)
    windows_now = {}
    for name, w in WINDOWS.items():
        b, bc, tot = burn(good, bad, n - 1, w, objective)
        windows_now[name] = {"burn": round(b, 3) if b is not None else None, "bad": int(bc), "total": int(tot)}
    timeline = []
    for t in range(max(n - 240, 0), n):  # last 4 h, per minute, for the chart
        if t in gaps:
            timeline.append({"minute": t, "at": minute_time(window, t), "no_data": True})
            continue
        b5, _, _ = burn(good, bad, t, 5, objective)
        b60, _, _ = burn(good, bad, t, 60, objective)
        timeline.append({"minute": t, "at": minute_time(window, t), "burn_5m": round(b5, 2) if b5 is not None else None,
                         "burn_1h": round(b60, 2) if b60 is not None else None})
    total_3d = increase(good, n - 1, n) + increase(bad, n - 1, n)
    bad_3d = increase(bad, n - 1, n)
    return {
        "service": service, "objective": objective, "window": window, "points": n,
        "selectors": av["selectors"],
        "no_data_alerts": [{"from_minute": a, "to_minute": b, "from": minute_time(window, a), "to": minute_time(window, b),
                            "minutes": b - a + 1, "note": "scrape gap: SLI unknown, no burn tier evaluated, the next increase spans the gap"}
                           for a, b in gap_ranges(gaps)],
        "counter_resets": resets,
        "tiers": [r | {"first_fired_at": minute_time(window, r["first_fired_minute"]) if r["first_fired_minute"] is not None else None} for r in tiers],
        "windows_now": windows_now,
        "occurrences": {"bad": int(bad_3d), "total": int(total_3d), "sli": 1 - bad_3d / total_3d if total_3d else None,
                        "burn": round((bad_3d / total_3d) / (1 - objective), 3) if total_3d else None},
        "timeslices": timeslices(good, bad, gaps, n, objective),
        "budget_30d_share": round(bad_3d / ((1 - objective) * 10 * total_3d), 4) if total_3d else None,
        "budget_assumption": "30-day volume assumed to be 10x the 72 h volume (only 72 h of data exist)",
        "latency": latency(counters, service, n, gaps, latency_threshold_ms, latency_objective),
        "merchants": merchants(counters, n, gaps, objective),
        "low_traffic_routes": low_traffic_routes(counters, service, n, gaps, objective),
        "timeline": timeline,
        "_series": {"good": good, "bad": bad, "gaps": gaps},
    }


def openslo(service: str, objective: float) -> dict:
    """OpenSLO v1 export of the availability objective (R8 asks for OpenSLO or Prometheus rules)."""
    return {"apiVersion": "openslo/v1", "kind": "SLO", "metadata": {"name": f"{service}-availability"},
            "spec": {"service": service, "budgetingMethod": "Occurrences", "timeWindow": [{"duration": "30d", "isRolling": True}],
                     "objectives": [{"target": objective}],
                     "indicator": {"metadata": {"name": f"{service}-good-requests"}, "spec": {"ratioMetric": {
                         "good": {"metricSource": {"type": "Prometheus", "spec": {"query": f'sum(rate(istio_requests_total{{reporter="destination",destination_service="{service}",response_code!~"5.."}}[5m]))'}}},
                         "total": {"metricSource": {"type": "Prometheus", "spec": {"query": f'sum(rate(istio_requests_total{{reporter="destination",destination_service="{service}"}}[5m])) + sum(rate(istio_requests_total{{reporter="source",source_workload="{service}",response_code=~"5.."}}[5m]))'}}}}}}}}
