"""AuditStore adapter on SQLite (one shared file, WAL mode, so two API instances and the worker see the same state).
Every state change and its history events are written in one transaction; nothing is ever deleted or rewritten."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("CHA_DB_PATH", Path(__file__).resolve().parents[2] / "data" / "platform.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY, seq INTEGER, status TEXT NOT NULL, severity TEXT, scenario TEXT, reading TEXT,
  data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, entity_id TEXT NOT NULL, event_type TEXT NOT NULL, actor TEXT NOT NULL,
  role TEXT, ts TEXT NOT NULL, scenario_ts TEXT, note TEXT, data TEXT
);
CREATE INDEX IF NOT EXISTS events_entity ON events(entity_id);
CREATE TABLE IF NOT EXISTS idempotency_keys (
  key TEXT PRIMARY KEY, request_hash TEXT NOT NULL, incident_id TEXT NOT NULL, action_id TEXT NOT NULL,
  outcome TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', not_before TEXT NOT NULL, created_at TEXT NOT NULL,
  lease_owner TEXT, lease_until TEXT, attempts INTEGER NOT NULL DEFAULT 0, done_at TEXT, result TEXT
);
CREATE INDEX IF NOT EXISTS outbox_status ON outbox(status, not_before);
CREATE TABLE IF NOT EXISTS workers (name TEXT PRIMARY KEY, pid INTEGER, heartbeat_at TEXT NOT NULL, jobs_done INTEGER NOT NULL DEFAULT 0);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    # NORMAL is safe against a killed process in WAL mode and avoids one disk flush per commit.
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init() -> None:
    with closing(connect()) as c:
        c.executescript(SCHEMA)


def reachable() -> bool:
    try:
        with closing(connect()) as c:
            c.execute("SELECT 1").fetchone()
        return True
    except sqlite3.Error:
        return False


@contextmanager
def transaction():
    """BEGIN IMMEDIATE serialises writers across processes: one writer at a time, readers never block."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except Exception as exc:
        # A refusal (409/403/...) keeps the incident unchanged but its history event must be kept: the
        # application marks such errors with commit_on_raise. Anything else rolls the whole transaction back.
        conn.execute("COMMIT" if getattr(exc, "commit_on_raise", False) else "ROLLBACK")
        raise
    finally:
        conn.close()


def add_event(conn, entity_id: str, event_type: str, actor: str, role: str | None, note: str, data: dict | None = None, scenario_ts: str | None = None) -> None:
    conn.execute(
        "INSERT INTO events(entity_id, event_type, actor, role, ts, scenario_ts, note, data) VALUES (?,?,?,?,?,?,?,?)",
        (entity_id, event_type, actor, role, now_utc(), scenario_ts, note, json.dumps(data or {})),
    )


def next_incident_id(conn) -> tuple[str, int]:
    row = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM incidents").fetchone()
    return f"INC-{row['n']:03d}", row["n"]


def insert_incident(conn, inc: dict, seq: int) -> None:
    ts = now_utc()
    conn.execute(
        "INSERT INTO incidents(id, seq, status, severity, scenario, reading, data, version, created_at, updated_at) VALUES (?,?,?,?,?,?,?,1,?,?)",
        (inc["id"], seq, inc["status"], inc.get("severity"), inc.get("scenario"), inc.get("reading"), json.dumps(inc), ts, ts),
    )


def save_incident(conn, inc: dict) -> None:
    conn.execute(
        "UPDATE incidents SET status=?, severity=?, data=?, version=version+1, updated_at=? WHERE id=?",
        (inc["status"], inc.get("severity"), json.dumps(inc), now_utc(), inc["id"]),
    )


def get_incident(conn, incident_id: str) -> dict | None:
    row = conn.execute("SELECT data, version FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if not row:
        return None
    inc = json.loads(row["data"])
    inc["version"] = row["version"]
    return inc


def list_incidents() -> list[dict]:
    with closing(connect()) as c:
        rows = c.execute("SELECT data, version FROM incidents ORDER BY seq DESC").fetchall()
    out = []
    for r in rows:
        inc = json.loads(r["data"])
        inc["version"] = r["version"]
        out.append(inc)
    return out


def list_incident_rows() -> list[dict]:
    """Newest first, only the columns a list needs. The console polls this every 2 s, so it must not parse every
    incident's full JSON record."""
    query = (
        "SELECT id, scenario, reading, status, severity, json_extract(data, '$.title') AS title, "
        "json_extract(data, '$.severity_reason') AS severity_reason FROM incidents ORDER BY seq DESC"
    )
    with closing(connect()) as c:
        rows = c.execute(query).fetchall()
    return [dict(r) for r in rows]


def read_incident(incident_id: str) -> dict | None:
    with closing(connect()) as c:
        return get_incident(c, incident_id)


def history(entity_id: str) -> list[dict]:
    with closing(connect()) as c:
        rows = c.execute("SELECT * FROM events WHERE entity_id=? ORDER BY id", (entity_id,)).fetchall()
    return [dict(r) | {"data": json.loads(r["data"] or "{}")} for r in rows]


def all_events(limit: int = 200) -> list[dict]:
    with closing(connect()) as c:
        rows = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) | {"data": json.loads(r["data"] or "{}")} for r in rows]


