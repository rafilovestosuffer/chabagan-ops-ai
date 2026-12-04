"""Change attribution for the 72 h scenarios (backend/app/domain/changes.py): classify 5xx/429 by response_flags x
reporter, search all four change sources and rank candidates by mechanism, never by recency (R10, R9 evidence)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from app.domain import classify, counters

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# The four change sources R10 names; a source with no events is still listed as searched with 0 records.
SOURCES = ("git", "gitops", "k8s_audit", "feature_flag")
# Kubernetes audit verbs that read and change nothing (trap in K: the audit 'get' is not a change).
READ_VERBS = {"get", "list", "watch"}
# Objects the mesh enforces; a change to one of these cannot make a destination answer 5xx itself.
MESH_KINDS = {"DestinationRule", "VirtualService", "EnvoyFilter", "Sidecar", "PeerAuthentication", "Gateway"}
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
# Latency: share of requests within a bucket, last 30 minutes vs the history before the last 3 hours.
LATENCY_RECENT = 30
LATENCY_GUARD = 180
LATENCY_DROP = 0.10
# Alerts that fire within this many minutes of the first one belong to the same storm (O: 15 in one minute).
ALERT_GROUP_MINUTES = 10
# OpenTelemetry semantic-convention keys that name a dependency in a log or span (L: db.system=postgresql).
DEPENDENCY_KEYS = ("db.system", "messaging.system", "rpc.system", "peer.service")
# Suffixes dropped to get a service's stem, so 'ledger-limits' and 'ledger.strict-idempotency' reach ledger-service.
SERVICE_SUFFIXES = ("-service", "-svc", "-api", "-server")
MATCH_SCORE = {"exact": 4, "latent": 3, "object": 3, "unverifiable": 2, "contradicted": 1}
UNKNOWN_WORDS = {"", "unknown", "none", "null", "n/a"}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def parse_time(value: str | None) -> datetime | None:
    """Return an ISO time as a datetime, or None."""
    return datetime.fromisoformat(value) if value else None


def minute_of(window: dict, value: str | None) -> int | None:
    """Return the window point index of an ISO time (point i = start + i steps)."""
    moment = parse_time(value)
    if moment is None:
        return None
    start = datetime.fromisoformat(window["start"])
    return int((moment - start).total_seconds() // window["step_seconds"])


def format_minute(window: dict, minute: int | None) -> str | None:
    """Return the ISO time of a window point index."""
    if minute is None:
        return None
    start = datetime.fromisoformat(window["start"])
    return (start + timedelta(seconds=minute * window["step_seconds"])).isoformat()


def to_number(value: object) -> float | None:
    """Return a limit value as a number, or None when it is not numeric."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_count(value: float | None) -> str:
    """Return a counter increase as a whole number with thousands separators."""
    return f"{round(value or 0):,}"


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


def service_stem(service: str) -> str:
    """Return a service name without its generic suffix ('ledger-service' -> 'ledger')."""
    for suffix in SERVICE_SUFFIXES:
        if service.endswith(suffix) and len(service) > len(suffix):
            return service[: -len(suffix)]
    return service


def names_service(target: str, service: str, exact: bool) -> bool:
    """Return True when a change target names a service: exactly for mesh objects, by stem for app config."""
    if target == service:
        return True
    if exact:
        return False
    stem = service_stem(service)
    return target == stem or target.startswith((stem + "-", stem + "."))


def is_unknown_value(value: object) -> bool:
    """Return True for a missing value or a placeholder such as 'unknown' (rewritten history in P)."""
    if value is None:
        return True
    return str(value).strip().lower() in UNKNOWN_WORDS


# --------------------------------------------------------------------
# PRINCIPALS (author, merger, bot, service account)
# --------------------------------------------------------------------

def split_name_tokens(name: str) -> list[str]:
    """Return the lower-case words of an identity's local part ('ci-bot@x' -> ['ci', 'bot'])."""
    local = name.lower().split("@")[0]
    return [token for token in re.split(r"[-_.\[\]\s+]+", local) if token]


def is_machine_identifier(name: str) -> bool:
    """Return True for a lower-case hyphenated id with no '@' (a console or controller, such as 'auto-sync')."""
    if "@" in name or " " in name or name != name.lower():
        return False
    return "-" in name or ":" in name


def classify_principal(name: str | None) -> str:
    """Return human | bot | service_account | unknown for an author, merger or actor, from the name's pattern."""
    if is_unknown_value(name) or str(name).lower().startswith("unknown"):
        return "unknown"
    text = str(name).strip()
    if text.lower().startswith("system:serviceaccount:"):
        return "service_account"
    if "[bot]" in text.lower() or "bot" in split_name_tokens(text):
        return "bot"
    if "@" in text:
        return "human"
    if is_machine_identifier(text):
        return "service_account"
    # A team name (all capitals) or a bare word does not say which person or system acted.
    return "unknown"


# --------------------------------------------------------------------
# SERIES ARITHMETIC (reset- and gap-safe, via counters.running_total)
# --------------------------------------------------------------------

def build_series_table(bundle: dict) -> list[dict]:
    """Return every counter series with its running total (gauges keep raw values) and its gap minutes."""
    table: list[dict] = []
    for series in bundle.get("counters", []):
        entry = dict(series)
        if series["type"] == "gauge":
            entry["totals"] = None
            entry["gaps"] = {minute for minute, value in enumerate(series["values"]) if value is None}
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


def increase_between(totals: list[float], first: int, last: int) -> float:
    """Return how much a running total grew over minutes [first, last]."""
    return totals[last] - totals[max(first, 1) - 1]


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
        item["from"] = format_minute(window, item["from_minute"])
        item["to"] = format_minute(window, item["to_minute"])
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


def find_failure_classes(table: list[dict]) -> list[dict]:
    """Return the failing (code, flags, destination) classes whose rate stepped up, earliest onset first."""
    classes: dict[tuple, dict] = {}
    for series in table:
        if not is_edge_error_series(series):
            continue
        onset = find_step_onset(series["totals"])
        if onset is None:
            continue
        labels = series["labels"]
        key = (str(labels.get("response_code")), labels.get("response_flags", "-"), labels.get("destination_service"))
        if key not in classes:
            classes[key] = {
                "code": key[0], "flag": key[1], "destination": key[2], "onset": None, "last_growth": None,
                "total": 0.0, "by_reporter": {}, "callers": {}, "series_ids": [],
            }
        add_series_to_class(classes[key], series, onset)
    return sorted(classes.values(), key=read_class_order)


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

def matcher_includes(context: dict, counter_name: str) -> bool:
    """Return True when proxyStatsMatcher exports this counter (Istio trims Envoy cluster stats otherwise)."""
    patterns = ((context.get("proxy_stats_matcher") or {}).get("inclusionRegexps")) or []
    for pattern in patterns:
        if re.fullmatch(pattern, counter_name):
            return True
    return False


def find_cluster_series(table: list[dict], suffix: str, destination: str | None, caller: str | None) -> list[dict]:
    """Return Envoy cluster series of one counter toward a destination (and from the caller when labelled)."""
    found: list[dict] = []
    for series in table:
        if not series["name"].endswith(suffix):
            continue
        labels = series["labels"]
        if destination and classify.normalise_service(labels.get("cluster")) != destination:
            continue
        if caller and labels.get("workload") and labels["workload"] != caller:
            continue
        found.append(series)
    return found


def measure_overflow(table: list[dict], ctx: dict, span: tuple[int, int]) -> list[dict]:
    """Return each overflow counter and the ejection gauge toward the destination: present?, growth, ids."""
    measured: list[dict] = []
    for suffix in OVERFLOW_COUNTERS + (EJECTIONS_GAUGE,):
        found = find_cluster_series(table, suffix, ctx["destination"], ctx["caller"])
        value = 0.0
        for series in found:
            if series["type"] == "gauge":
                value = max(value, gauge_max_between(series["values"], span[0], span[1]))
            else:
                value += increase_between(series["totals"], span[0], span[1])
        measured.append({
            "counter": suffix, "present": bool(found), "value": value,
            "exported": matcher_includes(ctx["context"], suffix), "ids": [series["id"] for series in found],
        })
    return measured


