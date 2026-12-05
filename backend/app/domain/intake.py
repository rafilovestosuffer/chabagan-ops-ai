"""Input intake (backend/app/domain/intake.py): repair or set aside malformed telemetry before any rule reads it, and
say what was missing. Statement line 863: preserve the input, mark for manual review, never invent; R7: every failed
join is a gap.

Full Flow:
  STEP 1: Read times the same way everywhere (Z, any offset, no offset = the window's zone, epoch s/ms/us/ns)
  STEP 2: Part I: clean_request_bundle repairs the bundle and the request rows in place and returns the gap strings
  STEP 3: Part II: clean_advanced_doc returns a repaired copy of the raw document plus its gap strings

Pure standard library: the domain imports no adapter or framework.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, tzinfo

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

OUTCOMES = ("success", "error")
REVISION_IDENTITY = ("object_kind", "object_name", "field", "commit_sha")
REVISION_TIMES = ("committed_at", "merged_at", "synced_at")
REVISION_VALUES = ("previous_value", "current_value")
CHANGE_TIMES = ("at", "merged_at")
FLAG_EXCLUSIONS = {"is_canary": "canary-route", "mesh_rejected": "mesh-rejected"}
EVIDENCE_SECTIONS = ("metric_series", "log_lines", "trace_spans", "config_revisions")


# --------------------------------------------------------------------
# STEP 1: TIMES
# --------------------------------------------------------------------

def read_zone(window: object) -> tzinfo:
    """Return the zone of the window's start (UTC when the start is missing or has no offset)."""
    if isinstance(window, dict) and isinstance(window.get("start"), str):
        try:
            return datetime.fromisoformat(window["start"]).tzinfo or UTC
        except ValueError:
            return UTC
    return UTC


def read_epoch(number: float) -> datetime:
    """Return an epoch number as an aware UTC time; the unit (s, ms, us, ns) is read from its size."""
    for limit, scale in ((1e17, 1e9), (1e14, 1e6), (1e11, 1e3)):
        if abs(number) >= limit:
            return datetime.fromtimestamp(number / scale, tz=UTC)
    return datetime.fromtimestamp(number, tz=UTC)


def normalise_time(value: object, zone: tzinfo) -> tuple[str | None, str | None]:
    """Return (aware ISO time or None, note or None). No offset is read in `zone` and noted; unreadable -> None."""
    if value is None or value == "":
        return None, None
    try:
        if isinstance(value, bool):
            raise TypeError
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
            return read_epoch(float(value)).astimezone(zone).isoformat(), "epoch number read as a time"
        if not isinstance(value, str):
            raise TypeError
        moment = datetime.fromisoformat(value.strip())
    except (TypeError, ValueError, OverflowError, OSError):
        return None, f"unreadable time {str(value)[:40]!r}"
    if moment.tzinfo is None:
        return moment.replace(tzinfo=zone).isoformat(), "time without an offset read in the window's zone"
    return moment.isoformat(), None


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def read_number(value: object) -> float | None:
    """Return a finite number from a number or numeric string, else None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def keep_dicts(value: object) -> list[dict]:
    """Return the dict items of a list (anything else: an empty list)."""
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def drop_duplicates(records: list[dict], section: str, gaps: list[str]) -> list[dict]:
    """Keep the first record of each id; a gap for every later copy."""
    seen: set[str] = set()
    kept: list[dict] = []
    for rec in records:
        if rec["id"] in seen:
            gaps.append(f"{section}: duplicate id {rec['id']} ignored (first copy kept)")
            continue
        seen.add(rec["id"])
        kept.append(rec)
    return kept


def text_or_none(value: object) -> str | None:
    """Return a string unchanged, None for None, anything else as text."""
    if value is None or isinstance(value, str):
        return value
    return str(value)


# --------------------------------------------------------------------
# STEP 2: PART I BUNDLE
# --------------------------------------------------------------------

def clean_window(bundle: dict, gaps: list[str]) -> None:
    """Make window a dict with aware ISO start/end; fall back to the metric window, else None, with a gap."""
    window = bundle.get("window") if isinstance(bundle.get("window"), dict) else {}
    bundle["window"] = window
    metrics = keep_dicts(bundle.get("metric_series"))
    for key, metric_key in (("start", "window_start"), ("end", "window_end")):
        value, _note = normalise_time(window.get(key), read_zone(window))
        if value is None:
            fallback = next((m.get(metric_key) for m in metrics if isinstance(m.get(metric_key), str)), None)
            value, _note = normalise_time(fallback, UTC)
            source = "taken from the metric window" if value else "unknown"
            gaps.append(f"window {key} missing or unreadable: {source}; manual review")
        window[key] = value


def find_entry_service(context: object, configured: str) -> str:
    """Return the user-facing service of a Part I fixture: the configured name when the service directory has it,
    else the service right after the edge on the fixture's edge path (renamed fixtures name their own services)."""
    if not isinstance(context, dict):
        return configured
    ids = {s.get("id") for s in context.get("services") or [] if isinstance(s, dict)}
    if configured in ids:
        return configured
    path = context.get("edge_path")
    if isinstance(path, list) and len(path) > 1 and isinstance(path[1], str) and path[1] in ids:
        return path[1]
    return configured


