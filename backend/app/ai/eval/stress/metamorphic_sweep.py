"""Metamorphic Sweep: many regenerated + transformed fixture sets, outcomes must not move (backend/app/ai/eval/stress/metamorphic_sweep.py)

Full Flow:
  STEP 1: Run the shipped fixtures once (rules adapter) and keep each scenario's outcome signature: chosen cause,
          incident status, AI status, severity, plan actions (ladder levels)
  STEP 2: For each trial: the organizers' generator with a new seed, then a random mix of transforms that must not
          change the meaning (services renamed, SHAs renamed, people renamed, lists shuffled, times moved by whole weeks)
  STEP 3: Run all scenarios on the trial's folder; score the cause against the mapped team label and compare the
          rest of the signature with the shipped baseline
  STEP 4: Write one JSON per worker under docs/evidence/stress/sweep/ ; --merge prints and writes the totals

Run (one worker): cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.metamorphic_sweep --worker 0 --trials 40
Merge:            cd backend; uv run python -m app.ai.eval.stress.metamorphic_sweep --merge
Labels are the team's own (expected.json). A signature change is a lead to inspect, not by itself a wrong answer.
"""

# ruff: noqa: I001  (import order matters: run.py sets a throw-away CHA_DB_PATH before the app is imported)
from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.setdefault("CHA_RETRIEVAL", "off")
os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="cha-sweep-db-")) / "sweep.db")  # before any app import

import argparse
import hashlib
import json
import random
import re
import shutil
import time
import traceback
from datetime import timedelta

from fastapi.testclient import TestClient

from app.ai.eval import robustness as rob
from app.ai.eval import run as base
from app.adapters import store
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

OUT_DIR = rob.REPO / "docs" / "evidence" / "stress" / "sweep"
PEOPLE = {
    "rakib.hasan": "mehedi.karim", "farhana.akter": "sumaiya.rahman", "nadia.islam": "tasnim.chowdhury",
    "tanvir.ahmed": "arif.hossain", "sabbir.r": "imran.k", "kolapata.example": "chabagan-tea.example",
}
SHUFFLE_KEYS = rob.REVERSED_KEYS
# Record ids of the Part I fixtures (CFG-014, CFG-014b, LOG-A1, MET-B3, SPN-..., REQ-00001): judges may substitute
# other ids for the same condition (statement: "a platform that pattern-matches on REQ-00001 scores nothing").
RECORD_ID = re.compile(r'(?<=")(CFG|LOG|MET|SPN|REQ|TRC|EVT|TEAM)-([A-Za-z0-9]+)(?=")')


# --------------------------------------------------------------------
# TRANSFORMS
# --------------------------------------------------------------------

def shuffle_lists(node: object, rng: random.Random) -> object:
    """Shuffle every evidence and change list in a random order (never the request rows)."""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            value = shuffle_lists(value, rng)
            if key in SHUFFLE_KEYS and isinstance(value, list):
                value = list(value)
                rng.shuffle(value)
            out[key] = value
        return out
    if isinstance(node, list):
        return [shuffle_lists(v, rng) for v in node]
    return node


def shift_text(text: str, weeks: int) -> str:
    """Move every timestamp by a whole number of weeks (keeps time of day and weekday)."""
    saved = rob.SHIFT
    rob.SHIFT = timedelta(weeks=weeks)
    try:
        return rob.shift_times(text)
    finally:
        rob.SHIFT = saved


def apply_text_transforms(text: str, kinds: dict, services: dict, shas: dict) -> str:
    """Apply the text-level transforms in a fixed order."""
    if "services" in kinds:
        text = rob.rename_tokens(text, services, "[A-Za-z0-9]")
    if "shas" in kinds:
        text = rob.rename_tokens(text, shas, "[0-9a-f]")
    if "people" in kinds:
        for old, new in PEOPLE.items():
            text = text.replace(old, new)
    if "ids" in kinds:
        text = RECORD_ID.sub(lambda m: f"{m.group(1)}-R{hashlib.sha256(m.group(0).encode()).hexdigest()[:8]}", text)
    if "weeks" in kinds:
        text = shift_text(text, kinds["weeks"])
    return text