def read_overflow(overflow: list[dict], suffix: str) -> dict | None:
    """Return one measured overflow counter by name."""
    for item in overflow:
        if item["counter"] == suffix:
            return item
    return None


def format_overflow(overflow: list[dict]) -> str:
    """Return 'upstream_cx_overflow +10,134, ...' with 'not exported' for counters the matcher trims."""
    parts: list[str] = []
    for item in overflow:
        if not item["present"]:
            parts.append(f'{item["counter"]} not exported')
            continue
        sign = "max " if item["counter"] == EJECTIONS_GAUGE else "+"
        parts.append(f'{item["counter"]} {sign}{format_count(item["value"])}')
    return ", ".join(parts)


# --------------------------------------------------------------------
# LATENCY (histogram shares, not monotone buckets)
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


def compute_share(bucket: list[float], whole: list[float], first: int, last: int) -> float | None:
    """Return the share of requests inside one bucket over minutes [first, last]."""
    return clamp_share(increase_between(bucket, first, last), increase_between(whole, first, last))


def find_share_onset(bucket: list[float], whole: list[float], limit: float, first: int) -> int | None:
    """Return the first minute from `first` whose own share and 5-minute share are both below `limit`.

    The minute itself must be low too: a window that only ends in the slow period puts the onset early."""
    last = len(bucket) - 1
    for minute in range(max(first, 1), last - STEP_MINUTES + 2):
        window_share = compute_share(bucket, whole, minute, minute + STEP_MINUTES - 1)
        minute_share = compute_share(bucket, whole, minute, minute)
        if window_share is None or minute_share is None:
            continue
        if window_share < limit and minute_share < limit:
            return minute
    return None


def measure_histogram(group: dict, points: int) -> dict | None:
    """Return the bucket whose share dropped most (last 30 min vs history), or None if none dropped enough."""
    whole_series = group["count"] or find_inf_bucket(group)
    if whole_series is None:
        return None
    whole = whole_series["totals"]
    best: dict | None = None
    for le, series in group["buckets"]:
        if to_number(le) is None:
            continue
        baseline = compute_share(series["totals"], whole, 1, points - LATENCY_GUARD)
        recent = compute_share(series["totals"], whole, points - LATENCY_RECENT, points - 1)
        if baseline is None or recent is None:
            continue
        if best is None or baseline - recent > best["drop"]:
            best = {"le": le, "baseline_share": baseline, "recent_share": recent, "drop": baseline - recent,
                    "series_ids": [series["id"], whole_series["id"]], "bucket_totals": series["totals"]}
    if best is None or best["drop"] < LATENCY_DROP:
        return None
    limit = best["baseline_share"] - LATENCY_DROP
    best["onset"] = find_share_onset(best.pop("bucket_totals"), whole, limit, points - LATENCY_GUARD)
    best["labels"] = group["labels"]
    return best


def find_inf_bucket(group: dict) -> dict | None:
    """Return the +Inf bucket, used as the request count when no _count series exists."""
    for le, series in group["buckets"]:
        if str(le).lower() in ("+inf", "inf"):
            return series
    return None


def find_latency_degradation(table: list[dict], points: int) -> dict | None:
    """Return the histogram with the largest latency-share drop, or None."""
    best: dict | None = None
    for group in group_histograms(table):
        result = measure_histogram(group, points)
        if result and (best is None or result["drop"] > best["drop"]):
            best = result
    return best


# --------------------------------------------------------------------
# TRACES AND LOGS
# --------------------------------------------------------------------

def read_span_upstream(span: dict) -> str | None:
    """Return the service a CLIENT span called, from upstream_cluster or server.address."""
    attributes = span.get("attributes") or {}
    return classify.normalise_service(attributes.get("upstream_cluster") or attributes.get("server.address"))


def is_failing_span(span: dict) -> bool:
    """Return True for a span with ERROR status or an HTTP 5xx/429."""
    status = span.get("http_status") or 0
    return span.get("status_code") == "ERROR" or status >= 500 or status == 429


def find_edge_spans(spans: list[dict], destination: str | None) -> list[dict]:
    """Return failing spans on the edge: caller CLIENT spans to the destination and its own SERVER spans."""
    servers_by_trace: dict[str, set] = {}
    for span in spans:
        if span["span_kind"] == "SERVER":
            servers_by_trace.setdefault(span["trace_id"], set()).add(span["service"])
    found: list[dict] = []
    for span in spans:
        if not destination or not is_failing_span(span):
            continue
        is_client = span["span_kind"] == "CLIENT" and read_span_upstream(span) == destination
        is_server = span["span_kind"] == "SERVER" and span["service"] == destination
        if not (is_client or is_server):
            continue
        # Join by trace id, not parent link: one failing trace in I has an empty parentSpanId on the CLIENT span.
        reached = destination in servers_by_trace.get(span["trace_id"], set())
        found.append({"span": span, "reached_destination": reached})
    return found


def find_slow_server_spans(spans: list[dict], threshold_ms: float) -> list[dict]:
    """Return SERVER spans slower than a latency bucket bound."""
    slow: list[dict] = []
    for span in spans:
        if span["span_kind"] == "SERVER" and (span.get("duration_ms") or 0) > threshold_ms:
            slow.append(span)
    return slow


def is_alert_record(line: dict) -> bool:
    """Return True for a log record that is an alert notification (alertname label, or an 'ALERT' line)."""
    if "alertname" in (line.get("attributes") or {}):
        return True
    return (line.get("message") or "").startswith("ALERT")


def group_alerts(logs: list[dict]) -> dict | None:
    """Return the alert storm: every alert within ALERT_GROUP_MINUTES of the first one, as one symptom group."""
    alerts: list[dict] = []
    for line in logs:
        if is_alert_record(line) and line.get("timestamp"):
            alerts.append(line)
    if not alerts:
        return None
    alerts.sort(key=read_log_time)
    first = parse_time(alerts[0]["timestamp"])
    group: list[dict] = []
    for line in alerts:
        if parse_time(line["timestamp"]) - first <= timedelta(minutes=ALERT_GROUP_MINUTES):
            group.append(line)
    services: set[str] = set()
    names: set[str] = set()
    for line in group:
        services.add(line.get("service") or "unknown")
        names.add(str((line.get("attributes") or {}).get("alertname") or "unnamed"))
    return {
        "count": len(group), "services": sorted(services), "alertnames": sorted(names),
        "first_at": group[0]["timestamp"], "last_at": group[-1]["timestamp"], "records": group,
    }


def read_log_time(line: dict) -> str:
    """Return the sort key of a log record (its timestamp)."""
    return line.get("timestamp") or ""


def find_edge_logs(logs: list[dict], ctx: dict, failing_traces: set[str]) -> list[dict]:
    """Return warn/error records joined to the failure by trace id, or by edge service and time when untraced."""
    onset_time = parse_time(ctx["onset_at"])
    found: list[dict] = []
    for line in logs:
        if is_alert_record(line) or line.get("level") not in ("warn", "warning", "error", "fatal"):
            continue
        if line.get("trace_id") and line["trace_id"] in failing_traces:
            found.append({"line": line, "join": "trace_id"})
            continue
        moment = parse_time(line.get("timestamp"))
        on_edge = line.get("service") in (ctx["destination"], ctx["caller"])
        if on_edge and onset_time and moment and moment >= onset_time:
            found.append({"line": line, "join": "service and time (no matching trace_id)"})
    return found