def clean_context(bundle: dict, default_service: str | None, gaps: list[str]) -> None:
    """Make context a dict with a list of service dicts (each with an id) and a list edge_path."""
    context = bundle.get("context") if isinstance(bundle.get("context"), dict) else None
    if context is None:
        gaps.append("context missing: no service directory or edge path; owners unknown")
        context = {}
    bundle["context"] = context
    services = [s for s in keep_dicts(context.get("services")) if isinstance(s.get("id"), str) and s["id"]]
    if not services:
        gaps.append("service directory missing or empty: owners unknown")
    elif len(services) != len(context.get("services") or []):
        gaps.append("service directory: entries without an id ignored")
    context["services"] = services
    if not isinstance(context.get("edge_path"), list):
        gaps.append("edge path missing: user-facing path unknown")
        context["edge_path"] = []
    if default_service and not any(s["id"] == default_service for s in services):
        gaps.append(f"service {default_service} is not in the service directory: owner unknown")


def clean_metrics(bundle: dict, gaps: list[str]) -> None:
    """Keep metric records with an id, a name, dict labels and a finite numeric value."""
    kept: list[dict] = []
    for rec in keep_dicts(bundle.get("metric_series")):
        rid = rec.get("id")
        if not isinstance(rid, str) or not rid or not isinstance(rec.get("name"), str):
            gaps.append(f"metric record {rid!r} has no id or name: ignored")
            continue
        value = read_number(rec.get("value"))
        if value is None or value < 0:
            gaps.append(f"metric {rid} value {str(rec.get('value'))[:20]!r} is not a usable count: ignored; manual review")
            continue
        rec["value"] = int(value) if value == int(value) and not isinstance(rec.get("value"), float) else value
        if not isinstance(rec.get("labels"), dict):
            gaps.append(f"metric {rid} has no labels: service unknown")
            rec["labels"] = {}
        kept.append(rec)
    bundle["metric_series"] = drop_duplicates(kept, "metric_series", gaps)
    note_ambiguous_series(bundle["metric_series"], gaps)


def note_ambiguous_series(metrics: list[dict], gaps: list[str]) -> None:
    """Gap when two metric series share a name and labels: a missing label (rollout, status) makes a canary or
    rate-limited series look like the whole-edge series, so the metric path could count that traffic."""
    seen: dict[str, str] = {}
    for rec in metrics:
        key = rec["name"] + repr(sorted(rec["labels"].items()))
        if key in seen:
            gaps.append(f"metrics {seen[key]} and {rec['id']} have the same name and labels: a label is missing, so "
                        "the metric path cannot tell which one is the whole edge (canary or rate-limited traffic may "
                        "be counted); manual review")
        else:
            seen[key] = rec["id"]


def clean_logs(bundle: dict, gaps: list[str]) -> None:
    """Keep log records with an id; message becomes text (None -> ''), level text or None."""
    kept: list[dict] = []
    for rec in keep_dicts(bundle.get("log_lines")):
        if not isinstance(rec.get("id"), str) or not rec["id"]:
            gaps.append("log record without an id: ignored")
            continue
        if rec.get("message") in (None, ""):
            gaps.append(f"log {rec['id']} has no message")
        rec["message"] = text_or_none(rec.get("message")) or ""
        level = rec.get("level")
        rec["level"] = level.lower() if isinstance(level, str) else None
        kept.append(rec)
    bundle["log_lines"] = drop_duplicates(kept, "log_lines", gaps)