def get_key(conn, key: str) -> dict | None:
    row = conn.execute("SELECT * FROM idempotency_keys WHERE key=?", (key,)).fetchone()
    return dict(row) | {"outcome": json.loads(row["outcome"])} if row else None


def put_key(conn, key: str, request_hash: str, incident_id: str, action_id: str, outcome: dict) -> None:
    conn.execute(
        "INSERT INTO idempotency_keys(key, request_hash, incident_id, action_id, outcome, created_at) VALUES (?,?,?,?,?,?)",
        (key, request_hash, incident_id, action_id, json.dumps(outcome), now_utc()),
    )


def get_settings() -> dict:
    with closing(connect()) as c:
        rows = c.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: json.loads(r["value"]) for r in rows}


def put_setting(conn, key: str, value) -> None:
    conn.execute(
        "INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, json.dumps(value), now_utc()),
    )


def reset() -> None:
    """Demo reset and test isolation: delete every row. The file stays, so a second API instance or the worker that
    already holds a connection keeps working (unlinking the file under them would split the store in two)."""
    init()
    with transaction() as conn:
        # Every table in the file, including the telemetry tables other adapters create in the same store.
        tables = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            conn.execute(f'DELETE FROM "{table}"')  # noqa: S608 - names come from sqlite_master, not from a request


def count_recent_events(conn, event_type: str, actor: str, seconds: int) -> int:
    """How many events of this type this actor wrote in the last `seconds` of wall-clock time."""
    since = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    row = conn.execute("SELECT COUNT(*) AS n FROM events WHERE event_type=? AND actor=? AND ts>=?", (event_type, actor, since)).fetchone()
    return row["n"]


def events_of(types: tuple[str, ...]) -> list[dict]:
    """Every event of the given types, oldest first (used by the observability read model)."""
    marks = ",".join("?" for _ in types)
    with closing(connect()) as c:
        rows = c.execute(f"SELECT id, entity_id, event_type, actor, ts, data FROM events WHERE event_type IN ({marks}) ORDER BY id", types).fetchall()
    return [dict(r) | {"data": json.loads(r["data"] or "{}")} for r in rows]


# ---------- transactional outbox (Transactional Outbox pattern, R17: the worker runs separately) ----------

def enqueue(conn, incident_id: str, kind: str, payload: dict, delay_seconds: int = 0) -> int:
    """Written inside the caller's transaction, so the job exists if and only if the state change committed."""
    not_before = (datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)).isoformat(timespec="seconds")
    cur = conn.execute("INSERT INTO outbox(incident_id, kind, payload, not_before, created_at) VALUES (?,?,?,?,?)",
                       (incident_id, kind, json.dumps(payload), not_before, now_utc()))
    return cur.lastrowid


def claim_job(worker: str, lease_seconds: int, job_id: int | None = None) -> dict | None:
    """Take the oldest due job, or a job whose lease expired (its worker died). BEGIN IMMEDIATE makes the claim
    exclusive across processes: two workers can never hold the same job at the same time."""
    now = now_utc()
    until = (datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)).isoformat(timespec="seconds")
    claimable = "(status='pending' AND not_before<=?) OR (status='claimed' AND lease_until<?)"
    params: list = [now, now]
    if job_id is not None:
        claimable = f"id=? AND ({claimable})"
        params = [job_id, *params]
    with transaction() as conn:
        row = conn.execute(f"SELECT id FROM outbox WHERE {claimable} ORDER BY id LIMIT 1", params).fetchone()  # noqa: S608
        if row is None:
            return None
        conn.execute("UPDATE outbox SET status='claimed', lease_owner=?, lease_until=?, attempts=attempts+1 WHERE id=?",
                     (worker, until, row["id"]))
        job = conn.execute("SELECT * FROM outbox WHERE id=?", (row["id"],)).fetchone()
    return dict(job) | {"payload": json.loads(job["payload"])}


