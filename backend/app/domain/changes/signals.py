"""Counter signals for change attribution (backend/app/domain/changes/signals.py): which 5xx/429 classes stepped
up (response code x response_flags x reporter) and which Envoy overflow counters moved with them (R10).

Flow:
  STEP 1: Turn every counter into a reset- and gap-safe running total (counters.running_total)
  STEP 2: Find failing classes: an error series whose rate stepped up from a quiet hour
  STEP 3: Measure the separating signatures (UO, UH, application 5xx at each reporter)
  STEP 4: Measure the overflow counters and the ejection gauge of the failing pool
"""

from __future__ import annotations

import re

from app.domain import classify, counters
from app.domain.changes import common

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# Envoy cluster overflow counters and the connectionPool field whose limit each one reports hitting.
OVERFLOW_COUNTERS = ("upstream_rq_pending_overflow", "upstream_cx_overflow", "upstream_rq_active_overflow")
FIELD_COUNTER = {
    "http1MaxPendingRequests": "upstream_rq_pending_overflow",
    "maxConnections": "upstream_cx_overflow",
    "http2MaxRequests": "upstream_rq_active_overflow",
    "maxRequests": "upstream_rq_active_overflow",
}
EJECTIONS_GAUGE = "outlier_detection_ejections_active"
# Labels that split one caller -> destination edge into parts; counting them too would double the edge.
BREAKDOWN_LABELS = ("pod", "route")
# Onset = first minute where a 5-minute rate is at least 1/min and 10x the hour before. The single payout 503
# (1 in 5 min) and the steady 500s (about 1-2/min all window) stay below it; a 0 -> 300/min step does not.
BASELINE_MINUTES = 60
STEP_MINUTES = 5
MIN_STEP_RATE = 1.0
STEP_FACTOR = 10.0
RATE_FLOOR = 0.1
BACKGROUND_SHARE = 0.05  # a failure class under 5% of the busiest class's per-minute rate is background noise
SUSTAINED_FACTOR = 3.0  # a real step: the rate after the onset is at least 3x the rate before it
# A failing class that is silent this many minutes and then grows again paused; it did not recover.
QUIET_MINUTES = 3


# --------------------------------------------------------------------
# SERIES ARITHMETIC (reset- and gap-safe, via counters.running_total)
# --------------------------------------------------------------------


def find_gauge_gaps(values: list) -> set[int]:
    """Return the minutes where a gauge has no sample."""
    gaps: set[int] = set()
    for minute, value in enumerate(values):
        if value is None:
            gaps.add(minute)
    return gaps


def build_series_table(bundle: dict) -> list[dict]:
    """Return every counter series with its running total (gauges keep raw values) and its gap minutes."""
    table: list[dict] = []
    for series in bundle.get("counters", []):
        entry = dict(series)
        if series["type"] == "gauge":
            entry["totals"] = None
            entry["gaps"] = find_gauge_gaps(series["values"])
        else:
            entry["totals"], entry["gaps"] = counters.running_total(series["values"])
        table.append(entry)
    return table


def find_first_growth(totals: list[float], first: int, last: int) -> int | None:
    """Return the first minute in [first, last] where the running total grew."""
    for minute in range(max(first, 1), last + 1):
        if totals[minute] > totals[minute - 1]:
            return minute
    return None


def find_last_growth(totals: list[float]) -> int | None:
    """Return the last minute where the running total grew."""
    for minute in range(len(totals) - 1, 0, -1):
        if totals[minute] > totals[minute - 1]:
            return minute
    return None


def find_step_onset(totals: list[float]) -> int | None:
    """Return the first minute where the rate steps up from a quiet hour (see the constants), or None."""
    last = len(totals) - 1
    for minute in range(BASELINE_MINUTES + 1, last + 1):
        step_end = min(minute + STEP_MINUTES - 1, last)
        step_rate = (totals[step_end] - totals[minute - 1]) / (step_end - minute + 1)
        if step_rate < MIN_STEP_RATE:
            continue
        baseline = (totals[minute - 1] - totals[minute - 1 - BASELINE_MINUTES]) / BASELINE_MINUTES
        if step_rate >= STEP_FACTOR * max(baseline, RATE_FLOOR):
            return find_first_growth(totals, minute, step_end)
    return None


