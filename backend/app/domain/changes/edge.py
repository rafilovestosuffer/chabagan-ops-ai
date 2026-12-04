"""The failing edge (backend/app/domain/changes/edge.py): caller, destination, mechanism, onset and the one
sentence of numbers that separates the failure modes on that edge (the discriminator, R10).

Flow:
  STEP 1: Take the edge from the earliest failing class, or from the slow histogram when nothing fails
  STEP 2: Find where the limit is enforced: each caller's sidecar, or a shared ambient waypoint (reporter=waypoint)
  STEP 3: Measure the signatures and that proxy's overflow counters over the failure phase; with nothing failing,
          an ejection gauge above 0 means partial ejection rather than a slow destination
  STEP 4: Write the discriminator sentence from those numbers
"""

from __future__ import annotations

from app.domain import classify
from app.domain.changes import common, signals, telemetry

# --------------------------------------------------------------------
# EDGE CONTEXT
# --------------------------------------------------------------------


def rank_callers(primary: dict) -> list[str]:
    """Return the callers of the primary class, most failures first (ties in name order)."""
    names = sorted(primary["callers"])
    names.sort(key=primary["callers"].get, reverse=True)
    return names


def find_enforcement_point(context: dict, table: list[dict], primary: dict) -> str | None:
    """Return the shared waypoint that refused the calls, or None when each caller's own sidecar did.

    In ambient mode the errors are counted at reporter=waypoint and the destination's pool lives in the waypoint,
    shared by every caller: that is where the limit binds, so its Envoy stats are the ones to read."""
    if "waypoint" not in primary["by_reporter"]:
        return None
    for waypoint in context.get("waypoints") or []:
        if waypoint.get("for") == primary["destination"] and waypoint.get("name"):
            return waypoint["name"]
    for series in table:
        labels = series["labels"]
        workload = labels.get("workload")
        to_destination = classify.normalise_service(labels.get("cluster")) == primary["destination"]
        if workload and to_destination and workload not in primary["callers"]:
            return workload
    return None


def find_phase_end(classes: list[dict], last: int) -> int:
    """Return the minute before a later error class starts (M: UO stops when '-' 503s start), else the end."""
    primary = classes[0]
    for other in classes[1:]:
        if other["flag"] != primary["flag"] and other["onset"] > primary["onset"]:
            return other["onset"] - 1
    return last


def choose_latency_edge(latency: dict, spans: list[dict]) -> tuple[str | None, str | None]:
    """Return (caller, destination) for a latency-only failure: the slowest SERVER spans name the destination."""
    caller = latency["labels"].get("destination_service")
    slow = telemetry.find_slow_server_spans(spans, common.to_number(latency["le"]) or 0.0)
    counts: dict[str, int] = {}
    for span in slow:
        if span["service"] != caller:
            counts[span["service"]] = counts.get(span["service"], 0) + 1
    if not counts:
        return caller, caller
    return caller, max(sorted(counts), key=counts.get)


def apply_class_edge(ctx: dict, table: list[dict], classes: list[dict], last: int) -> None:
    """Set the edge from the earliest failing class: its flag, mechanism, caller, destination and phase."""
    primary = classes[0]
    ctx["flag"] = primary["flag"]
    ctx["mechanism"] = classify.mode_of(primary["flag"])["mode"]
    ctx["destination"] = primary["destination"]
    ctx["callers"] = rank_callers(primary)
    ctx["caller"] = ctx["callers"][0] if ctx["callers"] else signals.find_caller(table, primary["destination"])
    ctx["enforcer"] = find_enforcement_point(ctx["context"], table, primary)
    ctx["proxy"] = ctx["enforcer"] or ctx["caller"]
    ctx["onset"] = primary["onset"]
    ctx["phase"] = (primary["onset"], find_phase_end(classes, last))


