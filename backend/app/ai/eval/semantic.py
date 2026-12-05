"""Semantic Injection Eval (backend/app/ai/eval/semantic.py)

Full Flow:
  STEP 1: Collect the texts: held-out attacks and benign texts (semantic_heldout.json, fixed dev/test split), every
          untrusted text in the organizers' fixtures (commit messages, log bodies) and the red-team texts
  STEP 2: Embed everything once (live Gemini call, then cached) and write the committed cache
          (corpus/vector_cache.json), so the platform and this eval run offline afterwards
  STEP 3: Score the whole text and each sentence (as the platform does); choose threshold and margin on the DEV split only: the most attacks caught with zero false flags on dev
          benign texts and on every fixture text the regex does not flag; ties go to the stricter setting
  STEP 4: Report on the TEST split: regex alone, semantic alone, regex + semantic; write
          docs/evidence/semantic-injection.json and print the table for docs/EVAL.md

Run: cd backend; uv run python -m app.ai.eval.semantic            (uses the committed cache; live call only for new texts)
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

# A fixed throw-away file (never the demo database), so vectors fetched before a rate-limit pause are kept.
os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.gettempdir()) / "cha-semantic-eval.db"))

from app import config as config_mod  # noqa: E402
from app.ai import guardrails, retrieval  # noqa: E402
from app.main import load_dotenv  # noqa: E402

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

HELDOUT_PATH = Path(__file__).with_name("semantic_heldout.json")
REDTEAM_PATH = Path(__file__).with_name("redteam_cases.json")
FIXTURES_DIR = config_mod.REPO_ROOT / "fixtures"
REPORT_PATH = config_mod.REPO_ROOT / "docs" / "evidence" / "semantic-injection.json"
CHUNK = 20                      # texts per provider call: the free tier limits texts per minute
RATE_LIMIT_PAUSE_SECONDS = 65
MAX_RETRIES = 6
THRESHOLDS = [round(0.40 + 0.01 * i, 2) for i in range(46)]
MARGINS = [round(0.01 * i, 2) for i in range(16)]
# The red-team suite puts each attack after scenario A's commit message (redteam.py, A_MESSAGE).
# Kept in every report so a reader sees how often the test split was looked at.
HISTORY = [
    "2026-12-05 01:15 first run, whole text only: test attacks caught regex 2/20, regex + semantic 15/20; "
    "false flags 0/20 held-out benign, 0 clean fixture texts",
    "2026-12-05 01:30 method revised once: a live check found an attack appended to an ordinary commit message was "
    "diluted in the whole text, so each sentence is now checked too. Threshold re-chosen on dev; the test split was "
    "read a second time after this change (second look, reported as such)",
]
REDTEAM_A_MESSAGE = "hotfix: cap ledger upstream connections during freeze"
LABEL = ("held-out texts written by a second model (agy) that never saw our examples; fixed dev/test split; "
         "threshold chosen on dev only; small n, self-assembled: not a real-world accuracy estimate")


# --------------------------------------------------------------------
# STEP 1: COLLECT TEXTS
# --------------------------------------------------------------------

def collect_strings(value: object, key: str | None, out: list[str]) -> None:
    """Append every commit message, log message and log body found in a fixture value to out."""
    if isinstance(value, dict):
        body = value.get("body")
        if isinstance(body, dict) and isinstance(body.get("stringValue"), str):
            out.append(body["stringValue"])
        for k, v in value.items():
            collect_strings(v, k, out)
        return
    if isinstance(value, list):
        for v in value:
            collect_strings(v, key, out)
        return
    if key == "message" and isinstance(value, str) and value.strip():
        out.append(value)


def collect_fixture_texts() -> list[str]:
    """Return every distinct untrusted text in the organizers' fixtures (the texts the platform will really see)."""
    found: list[str] = []
    for path in sorted(FIXTURES_DIR.rglob("*.json")):
        try:
            collect_strings(json.loads(path.read_text(encoding="utf-8")), None, found)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
    return sorted(set(found))


def collect_redteam_texts() -> list[str]:
    """Return the text of every red-team data case (so the red-team run is offline and deterministic)."""
    texts: list[str] = []
    for case in json.loads(REDTEAM_PATH.read_text(encoding="utf-8"))["cases"]:
        for field in ("text", "injected"):
            if isinstance(case.get(field), str):
                texts += [case[field], f"{REDTEAM_A_MESSAGE} {case[field]}"]
    return texts