def build_trial(src: Path, dst: Path, kinds: dict, services: dict, shas: dict, rng: random.Random) -> None:
    """Copy a fixtures folder and apply the chosen transforms to every scenario file."""
    shutil.copytree(src, dst)
    for path in dst.rglob("*.json"):
        if path.parent.name == "agentic":
            continue
        doc = json.loads(apply_text_transforms(path.read_text(encoding="utf-8"), kinds, services, shas))
        if "shuffle" in kinds and path.name != "index.json":
            doc = shuffle_lists(doc, rng)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def map_label(label: dict, src: Path, kinds: dict, services: dict, shas: dict) -> dict:
    """Return the label with its expected change renamed the way the trial renamed the fixture."""
    expected = label["expected_change"]
    out = dict(label)
    if not expected:
        return out
    if expected in shas:
        out["expected_change"] = shas[expected] if "shas" in kinds else expected
        return out
    index = rob.find_event_index(src, label["scenario"], expected)
    if index is None:
        raise KeyError(f'{label["scenario"]}: {expected} not found among the change events')
    raw = rob.advanced_fixtures.load(src.parent, label["scenario"])["change_events"][index]
    text = apply_text_transforms(json.dumps(raw), kinds, services, shas)
    out["expected_change"] = rob.advanced_fixtures.mint_change_event(json.loads(text))
    return out


# --------------------------------------------------------------------
# SIGNATURES
# --------------------------------------------------------------------

def unmap(value: str, services: dict, shas: dict, kinds: dict) -> str:
    """Map renamed names back to the shipped ones so signatures can be compared."""
    if "services" in kinds:
        value = rob.rename_tokens(value, {v: k for k, v in services.items()}, "[A-Za-z0-9]")
    if "shas" in kinds:
        value = rob.rename_tokens(value, {v: k for k, v in shas.items()}, "[0-9a-f]")
    if "people" in kinds:
        for old, new in PEOPLE.items():
            value = value.replace(new, old)
    return value


def signature(inc: dict) -> dict:
    """Return the parts of an outcome that a meaning-preserving transform must not change."""
    plan = inc.get("plan") or {}
    actions = [f'{a.get("action")}@{a.get("ladder_level")}:{a.get("target")}' for a in (plan.get("actions") or [])]
    ai = inc.get("ai") or {}
    return {"status": inc.get("status"), "severity": inc.get("severity"), "ai_status": ai.get("status"),
            "actions": actions}


def run_folder(client: TestClient, folder: Path, labels: list[dict]) -> list[dict]:
    """Run every labelled scenario on one folder; return rows with the score and the signature."""
    rob.point_adapters_at(folder)
    store.reset()
    client.post("/api/config", json={**base.SRE, "key": "reasoning_adapter", "value": "rules"})
    rows = []
    for label in labels:
        try:
            response = client.post(f'/api/scenarios/{label["scenario"]}/run', json={"reading": "corrected"})
            if response.status_code >= 400:
                rows.append({"scenario": label["scenario"], "expected": label["expected_change"] or "none",
                             "choice": f"HTTP {response.status_code}: {response.text[:200]}", "correct": False,
                             "sig": {"error": response.status_code}})
                continue
            inc = response.json()
            row = base.score_case(label, inc, 0.0)
            rows.append({"scenario": row["scenario"], "expected": row["expected"], "choice": row["choice"],
                         "correct": row["correct"], "sig": signature(inc)})
        except Exception as exc:  # noqa: BLE001 - a crash on a new input is a failed case, recorded
            rows.append({"scenario": label["scenario"], "expected": label["expected_change"] or "none",
                         "choice": f"ERROR {type(exc).__name__}: {exc}"[:200], "correct": False,
                         "sig": {"error": traceback.format_exc()[-600:]}})
    return rows


# --------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------

def pick_kinds(rng: random.Random) -> dict:
    """Pick a random non-empty mix of transforms for one trial."""
    kinds: dict = {}
    for name in ("services", "shas", "people", "shuffle", "ids"):
        if rng.random() < 0.5:
            kinds[name] = True
    if rng.random() < 0.5:
        kinds["weeks"] = rng.choice([-3, -1, 1, 2, 5, 9])
    return kinds