def clean_spans(bundle: dict, gaps: list[str]) -> None:
    """Keep span records with an id; attributes always a dict."""
    kept: list[dict] = []
    for rec in keep_dicts(bundle.get("trace_spans")):
        if not isinstance(rec.get("id"), str) or not rec["id"]:
            gaps.append("trace span without an id: ignored")
            continue
        if not isinstance(rec.get("attributes"), dict):
            gaps.append(f"span {rec['id']} has no attributes: status and flags unknown")
            rec["attributes"] = {}
        kept.append(rec)
    bundle["trace_spans"] = drop_duplicates(kept, "trace_spans", gaps)


def clean_revision(rec: dict, zone: tzinfo, gaps: list[str]) -> list[str]:
    """Repair one config revision in place; return the identity fields it is missing."""
    rid = rec["id"]
    missing = [k for k in REVISION_IDENTITY if not isinstance(rec.get(k), str) or not rec[k].strip()]
    for key in REVISION_VALUES:
        value = rec.get(key)
        if isinstance(value, (list, dict)):
            gaps.append(f"change record {rid}: {key} is not a single value: treated as unknown")
            value = None
        elif value == "":
            value = None
        if value is None:
            gaps.append(f"change record {rid}: {key} unknown")
        rec[key] = value if value is None or isinstance(value, str) else str(value)
    for key in ("author", "message"):
        rec[key] = text_or_none(rec.get(key))
    for key in REVISION_TIMES:
        if key not in rec:
            continue  # an absent optional time stays absent (no new keys on a clean record)
        rec[key], note = normalise_time(rec[key], zone)
        if note:
            gaps.append(f"change record {rid}: {key}: {note}")
    if rec.get("committed_at") is None:
        gaps.append(f"change record {rid}: commit time unknown")
    return missing


def clean_revisions(bundle: dict, zone: tzinfo, gaps: list[str]) -> None:
    """Repair every revision; records missing an identity field move to incomplete_revisions."""
    kept: list[dict] = []
    incomplete: list[dict] = []
    for rec in keep_dicts(bundle.get("config_revisions")):
        if not isinstance(rec.get("id"), str) or not rec["id"].strip():
            gaps.append("change record without an id: ignored; manual review")
            continue
        missing = clean_revision(rec, zone, gaps)
        if missing:
            gaps.append(f"change record {rec['id']} is incomplete (missing {', '.join(missing)}): it cannot be attributed; manual review")
            incomplete.append(rec)
            continue
        kept.append(rec)
    bundle["config_revisions"] = drop_duplicates(kept, "config_revisions", gaps)
    bundle["incomplete_revisions"] = incomplete


def clean_rows(rows: list[dict], default_service: str | None, gaps: list[str]) -> None:
    """Repair the request rows in place: known outcome, bool flags, int attempt, route and service present."""
    bad_outcome = bad_attempt = 0
    unknown_flags = {"is_canary": 0, "mesh_rejected": 0}
    kept: list[dict] = []
    for row in rows:
        if row.get("outcome") not in OUTCOMES:
            bad_outcome += 1
            continue
        for key in unknown_flags:
            if not isinstance(row.get(key), bool):
                if row.get(key) not in (0, 1):
                    unknown_flags[key] += 1
                row[key] = bool(row.get(key)) if row.get(key) in (0, 1) else False
        attempt = row.get("attempt_number")
        if not isinstance(attempt, int) or isinstance(attempt, bool):
            number = read_number(attempt)
            row["attempt_number"] = int(number) if number is not None and number >= 1 else 1
            bad_attempt += 1
        if not isinstance(row.get("route"), str):
            row["route"] = "unknown"
        if not isinstance(row.get("service"), str):
            row["service"] = default_service
        kept.append(row)
    if bad_outcome:
        gaps.append(f"{bad_outcome} request rows have an outcome other than success/error: left out of the indicator")
    if bad_attempt:
        gaps.append(f"{bad_attempt} request rows have a missing or unreadable attempt number: read as first attempts, "
                    "so retries may be counted as user requests and the indicator may be too high; manual review")
    for key, count in unknown_flags.items():
        if count:
            gaps.append(f"{count} request rows have no {key} value: read as false, so the {FLAG_EXCLUSIONS[key]} "
                        "exclusion cannot apply to them and the indicator may include that traffic; manual review")
    if bad_outcome:
        rows[:] = kept