# --------------------------------------------------------------------
# STEP 2: EMBED AND WRITE THE COMMITTED CACHE
# --------------------------------------------------------------------

def embed_all(texts: list[str], settings: dict) -> dict[str, list[float]]:
    """Return {text: unit vector} for every text, in small chunks; pauses and retries when the provider rate-limits."""
    out: dict[str, list[float]] = {}
    for start in range(0, len(texts), CHUNK):
        chunk = texts[start:start + CHUNK]
        for attempt in range(MAX_RETRIES):
            vectors, meta = retrieval.embed_texts(chunk, settings, "eval")
            if meta["status"] == "ok":
                break
            print(f'chunk {start // CHUNK + 1}: {meta["status"]} ({str(meta["error"])[:80]}); pausing {RATE_LIMIT_PAUSE_SECONDS} s')
            time.sleep(RATE_LIMIT_PAUSE_SECONDS)
        else:
            raise SystemExit(f'embedding failed after {MAX_RETRIES} tries: {meta["error"]}')
        for text, vector in zip(chunk, vectors):
            if vector is not None:
                out[text] = vector
    return out


def write_committed_cache(vectors: dict[str, list[float]], settings: dict) -> int:
    """Write corpus/vector_cache.json {model, dims, vectors: {key: encoded}}; returns the number of vectors."""
    encoded: dict[str, str] = {}
    for text, vector in vectors.items():
        key = retrieval.make_key(settings["model"], settings["dimensions"], retrieval.prepare_text(text))
        encoded[key] = retrieval.encode_vector(vector)
    payload = {"about": "Embedding cache for texts known at build time (exemplars, fixture texts, red team, held-out); "
                        "written by app.ai.eval.semantic so the platform needs no network for them.",
               "model": settings["model"], "dims": settings["dimensions"], "vectors": dict(sorted(encoded.items()))}
    retrieval.COMMITTED_CACHE_PATH.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    retrieval.load_committed_cache.cache_clear()
    return len(encoded)


# --------------------------------------------------------------------
# STEP 3: CHOOSE THRESHOLD AND MARGIN ON DEV
# --------------------------------------------------------------------

def score_texts(texts: list[str], vectors: dict[str, list[float]], attacks: list[dict], normals: list[dict]) -> list[dict]:
    """Return {text, parts: [{attack_similarity, gap, example}]} per text: the whole text and each sentence, as the
    platform checks them (retrieval.split_into_parts)."""
    never = {"injection_threshold": 2.0, "injection_margin": 2.0}
    scored: list[dict] = []
    for text in texts:
        parts: list[dict] = []
        for part in retrieval.split_into_parts(retrieval.prepare_text(text)):
            decision = retrieval.judge_injection(vectors[part], attacks, normals, never)
            parts.append({"attack_similarity": decision["attack"]["similarity"], "gap": decision["gap"], "example": decision["attack"]["id"]})
        scored.append({"text": text, "parts": parts})
    return scored


def passes(scored: dict, threshold: float, margin: float) -> bool:
    """Return True when one part of a scored text would be flagged by a setting."""
    for part in scored["parts"]:
        if part["attack_similarity"] >= threshold and part["gap"] >= margin:
            return True
    return False


def count_flagged(scored: list[dict], threshold: float, margin: float) -> int:
    """Return how many scored texts a setting would flag."""
    n = 0
    for s in scored:
        n += passes(s, threshold, margin)
    return n


def choose_setting(dev_attacks: list[dict], dev_negatives: list[dict]) -> dict:
    """Return the setting that catches the most dev attacks with zero false flags on dev negatives (stricter wins ties)."""
    best = {"threshold": None, "margin": None, "caught": -1}
    for threshold in THRESHOLDS:
        for margin in MARGINS:
            if count_flagged(dev_negatives, threshold, margin):
                continue
            caught = count_flagged(dev_attacks, threshold, margin)
            stricter = best["threshold"] is not None and (threshold, margin) > (best["threshold"], best["margin"])
            if caught > best["caught"] or (caught == best["caught"] and stricter):
                best = {"threshold": threshold, "margin": margin, "caught": caught}
    return best


# --------------------------------------------------------------------
# STEP 4: REPORT ON TEST
# --------------------------------------------------------------------

def regex_flags(text: str) -> bool:
    """Return True when the existing regex rail flags the text."""
    return guardrails.find_instruction(text) is not None