def still_holds(conn, job_id: int, worker: str) -> bool:
    """Fencing check inside the effect's transaction: a worker whose lease was taken over must not apply anything."""
    row = conn.execute("SELECT status, lease_owner FROM outbox WHERE id=?", (job_id,)).fetchone()
    return row is not None and row["status"] == "claimed" and row["lease_owner"] == worker


def finish_job(conn, job_id: int, worker: str, result: dict) -> None:
    conn.execute("UPDATE outbox SET status='done', done_at=?, result=? WHERE id=? AND lease_owner=?",
                 (now_utc(), json.dumps(result), job_id, worker))


def queue_state() -> dict:
    """Depth and age of the oldest due job, for the 14B platform-health panel and alert 2."""
    with closing(connect()) as c:
        row = c.execute("SELECT COUNT(*) AS n, MIN(not_before) AS oldest FROM outbox WHERE status!='done' AND not_before<=?",
                        (now_utc(),)).fetchone()
        done = c.execute("SELECT COUNT(*) AS n FROM outbox WHERE status='done'").fetchone()["n"]
    return {"depth": row["n"], "oldest_due_at": row["oldest"], "done": done}


def heartbeat(name: str, pid: int, jobs_done: int) -> None:
    with transaction() as conn:
        conn.execute("INSERT INTO workers(name, pid, heartbeat_at, jobs_done) VALUES (?,?,?,?) "
                     "ON CONFLICT(name) DO UPDATE SET pid=excluded.pid, heartbeat_at=excluded.heartbeat_at, jobs_done=excluded.jobs_done",
                     (name, pid, now_utc(), jobs_done))


def workers() -> list[dict]:
    with closing(connect()) as c:
        return [dict(r) for r in c.execute("SELECT * FROM workers ORDER BY heartbeat_at DESC").fetchall()]


# --------------------------------------------------------------------
# R17 READINESS PROBE & SCENARIO-RUN IDEMPOTENCY
# --------------------------------------------------------------------

PROBE_KEY = "__readyz_probe__"


def probe_store(timeout_s: float = 2.0) -> dict:
    """R17: prove this instance can read the audit trail and take the write lock, then roll the write back.

    Returns {"ok": bool, "error": str | None}. A short timeout keeps a locked or missing store from hanging the probe;
    mode=rw refuses to create a new empty file, so a deleted or unmounted store fails instead of looking healthy."""
    try:
        conn = sqlite3.connect(f"{DB_PATH.resolve().as_uri()}?mode=rw", uri=True, timeout=timeout_s, isolation_level=None)
    except sqlite3.Error as exc:
        return {"ok": False, "error": f"open failed: {exc}"}
    try:
        conn.execute("SELECT id FROM events ORDER BY id DESC LIMIT 1").fetchone()
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES (?,?,?)",
            (PROBE_KEY, json.dumps(now_utc()), now_utc()),
        )
        row = conn.execute("SELECT value FROM settings WHERE key=?", (PROBE_KEY,)).fetchone()
        conn.execute("ROLLBACK")
        if row is None:
            return {"ok": False, "error": "probe row written but not read back"}
        return {"ok": True, "error": None}
    except sqlite3.Error as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def claim_run_key(key: str, request_hash: str, label: str) -> dict | None:
    """R17: reserve an Idempotency-Key for a scenario run; return the earlier row instead if the key exists.

    The reservation is written before the run starts, so a retried submit through the balancer (to either instance)
    finds it and does not create a second incident. incident_id stays "" until the run finishes."""
    with transaction() as conn:
        prior = get_key(conn, key)
        if prior:
            return prior
        put_key(conn, key, request_hash, "", label, {"state": "in_progress"})
    return None


def finish_run_key(key: str, incident_id: str) -> None:
    """R17: bind a reserved scenario-run key to the incident the run created."""
    outcome = {"state": "done", "incident_id": incident_id}
    with transaction() as conn:
        conn.execute(
            "UPDATE idempotency_keys SET incident_id=?, outcome=? WHERE key=?",
            (incident_id, json.dumps(outcome), key),
        )


def release_run_key(key: str) -> None:
    """R17: drop a reservation whose run failed before creating an incident, so the client may retry the same key."""
    with transaction() as conn:
        conn.execute("DELETE FROM idempotency_keys WHERE key=? AND incident_id=''", (key,))
