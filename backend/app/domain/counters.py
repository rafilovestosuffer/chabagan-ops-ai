"""Reset-safe arithmetic on 1-minute cumulative counters (R8): pick a series by its labels, turn raw samples into a
running total that survives counter resets and missed scrapes, and read the increase over any window."""

from __future__ import annotations

import math


def select(counters: list[dict], name: str, labels: dict | None = None, without: tuple[str, ...] = ()) -> list[dict]:
    """Series with this metric name whose labels contain every pair in `labels` and none of the keys in `without`.

    Series are matched by label content, never by list position: the position changes between fixture variants."""
    wanted = labels or {}
    found = []
    for series in counters:
        if series.get("name") != name:
            continue
        have = series.get("labels") or {}
        if any(have.get(key) != value for key, value in wanted.items()):
            continue
        if any(key in have for key in without):
            continue
        found.append(series)
    return found


def is_readable(value: object) -> bool:
    """Return True for a usable cumulative sample: a finite number of 0 or more (a counter is never negative)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return math.isfinite(value) and value >= 0


def running_total(values: list) -> tuple[list[float], set[int]]:
    """Turn raw cumulative samples into a running total that only ever grows. Returns (totals, gap minutes).

    A sample lower than the one before means the process restarted and the counter began again at 0, so the new
    sample itself is the increase. A missing sample (None) is a missed scrape: the total stays flat there and the
    next real sample carries the whole increase, instead of treating None as 0 (which would look like a reset)."""
    totals: list[float] = []
    gaps: set[int] = set()
    total = 0.0
    previous = None
    for minute, value in enumerate(values):
        if not is_readable(value):
            value = None  # unreadable sample (string, NaN, negative): a missed scrape, never a number we invent
        if value is None:
            gaps.add(minute)
            totals.append(total)
            continue
        if previous is not None:
            step = value - previous if value >= previous else value
            total += step
        previous = value
        totals.append(total)
    return totals, gaps


def add_totals(*series_totals: list[float]) -> list[float]:
    """Element-wise sum of running totals of the same length (for example every bad series of one SLI)."""
    if not series_totals:
        return []
    return [sum(values) for values in zip(*series_totals)]


def totals_of(series_list: list[dict], points: int) -> tuple[list[float], set[int]]:
    """Summed running total of several series, plus every minute where any of them missed a scrape."""
    if not series_list:
        return [0.0] * points, set()
    all_totals = []
    gaps: set[int] = set()
    for series in series_list:
        values = list(series.get("values") or [])
        # A series that ends early has missed its last scrapes: those minutes are gaps, not the end of the data.
        values += [None] * (points - len(values))
        totals, series_gaps = running_total(values)
        all_totals.append(totals)
        gaps |= series_gaps
    return add_totals(*all_totals), gaps


def increase(totals: list[float], minute: int, window_minutes: int, gaps: set[int] | None = None) -> float:
    """How much the running total grew in the `window_minutes` ending at `minute` (clipped at the first sample).

    When the window starts inside a scrape gap, it starts at the first real sample instead: the jump at that sample
    holds growth from before the window (a 1000-minute gap would otherwise pour 1000 minutes into a 1 h window)."""
    start = max(0, minute - window_minutes)
    if gaps:
        while start < minute and start in gaps:
            start += 1
    return totals[minute] - totals[start]


def first_increase(totals: list[float]) -> int | None:
    """First minute at which the running total grew, or None if it never did."""
    for minute in range(1, len(totals)):
        if totals[minute] > totals[minute - 1]:
            return minute
    return None
