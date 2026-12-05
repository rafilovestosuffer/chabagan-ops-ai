"""Advanced fixture adapter (backend/app/adapters/advanced.py): turns a Part II 72 h scenario file into the Part I
bundle shape, every change source normalised to one record and every record linked to its query (R9, R10)."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.adapters import fixtures
from app.domain import counters, intake
from app.domain.changes import common as changes_common
from app.domain.changes import events as change_events
from app.domain.changes import evidence as changes_evidence

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

ADVANCED_DIR = Path("fixtures") / "advanced"
VARIANTS_DIR = "variants"
# OTLP enums (opentelemetry-proto): span kind and status code numbers to the names Part I bundles use.
SPAN_KINDS = {0: "UNSPECIFIED", 1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}
STATUS_CODES = {0: "UNSET", 1: "OK", 2: "ERROR"}
# Envoy writes the legacy key, the stable SDK the new one (fixture note); the bundle keeps only the stable key.
STATUS_KEYS = ("http.response.status_code", "http.status_code")
STABLE_STATUS_KEY = "http.response.status_code"
SERVICE_KEY = "service.name"
# Kubernetes / Istio kinds, so 'destinationrules/x.yaml' and 'configmap/x' both become 'Kind/x'.
KNOWN_KINDS = (
    "DestinationRule", "VirtualService", "EnvoyFilter", "Sidecar", "PeerAuthentication", "Gateway",
    "Deployment", "StatefulSet", "DaemonSet", "ConfigMap", "Secret", "Service", "HorizontalPodAutoscaler",
)
# Short prefixes for minted change ids of sources without a commit sha.
CHANGE_PREFIX = {"gitops": "sync", "k8s_audit": "audit", "feature_flag": "flag"}
# Raw change keys mapped to named fields; the rest is kept under `detail`.
MAPPED_CHANGE_KEYS = {
    "source", "at", "repo", "sha", "author", "merged_by", "path", "field", "previous", "current", "value",
    "message", "change_record", "is_emergency", "signed", "squash", "verb", "note", "user", "actor", "resource",
}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def compute_digest(content: object) -> str:
    """Return a short sha256 of a record's content, so an evidence link can prove what it pointed at."""
    text = json.dumps(content, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def parse_window_zone(window: dict) -> timezone:
    """Return the fixture's own UTC offset, so OTLP nanosecond times print in the same zone as the window."""
    return intake.read_zone(window)


def format_nanos(nanos: str | int | None, zone: timezone) -> str | None:
    """Return an OTLP unix-nanosecond timestamp as an ISO time in the window's zone."""
    if nanos in (None, "") or not str(nanos).isdigit():
        return None
    seconds = int(nanos) / 1_000_000_000
    return datetime.fromtimestamp(seconds, tz=zone).isoformat()


def read_attribute_value(value: dict) -> object:
    """Return the plain value of one OTLP AnyValue (intValue arrives as a string)."""
    if "intValue" in value:
        number = intake.read_number(value["intValue"])
        return int(number) if number is not None else value["intValue"]
    if "doubleValue" in value:
        return intake.read_number(value["doubleValue"])
    if "boolValue" in value:
        return bool(value["boolValue"])
    return value.get("stringValue")


def normalise_attribute_key(key: str) -> str:
    """Return 'service.name' for any spelling of it ('Service_Name' in some log lines); other keys unchanged."""
    if key.lower().replace("_", ".") == SERVICE_KEY:
        return SERVICE_KEY
    return key


def flatten_attributes(attributes: list | dict | None) -> dict:
    """Return OTLP key/value attributes as a dict with normalised keys and the stable HTTP status key."""
    flat: dict = {}
    if isinstance(attributes, dict):
        items = [{"key": key, "value": {"stringValue": value}} for key, value in attributes.items()]
    else:
        items = attributes if isinstance(attributes, list) else []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str):
            continue
        value = item.get("value")
        flat[normalise_attribute_key(item["key"])] = read_attribute_value(value if isinstance(value, dict) else {})
    for key in STATUS_KEYS:
        if key in flat and flat[key] is not None:
            number = intake.read_number(flat[key])
            flat[STABLE_STATUS_KEY] = int(number) if number is not None else None
            break
    flat.pop("http.status_code", None)
    return flat