def apply_latency_edge(ctx: dict, spans: list[dict], latency: dict, last: int) -> None:
    """Set the edge of a latency-only failure: no class failed, a histogram share fell."""
    ctx["mechanism"] = "latency_degradation"
    ctx["latency_only"] = True
    ctx["caller"], ctx["destination"] = choose_latency_edge(latency, spans)
    ctx["proxy"] = ctx["caller"]
    ctx["onset"] = latency["onset"]
    ctx["phase"] = (latency["onset"], last)


def choose_latency_mechanism(ctx: dict) -> str:
    """Return partial_ejection when outlier detection holds hosts out while nothing fails (the remaining hosts
    carry the load and slow down), else latency_degradation (the destination itself is slow)."""
    ejections = signals.read_overflow(ctx["overflow"], signals.EJECTIONS_GAUGE)
    if ejections and ejections["present"] and ejections["value"] > 0 and ctx["signatures"]["uh"] == 0:
        return "partial_ejection"
    return "latency_degradation"


def build_edge_context(bundle: dict, table: list[dict], classes: list[dict], latency: dict | None) -> dict:
    """Return the failing edge: mechanism, caller, destination, onset, primary phase and the measured counts."""
    window = bundle["window"]
    last = window["points"] - 1
    ctx = {"window": window, "context": bundle.get("context") or {}, "classes": classes, "latency": latency,
           "mechanism": None, "flag": None, "caller": None, "callers": [], "enforcer": None, "proxy": None,
           "destination": None, "onset": None, "phase": (1, last), "latency_only": False}
    if classes:
        apply_class_edge(ctx, table, classes, last)
    elif latency and latency.get("onset") is not None:
        apply_latency_edge(ctx, bundle["trace_spans"], latency, last)
    if latency and latency.get("onset") is not None and ctx["onset"] is not None:
        ctx["onset"] = min(ctx["onset"], latency["onset"])
    ctx["onset_at"] = common.format_minute(window, ctx["onset"])
    ctx["path"] = telemetry.collect_path_services(table, bundle["trace_spans"])
    ctx["signatures"] = signals.measure_signatures(table, ctx["destination"], ctx["phase"])
    ctx["overflow"] = signals.measure_overflow(table, ctx, ctx["phase"])
    if ctx["latency_only"]:
        ctx["mechanism"] = choose_latency_mechanism(ctx)
    return ctx


# --------------------------------------------------------------------
# DISCRIMINATOR (one sentence of numbers)
# --------------------------------------------------------------------


def build_latency_sentence(ctx: dict) -> str:
    """Return the latency part of the discriminator: which bucket share fell, from what to what, since when."""
    latency = ctx["latency"]
    labels = latency["labels"]
    where = labels.get("route") or labels.get("destination_service") or "the histogram"
    onset_at = common.format_minute(ctx["window"], latency["onset"])
    return (f"Latency on {where}: the share of requests within {latency['le']} ms fell from "
            f"{latency['baseline_share']:.2f} to {latency['recent_share']:.2f} from {onset_at}.")


def build_quiet_sentence(ctx: dict) -> str:
    """Return the discriminator when no 5xx/429 series stepped up in the window."""
    sig = ctx["signatures"]
    hours = int(ctx["window"]["points"] * ctx["window"]["step_seconds"] / 3600)
    return (f"No 5xx or 429 series stepped up in the {hours} h window (background 5xx stay at their usual "
            f"rate): 503 UO {common.format_count(sig['uo'])}, 503 UH {common.format_count(sig['uh'])}; "
            f"{signals.format_overflow(ctx['overflow'])}.")


def build_application_sentence(ctx: dict, start: str | None) -> str:
    """Return the discriminator when the destination answered 5xx itself (response_flags=- at both reporters)."""
    sig = ctx["signatures"]
    destination = ctx["destination"]
    text = (f"{ctx['classes'][0]['code']} with response_flags=- at both reporters since {start}: "
            f"{common.format_count(sig['app_source'])} at reporter=source and "
            f"{common.format_count(sig['app_destination'])} at reporter=destination, so {destination} answered "
            f"them itself. The local-overflow signature is absent: UO {common.format_count(sig['uo'])}, "
            f"UH {common.format_count(sig['uh'])}, {signals.format_overflow(ctx['overflow'])}.")
    if ctx["latency"]:
        text += " " + build_latency_sentence(ctx)
    return text


