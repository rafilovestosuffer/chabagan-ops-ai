"""Telemetry Store: one backend per signal (backend/app/adapters/telemetry_store.py)

Three SQLite tables in the platform database (CHA_DB_PATH): otel_spans, otel_logs, otel_metric_points, plus an ingest
receipt log. The OpenTelemetry Collector exports OTLP/JSON here; queries return evidence records (id, backend, query,
digest) so every claim can be re-run.

Full Flow:
  STEP 1: Flatten OTLP/JSON (traces, logs, metrics) into rows (R7)
  STEP 2: Store rows once — spans by (trace_id, span_id), logs by content hash, points by series + timestamp (R7)
  STEP 3: Query by trace id, service or window and return evidence records (R9)
"""

from __future__ import annotations

import hashlib
import json
import time
from contextlib import closing

from app.adapters import store

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS otel_spans (
  trace_id TEXT NOT NULL, span_id TEXT NOT NULL, parent_span_id TEXT, service TEXT, name TEXT, kind INTEGER,
  start_ns INTEGER, end_ns INTEGER, status_code INTEGER, attributes TEXT, collector TEXT, received_at TEXT,
  PRIMARY KEY (trace_id, span_id)
);
CREATE INDEX IF NOT EXISTS otel_spans_service ON otel_spans(service, start_ns);
CREATE TABLE IF NOT EXISTS otel_logs (
  hash TEXT PRIMARY KEY, service TEXT, ts_ns INTEGER, severity TEXT, body TEXT, trace_id TEXT, span_id TEXT,
  attributes TEXT, collector TEXT, received_at TEXT
);
CREATE INDEX IF NOT EXISTS otel_logs_trace ON otel_logs(trace_id);
CREATE TABLE IF NOT EXISTS otel_metric_points (
  name TEXT NOT NULL, series TEXT NOT NULL, ts_ns INTEGER NOT NULL, kind TEXT, value REAL, extra TEXT,
  exemplars TEXT, collector TEXT, received_at TEXT,
  PRIMARY KEY (name, series, ts_ns)
);
CREATE TABLE IF NOT EXISTS otel_ingest (
  id INTEGER PRIMARY KEY AUTOINCREMENT, signal TEXT NOT NULL, source TEXT, received_at TEXT NOT NULL,
  received_unix REAL NOT NULL, accepted INTEGER NOT NULL, duplicates INTEGER NOT NULL
);
"""

BACKENDS = {"traces": "sqlite:otel_spans", "logs": "sqlite:otel_logs", "metrics": "sqlite:otel_metric_points"}
METRIC_KINDS = ("gauge", "sum", "histogram", "exponentialHistogram", "summary")


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def connect_with_schema():
    """Open a connection to the platform database with the telemetry tables created."""
    conn = store.connect()
    conn.executescript(SCHEMA)
    return conn


def decode_any_value(value: dict | None):
    """Return the Python value of an OTLP/JSON AnyValue."""
    if not value:
        return None
    if "stringValue" in value:
        return value["stringValue"]
    if "intValue" in value:
        return int(value["intValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "boolValue" in value:
        return bool(value["boolValue"])
    if "arrayValue" in value:
        items: list = []
        for item in value["arrayValue"].get("values", []):
            items.append(decode_any_value(item))
        return items
    if "kvlistValue" in value:
        return decode_attributes(value["kvlistValue"].get("values", []))
    return None


def decode_attributes(attributes: list[dict] | None) -> dict:
    """Return {key: value} from an OTLP/JSON attribute list."""
    out: dict = {}
    for attr in attributes or []:
        out[attr["key"]] = decode_any_value(attr.get("value"))
    return out


def build_digest(rows: list[dict]) -> str:
    """Return a short sha256 digest of query result rows (the evidence fingerprint)."""
    return hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()[:16]


def build_evidence(signal: str, sql: str, params: list, rows: list[dict]) -> dict:
    """Return an evidence record for a query: id, backend, the exact query and its result digest."""
    digest = build_digest(rows)
    return {"id": f"ev-{signal}-{digest[:8]}", "backend": BACKENDS[signal], "query": {"sql": sql, "params": params},
            "digest": digest, "rows": len(rows)}


# --------------------------------------------------------------------
# STEP 1: FLATTEN OTLP/JSON
# --------------------------------------------------------------------

def flatten_spans(payload: dict, source: str) -> list[dict]:
    """Return one row per span in an OTLP/JSON ExportTraceServiceRequest."""
    rows: list[dict] = []
    for resource_spans in payload.get("resourceSpans", []):
        resource = decode_attributes((resource_spans.get("resource") or {}).get("attributes"))
        for scope_spans in resource_spans.get("scopeSpans", []):
            for span in scope_spans.get("spans", []):
                rows.append({
                    "trace_id": (span.get("traceId") or "").lower(),
                    "span_id": (span.get("spanId") or "").lower(),
                    "parent_span_id": (span.get("parentSpanId") or "").lower(),
                    "service": resource.get("service.name"),
                    "name": span.get("name"),
                    "kind": int(span.get("kind") or 0),
                    "start_ns": int(span.get("startTimeUnixNano") or 0),
                    "end_ns": int(span.get("endTimeUnixNano") or 0),
                    "status_code": int((span.get("status") or {}).get("code") or 0),
                    "attributes": decode_attributes(span.get("attributes")),
                    "collector": resource.get("collector.name") or source,
                })
    return rows


def flatten_logs(payload: dict, source: str) -> list[dict]:
    """Return one row per log record in an OTLP/JSON ExportLogsServiceRequest, keyed by a content hash."""
    rows: list[dict] = []
    for resource_logs in payload.get("resourceLogs", []):
        resource = decode_attributes((resource_logs.get("resource") or {}).get("attributes"))
        for scope_logs in resource_logs.get("scopeLogs", []):
            for record in scope_logs.get("logRecords", []):
                row = {
                    "service": resource.get("service.name"),
                    "ts_ns": int(record.get("timeUnixNano") or record.get("observedTimeUnixNano") or 0),
                    "severity": record.get("severityText") or str(record.get("severityNumber") or ""),
                    "body": decode_any_value(record.get("body")),
                    "trace_id": (record.get("traceId") or "").lower(),
                    "span_id": (record.get("spanId") or "").lower(),
                    "attributes": decode_attributes(record.get("attributes")),
                }
                row["hash"] = build_digest([row])
                row["collector"] = resource.get("collector.name") or source
                rows.append(row)
    return rows


def extract_point_value(kind: str, point: dict) -> tuple[float, dict]:
    """Return (value, extra) for one metric data point: the number, or the count for histograms and summaries."""
    if kind in ("gauge", "sum"):
        raw = point.get("asDouble", point.get("asInt", 0))
        return float(raw), {}
    extra = {"sum": point.get("sum"), "count": point.get("count")}
    if "bucketCounts" in point:
        extra["bucket_counts"] = point["bucketCounts"]
        extra["explicit_bounds"] = point.get("explicitBounds")
    return float(point.get("count") or 0), extra


def extract_exemplars(point: dict) -> list[dict]:
    """Return the exemplars of one metric data point as {trace_id, span_id, value, ts_ns}."""
    out: list[dict] = []
    for exemplar in point.get("exemplars") or []:
        out.append({
            "trace_id": (exemplar.get("traceId") or "").lower(),
            "span_id": (exemplar.get("spanId") or "").lower(),
            "value": exemplar.get("asDouble", exemplar.get("asInt")),
            "ts_ns": int(exemplar.get("timeUnixNano") or 0),
        })
    return out


def flatten_metrics(payload: dict, source: str) -> list[dict]:
    """Return one row per metric data point in an OTLP/JSON ExportMetricsServiceRequest."""
    rows: list[dict] = []
    for resource_metrics in payload.get("resourceMetrics", []):
        resource = decode_attributes((resource_metrics.get("resource") or {}).get("attributes"))
        for scope_metrics in resource_metrics.get("scopeMetrics", []):
            for metric in scope_metrics.get("metrics", []):
                for kind in METRIC_KINDS:
                    if kind not in metric:
                        continue
                    for point in metric[kind].get("dataPoints", []):
                        labels = decode_attributes(point.get("attributes"))
                        labels["service.name"] = resource.get("service.name")
                        value, extra = extract_point_value(kind, point)
                        rows.append({
                            "name": metric["name"],
                            "series": json.dumps(labels, sort_keys=True),
                            "ts_ns": int(point.get("timeUnixNano") or 0),
                            "kind": kind,
                            "value": value,
                            "extra": extra,
                            "exemplars": extract_exemplars(point),
                            "collector": resource.get("collector.name") or source,
                        })
    return rows


# --------------------------------------------------------------------
# STEP 2: STORE ONCE
# --------------------------------------------------------------------

def insert_span_rows(conn, rows: list[dict], received_at: str) -> int:
    """Insert span rows, ignoring any (trace_id, span_id) already stored; return how many were new."""
    added = 0
    for r in rows:
        cur = conn.execute(
            "INSERT OR IGNORE INTO otel_spans(trace_id, span_id, parent_span_id, service, name, kind, start_ns, end_ns, "
            "status_code, attributes, collector, received_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["trace_id"], r["span_id"], r["parent_span_id"], r["service"], r["name"], r["kind"], r["start_ns"],
             r["end_ns"], r["status_code"], json.dumps(r["attributes"]), r["collector"], received_at),
        )
        added += cur.rowcount
    return added


def insert_log_rows(conn, rows: list[dict], received_at: str) -> int:
    """Insert log rows, ignoring any content hash already stored; return how many were new."""
    added = 0
    for r in rows:
        cur = conn.execute(
            "INSERT OR IGNORE INTO otel_logs(hash, service, ts_ns, severity, body, trace_id, span_id, attributes, "
            "collector, received_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (r["hash"], r["service"], r["ts_ns"], r["severity"], json.dumps(r["body"]), r["trace_id"], r["span_id"],
             json.dumps(r["attributes"]), r["collector"], received_at),
        )
        added += cur.rowcount
    return added


def insert_metric_rows(conn, rows: list[dict], received_at: str) -> int:
    """Insert metric points, ignoring any (name, series, timestamp) already stored; return how many were new."""
    added = 0
    for r in rows:
        cur = conn.execute(
            "INSERT OR IGNORE INTO otel_metric_points(name, series, ts_ns, kind, value, extra, exemplars, collector, "
            "received_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (r["name"], r["series"], r["ts_ns"], r["kind"], r["value"], json.dumps(r["extra"]),
             json.dumps(r["exemplars"]), r["collector"], received_at),
        )
        added += cur.rowcount
    return added


FLATTEN = {"traces": flatten_spans, "logs": flatten_logs, "metrics": flatten_metrics}
INSERT = {"traces": insert_span_rows, "logs": insert_log_rows, "metrics": insert_metric_rows}


def ingest(signal: str, payload: dict, source: str) -> dict:
    """Flatten one OTLP/JSON export request, store its records once and write an ingest receipt."""
    rows = FLATTEN[signal](payload, source)
    received_at = store.now_utc()
    connect_with_schema().close()
    with store.transaction() as conn:
        accepted = INSERT[signal](conn, rows, received_at)
        duplicates = len(rows) - accepted
        conn.execute(
            "INSERT INTO otel_ingest(signal, source, received_at, received_unix, accepted, duplicates) VALUES (?,?,?,?,?,?)",
            (signal, source, received_at, time.time(), accepted, duplicates),
        )
    return {"signal": signal, "records": len(rows), "accepted": accepted, "duplicates": duplicates}


# --------------------------------------------------------------------
# STEP 3: QUERY WITH EVIDENCE
# --------------------------------------------------------------------

def build_where(filters: list[tuple[str, object]]) -> tuple[str, list]:
    """Return (WHERE clause, params) for the filters whose value is not None."""
    clauses: list[str] = []
    params: list = []
    for clause, value in filters:
        if value is None:
            continue
        clauses.append(clause)
        params.append(value)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def run_query(sql: str, params: list) -> list[dict]:
    """Run one read query on the telemetry tables and return plain dict rows."""
    with closing(connect_with_schema()) as conn:
        rows = conn.execute(sql, params).fetchall()
    out: list[dict] = []
    for row in rows:
        out.append(dict(row))
    return out


def decode_json_columns(rows: list[dict], columns: tuple[str, ...]) -> list[dict]:
    """Return the rows with the named JSON text columns decoded."""
    for row in rows:
        for column in columns:
            if row.get(column) is not None:
                row[column] = json.loads(row[column])
    return rows


def query_spans(trace_id: str | None = None, service: str | None = None, start_ns: int | None = None,
                end_ns: int | None = None, limit: int = 2000) -> dict:
    """Return spans by trace id, service and/or start-time window, with the evidence record of the query."""
    where, params = build_where([("trace_id = ?", trace_id.lower() if trace_id else None), ("service = ?", service),
                                 ("start_ns >= ?", start_ns), ("start_ns <= ?", end_ns)])
    sql = f"SELECT * FROM otel_spans{where} ORDER BY start_ns, span_id LIMIT {int(limit)}"
    rows = decode_json_columns(run_query(sql, params), ("attributes",))
    return {"evidence": build_evidence("traces", sql, params, rows), "rows": rows}


def query_logs(trace_id: str | None = None, service: str | None = None, start_ns: int | None = None,
               end_ns: int | None = None, contains: str | None = None, limit: int = 2000) -> dict:
    """Return log records by trace id, service, window and/or body text, with the evidence record of the query."""
    where, params = build_where([("trace_id = ?", trace_id.lower() if trace_id else None), ("service = ?", service),
                                 ("ts_ns >= ?", start_ns), ("ts_ns <= ?", end_ns),
                                 ("body LIKE ?", f"%{contains}%" if contains else None)])
    sql = f"SELECT * FROM otel_logs{where} ORDER BY ts_ns, hash LIMIT {int(limit)}"
    rows = decode_json_columns(run_query(sql, params), ("attributes", "body"))
    return {"evidence": build_evidence("logs", sql, params, rows), "rows": rows}


def query_metric(name: str | None = None, labels: dict | None = None, start_ns: int | None = None,
                 end_ns: int | None = None, limit: int = 5000) -> dict:
    """Return metric points by name, label subset and window, with the evidence record of the query."""
    where, params = build_where([("name = ?", name), ("ts_ns >= ?", start_ns), ("ts_ns <= ?", end_ns)])
    sql = f"SELECT * FROM otel_metric_points{where} ORDER BY name, series, ts_ns LIMIT {int(limit)}"
    rows = decode_json_columns(run_query(sql, params), ("series", "extra", "exemplars"))
    matched: list[dict] = []
    for row in rows:
        if all(row["series"].get(k) == v for k, v in (labels or {}).items()):
            matched.append(row)
    query_params = params + ([{"labels": labels}] if labels else [])
    return {"evidence": build_evidence("metrics", sql, query_params, matched), "rows": matched}


def find_known_trace_ids(trace_ids: list[str]) -> set[str]:
    """Return the subset of the given trace ids that the trace backend holds."""
    known: set[str] = set()
    for trace_id in trace_ids:
        rows = run_query("SELECT 1 FROM otel_spans WHERE trace_id = ? LIMIT 1", [trace_id])
        if rows:
            known.add(trace_id)
    return known


def list_receipts(since_unix: float) -> list[dict]:
    """Return ingest receipts received after since_unix, oldest first."""
    return run_query("SELECT * FROM otel_ingest WHERE received_unix >= ? ORDER BY received_unix", [since_unix])


def find_last_receipt(signal: str) -> dict | None:
    """Return the newest ingest receipt of one signal, or None if that signal never arrived."""
    rows = run_query("SELECT * FROM otel_ingest WHERE signal = ? ORDER BY received_unix DESC LIMIT 1", [signal])
    return rows[0] if rows else None


def count_rows() -> dict:
    """Return the row count of each signal table."""
    counts: dict = {}
    for signal, table in (("traces", "otel_spans"), ("logs", "otel_logs"), ("metrics", "otel_metric_points")):
        counts[signal] = run_query(f"SELECT COUNT(*) AS n FROM {table}", [])[0]["n"]
    return counts