# --------------------------------------------------------------------
# FIXTURE FILES
# --------------------------------------------------------------------

def find_advanced_dir(root: Path | str | None) -> Path:
    """Return the fixtures/advanced folder under a repo root (default: this repo)."""
    base = Path(root) if root else fixtures.REPO
    return base / ADVANCED_DIR


def list_advanced(root: Path | str | None = None) -> list[dict]:
    """List scenarios I-Q from index.json and every file in variants/ (new variant files appear without code)."""
    folder = find_advanced_dir(root)
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    entries: list[dict] = []
    for item in index.get("scenarios", []):
        entries.append({"id": item["id"], "title": item["title"], "file": item["file"], "kind": "scenario"})
    indexed: dict[str, dict] = {}
    for item in index.get("variants", []):
        indexed[Path(item["file"]).name] = item
    for path in sorted((folder / VARIANTS_DIR).glob("*.json")):
        item = indexed.get(path.name, {})
        entries.append({
            "id": item.get("id", path.stem),
            "title": item.get("title", path.stem),
            "file": f"{VARIANTS_DIR}/{path.name}",
            "kind": "variant",
            "requirement": item.get("requirement"),
        })
    return entries


def load(root: Path | str | None, name: str) -> dict:
    """Return the raw document of one scenario or variant by its id (for example 'I' or 'http2')."""
    known: dict[str, str] = {}
    for entry in list_advanced(root):
        known[entry["id"]] = entry["file"]
    if name not in known:
        raise KeyError(name)
    path = find_advanced_dir(root) / known[name]
    return repair_shape(json.loads(path.read_text(encoding="utf-8")))


def repair_shape(doc: dict) -> dict:
    """Return the document as read, unless its window or counters are missing or malformed: then the repaired copy
    from domain/intake.py, so every reader of the raw document (SLO evaluator, recovery) sees the same safe shape.
    The gap lines themselves are produced again by to_bundle."""
    if isinstance(doc.get("window"), dict) and isinstance(doc.get("counters"), list):
        return doc
    clean, _gaps = intake.clean_advanced_doc(doc)
    return clean


# --------------------------------------------------------------------
# COUNTERS -> METRIC SERIES
# --------------------------------------------------------------------

def mint_metric_id(name: str, labels: dict) -> str:
    """Return a metric id from the series name and labels only: list order differs between fixture variants."""
    return "MET-" + compute_digest({"name": name, "labels": labels})[:8]


def build_counters(raw_counters: list[dict]) -> list[dict]:
    """Return the counter series with minted ids; values are shared, not copied (domain arithmetic only)."""
    series_list: list[dict] = []
    for raw in raw_counters:
        series_list.append({
            "id": mint_metric_id(raw["name"], raw["labels"]),
            "name": raw["name"],
            "labels": dict(raw["labels"]),
            "type": raw.get("type", "counter"),
            "values": raw["values"],
        })
    return series_list


def summarise_series(series: dict, window: dict) -> dict:
    """Return one metric_series summary: 72 h reset-safe increase (or last gauge value), first growth, gaps."""
    totals, gaps = counters.running_total(series["values"])
    first = counters.first_increase(totals)
    is_gauge = series["type"] == "gauge"
    selector = changes_evidence.format_selector(series["name"], series["labels"])
    hours = int(window["points"] * window["step_seconds"] / 3600)
    value = changes_common.read_last_gauge(series["values"]) if is_gauge else totals[-1]
    query = f"max_over_time({selector}[{hours}h])" if is_gauge else f"increase({selector}[{hours}h])"
    return {
        "id": series["id"],
        "name": series["name"],
        "labels": series["labels"],
        "type": series["type"],
        "value": value,
        "window_start": window["start"],
        "window_end": window["end"],
        "first_increase_minute": first,
        "first_increase_at": changes_common.format_minute(window, first) if first is not None else None,
        "resets": changes_common.count_resets(series["values"]),
        "gap_minutes": sorted(gaps),
        "backend": "metrics",
        "query": query,
        "digest": compute_digest({"name": series["name"], "labels": series["labels"], "values": series["values"]}),
    }