def clean_request_bundle(bundle: dict, rows: list[dict], default_service: str | None) -> list[str]:
    """Repair a Part I bundle and its request rows IN PLACE; return the gap strings (also bundle["intake_gaps"])."""
    gaps: list[str] = []
    clean_window(bundle, gaps)
    zone = read_zone(bundle["window"])
    clean_context(bundle, default_service, gaps)
    clean_metrics(bundle, gaps)
    clean_logs(bundle, gaps)
    clean_spans(bundle, gaps)
    clean_revisions(bundle, zone, gaps)
    clean_rows(rows, default_service, gaps)
    for section in EVIDENCE_SECTIONS:
        if not bundle[section]:
            gaps.append(f"no {section} records: that evidence is missing")
    bundle["intake_gaps"] = gaps
    return gaps


# --------------------------------------------------------------------
# STEP 3: PART II DOCUMENT
# --------------------------------------------------------------------

def clean_counter_values(values: object, points: int | None) -> tuple[list, int, bool]:
    """Return (values with numbers or None, how many samples were unreadable, whether the length was repaired)."""
    raw = values if isinstance(values, list) else []
    out: list = []
    bad = 0
    for value in raw:
        number = None if value is None else read_number(value)
        if value is not None and (number is None or number < 0):
            bad += 1
            number = None
        out.append(number if number is None or not isinstance(value, int) else value)
    resized = False
    if points and len(out) < points:
        out = (out + [None] * points)[:points]
        resized = True
    return out, bad, resized


def clean_counters(doc: dict, points: int | None, gaps: list[str]) -> list[dict]:
    """Return the counter series with a name, dict labels and a full-length list of numbers or None."""
    if not isinstance(doc.get("counters"), list):
        gaps.append("counters missing: no metric evidence; manual review")
    out: list[dict] = []
    for raw in keep_dicts(doc.get("counters")):
        if not isinstance(raw.get("name"), str):
            gaps.append("counter series without a name: ignored")
            continue
        series = dict(raw)
        if not isinstance(raw.get("labels"), dict):
            gaps.append(f"counter {raw['name']} has no labels: ignored labels")
            series["labels"] = {}
        series["values"], bad, resized = clean_counter_values(raw.get("values"), points)
        label = f"counter {raw['name']} {series['labels']}"
        if bad:
            gaps.append(f"{label}: {bad} unreadable samples treated as missed scrapes")
        if resized:
            gaps.append(f"{label}: {len(raw.get('values') or [])} samples for {points} window points; missing points are gaps")
        out.append(series)
    return out


def clean_advanced_window(doc: dict, gaps: list[str]) -> dict:
    """Return a window dict with start, end, step_seconds and points; unknown parts are noted as gaps."""
    window = dict(doc["window"]) if isinstance(doc.get("window"), dict) else {}
    if not window:
        gaps.append("window missing: times cannot be placed in the window; manual review")
    zone = read_zone(window)
    for key in ("start", "end"):
        window[key], note = normalise_time(window.get(key), zone)
        if note or window[key] is None:
            gaps.append(f"window {key}: {note or 'missing'}")
    step = read_number(window.get("step_seconds"))
    window["step_seconds"] = int(step) if step and step > 0 else 60
    lengths = [len(c.get("values") or []) for c in keep_dicts(doc.get("counters")) if isinstance(c.get("values"), list)]
    points = read_number(window.get("points"))
    window["points"] = int(points) if points and points > 0 else (max(lengths) if lengths else 0)
    if window["start"] is None and window["end"]:
        gaps.append("window start unknown")
    if window["start"] is None or window["end"] is None:
        anchor = window["end"] or window["start"] or datetime(1970, 1, 1, tzinfo=UTC).isoformat()
        window["start"] = window["start"] or anchor
        window["end"] = window["end"] or anchor
        gaps.append("window bounds unknown: placeholder used only to keep the input readable; manual review")
    return window


def clean_span(span: dict, gaps: list[str]) -> dict | None:
    """Return a span with string ids and numeric times, or None (with a gap) when it has no ids."""
    if not isinstance(span.get("traceId"), str) or not span["traceId"] or not isinstance(span.get("spanId"), str) or not span["spanId"]:
        gaps.append(f"span {str(span.get('spanId'))[:20]!r} has no trace or span id: ignored (failed join)")
        return None
    out = dict(span)
    for key in ("startTimeUnixNano", "endTimeUnixNano"):
        if out.get(key) is not None and not str(out[key]).isdigit():
            gaps.append(f"span {span['spanId']}: {key} {str(out[key])[:20]!r} unreadable")
            out.pop(key)
    if out.get("attributes") is not None and not isinstance(out["attributes"], (list, dict)):
        gaps.append(f"span {span['spanId']}: attributes unreadable")
        out["attributes"] = None
    if out.get("status") is not None and not isinstance(out["status"], dict):
        gaps.append(f"span {span['spanId']}: status unreadable")
        out["status"] = {}
    return out