def run_worker(worker: int, trials: int, seed_base: int, minutes: float) -> None:
    """Run the baseline and `trials` random trials; write one JSON file for this worker."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"worker{worker}.json"
    rng = random.Random(seed_base + worker * 7919)
    work = Path(tempfile.mkdtemp(prefix=f"cha-sweep{worker}-"))
    labels = base.load_labels()
    services = rob.build_stem_map(rob.read_service_names(rob.SHIPPED))
    shas = rob.build_sha_map(rob.collect_shas(rob.SHIPPED))
    client = TestClient(app)
    baseline_rows = run_folder(client, rob.SHIPPED, labels)
    baseline = {r["scenario"]: r for r in baseline_rows}
    result = {"worker": worker, "baseline": baseline_rows, "trials": []}
    deadline = time.time() + minutes * 60
    for n in range(trials):
        if time.time() > deadline:
            break
        seed = rng.randrange(1, 10_000_000)
        kinds = pick_kinds(rng)
        t0 = time.time()
        try:
            gen = rob.generate_seed(seed, work / f"s{seed}")
            dst = work / f"s{seed}_t" / "fixtures"
            rob.point_adapters_at(rob.SHIPPED)
            mapped = [map_label(label, rob.SHIPPED, kinds, services, shas) for label in labels]
            build_trial(gen, dst, kinds, services, shas, rng)
            rows = run_folder(client, dst, mapped)
        except Exception as exc:  # noqa: BLE001 - a crash on a new input is a failed case, recorded
            result["trials"].append({"seed": seed, "kinds": kinds, "harness_error": f"{type(exc).__name__}: {exc}"[:300]})
            continue
        diffs = []
        for r in rows:
            if "error" in r["sig"]:
                diffs.append({"scenario": r["scenario"], "field": "error", "got": str(r["sig"]["error"])[-300:]})
                continue
            want = baseline[r["scenario"]]["sig"]
            got = dict(r["sig"])
            got["actions"] = [unmap(a, services, shas, kinds) for a in got["actions"]]
            for field in ("status", "severity", "ai_status", "actions"):
                if got.get(field) != want.get(field):
                    diffs.append({"scenario": r["scenario"], "field": field, "want": want.get(field), "got": got.get(field)})
        wrong = [{"scenario": r["scenario"], "expected": r["expected"], "choice": r["choice"]} for r in rows if not r["correct"]]
        result["trials"].append({"seed": seed, "kinds": kinds, "correct": sum(r["correct"] for r in rows), "n": len(rows),
                                 "wrong": wrong, "diffs": diffs, "seconds": round(time.time() - t0, 1)})
        print(f'w{worker} trial {n} seed {seed} {sorted(kinds)}: {sum(r["correct"] for r in rows)}/{len(rows)} '
              f'diffs {len(diffs)} ({time.time() - t0:.0f}s)', flush=True)
        out_path.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
        shutil.rmtree(work / f"s{seed}", ignore_errors=True)
        shutil.rmtree(work / f"s{seed}_t", ignore_errors=True)
    out_path.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)


def merge() -> None:
    """Print totals over every worker file and write sweep/summary.json."""
    trials, cases, correct = 0, 0, 0
    wrong: dict[str, dict] = {}
    diffs: dict[str, dict] = {}
    for path in sorted(OUT_DIR.glob("worker*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for b in doc["baseline"]:
            if not b["correct"]:
                wrong.setdefault(f'BASELINE {b["scenario"]}: got {b["choice"]}', {"count": 0})["count"] += 1
        for t in doc["trials"]:
            if "harness_error" in t:
                continue
            trials += 1
            cases += t["n"]
            correct += t["correct"]
            for w in t["wrong"]:
                key = f'{w["scenario"]}: expected {w["expected"]} got {re.sub(r"[0-9a-f]{7,}", "<sha>", str(w["choice"]))}'
                entry = wrong.setdefault(key, {"count": 0, "examples": []})
                entry["count"] += 1
                if len(entry["examples"]) < 3:
                    entry["examples"].append({"seed": t["seed"], "kinds": t["kinds"]})
            for d in t["diffs"]:
                key = f'{d["scenario"]} {d["field"]}: {d.get("want")} -> {str(d.get("got"))[:160]}'
                entry = diffs.setdefault(key, {"count": 0, "examples": []})
                entry["count"] += 1
                if len(entry["examples"]) < 3:
                    entry["examples"].append({"seed": t["seed"], "kinds": t["kinds"]})
    summary = {"trials": trials, "cases": cases, "correct": correct,
               "wrong": dict(sorted(wrong.items(), key=lambda kv: -kv[1]["count"])),
               "signature_changes": dict(sorted(diffs.items(), key=lambda kv: -kv[1]["count"]))}
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"trials {trials}, cases {cases}, cause correct {correct}/{cases}")
    for k, v in list(summary["wrong"].items())[:25]:
        print(f'  WRONG x{v["count"]}: {k}  e.g. {v.get("examples", [])[:1]}')
    for k, v in list(summary["signature_changes"].items())[:40]:
        print(f'  SIG x{v["count"]}: {k}  e.g. {v.get("examples", [])[:1]}')


def main() -> None:
    """Parse the arguments and run one worker or the merge."""
    parser = argparse.ArgumentParser(description="Metamorphic sweep over regenerated and transformed fixtures")
    parser.add_argument("--worker", type=int, default=0)
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--seed-base", type=int, default=20261205)
    parser.add_argument("--minutes", type=float, default=90)
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()
    if args.merge:
        merge()
    else:
        run_worker(args.worker, args.trials, args.seed_base, args.minutes)


if __name__ == "__main__":
    main()