# --------------------------------------------------------------------
# OTLP -> TRACE SPANS AND LOG LINES
# --------------------------------------------------------------------

def read_resource_service(resource: dict | None) -> str | None:
    """Return the service.name resource attribute of one OTLP resource."""
    attributes = flatten_attributes((resource or {}).get("attributes"))
    return attributes.get(SERVICE_KEY)


def build_span(span: dict, service: str | None, zone: timezone) -> dict:
    """Return one OTLP span in the Part I trace_spans shape, with a content id, query and digest."""
    attributes = flatten_attributes(span.get("attributes"))
    start = int(span.get("startTimeUnixNano") or 0) if str(span.get("startTimeUnixNano") or 0).isdigit() else 0
    end = int(span.get("endTimeUnixNano") or start) if str(span.get("endTimeUnixNano") or start).isdigit() else start
    status = (span.get("status") or {}).get("code", 0)
    return {
        "id": f'SPN-{span["spanId"]}',
        "trace_id": span["traceId"],
        "span_id": span["spanId"],
        "parent_span_id": span.get("parentSpanId") or None,
        "service": service,
        "name": span.get("name"),
        "span_kind": SPAN_KINDS.get(span.get("kind"), "UNSPECIFIED"),
        "status_code": STATUS_CODES.get(status, "UNSET"),
        "http_status": attributes.get(STABLE_STATUS_KEY),
        "start": format_nanos(start, zone),
        "duration_ms": round((end - start) / 1_000_000, 3),
        "attributes": attributes,
        "backend": "traces",
        "query": f'{{ trace:id = "{span["traceId"]}" && span:id = "{span["spanId"]}" }}',
        "digest": compute_digest(span),
    }


def flatten_spans(otlp: dict, zone: timezone) -> list[dict]:
    """Return every span of the OTLP traces payload, each tagged with its resource's service."""
    spans: list[dict] = []
    for resource_spans in (otlp.get("traces") or {}).get("resourceSpans", []):
        service = read_resource_service(resource_spans.get("resource"))
        for scope in resource_spans.get("scopeSpans", []):
            for span in scope.get("spans", []):
                spans.append(build_span(span, service, zone))
    return spans


def build_log_line(record: dict, service: str | None, zone: timezone) -> dict:
    """Return one OTLP log record in the Part I log_lines shape, with a content id, query and digest."""
    attributes = flatten_attributes(record.get("attributes"))
    service_name = service or attributes.get(SERVICE_KEY)
    level = (record.get("severityText") or "").lower()
    trace_id = record.get("traceId") or None
    query = f'{{service_name="{service_name}"}} | severity="{level}"'
    if trace_id:
        query += f' | trace_id="{trace_id}"'
    return {
        "id": "LOG-" + compute_digest(record)[:8],
        "timestamp": format_nanos(record.get("timeUnixNano"), zone),
        "service": service_name,
        "level": level,
        "message": (record.get("body") or {}).get("stringValue", ""),
        "trace_id": trace_id,
        "span_id": record.get("spanId") or None,
        "response_flags": attributes.get("response_flags"),
        "upstream_cluster": attributes.get("upstream_cluster"),
        "reporter": attributes.get("reporter"),
        "attributes": attributes,
        "backend": "logs",
        "query": query,
        "digest": compute_digest(record),
    }