def is_steady_background(totals: list[float], onset: int) -> bool:
    """Return True when a series ran at about the same rate before its step onset as after it.

    Steady background errors (a few application 500s a minute for all 72 h) can show a 5-minute burst after a quiet
    hour by chance; that is noise, not an incident: the rate after the onset must be SUSTAINED_FACTOR times the rate
    before it."""
    last = len(totals) - 1
    if onset <= 1 or onset > last:
        return False
    before = increase_between(totals, 1, onset - 1) / (onset - 1)
    after = increase_between(totals, onset, last) / (last - onset + 1)
    return before > 0 and after < SUSTAINED_FACTOR * before


def increase_between(totals: list[float], first: int, last: int) -> float:
    """Return how much a running total grew over minutes [first, last] (indexes clipped to the series)."""
    if not totals:
        return 0.0
    last = min(max(last, 0), len(totals) - 1)
    first = min(max(first, 1), len(totals))
    return totals[last] - totals[first - 1]


def gauge_max_between(values: list, first: int, last: int) -> float:
    """Return the highest gauge sample over minutes [first, last] (missing samples skipped)."""
    highest = 0.0
    for value in values[first : last + 1]:
        if value is not None and value > highest:
            highest = value
    return highest


def find_gap_ranges(table: list[dict], window: dict) -> list[dict]:
    """Return each run of minutes where any series missed a scrape, with its real times."""
    minutes: set[int] = set()
    for series in table:
        minutes |= series["gaps"]
    ranges: list[dict] = []
    for minute in sorted(minutes):
        if ranges and ranges[-1]["to_minute"] == minute - 1:
            ranges[-1]["to_minute"] = minute
            continue
        ranges.append({"from_minute": minute, "to_minute": minute})
    for item in ranges:
        item["from"] = common.format_minute(window, item["from_minute"])
        item["to"] = common.format_minute(window, item["to_minute"])
        item["minutes"] = item["to_minute"] - item["from_minute"] + 1
    return ranges


# --------------------------------------------------------------------
# FAILURE CLASSES (response code x response_flags x reporter)
# --------------------------------------------------------------------


def is_edge_error_series(series: dict) -> bool:
    """Return True for a 5xx or 429 request counter of a whole edge (has a reporter, no pod/route split)."""
    labels = series["labels"]
    if series["type"] == "gauge" or "reporter" not in labels:
        return False
    for key in BREAKDOWN_LABELS:
        if key in labels:
            return False
    code = str(labels.get("response_code", ""))
    return code.startswith("5") or code == "429"


def add_series_to_class(entry: dict, series: dict, onset: int) -> None:
    """Add one failing series to its class: reporter counts, callers, onset and last growth."""
    labels = series["labels"]
    totals = series["totals"]
    grown = increase_between(totals, onset, len(totals) - 1)
    reporter = labels["reporter"]
    entry["by_reporter"][reporter] = entry["by_reporter"].get(reporter, 0.0) + grown
    entry["total"] += grown
    entry["series_ids"].append(series["id"])
    caller = labels.get("source_workload")
    if caller:
        entry["callers"][caller] = entry["callers"].get(caller, 0.0) + grown
    if entry["onset"] is None or onset < entry["onset"]:
        entry["onset"] = onset
    last = find_last_growth(totals)
    if last is not None and (entry["last_growth"] is None or last > entry["last_growth"]):
        entry["last_growth"] = last


def read_class_order(entry: dict) -> tuple[int, float, str]:
    """Return the sort key of a failure class: earliest onset first, then the larger count."""
    return (entry["onset"], -entry["total"], entry["flag"])


def read_class_rate(entry: dict, points: int) -> float:
    """Return a class's errors per minute since its onset."""
    return entry["total"] / max(1, points - entry["onset"])


def order_failure_classes(classes: list[dict], points: int) -> list[dict]:
    """Return the classes earliest onset first, background classes last.

    A class whose error rate since its onset is under BACKGROUND_SHARE of the busiest class's rate is background
    noise (a few application errors over hours), not the incident, so an early but tiny class cannot hide it."""
    if not classes:
        return []
    top = max(read_class_rate(c, points) for c in classes)
    return sorted(classes, key=lambda c: (read_class_rate(c, points) < BACKGROUND_SHARE * top, *read_class_order(c)))


def new_failure_class(key: tuple) -> dict:
    """Return an empty failure class for (code, flags, destination)."""
    return {
        "code": key[0], "flag": key[1], "destination": key[2], "onset": None, "last_growth": None,
        "total": 0.0, "by_reporter": {}, "callers": {}, "series_ids": [],
    }