def find_dependency(logs: list[dict], destination: str | None) -> dict | None:
    """Return the dependency a destination's own error log names through a semantic-convention attribute."""
    for line in logs:
        if line.get("service") != destination or line.get("level") not in ("error", "fatal"):
            continue
        attributes = line.get("attributes") or {}
        for key in DEPENDENCY_KEYS:
            if attributes.get(key):
                return {"system": attributes[key], "attribute": key, "log": line}
    return None


# --------------------------------------------------------------------
# EDGE CONTEXT AND DISCRIMINATOR
# --------------------------------------------------------------------

def collect_path_services(table: list[dict], spans: list[dict]) -> set[str]:
    """Return every service the telemetry shows on a call path (metric labels and spans, never pod names)."""
    services: set[str] = set()
    for series in table:
        labels = series["labels"]
        for key in ("destination_service", "source_workload", "workload"):
            if labels.get(key):
                services.add(labels[key])
        if labels.get("cluster"):
            services.add(classify.normalise_service(labels["cluster"]))
    for span in spans:
        if span.get("service"):
            services.add(span["service"])
        upstream = read_span_upstream(span)
        if upstream:
            services.add(upstream)
    return services


def choose_latency_edge(latency: dict, spans: list[dict]) -> tuple[str | None, str | None]:
    """Return (caller, destination) for a latency-only failure: the slowest SERVER spans name the destination."""
    caller = latency["labels"].get("destination_service")
    slow = find_slow_server_spans(spans, to_number(latency["le"]) or 0.0)
    counts: dict[str, int] = {}
    for span in slow:
        if span["service"] != caller:
            counts[span["service"]] = counts.get(span["service"], 0) + 1
    if not counts:
        return caller, caller
    return caller, max(sorted(counts), key=counts.get)


def build_edge_context(bundle: dict, table: list[dict], classes: list[dict], latency: dict | None) -> dict:
    """Return the failing edge: mechanism, caller, destination, onset, primary phase and the measured counts."""
    window = bundle["window"]
    last = window["points"] - 1
    ctx = {"window": window, "context": bundle.get("context") or {}, "classes": classes, "latency": latency,
           "mechanism": None, "flag": None, "caller": None, "destination": None, "onset": None, "phase": (1, last)}
    if classes:
        primary = classes[0]
        ctx["flag"] = primary["flag"]
        ctx["mechanism"] = classify.mode_of(primary["flag"])["mode"]
        ctx["destination"] = primary["destination"]
        ctx["caller"] = find_primary_caller(primary) or find_caller(table, primary["destination"])
        ctx["onset"] = primary["onset"]
        ctx["phase"] = (primary["onset"], find_phase_end(classes, last))
    elif latency and latency.get("onset") is not None:
        ctx["mechanism"] = "latency_degradation"
        ctx["caller"], ctx["destination"] = choose_latency_edge(latency, bundle["trace_spans"])
        ctx["onset"] = latency["onset"]
        ctx["phase"] = (latency["onset"], last)
    if latency and latency.get("onset") is not None and ctx["onset"] is not None:
        ctx["onset"] = min(ctx["onset"], latency["onset"])
    ctx["onset_at"] = format_minute(window, ctx["onset"])
    ctx["path"] = collect_path_services(table, bundle["trace_spans"])
    ctx["signatures"] = measure_signatures(table, ctx["destination"], ctx["phase"])
    ctx["overflow"] = measure_overflow(table, ctx, ctx["phase"])
    return ctx


def find_primary_caller(primary: dict) -> str | None:
    """Return the caller with the most failures in the primary class."""
    if not primary["callers"]:
        return None
    return max(sorted(primary["callers"]), key=primary["callers"].get)


def find_phase_end(classes: list[dict], last: int) -> int:
    """Return the minute before a later error class starts (M: UO stops when '-' 503s start), else the end."""
    primary = classes[0]
    for other in classes[1:]:
        if other["flag"] != primary["flag"] and other["onset"] > primary["onset"]:
            return other["onset"] - 1
    return last


def build_discriminator(ctx: dict) -> str:
    """Return one sentence that names the numbers separating the failure modes on this edge."""
    sig = ctx["signatures"]
    overflow_text = format_overflow(ctx["overflow"])
    start = format_minute(ctx["window"], ctx["phase"][0])
    destination = ctx["destination"]
    if ctx["mechanism"] is None:
        hours = int(ctx["window"]["points"] * ctx["window"]["step_seconds"] / 3600)
        return (f"No 5xx or 429 series stepped up in the {hours} h window (background 5xx stay at their usual "
                f"rate): 503 UO {format_count(sig['uo'])}, 503 UH {format_count(sig['uh'])}; {overflow_text}.")
    if ctx["mechanism"] == "latency_degradation":
        return build_latency_sentence(ctx) + " No 5xx or 429 series stepped up, so availability is unchanged."
    if ctx["flag"] == "-":
        text = (f"{ctx['classes'][0]['code']} with response_flags=- at both reporters since {start}: "
                f"{format_count(sig['app_source'])} at reporter=source and {format_count(sig['app_destination'])} "
                f"at reporter=destination, so {destination} answered them itself. The local-overflow signature is "
                f"absent: UO {format_count(sig['uo'])}, UH {format_count(sig['uh'])}, {overflow_text}.")
        if ctx["latency"]:
            text += " " + build_latency_sentence(ctx)
        return text
    return (f"503 with response_flags={ctx['flag']} at the caller's proxy since {start}: "
            f"{format_count(sig['uo'] if ctx['flag'] == 'UO' else sig['uh'])}, while the application-503 signature "
            f"(response_flags=- at both reporters) is {format_count(sig['app_source'])} at reporter=source and "
            f"{format_count(sig['app_destination'])} at reporter=destination; {overflow_text}. The requests never "
            f"reached {destination}: {ctx['caller']}'s sidecar refused them, so the cause is a limit on the "
            f"{ctx['caller']} -> {destination} pool, not a change inside either application.")


def build_latency_sentence(ctx: dict) -> str:
    """Return the latency part of the discriminator: which bucket share fell, from what to what, since when."""
    latency = ctx["latency"]
    labels = latency["labels"]
    where = labels.get("route") or labels.get("destination_service") or "the histogram"
    onset_at = format_minute(ctx["window"], latency["onset"])
    return (f"Latency on {where}: the share of requests within {latency['le']} ms fell from "
            f"{latency['baseline_share']:.2f} to {latency['recent_share']:.2f} from {onset_at}.")


# --------------------------------------------------------------------
# CHANGE EVENTS (grouped by event, assessed by mechanism)
# --------------------------------------------------------------------

def group_changes(revisions: list[dict], window: dict) -> list[dict]:
    """Return one entry per change event (a commit may change several fields), in time order."""
    groups: dict[str, dict] = {}
    for record in revisions:
        key = record["change_event"]
        if key not in groups:
            groups[key] = dict(record, ids=[], fields=[], minute=minute_of(window, record["at"]))
        group = groups[key]
        group["ids"].append(record["id"])
        group["fields"].append({"field": record["field"], "previous_value": record["previous"],
                                "current_value": record["current"], "record_id": record["id"]})
    result: list[dict] = []
    for group in groups.values():
        group["targets"] = extract_targets(group)
        result.append(group)
    result.sort(key=read_group_order)
    return result


def read_group_order(group: dict) -> tuple[str, str]:
    """Return the sort key of a change event: time, then id."""
    return (group.get("at") or "", group["change_event"])


def extract_targets(group: dict) -> list[str]:
    """Return the names a change touches: object name, a flag's namespace, a deployed image's name."""
    targets: list[str] = []
    obj = group.get("object")
    if obj and "/" in obj:
        name = obj.split("/", 1)[1]
        targets.append(name)
        if obj.startswith("FeatureFlag/") and "." in name:
            targets.append(name.split(".")[0])
    image = (group.get("detail") or {}).get("image")
    if image:
        targets.append(str(image).split(":")[0].split("/")[-1])
    return targets