def clean_log_record(record: dict, gaps: list[str]) -> dict:
    """Return a log record with a dict body, readable time and list/dict attributes."""
    out = dict(record)
    body = out.get("body")
    if body is None:
        gaps.append("log record without a body")
        out["body"] = {}
    elif not isinstance(body, dict):
        out["body"] = {"stringValue": str(body)}
    elif "stringValue" in body and not isinstance(body["stringValue"], str):
        out["body"] = {"stringValue": text_or_none(body["stringValue"]) or ""}
    if out.get("timeUnixNano") is not None and not str(out["timeUnixNano"]).isdigit():
        gaps.append(f"log record time {str(out['timeUnixNano'])[:20]!r} unreadable")
        out.pop("timeUnixNano")
    if out.get("attributes") is not None and not isinstance(out["attributes"], (list, dict)):
        gaps.append("log record attributes unreadable: ignored")
        out["attributes"] = None
    return out


def clean_scopes(container: object, outer: str, inner: str, items: str, fix, gaps: list[str]) -> dict:
    """Return an OTLP container with only list-of-dict levels and each leaf item passed through fix."""
    resources = []
    for resource in keep_dicts((container or {}).get(outer) if isinstance(container, dict) else None):
        scopes = []
        for scope in keep_dicts(resource.get(inner)):
            kept = [x for x in (fix(item, gaps) for item in keep_dicts(scope.get(items))) if x is not None]
            scopes.append({**scope, items: kept})
        resources.append({**resource, inner: scopes})
    return {outer: resources}


def clean_otlp(doc: dict, gaps: list[str]) -> dict:
    """Return the otlp block with traces and logs in a readable shape; missing signals are gaps."""
    otlp = doc.get("otlp") if isinstance(doc.get("otlp"), dict) else {}
    if not otlp.get("traces"):
        gaps.append("no traces: no span can confirm the failing call")
    if not otlp.get("logs"):
        gaps.append("no logs")
    return {**otlp,
            "traces": clean_scopes(otlp.get("traces"), "resourceSpans", "scopeSpans", "spans", clean_span, gaps),
            "logs": clean_scopes(otlp.get("logs"), "resourceLogs", "scopeLogs", "logRecords", clean_log_record, gaps)}


def clean_change_events(doc: dict, zone: tzinfo, gaps: list[str]) -> list[dict]:
    """Return change events with aware ISO times; unreadable times become None, missing sha/field are noted."""
    out: list[dict] = []
    for raw in keep_dicts(doc.get("change_events")):
        event = dict(raw)
        label = str(raw.get("sha") or raw.get("revision") or raw.get("source") or "change")[:20]
        for key in CHANGE_TIMES:
            if key in event:
                event[key], note = normalise_time(event[key], zone)
                if note:
                    gaps.append(f"change {label}: {key}: {note}")
        if event.get("at") is None:
            gaps.append(f"change {label}: time unknown; manual review")
        if raw.get("source") == "git" and not raw.get("sha"):
            gaps.append(f"git change at {event.get('at')}: sha unknown; manual review")
        if raw.get("source") == "git" and not raw.get("field"):
            gaps.append(f"change {label}: field path unknown; manual review")
        out.append(event)
    return out


def clean_advanced_doc(doc: dict) -> tuple[dict, list[str]]:
    """Return a repaired shallow copy of a Part II document and its gap strings; the input is not changed."""
    gaps: list[str] = []
    window = clean_advanced_window(doc, gaps)
    zone = read_zone(window)
    clean = dict(doc)
    clean["window"] = window
    clean["context"] = doc.get("context") if isinstance(doc.get("context"), dict) else {}
    if not isinstance(doc.get("context"), dict):
        gaps.append("context missing: controllers and mesh mode unknown")
    clean["counters"] = clean_counters(doc, window["points"] or None, gaps)
    clean["otlp"] = clean_otlp(doc, gaps)
    clean["change_events"] = clean_change_events(doc, zone, gaps)
    clean["notes"] = doc.get("notes") if isinstance(doc.get("notes"), list) else []
    return clean, gaps
