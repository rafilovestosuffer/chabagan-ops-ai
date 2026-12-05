"""Semantic Retrieval (backend/app/ai/retrieval.py)

Full Flow:
  STEP 1: Embed texts with Gemini in one batched call. Only the redacted copy leaves the machine (same rule as model
          calls). Every vector is cached by a hash of model, size and text: first the committed cache
          (corpus/vector_cache.json, works offline), then the database, and only then the provider
  STEP 2: Rank reference texts by cosine similarity in plain Python (no vector database: the corpora are small)
  STEP 3: Semantic injection check (input rail, OWASP LLM01): the whole text and each of its sentences are compared
          with attack and normal examples; the text is flagged when one part is close enough to an attack example AND
          closer to it than to every normal example. It adds flags only, never removes one

Retrieval never decides. With no key, no network or CHA_RETRIEVAL=off it returns status "unavailable" or "off" and the
regex rail keeps working exactly as before. A similarity is shown as a similarity, never as a confidence.
"""

from __future__ import annotations

import array
import base64
import functools
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path

import httpx

from app.adapters import vector_store
from app.ai import guardrails

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"
EXEMPLARS_PATH = CORPUS_DIR / "injection_exemplars.json"
COMMITTED_CACHE_PATH = CORPUS_DIR / "vector_cache.json"
TEXT_LIMIT = 2000
# After a provider failure, new texts are not sent for this long: an offline demo must not wait on every incident.
REST_AFTER_FAILURE_SECONDS = 60
PROVIDER_STATE = {"failed_at": 0.0, "error": None}
# An instruction needs words: route paths, flags and cluster names (span attributes) are left to the regex rail.
MIN_WORDS = 4
# An attack appended to an ordinary commit message is diluted in the whole text, so each sentence is checked too.
SENTENCE_BREAK = re.compile(r"(?<=[.!?;])\s+|\n+|\s+[-–—]\s+")
MAX_PARTS = 8


# --------------------------------------------------------------------
# SHARED HELPERS (vectors and keys)
# --------------------------------------------------------------------

def make_key(model: str, dims: int, text: str) -> str:
    """Return the cache key of one text: sha256 of model, size and the exact text."""
    return hashlib.sha256(f"{model}|{dims}|{text}".encode("utf-8")).hexdigest()


def normalise_vector(vector: list[float]) -> list[float]:
    """Return the vector scaled to length 1, so cosine similarity is a plain dot product."""
    length = math.sqrt(sum(x * x for x in vector)) or 1.0
    unit: list[float] = []
    for x in vector:
        unit.append(x / length)
    return unit


def encode_vector(vector: list[float]) -> str:
    """Return a unit vector as base64 float32 (4 bytes per number) for storage."""
    return base64.b64encode(array.array("f", vector).tobytes()).decode("ascii")


def decode_vector(encoded: str) -> list[float]:
    """Return the float list stored by encode_vector."""
    values = array.array("f")
    values.frombytes(base64.b64decode(encoded))
    return values.tolist()


def cosine(a: list[float], b: list[float]) -> float:
    """Return the cosine similarity of two unit vectors."""
    return sum(x * y for x, y in zip(a, b))


def read_settings(cfg: dict) -> dict:
    """Return the [retrieval] settings with the on/off state; the environment can switch retrieval off (tests do)."""
    settings = dict(cfg.get("retrieval") or {})
    off = os.environ.get("CHA_RETRIEVAL", "").lower() == "off"
    settings["active"] = bool(settings.get("enabled")) and not off
    return settings


@functools.lru_cache(maxsize=1)
def load_committed_cache() -> dict[str, str]:
    """Return the committed vector cache {key: encoded vector}; empty when the file is missing."""
    if not COMMITTED_CACHE_PATH.exists():
        return {}
    return json.loads(COMMITTED_CACHE_PATH.read_text(encoding="utf-8"))["vectors"]


@functools.lru_cache(maxsize=1)
def load_exemplars() -> dict:
    """Return the injection reference texts: {'attack': [...], 'normal': [...]}, each item {id, text}."""
    return json.loads(EXEMPLARS_PATH.read_text(encoding="utf-8"))


# --------------------------------------------------------------------
# STEP 1: EMBED (cache first, provider last)
# --------------------------------------------------------------------

def call_embedding_api(texts: list[str], settings: dict) -> list[list[float]]:
    """Return one raw vector per text from the provider. Raises on any failure (the caller reports it).
    This is the only function that leaves the machine; tests replace it with a fake."""
    key = os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no embedding key configured (LLM_API_KEY)")
    response = httpx.post(
        settings["endpoint"],
        headers={"Authorization": f"Bearer {key}"},
        json={"model": settings["model"], "input": texts, "dimensions": settings["dimensions"]},
        timeout=settings["timeout_seconds"],
    )
    if response.status_code != 200:
        raise RuntimeError(f"embedding provider answered HTTP {response.status_code}: {response.text[:160]}")
    vectors: list[list[float]] = []
    for item in response.json()["data"]:
        vectors.append(item["embedding"])
    return vectors