def find_failure_classes(table: list[dict]) -> list[dict]:
    """Return the failing (code, flags, destination) classes whose rate stepped up, earliest onset first,
    background-rate classes last."""
    classes: dict[tuple, dict] = {}
    points = 0
    for series in table:
        if not is_edge_error_series(series):
            continue
        onset = find_step_onset(series["totals"])
        if onset is None or is_steady_background(series["totals"], onset):
            continue
        labels = series["labels"]
        key = (str(labels.get("response_code")), labels.get("response_flags", "-"), labels.get("destination_service"))
        if key not in classes:
            classes[key] = new_failure_class(key)
        add_series_to_class(classes[key], series, onset)
        points = max(points, len(series["totals"]))
    return order_failure_classes(list(classes.values()), points)


def sum_class_totals(table: list[dict], entry: dict) -> list[float]:
    """Return the summed running total of every series in one failure class."""
    totals_list: list[list[float]] = []
    for series in table:
        if series["id"] in entry["series_ids"]:
            totals_list.append(series["totals"])
    return counters.add_totals(*totals_list)


def find_quiet_stretches(totals: list[float], first: int, last: int) -> list[tuple[int, int]]:
    """Return runs of at least QUIET_MINUTES without growth that end in growth again, within [first, last].

    Errors that stop and come back are one incident with a pause (an out-of-band fix undone by GitOps)."""
    stretches: list[tuple[int, int]] = []
    start: int | None = None
    for minute in range(max(first, 1), last + 1):
        if totals[minute] <= totals[minute - 1]:
            if start is None:
                start = minute
            continue
        if start is not None and minute - start >= QUIET_MINUTES:
            stretches.append((start, minute - 1))
        start = None
    return stretches


# --------------------------------------------------------------------
# SIGNATURES (what separates local overflow, no healthy upstream and an application 5xx)
# --------------------------------------------------------------------


def sum_edge_errors(table: list[dict], destination: str | None, flag: str, side: str, span: tuple[int, int]) -> float:
    """Return 5xx/429 growth to a destination with one flag, at the proxy side (source/waypoint) or destination."""
    total = 0.0
    for series in table:
        if not is_edge_error_series(series):
            continue
        labels = series["labels"]
        if destination and labels.get("destination_service") != destination:
            continue
        if labels.get("response_flags", "-") != flag:
            continue
        at_destination = labels["reporter"] == "destination"
        if (side == "destination") != at_destination:
            continue
        total += increase_between(series["totals"], span[0], span[1])
    return total


def measure_signatures(table: list[dict], destination: str | None, span: tuple[int, int]) -> dict:
    """Return the four counts that separate local overflow, no healthy upstream and a genuine application 5xx."""
    return {
        "uo": sum_edge_errors(table, destination, "UO", "proxy", span),
        "uh": sum_edge_errors(table, destination, "UH", "proxy", span),
        "app_source": sum_edge_errors(table, destination, "-", "proxy", span),
        "app_destination": sum_edge_errors(table, destination, "-", "destination", span),
    }


def find_caller(table: list[dict], destination: str) -> str | None:
    """Return the workload that calls a destination, from the cluster series or the source-side request series."""
    for series in table:
        labels = series["labels"]
        cluster = classify.normalise_service(labels.get("cluster"))
        if cluster == destination and labels.get("workload"):
            return labels["workload"]
        if labels.get("destination_service") == destination and labels.get("source_workload"):
            return labels["source_workload"]
    return None


# --------------------------------------------------------------------
# OVERFLOW COUNTERS (the mechanism behind UO / UH)
# --------------------------------------------------------------------


def read_matcher_patterns(context: dict) -> list[str] | None:
    """Return proxyStatsMatcher.inclusionRegexps, or None when the context does not state the matcher."""
    matcher = context.get("proxy_stats_matcher")
    if not matcher:
        return None
    return list(matcher.get("inclusionRegexps") or [])


def matcher_includes(context: dict, counter_name: str) -> bool | None:
    """Return True when proxyStatsMatcher exports this counter (Istio trims Envoy cluster stats otherwise),
    None when the context does not state the matcher."""
    patterns = read_matcher_patterns(context)
    if patterns is None:
        return None
    for pattern in patterns:
        if re.fullmatch(pattern, counter_name):
            return True
    return False