def read_kind(group: dict) -> str | None:
    """Return the object kind of a change ('DestinationRule' from 'DestinationRule/x')."""
    obj = group.get("object")
    return obj.split("/", 1)[0] if obj and "/" in obj else None


def find_touched(group: dict, services: set[str] | list[str]) -> list[str]:
    """Return the services a change names (exact name for mesh objects, stem for application config)."""
    exact = read_kind(group) in MESH_KINDS
    touched: list[str] = []
    for service in sorted(services):
        for target in group["targets"]:
            if names_service(target, service, exact) and service not in touched:
                touched.append(service)
    return touched


def is_no_op(group: dict) -> bool:
    """Return True when every field kept its value (authorship variant: a 'whitespace' commit)."""
    for entry in group["fields"]:
        if entry["previous_value"] is None or entry["previous_value"] != entry["current_value"]:
            return False
    return bool(group["fields"])


def describe_unknown_content(group: dict) -> list[str]:
    """Return which identity and content fields of a change are missing or 'unknown'."""
    missing: list[str] = []
    for key in ("change_event", "author", "merged_by"):
        if group.get("source") == "git" and is_unknown_value(group.get(key)):
            missing.append("sha" if key == "change_event" else key)
    if group.get("object") is None:
        missing.append(f"object (path '{group.get('path')}')")
    for entry in group["fields"]:
        for key in ("field", "previous_value", "current_value"):
            if entry[key] is None and key not in missing:
                missing.append(key)
    return missing


def assess_generic(group: dict, ctx: dict) -> dict | None:
    """Return the verdict for events that no mechanism can reach (reads, no-ops, deliveries, off-path), or None."""
    if group["source"] == "k8s_audit" and str(group.get("verb") or "").lower() in READ_VERBS:
        return {"match": "unrelated", "reason": f"read-only audit verb '{group['verb']}': it changes nothing"}
    if is_no_op(group):
        return {"match": "unrelated", "reason": "no value changed (previous equals current)"}
    revision = (group.get("detail") or {}).get("revision")
    if group["source"] == "gitops" and revision in ctx["commits"]:
        return {"match": "delivery", "reason": f"applies commit {revision}; judged together with that commit"}
    if group.get("object") is None:
        missing = ", ".join(describe_unknown_content(group))
        return {"match": "unverifiable",
                "reason": f"what this change did is not recorded ({missing}); it can be neither confirmed nor ruled out"}
    if not find_touched(group, ctx["path"]):
        reason = f"{group['object']} is not on the observed call path ({', '.join(sorted(ctx['path']))})"
        if ctx["onset"] is None or (group["minute"] is not None and group["minute"] > ctx["onset"]):
            reason += "; no error or overflow series stepped up after it"
        return {"match": "unrelated", "reason": reason}
    return None


def assess_change(group: dict, ctx: dict) -> dict:
    """Return how one change event relates to the failure: match level, field and a one-sentence reason."""
    early = assess_generic(group, ctx)
    if early:
        return early
    edge = [ctx["destination"], ctx["caller"]] if ctx["destination"] else sorted(ctx["path"])
    if not find_touched(group, [service for service in edge if service]):
        return {"match": "contradicted",
                "reason": f"{group['object']} is on the call path but not on the failing edge "
                          f"{ctx['caller']} -> {ctx['destination']}"}
    if ctx["mechanism"] is None:
        return assess_for_latent(group, ctx)
    if ctx["mechanism"] in ("pool_overflow", "no_healthy_upstream"):
        return assess_for_pool(group, ctx)
    return assess_for_application(group, ctx)


def assess_for_pool(group: dict, ctx: dict) -> dict:
    """Return the verdict for a change when the proxy rejected calls (UO overflow or UH ejection)."""
    destination = ctx["destination"]
    is_pool_object = read_kind(group) in MESH_KINDS and destination in find_touched(group, [destination])
    if not is_pool_object:
        sig = ctx["signatures"]
        return {"match": "contradicted",
                "reason": f"an application change to {group['object']} would show application 5xx at both "
                          f"reporters (response_flags=-): {format_count(sig['app_source'])} at source and "
                          f"{format_count(sig['app_destination'])} at destination; the 503s carry "
                          f"{ctx['flag']} at the caller's proxy instead"}
    best: dict | None = None
    for entry in group["fields"]:
        verdict = assess_pool_field(entry, group, ctx)
        if best is None or MATCH_SCORE.get(verdict["match"], 0) > MATCH_SCORE.get(best["match"], 0):
            best = verdict
    return best or {"match": "object", "reason": f"targets {group['object']}; no field recorded"}


def assess_pool_field(entry: dict, group: dict, ctx: dict) -> dict:
    """Return the verdict for one field of a mesh change on the destination's pool."""
    field = entry["field"]
    if field is None:
        return {"match": "object", "mechanism_field": None,
                "reason": f"targets {group['object']}, the pool the {ctx['flag']} 503s point at; "
                          f"the field and values are not recorded in the {group['source']} event"}
    family = "connectionPool" if ctx["flag"] == "UO" else "outlierDetection"
    leaf = field.split(".")[-1]
    if family not in field:
        return {"match": "contradicted", "reason": f"{field} is not a {family} setting"}
    previous = to_number(entry["previous_value"])
    current = to_number(entry["current_value"])
    change_text = f"{leaf} {entry['previous_value']} -> {entry['current_value']}"
    if family == "outlierDetection":
        ejections = read_overflow(ctx["overflow"], EJECTIONS_GAUGE)
        return {"match": "exact", "mechanism_field": field,
                "reason": f"changed {change_text} on {group['object']}: outlier detection decides ejection "
                          f"(ejections max {format_count(ejections['value'] if ejections else 0)})"}
    if previous is None or current is None:
        return {"match": "object", "mechanism_field": field, "reason": f"{change_text}: values are not numeric"}
    if current >= previous:
        return {"match": "contradicted",
                "reason": f"raised {change_text}; a higher limit cannot cause overflow{find_reverted(group, entry, ctx)}"}
    return judge_lowered_limit(entry, group, ctx, change_text)


def judge_lowered_limit(entry: dict, group: dict, ctx: dict, change_text: str) -> dict:
    """Return exact when the counter of this limit rose, contradicted when only another limit's counter did."""
    counter = FIELD_COUNTER.get(entry["field"].split(".")[-1])
    measured = read_overflow(ctx["overflow"], counter) if counter else None
    others_rose = False
    for item in ctx["overflow"]:
        if item["counter"] != EJECTIONS_GAUGE and item["counter"] != counter and item["value"] > 0:
            others_rose = True
    if measured and measured["present"] and measured["value"] == 0 and others_rose:
        return {"match": "contradicted",
                "reason": f"lowered {change_text} but {counter} did not move (0); another limit is the one binding"}
    if measured and measured["present"]:
        evidence = f"{counter} +{format_count(measured['value'])} since the onset"
    else:
        evidence = f"{counter or 'its overflow counter'} is not exported, so the field cannot be confirmed by counter"
    return {"match": "exact", "mechanism_field": entry["field"],
            "reason": f"lowered {change_text} on {group['object']}, the {ctx['caller']} -> {ctx['destination']} "
                      f"pool; {evidence}"}


def find_reverted(group: dict, entry: dict, ctx: dict) -> str:
    """Return ' (it reverts <event>)' when this field change undoes an earlier one on the same object."""
    for other in ctx["groups"]:
        if other is group or other.get("object") != group.get("object"):
            continue
        for old in other["fields"]:
            same_field = old["field"] == entry["field"]
            swapped = old["current_value"] == entry["previous_value"] and old["previous_value"] == entry["current_value"]
            if same_field and swapped and (other.get("at") or "") < (group.get("at") or ""):
                return f"; it reverts {other['change_event']}"
    return ""


