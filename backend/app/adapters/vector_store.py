"""Vector Cache adapter on SQLite (backend/app/adapters/vector_store.py)

Full Flow:
  STEP 1: Read cached embedding vectors by key (sha256 of model, size and text)
  STEP 2: Save new vectors after an embedding call, so the same text is never sent to the provider twice

The cache is a table in the same platform.db (no vector database: the corpora hold a few hundred texts). It is a
cache, not incident state: a write that cannot get the lock within one second is skipped and reported, never retried
inside an incident transaction.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

from app.adapters import store

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

LOCK_TIMEOUT_MS = 1000


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def open_cache() -> sqlite3.Connection:
    """Return a connection that waits at most one second for a lock (a cache must never stall a request)."""
    conn = store.connect()
    conn.execute(f"PRAGMA busy_timeout={LOCK_TIMEOUT_MS}")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS embeddings (text_hash TEXT PRIMARY KEY, model TEXT NOT NULL, dims INTEGER NOT NULL, "
        "kind TEXT NOT NULL, ref_id TEXT, vector TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    return conn


# --------------------------------------------------------------------
# STEP 1: READ
# --------------------------------------------------------------------

def read_vectors(keys: list[str]) -> dict[str, str]:
    """Return {key: encoded vector} for every key already in the cache."""
    found: dict[str, str] = {}
    if not keys:
        return found
    with closing(open_cache()) as conn:
        for key in keys:
            row = conn.execute("SELECT vector FROM embeddings WHERE text_hash = ?", (key,)).fetchone()
            if row:
                found[key] = row["vector"]
    return found


# --------------------------------------------------------------------
# STEP 2: WRITE
# --------------------------------------------------------------------

def save_vectors(rows: list[dict]) -> bool:
    """Save {key, model, dims, kind, ref_id, vector} rows. Returns False when the store was busy and the write skipped."""
    if not rows:
        return True
    try:
        with closing(open_cache()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            for row in rows:
                conn.execute(
                    "INSERT OR IGNORE INTO embeddings (text_hash, model, dims, kind, ref_id, vector, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (row["key"], row["model"], row["dims"], row["kind"], row.get("ref_id"), row["vector"], store.now_utc()),
                )
            conn.execute("COMMIT")
        return True
    except sqlite3.OperationalError:
        return False
