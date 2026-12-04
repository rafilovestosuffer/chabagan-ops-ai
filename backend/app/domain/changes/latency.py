"""Latency degradation from histograms (backend/app/domain/changes/latency.py): which bucket's share of requests
fell, by how much and since when, so a slow edge is found even when no request fails (gray failure, queueing).

Flow:
  STEP 1: Group bucket series into histograms (labels without 'le') with their _count or +Inf series
  STEP 2: Compare each bucket's share in the last 30 minutes with the history before the last 3 hours
  STEP 3: Find the onset: the first minute whose own share and 5-minute share are both below the limit
"""

from __future__ import annotations

from app.domain.changes import common, signals

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# Share of requests within a bucket, last 30 minutes vs the history before the last 3 hours.
LATENCY_RECENT = 30
LATENCY_GUARD = 180
LATENCY_DROP = 0.10


# --------------------------------------------------------------------
# HISTOGRAMS (shares, not monotone buckets)
# --------------------------------------------------------------------


def group_histograms(table: list[dict]) -> list[dict]:
    """Return histograms as {labels, buckets [(le, series)], count series} grouped by labels without 'le'."""
    groups: dict[str, dict] = {}
    for series in table:
        if not series["name"].endswith("_bucket") or "le" not in series["labels"]:
            continue
        labels = dict(series["labels"])
        le = labels.pop("le")
        base = series["name"][: -len("_bucket")]
        key = base + repr(sorted(labels.items()))
        group = groups.setdefault(key, {"base": base, "labels": labels, "buckets": [], "count": None})
        group["buckets"].append((le, series))
    for group in groups.values():
        for series in table:
            if series["name"] == group["base"] + "_count" and series["labels"] == group["labels"]:
                group["count"] = series
    return list(groups.values())


def find_inf_bucket(group: dict) -> dict | None:
    """Return the +Inf bucket, used as the request count when no _count series exists."""
    for le, series in group["buckets"]:
        if str(le).lower() in ("+inf", "inf"):
            return series
    return None


def compute_share(bucket: list[float], whole: list[float], first: int, last: int) -> float | None:
    """Return the share of requests inside one bucket over minutes [first, last]."""
    part = signals.increase_between(bucket, first, last)
    return common.clamp_share(part, signals.increase_between(whole, first, last))


def find_share_onset(bucket: list[float], whole: list[float], limit: float, first: int) -> int | None:
    """Return the first minute from `first` whose own share and 5-minute share are both below `limit`.

    The minute itself must be low too: a window that only ends in the slow period puts the onset early."""
    last = len(bucket) - 1
    for minute in range(max(first, 1), last - signals.STEP_MINUTES + 2):
        window_share = compute_share(bucket, whole, minute, minute + signals.STEP_MINUTES - 1)
        minute_share = compute_share(bucket, whole, minute, minute)
        if window_share is None or minute_share is None:
            continue
        if window_share < limit and minute_share < limit:
            return minute
    return None


def find_biggest_drop(group: dict, whole_series: dict, points: int) -> dict | None:
    """Return the bucket whose share dropped most between the history and the last 30 minutes."""
    whole = whole_series["totals"]
    best: dict | None = None
    for le, series in group["buckets"]:
        if common.to_number(le) is None:
            continue
        baseline = compute_share(series["totals"], whole, 1, points - LATENCY_GUARD)
        recent = compute_share(series["totals"], whole, points - LATENCY_RECENT, points - 1)
        if baseline is None or recent is None:
            continue
        if best is None or baseline - recent > best["drop"]:
            best = {"le": le, "baseline_share": baseline, "recent_share": recent, "drop": baseline - recent,
                    "series_ids": [series["id"], whole_series["id"]], "bucket_totals": series["totals"]}
    return best


def measure_histogram(group: dict, points: int) -> dict | None:
    """Return the bucket whose share dropped most (last 30 min vs history), or None if none dropped enough."""
    whole_series = group["count"] or find_inf_bucket(group)
    if whole_series is None:
        return None
    best = find_biggest_drop(group, whole_series, points)
    if best is None or best["drop"] < LATENCY_DROP:
        return None
    limit = best["baseline_share"] - LATENCY_DROP
    bucket_totals = best.pop("bucket_totals")
    best["onset"] = find_share_onset(bucket_totals, whole_series["totals"], limit, points - LATENCY_GUARD)
    best["labels"] = group["labels"]
    return best


def find_latency_degradation(table: list[dict], points: int) -> dict | None:
    """Return the histogram with the largest latency-share drop, or None."""
    best: dict | None = None
    for group in group_histograms(table):
        result = measure_histogram(group, points)
        if result and (best is None or result["drop"] > best["drop"]):
            best = result
    return best