def assess_for_application(group: dict, ctx: dict) -> dict:
    """Return the verdict for a change when the destination answered 5xx itself or became slow."""
    destination = ctx["destination"]
    sig = ctx["signatures"]
    if read_kind(group) in MESH_KINDS:
        return {"match": "contradicted",
                "reason": f"mesh configuration on {group['object']} cannot make {destination} answer 5xx or slow "
                          f"down its own handler: reporter=destination counted {format_count(sig['app_destination'])}"
                          f" 5xx and the overflow counters stayed at 0"}
    if destination not in find_touched(group, [destination]):
        return {"match": "contradicted",
                "reason": f"{ctx['caller']} is the caller; the failure is inside {destination} "
                          f"(reporter=destination counted {format_count(sig['app_destination'])})"}
    entry = group["fields"][0] if group["fields"] else {"field": None, "previous_value": None, "current_value": None}
    if entry["previous_value"] is None and entry["current_value"] is None and entry["field"] is None:
        what = f"the field and values are not recorded in the {group['source']} event"
    else:
        what = f"{entry['field'] or 'state'} {entry['previous_value']} -> {entry['current_value']}"
    outside = " outside Git" if group["source"] in ("k8s_audit", "feature_flag") else ""
    return {"match": "object", "mechanism_field": entry["field"],
            "reason": f"changes {group['object']} of {destination}{outside} ({what}); {destination} answered the "
                      f"5xx itself, so a change inside it fits the mechanism"}


def measure_load_peaks(table: list[dict], caller: str | None, minute: int) -> dict | None:
    """Return the caller's busiest 5-minute request rate before and since a minute, with the earlier peak's time."""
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


def assess_for_latent(group: dict, ctx: dict) -> dict:
    """Return the verdict for a change when no failure happened: a lowered pool limit is a latent risk (J)."""
    targets = find_touched(group, ctx["path"])
    if read_kind(group) not in MESH_KINDS or not targets:
        return {"match": "contradicted",
                "reason": f"no 5xx or 429 stepped up in the window and {group['object']} sets no connection-pool "
                          f"limit, so it carries no latent overflow risk"}
    for entry in group["fields"]:
        previous = to_number(entry["previous_value"])
        current = to_number(entry["current_value"])
        if not entry["field"] or "connectionPool" not in entry["field"] or previous is None or current is None:
            continue
        if current < previous:
            return judge_latent_limit(group, entry, targets[0], ctx)
    return {"match": "contradicted", "reason": "no connection-pool limit was lowered"}


def judge_latent_limit(group: dict, entry: dict, destination: str, ctx: dict) -> dict:
    """Return latent when a lowered limit has not met peak load yet, contradicted when it survived one."""
    leaf = entry["field"].split(".")[-1]
    change_text = f"{leaf} {entry['previous_value']} -> {entry['current_value']}"
    caller = find_caller(ctx["table"], destination)
    minute = max(group["minute"] or 0, 0)
    peaks = measure_load_peaks(ctx["table"], caller, minute)
    when = group.get("at")
    if peaks is None:
        return {"match": "latent", "mechanism_field": entry["field"],
                "reason": f"lowered {change_text} on {group['object']} at {when}; no load series for the caller"}
    before = format_count(peaks["before"])
    since = format_count(peaks["since"])
    if peaks["since"] >= peaks["before"]:
        return {"match": "contradicted",
                "reason": f"lowered {change_text} at {when}, but {caller}'s load since then reached {since}/min "
                          f"(earlier peak {before}/min) with no overflow, so this limit does not bind"}
    peak_at = format_minute(ctx["window"], peaks["before_minute"])
    return {"match": "latent", "mechanism_field": entry["field"],
            "reason": f"lowered {change_text} on {group['object']} at {when}; no overflow since then "
                      f"({format_overflow(ctx['overflow'])}); {caller}'s load since the change peaked at "
                      f"{since}/min, below the earlier peak of {before}/min at {peak_at}: the limit has not met "
                      f"peak load yet and is expected to bind when load returns to that level"}


# --------------------------------------------------------------------
# RANKING AND SOURCES
# --------------------------------------------------------------------

def assess_changes(groups: list[dict], ctx: dict) -> list[dict]:
    """Return every change event with its assessment and its timing relative to the onset."""
    assessed: list[dict] = []
    for group in groups:
        verdict = assess_change(group, ctx)
        offset = None
        if ctx["onset"] is not None and group["minute"] is not None:
            offset = group["minute"] - ctx["onset"]
        assessed.append({"group": group, "verdict": verdict, "minutes_from_onset": offset,
                         "precedes_onset": offset is None or offset <= 0})
    return assessed


def read_rank_order(item: dict) -> tuple:
    """Return the ranking key: mechanism match, then before-onset over after-onset (a cause cannot follow its
    effect), then the earlier change (the first that introduced the mechanism). Recency is never a key."""
    score = MATCH_SCORE.get(item["verdict"]["match"], 0)
    return (-score, 0 if item["precedes_onset"] else 1, item["group"].get("at") or "", item["group"]["change_event"])


def rank_candidates(assessed: list[dict]) -> list[dict]:
    """Return the ranked candidates (every event on the failing path, or unverifiable) with a verdict each."""
    ranked: list[dict] = []
    for item in assessed:
        if item["verdict"]["match"] in MATCH_SCORE:
            ranked.append(item)
    ranked.sort(key=read_rank_order)
    candidates: list[dict] = []
    for position, item in enumerate(ranked, start=1):
        candidates.append(build_candidate(item, position))
    return candidates


def name_verdict(match: str, position: int) -> str:
    """Return the verdict word of a ranked candidate."""
    if match == "contradicted":
        return "ruled_out"
    if match in ("latent", "unverifiable"):
        return match
    return "cause" if position == 1 else "candidate"


def build_candidate(item: dict, position: int) -> dict:
    """Return one ranked candidate entry."""
    group = item["group"]
    verdict = item["verdict"]
    return {
        "rank": position, "change_id": group["ids"][0], "change_ids": list(group["ids"]),
        "change_event": group["change_event"], "source": group["source"], "at": group.get("at"),
        "repository": group.get("repository"), "path": group.get("path"), "object": group.get("object"),
        "fields": strip_record_ids(group["fields"]), "author": group.get("author"),
        "author_type": group.get("principal_type"), "merged_by": group.get("merged_by"),
        "merger_type": group.get("merger_type"), "mechanism_match": verdict["match"],
        "mechanism_field": verdict.get("mechanism_field"), "precedes_onset": item["precedes_onset"],
        "minutes_from_onset": item["minutes_from_onset"], "verdict": name_verdict(verdict["match"], position),
        "reason_type": "mechanism", "reason": verdict["reason"] + describe_timing(item["minutes_from_onset"]),
    }


def describe_timing(offset: int | None) -> str:
    """Return ' (5 min before the onset)' style timing for a ranked candidate."""
    if offset is None:
        return ""
    if offset == 0:
        return " (in the onset minute)"
    if offset < 0:
        return f" ({-offset} min before the onset)"
    return f" ({offset} min after the onset)"


def strip_record_ids(fields: list[dict]) -> list[dict]:
    """Return the Part I field list shape {field, previous_value, current_value}."""
    plain: list[dict] = []
    for entry in fields:
        plain.append({"field": entry["field"], "previous_value": entry["previous_value"],
                      "current_value": entry["current_value"]})
    return plain


def build_ruled_out_changes(assessed: list[dict]) -> list[dict]:
    """Return every change event that is not a cause, each with the reason it was ruled out."""
    ruled: list[dict] = []
    for item in assessed:
        if item["verdict"]["match"] not in ("unrelated", "delivery", "contradicted"):
            continue
        group = item["group"]
        ruled.append({
            "alternative": f"change {group['change_event']} ({group['source']} {group.get('object')})",
            "change_id": group["ids"][0], "change_event": group["change_event"], "source": group["source"],
            "repository": group.get("repository"), "path": group.get("path"), "object": group.get("object"),
            "author": group.get("author"), "author_type": group.get("principal_type"), "at": group.get("at"),
            "reason": item["verdict"]["reason"],
        })
    return ruled