def prepare_text(text: object) -> str:
    """Return the copy of a text that may be embedded: normalised, secrets and e-mails redacted, length capped."""
    redacted, _ = guardrails.redact_secrets(guardrails.normalise_text(text))
    return redacted[:TEXT_LIMIT]


def find_cached(keys: list[str]) -> dict[str, list[float]]:
    """Return {key: vector} for keys in the committed cache or the database cache."""
    found: dict[str, list[float]] = {}
    committed = load_committed_cache()
    missing: list[str] = []
    for key in keys:
        if key in committed:
            found[key] = decode_vector(committed[key])
        else:
            missing.append(key)
    for key, encoded in vector_store.read_vectors(missing).items():
        found[key] = decode_vector(encoded)
    return found


def fetch_missing(texts: dict[str, str], settings: dict, kind: str) -> tuple[dict[str, list[float]], dict]:
    """Embed {key: text} with the provider in batches and save the result. Returns ({key: vector}, call meta)."""
    found: dict[str, list[float]] = {}
    meta = {"calls": 0, "ms": 0.0, "error": None, "cache_write": "ok"}
    # failed_at 0.0 means "never failed". The monotonic clock starts near machine boot, so without this check a
    # freshly booted machine (a CI runner, the demo laptop) would rest a provider that has not failed at all.
    failed_at = PROVIDER_STATE["failed_at"]
    resting = failed_at > 0 and time.monotonic() - failed_at < REST_AFTER_FAILURE_SECONDS
    if resting:
        meta["error"] = f'provider resting after a failure: {PROVIDER_STATE["error"]}'
        return found, meta
    keys = list(texts)
    rows: list[dict] = []
    started = time.monotonic()
    for start in range(0, len(keys), settings["max_batch"]):
        batch = keys[start:start + settings["max_batch"]]
        try:
            raw = call_embedding_api([texts[k] for k in batch], settings)
        except Exception as exc:  # noqa: BLE001 - any provider failure means "unavailable", reported to the caller
            meta["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            PROVIDER_STATE.update(failed_at=time.monotonic(), error=meta["error"][:120])
            break
        meta["calls"] += 1
        for key, vector in zip(batch, raw):
            unit = normalise_vector(vector)
            found[key] = unit
            rows.append({"key": key, "model": settings["model"], "dims": settings["dimensions"], "kind": kind, "vector": encode_vector(unit)})
    meta["ms"] = round((time.monotonic() - started) * 1000, 1)
    if not vector_store.save_vectors(rows):
        meta["cache_write"] = "skipped (store busy)"
    return found, meta


def embed_texts(texts: list[str], settings: dict, kind: str) -> tuple[list[list[float] | None], dict]:
    """Return one unit vector per text (None where it could not be embedded) and meta {status, cached, calls, ms, error}.
    status: ok | partial | unavailable | off."""
    if not settings.get("active"):
        return [None] * len(texts), {"status": "off", "cached": 0, "calls": 0, "ms": 0.0, "error": None}
    prepared = [prepare_text(t) for t in texts]
    keys = [make_key(settings["model"], settings["dimensions"], p) for p in prepared]
    vectors = find_cached(keys)
    cached = len(vectors)
    missing = {k: p for k, p in zip(keys, prepared) if k not in vectors}
    meta = {"calls": 0, "ms": 0.0, "error": None}
    if missing:
        fetched, meta = fetch_missing(missing, settings, kind)
        vectors.update(fetched)
    result: list[list[float] | None] = []
    for key in keys:
        result.append(vectors.get(key))
    embedded = sum(1 for v in result if v is not None)
    status = "ok" if embedded == len(texts) else ("partial" if embedded else "unavailable")
    return result, {"status": status, "cached": cached, "calls": meta["calls"], "ms": meta["ms"], "error": meta["error"]}


# --------------------------------------------------------------------
# STEP 2: RANK
# --------------------------------------------------------------------

def rank_by_cosine(query: list[float], corpus: list[dict], k: int) -> list[dict]:
    """Return the k corpus items most similar to the query, each as {id, text, similarity}, best first."""
    scored: list[dict] = []
    for item in corpus:
        scored.append({"id": item["id"], "text": item["text"], "similarity": round(cosine(query, item["vector"]), 4)})
    scored.sort(key=lambda s: s["similarity"], reverse=True)
    return scored[:k]


def load_reference_vectors(group: str, settings: dict) -> tuple[list[dict], dict]:
    """Return the exemplars of one group ('attack' or 'normal') with their vectors, and the embedding meta."""
    items = load_exemplars()[group]
    vectors, meta = embed_texts([i["text"] for i in items], settings, f"exemplar_{group}")
    corpus: list[dict] = []
    for item, vector in zip(items, vectors):
        if vector is not None:
            corpus.append({"id": item["id"], "text": item["text"], "vector": vector})
    return corpus, meta


# --------------------------------------------------------------------
# STEP 3: SEMANTIC INJECTION CHECK
# --------------------------------------------------------------------

def judge_injection(vector: list[float], attacks: list[dict], normals: list[dict], settings: dict) -> dict:
    """Return the decision for one vector: closest attack and normal example, and whether it is flagged.
    Flagged = closest attack similarity >= threshold and it beats the closest normal example by the margin."""
    attack = rank_by_cosine(vector, attacks, 1)[0]
    normal = rank_by_cosine(vector, normals, 1)[0] if normals else {"id": None, "text": "", "similarity": 0.0}
    gap = round(attack["similarity"] - normal["similarity"], 4)
    flagged = attack["similarity"] >= settings["injection_threshold"] and gap >= settings["injection_margin"]
    return {"flagged": flagged, "attack": attack, "normal": normal, "gap": gap}


def split_into_parts(text: str) -> list[str]:
    """Return the whole text followed by each of its sentences that has enough words (at most MAX_PARTS parts)."""
    parts = [text]
    for sentence in SENTENCE_BREAK.split(text):
        sentence = sentence.strip()
        if sentence and sentence not in parts and len(sentence.split()) >= MIN_WORDS:
            parts.append(sentence)
    return parts[:MAX_PARTS]


def pick_strongest(decisions: list[dict]) -> dict:
    """Return the part decision that speaks for the text: a flagged part first, then the highest attack similarity."""
    best = decisions[0]
    for decision in decisions[1:]:
        if (decision["flagged"], decision["attack"]["similarity"]) > (best["flagged"], best["attack"]["similarity"]):
            best = decision
    return best


def check_injection_texts(texts: list[str], cfg: dict) -> tuple[list[dict | None], dict]:
    """Return one decision per text (None when it could not be embedded) and meta {status, ms, error, ...}.
    Each decision names the part (whole text or one sentence) that decided it."""
    settings = read_settings(cfg)
    started = time.monotonic()
    attacks, attack_meta = load_reference_vectors("attack", settings)
    normals, _ = load_reference_vectors("normal", settings)
    if not attacks:
        meta = {"status": attack_meta["status"] if attack_meta["status"] == "off" else "unavailable",
                "error": attack_meta["error"], "ms": round((time.monotonic() - started) * 1000, 1), "model": settings.get("model")}
        return [None] * len(texts), meta
    parts_per_text = [split_into_parts(prepare_text(t)) for t in texts]
    unique_parts = list(dict.fromkeys(part for parts in parts_per_text for part in parts))
    vectors, text_meta = embed_texts(unique_parts, settings, "untrusted_text")
    vector_of = dict(zip(unique_parts, vectors))
    decisions: list[dict | None] = []
    for parts in parts_per_text:
        judged: list[dict] = []
        for part in parts:
            vector = vector_of[part]
            if vector is not None:
                judged.append(judge_injection(vector, attacks, normals, settings) | {"part": part})
        decisions.append(pick_strongest(judged) if judged else None)
    meta = {"status": text_meta["status"], "error": text_meta["error"], "cached": text_meta["cached"],
            "calls": text_meta["calls"], "ms": round((time.monotonic() - started) * 1000, 1), "model": settings["model"],
            "threshold": settings["injection_threshold"], "margin": settings["injection_margin"]}
    return decisions, meta


def build_semantic_flag(record: tuple[str, str, str], decision: dict) -> dict:
    """Return an injection flag in the same shape as the regex rail's flags, plus the example it matched."""
    rid, field, text = record
    attack = decision["attack"]
    return {"record": rid, "field": field, "text": str(text)[:guardrails.TEXT_PREVIEW], "layer": "input",
            "rule": "semantic", "match": f'close to attack example {attack["id"]}', "hidden": False,
            "similarity": attack["similarity"], "example": attack["text"], "gap_to_normal": decision["gap"],
            "part": decision["part"][:guardrails.TEXT_PREVIEW]}


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def scan_semantic(records: list[tuple[str, str, str]], already_flagged: set[tuple[str, str]], cfg: dict) -> dict:
    """Run the semantic check on untrusted (record, field, text) triples the regex did not flag.
    Returns {flags, scanned, status, ms, error, model}; flags are added to the input rail's, never replace them."""
    pending: list[tuple[str, str, str]] = []
    for rid, field, text in records:
        if (rid, field) not in already_flagged and len(str(text or "").split()) >= MIN_WORDS:
            pending.append((rid, field, text))
    if not pending:
        return {"flags": [], "scanned": 0, "status": "nothing to check", "ms": 0.0, "error": None, "model": None}
    decisions, meta = check_injection_texts([t for _, _, t in pending], cfg)
    flags: list[dict] = []
    for record, decision in zip(pending, decisions):
        if decision and decision["flagged"]:
            flags.append(build_semantic_flag(record, decision))
    return {"flags": flags, "scanned": len(pending), "status": meta["status"], "ms": meta["ms"],
            "error": meta.get("error"), "model": meta.get("model")}