def find_cluster_series(table: list[dict], suffix: str, destination: str | None, proxy: str | None) -> list[dict]:
    """Return Envoy cluster series of one counter toward a destination (and from the proxy when labelled)."""
    found: list[dict] = []
    for series in table:
        if not series["name"].endswith(suffix):
            continue
        labels = series["labels"]
        if destination and classify.normalise_service(labels.get("cluster")) != destination:
            continue
        if proxy and labels.get("workload") and labels["workload"] != proxy:
            continue
        found.append(series)
    return found


def read_series_ids(found: list[dict]) -> list[str]:
    """Return the ids of a list of series."""
    ids: list[str] = []
    for series in found:
        ids.append(series["id"])
    return ids


def find_counter_onset(found: list[dict]) -> int | None:
    """Return the earliest step onset among counter series (gauges have no running total and are skipped)."""
    first: int | None = None
    for series in found:
        if series["type"] == "gauge":
            continue
        onset = find_step_onset(series["totals"])
        if onset is not None and (first is None or onset < first):
            first = onset
    return first


def measure_overflow(table: list[dict], ctx: dict, span: tuple[int, int]) -> list[dict]:
    """Return each overflow counter and the ejection gauge of the proxy that enforces the pool (the caller's
    sidecar, or the shared waypoint in ambient mode): present?, growth over the span, first step, ids."""
    proxy = ctx.get("proxy") or ctx["caller"]
    measured: list[dict] = []
    for suffix in OVERFLOW_COUNTERS + (EJECTIONS_GAUGE,):
        found = find_cluster_series(table, suffix, ctx["destination"], proxy)
        value = 0.0
        for series in found:
            if series["type"] == "gauge":
                value = max(value, gauge_max_between(series["values"], span[0], span[1]))
            else:
                value += increase_between(series["totals"], span[0], span[1])
        measured.append({
            "counter": suffix, "present": bool(found), "value": value, "first_minute": find_counter_onset(found),
            "exported": matcher_includes(ctx["context"], suffix), "ids": read_series_ids(found),
        })
    return measured


def describe_absent(item: dict) -> str:
    """Return why a counter has no series: trimmed by proxyStatsMatcher, or simply not in the data."""
    if item["exported"] is False:
        return f'{item["counter"]} not exported (proxyStatsMatcher)'
    return f'{item["counter"]} has no series'


def read_overflow(overflow: list[dict], suffix: str) -> dict | None:
    """Return one measured overflow counter by name."""
    for item in overflow:
        if item["counter"] == suffix:
            return item
    return None


def format_overflow(overflow: list[dict]) -> str:
    """Return 'upstream_cx_overflow +10,134, ...'; a counter with no series is named as missing, never as 0."""
    parts: list[str] = []
    for item in overflow:
        if not item["present"]:
            parts.append(describe_absent(item))
            continue
        sign = "max " if item["counter"] == EJECTIONS_GAUGE else "+"
        parts.append(f'{item["counter"]} {sign}{common.format_count(item["value"])}')
    return ", ".join(parts)


# --------------------------------------------------------------------
# LOAD (for a latent limit: has the lowered limit met peak load yet?)
# --------------------------------------------------------------------


def collect_load_totals(table: list[dict], caller: str | None) -> tuple[list[list[float]], set[int]]:
    """Return the running totals of every whole-edge request series into a service, and their gap minutes."""
    totals_list: list[list[float]] = []
    gaps: set[int] = set()
    for series in table:
        labels = series["labels"]
        if series["type"] == "gauge" or labels.get("destination_service") != caller:
            continue
        if labels.get("reporter") != "destination" or "pod" in labels or "route" in labels:
            continue
        totals_list.append(series["totals"])
        gaps |= series["gaps"]
    return totals_list, gaps


def measure_load_peaks(table: list[dict], caller: str | None, minute: int) -> dict | None:
    """Return the caller's busiest 5-minute request rate before and since a minute, with the earlier peak's time."""
    totals_list, gaps = collect_load_totals(table, caller)
    if not totals_list:
        return None
    totals = counters.add_totals(*totals_list)
    peaks = {"before": 0.0, "before_minute": None, "since": 0.0}
    for end in range(STEP_MINUTES, len(totals)):
        # A window edge inside a scrape gap reads a flat total and over-counts the window (J showed 8,367/min).
        if end in gaps or end - STEP_MINUTES in gaps:
            continue
        rate = (totals[end] - totals[end - STEP_MINUTES]) / STEP_MINUTES
        side = "since" if end - STEP_MINUTES >= minute else "before"
        if rate > peaks[side]:
            peaks[side] = rate
            if side == "before":
                peaks["before_minute"] = end
    return peaks