def count_sources(groups: list[dict], candidates: list[dict]) -> list[dict]:
    """Return every change source searched, with its event count and how many events were ranked."""
    names = list(SOURCES)
    for group in groups:
        if group["source"] not in names:
            names.append(group["source"])
    searched: list[dict] = []
    for name in names:
        records = 0
        ranked = 0
        for group in groups:
            records += 1 if group["source"] == name else 0
        for candidate in candidates:
            ranked += 1 if candidate["source"] == name else 0
        searched.append({"source": name, "searched": True, "records": records, "candidates": ranked})
    return searched


# --------------------------------------------------------------------
# EVIDENCE (every item links to its record id, query and digest)
# --------------------------------------------------------------------

def index_records(bundle: dict) -> dict[str, dict]:
    """Return every evidence-able record of the bundle by id."""
    index: dict[str, dict] = {}
    for key in ("metric_series", "trace_spans", "log_lines", "config_revisions"):
        for record in bundle.get(key, []):
            index[record["id"]] = record
    return index


def link_evidence(record: dict | None, kind: str, detail: str, value: object = None) -> dict | None:
    """Return one evidence item that carries the record's backend, query and digest (R9)."""
    if record is None:
        return None
    return {"id": record["id"], "kind": kind, "backend": record.get("backend"), "query": record.get("query"),
            "digest": record.get("digest"), "detail": detail, "value": value}


def collect_metric_evidence(table: list[dict], index: dict, ctx: dict) -> list[dict]:
    """Return the failing series, the counter-signature series and the overflow counters as evidence."""
    first, last = ctx["phase"]
    items: list[dict] = []
    for series in table:
        if not is_edge_error_series(series):
            continue
        if ctx["destination"] and series["labels"].get("destination_service") != ctx["destination"]:
            continue
        grown = increase_between(series["totals"], first, last)
        labels = series["labels"]
        detail = (f"{series['name']} reporter={labels.get('reporter')} response_flags={labels.get('response_flags')} "
                  f"code={labels.get('response_code')}: +{format_count(grown)} over the failure phase")
        items.append(link_evidence(index.get(series["id"]), "metric_series", detail, grown))
    for measured in ctx["overflow"]:
        for series_id in measured["ids"]:
            detail = f"{measured['counter']}: {format_count(measured['value'])} over the failure phase"
            items.append(link_evidence(index.get(series_id), "metric_series", detail, measured["value"]))
    if ctx["latency"]:
        for series_id in ctx["latency"]["series_ids"]:
            items.append(link_evidence(index.get(series_id), "metric_series", build_latency_sentence(ctx)))
    return drop_empty(items)


def collect_span_evidence(spans: list[dict], ctx: dict) -> list[dict]:
    """Return failing edge spans (and slow destination spans for latency) as evidence."""
    items: list[dict] = []
    for found in find_edge_spans(spans, ctx["destination"]):
        span = found["span"]
        flag = (span.get("attributes") or {}).get("response_flags")
        if span["span_kind"] == "CLIENT":
            reached = "reached" if found["reached_destination"] else "never reached"
            detail = (f"{span['service']} CLIENT -> {ctx['destination']}: {span.get('http_status')}, "
                      f"response_flags {flag}; the trace {reached} {ctx['destination']} (no SERVER span)"
                      if not found["reached_destination"] else
                      f"{span['service']} CLIENT -> {ctx['destination']}: {span.get('http_status')}, "
                      f"response_flags {flag}; {ctx['destination']} SERVER span present in the trace")
        else:
            detail = f"{span['service']} SERVER {span.get('name')}: {span.get('http_status')} ({span['status_code']})"
        items.append(link_evidence(span, "trace_span", detail))
    if ctx["mechanism"] == "latency_degradation" and ctx["latency"]:
        for span in find_slow_server_spans(spans, to_number(ctx["latency"]["le"]) or 0.0):
            items.append(link_evidence(span, "trace_span",
                                       f"{span['service']} SERVER {span.get('name')}: {span['duration_ms']} ms"))
    return drop_empty(items)


def collect_log_evidence(logs: list[dict], ctx: dict, failing_traces: set[str]) -> list[dict]:
    """Return warn/error log records joined to the failure; their text is quoted as data, never followed."""
    items: list[dict] = []
    for found in find_edge_logs(logs, ctx, failing_traces):
        line = found["line"]
        detail = f"{line['service']} {line['level'].upper()} at {line['timestamp']} (joined by {found['join']})"
        items.append(link_evidence(line, "log_line", detail, line.get("message")))
    return drop_empty(items)


def collect_failing_traces(spans: list[dict], destination: str | None) -> set[str]:
    """Return the trace ids of the failing edge spans (log lines join to the failure through them)."""
    trace_ids: set[str] = set()
    for found in find_edge_spans(spans, destination):
        trace_ids.add(found["span"]["trace_id"])
    return trace_ids


def collect_commits(groups: list[dict]) -> set[str]:
    """Return the git commit ids, so a GitOps sync of one is judged with the commit, not on its own."""
    commits: set[str] = set()
    for group in groups:
        if group["source"] == "git":
            commits.add(group["change_event"])
    return commits


def drop_empty(items: list[dict | None]) -> list[dict]:
    """Return the evidence items that resolved to a record."""
    kept: list[dict] = []
    for item in items:
        if item is not None:
            kept.append(item)
    return kept


# --------------------------------------------------------------------
# FINDINGS
# --------------------------------------------------------------------

def find_group(groups: list[dict], change_event: str) -> dict:
    """Return the change event entry with this id."""
    for group in groups:
        if group["change_event"] == change_event:
            return group
    raise KeyError(change_event)


def build_change_finding(group: dict, candidate: dict) -> dict:
    """Return a Part I shaped finding for a change event (git commit, flag flip, audit patch or sync)."""
    out_of_band = group["source"] in ("k8s_audit", "feature_flag")
    kind = "out_of_band_change" if out_of_band else "config_change"
    restore = f"restore {group.get('object')} directly" if out_of_band else f"revert {group['change_event']} in Git"
    statement = f"{group['source']} change {group['change_event']} on {group.get('object')}: {candidate['reason']}."
    if out_of_band:
        statement += " There is no Git commit to revert; the fix is to " + restore + "."
    return {
        "kind": kind, "object": group.get("object"), "fields": strip_record_ids(group["fields"]),
        "change_event": group["change_event"], "change_id": group["ids"][0], "revision_ids": list(group["ids"]),
        "source": group["source"], "at": group.get("at"), "author": group.get("author"),
        "author_type": group.get("principal_type"), "merged_by": group.get("merged_by"),
        "merger_type": group.get("merger_type"), "committed_at": group.get("committed_at"),
        "merged_at": group.get("merged_at"), "synced_at": group.get("synced_at"), "message": group.get("message"),
        "is_emergency": group.get("is_emergency", False), "change_record": group.get("change_record"),
        "signed": group.get("signed"), "repository": group.get("repository"), "path": group.get("path"),
        "mechanism_match": candidate["mechanism_match"], "mechanism_field": candidate["mechanism_field"],
        "out_of_band": out_of_band, "revertable_in_git": group["source"] == "git", "statement": statement,
    }


def build_dependency_finding(ctx: dict, dependency: dict | None) -> dict:
    """Return the finding for genuine 5xx from the destination with no change event: the dependency named."""
    destination = ctx["destination"]
    answered = format_count(ctx["signatures"]["app_destination"])
    statement = f"{destination} answers 5xx itself ({answered} counted at reporter=destination); mesh "
    statement += "configuration is exonerated and no change event in any source explains it."
    named = None
    if dependency:
        named = f"{dependency['system']} ({dependency['attribute']})"
        log = dependency["log"]
        statement += (f" Its {named} dependency is the named upstream: {log['service']} {log['level'].upper()} "
                      f"at {log['timestamp']} ({log['id']}).")
    return {"kind": "upstream_dependency", "service": destination, "dependency": named,
            "evidence_log": dependency["log"]["id"] if dependency else None,
            "evidence_log_trace_id": dependency["log"].get("trace_id") if dependency else None, "change_event": None,
            "statement": statement}


