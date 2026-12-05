"""Shared helpers for change attribution (backend/app/domain/changes/common.py): window minutes, numbers and
counter arithmetic that every other module of the package uses.

Flow:
  STEP 1: Convert between ISO times and window point indexes (point i = window start + i steps)
  STEP 2: Read numbers safely (limit values, counter growth, shares, gauges)
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

# --------------------------------------------------------------------
# WINDOW TIME
# --------------------------------------------------------------------


def parse_time(value: str | None) -> datetime | None:
    """Return an ISO time as a datetime, or None (also for an unreadable time: the intake records that gap)."""
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def instant(value: str | None) -> float:
    """Return an ISO time as seconds since the epoch, for comparing and sorting times.

    Times must never be compared as text: '2026-12-02T19:50:00Z' and '2026-12-03T01:50:00+06:00' are the same
    instant but sort apart. A missing or unreadable time sorts first (as an empty string did); a time without an
    offset is read as UTC (the intake has already given Part I times the window's offset)."""
    moment = parse_time(value)
    if moment is None:
        return float("-inf")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp()


def minute_of(window: dict, value: str | None) -> int | None:
    """Return the window point index of an ISO time (point i = start + i steps)."""
    moment = parse_time(value)
    if moment is None:
        return None
    start = parse_time(window.get("start"))
    if start is None:
        return None
    if (moment.tzinfo is None) != (start.tzinfo is None):
        moment = moment.replace(tzinfo=start.tzinfo)
    return int((moment - start).total_seconds() // window["step_seconds"])


def format_minute(window: dict, minute: int | None) -> str | None:
    """Return the ISO time of a window point index."""
    if minute is None:
        return None
    start = datetime.fromisoformat(window["start"])
    return (start + timedelta(seconds=minute * window["step_seconds"])).isoformat()


def format_time_of_day(value: str | None) -> str | None:
    """Return the wall-clock HH:MM of an ISO time, for short sentences."""
    moment = parse_time(value)
    if moment is None:
        return None
    return moment.strftime("%H:%M")


# --------------------------------------------------------------------
# NUMBERS
# --------------------------------------------------------------------


def to_number(value: object) -> float | None:
    """Return a limit value as a number, or None when it is not numeric."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_count(value: float | None) -> str:
    """Return a counter increase as a whole number with thousands separators."""
    if value is None or not math.isfinite(value):
        return "0"
    return f"{round(value):,}"


def clamp_share(part: float, whole: float) -> float | None:
    """Return part/whole clamped to [0, 1]: histogram buckets carry independent noise and can exceed +Inf."""
    if whole <= 0:
        return None
    return max(0.0, min(1.0, part / whole))


def read_last_gauge(values: list) -> float | None:
    """Return the last non-missing sample of a gauge."""
    for value in reversed(values):
        if value is not None:
            return value
    return None


def count_resets(values: list) -> int:
    """Return how many times a cumulative counter dropped (a process restart)."""
    resets = 0
    previous = None
    for value in values:
        if value is None:
            continue
        if previous is not None and value < previous:
            resets += 1
        previous = value
    return resets


def drop_empty(items: list[dict | None]) -> list[dict]:
    """Return the items that are not None (evidence links that resolved to a record)."""
    kept: list[dict] = []
    for item in items:
        if item is not None:
            kept.append(item)
    return kept