def flatten_logs(otlp: dict, zone: timezone) -> list[dict]:
    """Return every log record of the OTLP logs payload, each tagged with its resource's service."""
    lines: list[dict] = []
    for resource_logs in (otlp.get("logs") or {}).get("resourceLogs", []):
        service = read_resource_service(resource_logs.get("resource"))
        for scope in resource_logs.get("scopeLogs", []):
            for record in scope.get("logRecords", []):
                lines.append(build_log_line(record, service, zone))
    return lines


# --------------------------------------------------------------------
# CHANGE EVENTS -> CONFIG REVISIONS (four sources, one shape)
# --------------------------------------------------------------------

def find_kind(word: str) -> str | None:
    """Return the Kubernetes kind for a singular or plural lower-case resource word, or None."""
    lowered = word.lower()
    for kind in KNOWN_KINDS:
        if lowered in (kind.lower(), kind.lower() + "s"):
            return kind
    return None


def build_object(raw: dict) -> str | None:
    """Return 'Kind/name' for the object a change touches, or None when the event does not say."""
    source = raw.get("source")
    if source == "git":
        path = Path(str(raw.get("path") or ""))
        if not path.suffix:
            return None
        kind = find_kind(path.parent.name) or "File"
        return f"{kind}/{path.stem}"
    if source == "k8s_audit":
        resource = str(raw.get("resource") or "")
        if "/" not in resource:
            return resource or None
        word, name = resource.split("/", 1)
        return f"{find_kind(word) or word}/{name}"
    if source == "feature_flag":
        return f'FeatureFlag/{raw.get("flag")}'
    if source == "gitops":
        name = raw.get("app") or raw.get("name")
        return f'{raw.get("kind") or "Application"}/{name}' if name else None
    return None


def find_actor(raw: dict) -> str | None:
    """Return who made the change in this source: git author, flag actor, audit user, gitops initiator."""
    for key in ("author", "actor", "user", "initiated_by"):
        if raw.get(key):
            return raw[key]
    return None


def build_change_query(raw: dict) -> str:
    """Return the command or query that would fetch this change event from its own system."""
    source = raw.get("source")
    if source == "git":
        return f'git -C {raw.get("repo")} show {raw.get("sha")} -- {raw.get("path")}'
    if source == "gitops":
        name = raw.get("app") or raw.get("name")
        return f'{raw.get("controller")} history {name} --revision {raw.get("revision")} --at {raw.get("at")}'
    if source == "k8s_audit":
        return (
            f'audit.log | verb="{raw.get("verb")}" objectRef="{raw.get("resource")}" '
            f'user="{raw.get("user")}" time="{raw.get("at")}"'
        )
    if source == "feature_flag":
        return f'{raw.get("provider")} flag history {raw.get("flag")} --at {raw.get("at")}'
    return f'changes | source="{source}" time="{raw.get("at")}"'


def mint_change_event(raw: dict) -> str:
    """Return the change event id: the commit sha for git, a content digest for sources without one."""
    source = raw.get("source")
    if source == "git" and raw.get("sha"):
        return str(raw["sha"])
    prefix = CHANGE_PREFIX.get(source, str(source))
    return f"{prefix}-{compute_digest(raw)[:8]}"


def count_change_events(events: list[dict]) -> dict[str, int]:
    """Return how many records each change event has (one git commit can change several fields)."""
    counts: dict[str, int] = {}
    for raw in events:
        key = mint_change_event(raw)
        counts[key] = counts.get(key, 0) + 1
    return counts


def find_sync_times(events: list[dict]) -> dict[str, str]:
    """Return revision -> time of the first GitOps event that applied it. Skipped or failed syncs do not count, nor
    does a drift correction: it re-applies a revision that was already live, so it does not date the first sync."""
    synced: dict[str, str] = {}
    for raw in events:
        if raw.get("source") != "gitops" or not raw.get("revision"):
            continue
        result = str(raw.get("result") or "").lower()
        if "skip" in result or "fail" in result or "drift" in result:
            continue
        if raw["revision"] not in synced:
            synced[raw["revision"]] = raw["at"]
    return synced