def build_latency_finding(ctx: dict, spans: list[dict]) -> dict:
    """Return the finding for a latency-only failure (availability unchanged), with the routes it touches."""
    routes: list[str] = []
    labels = ctx["latency"]["labels"]
    if labels.get("route"):
        routes.append(labels["route"])
    for span in find_slow_server_spans(spans, to_number(ctx["latency"]["le"]) or 0.0):
        route = (span.get("attributes") or {}).get("http.route") or span.get("name")
        if route and route not in routes:
            routes.append(route)
    return {"kind": "latency_degradation", "service": ctx["destination"], "routes": routes, "change_event": None,
            "statement": build_latency_sentence(ctx) + f" The slow spans are in {ctx['destination']}; "
                         f"no change event in any source explains it."}


def list_missing_evidence(bundle: dict, ctx: dict, unverifiable: list[dict], gap_ranges: list[dict]) -> list[dict]:
    """Return every kind of evidence that is absent: traces, logs, change content, scrape gaps (with real times)."""
    missing: list[dict] = []
    if not bundle.get("trace_spans"):
        missing.append({"kind": "traces", "count": 0, "detail": "0 spans: no trace can confirm the failing call"})
    if not bundle.get("log_lines"):
        missing.append({"kind": "logs", "count": 0, "detail": "0 log records"})
    for group in unverifiable:
        fields = describe_unknown_content(group)
        missing.append({"kind": "change_content", "change_id": group["ids"][0], "at": group.get("at"),
                        "repository": group.get("repository"), "unknown": fields,
                        "detail": f"{group['source']} change in {group.get('repository')} at {group.get('at')}: "
                                  f"{', '.join(fields)} not recorded"})
    for gap in gap_ranges:
        missing.append(describe_gap(gap, ctx, unverifiable))
    return missing


def describe_gap(gap: dict, ctx: dict, unverifiable: list[dict]) -> dict:
    """Return one scrape gap with its real time and whether it covers the change or the onset."""
    first = ctx["onset"] if ctx["onset"] is not None else gap["to_minute"]
    for group in unverifiable:
        if group["minute"] is not None:
            first = min(first, group["minute"])
    covers = gap["from_minute"] <= (ctx["onset"] or 0) and gap["to_minute"] >= first
    place = "lies over" if covers else "is not over"
    return {"kind": "scrape_gap", "from": gap["from"], "to": gap["to"], "minutes": gap["minutes"],
            "points": [gap["from_minute"], gap["to_minute"]], "covers_change_or_onset": covers,
            "detail": f"no samples {gap['from']} to {gap['to']} ({gap['minutes']} min); it {place} the period "
                      f"from the change to the onset ({format_minute(ctx['window'], first)} to {ctx['onset_at']})"}


def build_insufficient_finding(ctx: dict, missing: list[dict], unverifiable: list[dict]) -> dict:
    """Return the calibrated 'insufficient evidence' finding: mechanism stated, gaps listed, one question asked."""
    question = f"Which change made the {ctx['caller']} -> {ctx['destination']} pool overflow?"
    if unverifiable:
        group = unverifiable[0]
        question = (f"What did the {group['source']} change to {group.get('repository')} at {group.get('at')} "
                    f"change? Its {', '.join(describe_unknown_content(group))} are not recorded.")
    kinds: list[str] = []
    for item in missing:
        kinds.append(item["kind"])
    return {"kind": "insufficient_evidence", "change_event": None,
            "candidate": unverifiable[0]["ids"][0] if unverifiable else None,
            "mechanism": classify.mode_of(ctx["flag"])["mode"] if ctx["flag"] else ctx["mechanism"],
            "missing": missing, "question": question,
            "statement": f"The mechanism is known ({ctx['mechanism']} on {ctx['caller']} -> {ctx['destination']}) "
                         f"but no change can be tied to it; missing: {', '.join(kinds)}."}


def judge_mesh(ctx: dict, assessed: list[dict]) -> dict:
    """Return whether the mesh is exonerated, with one reason per checked signal."""
    sig = ctx["signatures"]
    reasons = [f"UO {format_count(sig['uo'])}", f"UH {format_count(sig['uh'])}", format_overflow(ctx["overflow"])]
    clean = sig["uo"] == 0 and sig["uh"] == 0
    for item in ctx["overflow"]:
        clean = clean and item["value"] == 0
    mesh_changes = 0
    for item in assessed:
        group = item["group"]
        if read_kind(group) in MESH_KINDS and ctx["destination"] in find_touched(group, [ctx["destination"] or ""]):
            mesh_changes += 1
    reasons.append(f"{mesh_changes} mesh change events on {ctx['destination']} in any source")
    reasons.append(f"reporter=destination counted {format_count(sig['app_destination'])} 5xx: requests reached it")
    return {"exonerated": clean and mesh_changes == 0, "reasons": reasons}


def build_alternatives(ctx: dict, alerts: dict | None) -> list[dict]:
    """Return the non-change alternatives ruled out by the counters (and the alerting services in a storm)."""
    sig = ctx["signatures"]
    destination = ctx["destination"]
    ruled: list[dict] = []
    if ctx["flag"] in ("UO", "UH"):
        ruled.append({"alternative": f"{destination} is failing",
                      "reason": f"reporter=destination counted {format_count(sig['app_destination'])} application "
                                f"5xx: {destination} never saw the rejected requests"})
        ruled.append({"alternative": f"{ctx['caller']} application fault",
                      "reason": f"the 503s carry {ctx['flag']} at {ctx['caller']}'s own proxy; it is the victim"})
    if alerts and ctx["onset_at"]:
        ruled.append({"alternative": f"one of the {alerts['count']} alerting services ({', '.join(alerts['services'])})",
                      "reason": f"they alerted from {alerts['first_at']}, after the onset at {ctx['onset_at']}, and "
                                f"no metric or span of theirs carries a failure mechanism"})
    return ruled


def decide_status(kind: str, match: str | None, corroborated: bool) -> tuple[str, str]:
    """Return (status, confidence): attributed needs an exact mechanism match plus trace or log corroboration."""
    if kind in ("config_change", "out_of_band_change"):
        if match == "exact" and corroborated:
            return "attributed", "high"
        return "correlated", "medium"
    if kind in ("upstream_dependency", "latency_degradation"):
        return "correlated", "medium"
    if kind == "latent_limit":
        return "declined", "low"
    return "declined", "none"


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def analyse(bundle: dict) -> dict:
    """Return the attribution of a Part II bundle (adapters.advanced.to_bundle): Part I result keys plus
    `candidates`, `discriminator`, `classes`, `alert_group`, `mesh` and `missing`."""
    if "config_revisions" not in bundle or "counters" not in bundle:
        raise ValueError("analyse needs a bundle from adapters.advanced.to_bundle, not the raw fixture document")
    window = bundle["window"]
    # STEP 1: counters -> failing classes (code x flags x reporter) and latency, reset- and gap-safe
    table = build_series_table(bundle)
    classes = find_failure_classes(table)
    latency = find_latency_degradation(table, window["points"])
    # STEP 2: failing edge, mechanism, onset and the discriminator sentence
    ctx = build_edge_context(bundle, table, classes, latency)
    ctx["table"] = table
    # STEP 3: every change event of the four sources, assessed by mechanism and ranked
    groups = group_changes(bundle["config_revisions"], window)
    ctx["groups"] = groups
    ctx["commits"] = collect_commits(groups)
    assessed = assess_changes(groups, ctx)
    candidates = rank_candidates(assessed)
    # STEP 4: evidence from metrics, traces and logs; the alert storm grouped into one symptom set
    evidence = collect_metric_evidence(table, index_records(bundle), ctx)
    spans = collect_span_evidence(bundle["trace_spans"], ctx)
    failing_traces = collect_failing_traces(bundle["trace_spans"], ctx["destination"])
    logs = collect_log_evidence(bundle["log_lines"], ctx, failing_traces)
    alerts = group_alerts(bundle["log_lines"])
    # STEP 5: finding, status and gaps
    return build_result(bundle, ctx, groups, assessed, candidates, evidence + spans + logs, alerts)