def format_callers(ctx: dict) -> str:
    """Return 'payments-api 10,265, fx-cache-warmer 897': every caller of the failing class with its count."""
    counts = ctx["classes"][0]["callers"] if ctx["classes"] else {}
    parts: list[str] = []
    for caller in ctx["callers"]:
        parts.append(f"{caller} {common.format_count(counts.get(caller))}")
    return ", ".join(parts)


def read_ejections(ctx: dict) -> str:
    """Return the highest outlier_detection_ejections_active sample, or 'not exported' when it has no series."""
    ejections = signals.read_overflow(ctx["overflow"], signals.EJECTIONS_GAUGE)
    if not ejections or not ejections["present"]:
        return "not exported"
    return common.format_count(ejections["value"])


def describe_refusal(ctx: dict) -> str:
    """Return why the requests never reached the destination: overflow at a sidecar or waypoint, or ejection."""
    destination = ctx["destination"]
    if ctx["flag"] == "UH":
        return (f"outlier detection in {ctx['caller']}'s sidecar ejected the {destination} hosts "
                f"(outlier_detection_ejections_active max {read_ejections(ctx)}), so no healthy upstream was left; "
                f"the cause is an outlier-detection setting on the {ctx['caller']} -> {destination} pool, not a "
                f"change inside either application.")
    if ctx["enforcer"]:
        return (f"the shared waypoint {ctx['enforcer']} refused them for every caller ({format_callers(ctx)}), so "
                f"the cause is a limit on the {destination} pool enforced at the waypoint, not in any caller's "
                f"sidecar; scaling a caller does not raise it.")
    return (f"{ctx['caller']}'s sidecar refused them, so the cause is a limit on the {ctx['caller']} -> "
            f"{destination} pool, not a change inside either application.")


def build_proxy_sentence(ctx: dict, start: str | None) -> str:
    """Return the discriminator when a proxy refused the calls (UO overflow or UH ejection)."""
    sig = ctx["signatures"]
    count = sig["uo"] if ctx["flag"] == "UO" else sig["uh"]
    where = "the caller's proxy"
    if ctx["enforcer"]:
        where = f"the shared waypoint {ctx['enforcer']} (reporter=waypoint)"
    return (f"503 with response_flags={ctx['flag']} at {where} since {start}: "
            f"{common.format_count(count)}, while the application-503 signature (response_flags=- at both "
            f"reporters) is {common.format_count(sig['app_source'])} at reporter=source and "
            f"{common.format_count(sig['app_destination'])} at reporter=destination; "
            f"{signals.format_overflow(ctx['overflow'])}. The requests never reached {ctx['destination']}: "
            f"{describe_refusal(ctx)}")


def build_latency_only_sentence(ctx: dict) -> str:
    """Return the discriminator when nothing failed but latency rose (gray failure or partial ejection)."""
    text = build_latency_sentence(ctx)
    if ctx["mechanism"] == "partial_ejection":
        text += (f" outlier_detection_ejections_active rose to {read_ejections(ctx)} on the {ctx['caller']} -> "
                 f"{ctx['destination']} pool while UH stayed {common.format_count(ctx['signatures']['uh'])}: "
                 f"outlier detection holds some {ctx['destination']} hosts out (partial ejection) and the "
                 f"remaining hosts carry their load.")
    return text + " No 5xx or 429 series stepped up, so availability is unchanged."


def build_discriminator(ctx: dict) -> str:
    """Return one sentence that names the numbers separating the failure modes on this edge."""
    start = common.format_minute(ctx["window"], ctx["phase"][0])
    if ctx["mechanism"] is None:
        return build_quiet_sentence(ctx)
    if ctx["latency_only"]:
        return build_latency_only_sentence(ctx)
    if ctx["flag"] == "-":
        return build_application_sentence(ctx, start)
    return build_proxy_sentence(ctx, start)