def normalise_change(raw: dict, record_count: int, synced: dict[str, str]) -> dict:
    """Return one change event of any source in the shared config_revisions shape."""
    change_event = mint_change_event(raw)
    field = raw.get("field")
    record_id = f"CHG-{change_event}"
    if record_count > 1:
        leaf = str(field).split(".")[-1] if field else compute_digest(raw)[:6]
        record_id = f"{record_id}-{leaf}"
    author = find_actor(raw)
    merged_by = raw.get("merged_by")
    current = raw["current"] if "current" in raw else raw.get("value")
    detail: dict = {}
    for key, value in raw.items():
        if key not in MAPPED_CHANGE_KEYS:
            detail[key] = value
    is_git = raw.get("source") == "git"
    return {
        "id": record_id, "change_event": change_event, "source": raw.get("source"), "at": raw.get("at"),
        "repository": raw.get("repo"), "path": raw.get("path") or raw.get("resource"), "object": build_object(raw),
        "field": field, "previous": raw.get("previous"), "current": current,
        "author": author, "merged_by": merged_by,
        "principal_type": change_events.classify_principal(author),
        "merger_type": change_events.classify_principal(merged_by) if merged_by else None,
        "committed_at": raw.get("at") if is_git else None, "merged_at": raw.get("merged_at"),
        "synced_at": synced.get(change_event) if is_git else None,
        "message": raw.get("message"), "change_record": raw.get("change_record"),
        "is_emergency": bool(raw.get("is_emergency", False)), "signed": raw.get("signed"),
        "squash": raw.get("squash"), "verb": raw.get("verb"), "note": raw.get("note"), "detail": detail,
        "backend": "changes", "query": build_change_query(raw), "digest": compute_digest(raw),
    }


def read_change_order(record: dict) -> tuple[str, str]:
    """Return the sort key of a change record: time, then id (never the position in the file)."""
    return (record["at"] or "", record["id"])


def normalise_changes(events: list[dict]) -> list[dict]:
    """Return every change event of the four sources normalised, in time order."""
    counts = count_change_events(events)
    synced = find_sync_times(events)
    records: list[dict] = []
    for raw in events:
        records.append(normalise_change(raw, counts[mint_change_event(raw)], synced))
    records.sort(key=read_change_order)
    return records


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def to_bundle(doc: dict) -> dict:
    """Return the Part I bundle shape for one Part II document; the loaded document is not changed. Malformed input
    is repaired or set aside first (domain/intake.py); what was missing is listed in bundle["intake_gaps"]."""
    doc, gaps = intake.clean_advanced_doc(doc)
    window = dict(doc["window"])
    zone = parse_window_zone(window)
    series_list = build_counters(doc["counters"])
    summaries: list[dict] = []
    for series in series_list:
        summaries.append(summarise_series(series, window))
    context = copy.deepcopy(doc.get("context") or {})
    context.setdefault("decision_time", window["end"])
    otlp = doc.get("otlp") or {}
    return {
        "scenario": doc.get("scenario"),
        "title": doc.get("title"),
        "window": window,
        "context": context,
        "notes": list(doc.get("notes") or []),
        "counters": series_list,
        "metric_series": summaries,
        "trace_spans": flatten_spans(otlp, zone),
        "log_lines": flatten_logs(otlp, zone),
        "config_revisions": normalise_changes(doc.get("change_events") or []),
        "intake_gaps": gaps,
    }


def bundle_ids_are_unique(bundle: dict) -> bool:
    """Return True when no two evidence records share an id (a minted id must name one record)."""
    seen: set[str] = set()
    for key in ("metric_series", "trace_spans", "log_lines", "config_revisions"):
        for record in bundle.get(key, []):
            if record["id"] in seen:
                return False
            seen.add(record["id"])
    return True