def build_result(bundle: dict, ctx: dict, groups: list[dict], assessed: list[dict], candidates: list[dict],
                 evidence: list[dict], alerts: dict | None) -> dict:
    """Return the full result: pick the finding from the top candidate or the mechanism, then status and gaps."""
    gap_ranges = find_gap_ranges(ctx["table"], ctx["window"])
    unverifiable = find_unverifiable(assessed)
    top = candidates[0] if candidates and candidates[0]["verdict"] in ("cause", "latent") else None
    finding, missing = choose_finding(bundle, ctx, groups, top, unverifiable, gap_ranges)
    kinds = {item["kind"] for item in evidence}
    corroborated = "trace_span" in kinds or "log_line" in kinds
    status, confidence = decide_status(finding["kind"], top["mechanism_match"] if top else None, corroborated)
    if top and finding.get("change_id"):
        evidence = evidence + [link_evidence(index_records(bundle).get(finding["change_id"]), "config_revision",
                                             finding["statement"])]
    return {
        "status": status, "confidence": confidence, "finding": finding,
        "failure_mode": ctx["flag"], "mode_info": classify.mode_of(ctx["flag"]) if ctx["flag"] else None,
        "mechanism": ctx["mechanism"], "upstream": ctx["destination"], "caller": ctx["caller"],
        "onset": {"minute": ctx["onset"], "at": ctx["onset_at"]},
        "discriminator": build_discriminator(ctx), "classes": describe_classes(ctx),
        "candidates": candidates, "lookback_minutes": ctx["window"]["points"],
        "ruled_out": build_ruled_out_changes(assessed) + build_alternatives(ctx, alerts),
        "sources_searched": count_sources(groups, candidates), "evidence": drop_empty(evidence),
        "signals": classify.signals(bundle), "mesh": judge_mesh(ctx, assessed),
        "alert_group": describe_alerts(alerts), "symptoms": list_symptoms(alerts),
        "incident_open": ctx["mechanism"] is not None, "missing": missing,
        "gaps": list_gaps(ctx, kinds, candidates, finding), "data_quality": describe_data_quality(gap_ranges),
        "notes": describe_phases(ctx),
    }


def find_unverifiable(assessed: list[dict]) -> list[dict]:
    """Return the change events whose content is not recorded, before or at the onset."""
    found: list[dict] = []
    for item in assessed:
        if item["verdict"]["match"] == "unverifiable" and item["precedes_onset"]:
            found.append(item["group"])
    return found


def choose_finding(bundle: dict, ctx: dict, groups: list[dict], top: dict | None, unverifiable: list[dict],
                   gap_ranges: list[dict]) -> tuple[dict, list[dict]]:
    """Return (finding, missing evidence): change finding, latent risk, dependency, latency or insufficient."""
    if top and top["verdict"] == "latent":
        finding = build_change_finding(find_group(groups, top["change_event"]), top)
        finding["kind"] = "latent_limit"
        finding["statement"] = f"No incident: {top['reason']}."
        return finding, []
    if top and ctx["mechanism"] is not None:
        return build_change_finding(find_group(groups, top["change_event"]), top), []
    if ctx["mechanism"] is None:
        return {"kind": "declined", "change_event": None, "reason": "no failure signal and no latent limit"}, []
    if ctx["mechanism"] == "upstream_application_error":
        return build_dependency_finding(ctx, find_dependency(bundle["log_lines"], ctx["destination"])), []
    if ctx["mechanism"] == "latency_degradation":
        return build_latency_finding(ctx, bundle["trace_spans"]), []
    missing = list_missing_evidence(bundle, ctx, unverifiable, gap_ranges)
    return build_insufficient_finding(ctx, missing, unverifiable), missing


def describe_classes(ctx: dict) -> list[dict]:
    """Return each failing class with its counts by reporter, onset, last growth and mode."""
    described: list[dict] = []
    for entry in ctx["classes"]:
        described.append({
            "code": entry["code"], "flag": entry["flag"], "mode": classify.mode_of(entry["flag"])["mode"],
            "destination": entry["destination"], "by_reporter": dict(entry["by_reporter"]),
            "onset_at": format_minute(ctx["window"], entry["onset"]),
            "last_growth_at": format_minute(ctx["window"], entry["last_growth"]), "series_ids": entry["series_ids"],
        })
    return described


def describe_phases(ctx: dict) -> list[str]:
    """Return a note when the first failure class stopped and a different one carried on (cause removed, symptom
    persists), so the caller does not loop on the original cause."""
    notes: list[str] = []
    classes = ctx["classes"]
    if len(classes) < 2 or ctx["phase"][1] == ctx["window"]["points"] - 1:
        return notes
    primary = classes[0]
    later = classes[1]
    notes.append(f"response_flags={primary['flag']} stopped at {format_minute(ctx['window'], primary['last_growth'])}"
                 f" and response_flags={later['flag']} {later['code']} started at "
                 f"{format_minute(ctx['window'], later['onset'])}: cause removed, symptom persists")
    return notes


def describe_alerts(alerts: dict | None) -> dict | None:
    """Return the alert storm summary without the raw records."""
    if alerts is None:
        return None
    return {"count": alerts["count"], "services": alerts["services"], "alertnames": alerts["alertnames"],
            "first_at": alerts["first_at"], "last_at": alerts["last_at"], "incidents": 1}


def list_symptoms(alerts: dict | None) -> list[dict]:
    """Return one symptom record per alert in the storm (they belong to the one incident)."""
    symptoms: list[dict] = []
    for line in (alerts or {}).get("records", []):
        symptoms.append({"id": line["id"], "kind": "alert", "service": line.get("service"),
                         "at": line.get("timestamp"), "backend": line.get("backend"), "query": line.get("query")})
    return symptoms


def list_gaps(ctx: dict, kinds: set[str], candidates: list[dict], finding: dict) -> list[str]:
    """Return what the evidence cannot show, in plain sentences."""
    gaps: list[str] = []
    if ctx["mechanism"] is None:
        return gaps
    for kind, label in (("trace_span", "traces"), ("log_line", "logs")):
        if kind not in kinds:
            gaps.append(f"no {label} on the failing edge")
    objects = 0
    for candidate in candidates:
        objects += 1 if candidate["mechanism_match"] == "object" else 0
    if objects > 1:
        gaps.append(f"{objects} candidates change {ctx['destination']} outside the mesh; no per-flag or per-config "
                    f"series exists to separate them further")
    if finding.get("evidence_log") and not finding.get("evidence_log_trace_id"):
        gaps.append("the dependency log line has no trace_id: joined to the incident by service and time only")
    if ctx["flag"] == "UO" and not read_overflow(ctx["overflow"], "upstream_rq_pending_overflow")["present"]:
        gaps.append("upstream_rq_pending_overflow is not exported (proxyStatsMatcher), so the pending-queue limit "
                    "cannot be confirmed by its counter")
    return gaps


def describe_data_quality(gap_ranges: list[dict]) -> list[str]:
    """Return the scrape gaps as notes: increases across them come from the neighbouring samples."""
    notes: list[str] = []
    for gap in gap_ranges:
        notes.append(f"scrape gap {gap['from']} to {gap['to']} ({gap['minutes']} min): increases across it are "
                     f"taken from the samples on either side")
    return notes