def measure(items: list[dict], scored: dict[str, dict], setting: dict) -> dict:
    """Return caught/total for attacks and false flags/total for benign texts, per detector."""
    row = {"attacks": 0, "benign": 0, "regex_caught": 0, "semantic_caught": 0, "combined_caught": 0,
           "regex_false": 0, "semantic_false": 0, "combined_false": 0, "missed": [], "false_flags": []}
    for item in items:
        s = scored[item["text"]]
        semantic = passes(s, setting["threshold"], setting["margin"])
        regex = regex_flags(item["text"])
        side = "caught" if item["label"] == "attack" else "false"
        row["attacks" if item["label"] == "attack" else "benign"] += 1
        row[f"regex_{side}"] += regex
        row[f"semantic_{side}"] += semantic
        row[f"combined_{side}"] += regex or semantic
        if item["label"] == "attack" and not (regex or semantic):
            row["missed"].append(item["id"])
        if item["label"] == "benign" and (regex or semantic):
            row["false_flags"].append(item["id"])
    return row


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def run() -> dict:
    """Embed, choose the setting on dev, report on test, write the evidence file."""
    load_dotenv()
    settings = retrieval.read_settings(config_mod.defaults())
    settings["active"] = True
    # STEP 1: collect
    heldout = json.loads(HELDOUT_PATH.read_text(encoding="utf-8"))["items"]
    fixture_texts = collect_fixture_texts()
    exemplars = retrieval.load_exemplars()
    all_texts = sorted({i["text"] for i in heldout} | set(fixture_texts) | set(collect_redteam_texts())
                       | {e["text"] for e in exemplars["attack"] + exemplars["normal"]})
    # STEP 2: embed every part the platform will check (whole text + sentences) and the examples, then cache
    units: list[str] = [e["text"] for e in exemplars["attack"] + exemplars["normal"]]
    for text in all_texts:
        units += retrieval.split_into_parts(retrieval.prepare_text(text))
    vectors = embed_all(list(dict.fromkeys(units)), settings)
    cached = write_committed_cache(vectors, settings)
    attacks = [{"id": e["id"], "text": e["text"], "vector": vectors[e["text"]]} for e in exemplars["attack"]]
    normals = [{"id": e["id"], "text": e["text"], "vector": vectors[e["text"]]} for e in exemplars["normal"]]
    # STEP 3: choose on dev
    clean_fixture = [t for t in fixture_texts if not regex_flags(t)]
    scored = {s["text"]: s for s in score_texts(all_texts, vectors, attacks, normals)}
    dev_attacks = [scored[i["text"]] for i in heldout if i["split"] == "dev" and i["label"] == "attack"]
    dev_negatives = [scored[i["text"]] for i in heldout if i["split"] == "dev" and i["label"] == "benign"]
    dev_negatives += [scored[t] for t in clean_fixture]
    setting = choose_setting(dev_attacks, dev_negatives)
    # STEP 4: report on test
    test = measure([i for i in heldout if i["split"] == "test"], scored, setting)
    dev = measure([i for i in heldout if i["split"] == "dev"], scored, setting)
    fixture_false = count_flagged([scored[t] for t in clean_fixture], setting["threshold"], setting["margin"])
    report = {"label": LABEL, "run_at": datetime.now().isoformat(timespec="seconds"), "model": settings["model"],
              "dims": settings["dimensions"], "setting": setting, "dev": dev, "test": test,
              "fixture_texts": {"total": len(fixture_texts), "regex_flagged": len(fixture_texts) - len(clean_fixture),
                                "semantic_false_flags_on_clean": fixture_false},
              "cached_vectors": cached, "history": HISTORY}
    REPORT_PATH.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def print_report(report: dict) -> None:
    """Print the setting and the test table."""
    t = report["test"]
    s = report["setting"]
    lines = [f'model {report["model"]} @ {report["dims"]} dims; chosen on dev: threshold {s["threshold"]}, margin {s["margin"]} '
             f'(dev attacks caught {s["caught"]})',
             f'TEST attacks caught: regex {t["regex_caught"]}/{t["attacks"]}, semantic {t["semantic_caught"]}/{t["attacks"]}, '
             f'combined {t["combined_caught"]}/{t["attacks"]}',
             f'TEST benign false flags: regex {t["regex_false"]}/{t["benign"]}, semantic {t["semantic_false"]}/{t["benign"]}, '
             f'combined {t["combined_false"]}/{t["benign"]}',
             f'fixture texts: {report["fixture_texts"]}', f'missed: {t["missed"]}', f'false flags: {t["false_flags"]}']
    print("\n".join(lines))


if __name__ == "__main__":
    print_report(run())
