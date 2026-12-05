"""Robustness Evaluation: the attribution eval on fixtures the rules never saw (backend/app/ai/eval/robustness.py)

Full Flow:
  STEP 1: Build each test set in a throw-away folder: the organizers' generator with new seeds (new noise, new row
          positions, new trace ids), and the shipped fixtures transformed (services renamed, commit SHAs renamed,
          every list reversed, every timestamp moved by whole weeks, or all four at once)
  STEP 2: Map each hand label through the same transform (a renamed SHA, a re-minted change id)
  STEP 3: Point the fixture adapters at the folder and run all 27 scenarios through the real API (rules adapter)
  STEP 4: Score each set like run.py does and write docs/evidence/robustness.json and robustness.md

Run: cd backend; uv run python -m app.ai.eval.robustness [--seeds 1 7 42]
The labels are still the team's own (expected.json); the sets are new inputs, not new ground truth.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# A throw-away database BEFORE any app import: app.adapters.store reads CHA_DB_PATH once, at import, and store.reset()
# deletes every row. Without this line the eval ran on backend/data/platform.db and wiped it (found 5 Dec 05:05).
os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp(prefix="cha-robust-db-")) / "eval.db"))

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app import config as config_mod
from app.adapters import advanced as advanced_fixtures
from app.adapters import fixtures, store
from app.ai.eval import (
    run as base,  # sets a throw-away CHA_DB_PATH before the app is imported
)
from app.application import advanced as advanced_app
from app.application import observability
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

REPO = config_mod.REPO_ROOT
SHIPPED = REPO / "fixtures"
GENERATOR = REPO / "tools" / "make_fixtures.py"
CHECKER = REPO / "tools" / "check_fixtures.py"
OUT_JSON = REPO / "docs" / "evidence" / "robustness.json"
OUT_MD = REPO / "docs" / "evidence" / "robustness.md"
DEFAULT_SEEDS = [1, 7, 42, 1234, 99999]
# Whole weeks, so time-of-day rules (sync windows) and weekdays stay what they were.
SHIFT = timedelta(days=35)
# New stems for the service names' stems, so 'ledger-service', the flag 'ledger.strict-idempotency' and the configmap
# 'ledger-limits' are renamed together, as a regenerated fixture with new names would be.
NEW_STEMS = ["checkout", "vault", "idcheck", "fxq", "clearing", "notify", "frontdoor", "stem-h", "stem-i", "stem-j"]
REVERSED_KEYS = ("change_events", "counters", "config_revisions", "metric_series", "log_lines", "trace_spans",
                 "resourceSpans", "scopeSpans", "spans", "resourceLogs", "scopeLogs", "logRecords", "resourceMetrics")
ISO = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")
NANO = re.compile(r'("(?:start|end)?[Tt]imeUnixNano"\s*:\s*")(\d+)(")')


# --------------------------------------------------------------------
# BUILDING THE TEST SETS
# --------------------------------------------------------------------

def generate_seed(seed: int, root: Path) -> Path:
    """Run the organizers' generator and checker for one seed; return the fixtures folder."""
    out = root / "fixtures"
    subprocess.run([sys.executable, str(GENERATOR), "--out", str(out), "--seed", str(seed)], check=True, capture_output=True)
    check = subprocess.run([sys.executable, str(CHECKER), "--dir", str(out)], capture_output=True, text=True, check=False)
    if check.returncode != 0:
        raise RuntimeError(f"organizers' checker failed for seed {seed}: {check.stdout[-400:]}")
    return out


def read_service_names(folder: Path) -> list[str]:
    """Return the service names from the Part I service directory (the scenario files all carry the same one)."""
    index = json.loads((folder / "corrected" / "index.json").read_text(encoding="utf-8"))
    first = json.loads((folder / "corrected" / index["scenarios"][0]["file"]).read_text(encoding="utf-8"))
    return [s["id"] for s in first["context"]["services"]]


def build_stem_map(services: list[str]) -> dict[str, str]:
    """Return old stem -> new stem ('ledger-service' has the stem 'ledger'; 'fx-rates-cache' has 'fx-rates')."""
    stems: list[str] = []
    for service in services:
        stem = service.rsplit("-", 1)[0] if "-" in service else service
        if stem not in stems:
            stems.append(stem)
    return dict(zip(stems, NEW_STEMS))


def collect_shas(folder: Path) -> list[str]:
    """Return every commit SHA named by a Part I revision or a Part II change event."""
    shas: set[str] = set()
    for path in folder.rglob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            continue
        for rev in doc.get("config_revisions") or []:
            shas.add(rev.get("commit_sha") or "")
        for event in doc.get("change_events") or []:
            shas.add(event.get("sha") or "")
            shas.add(event.get("revision") or "")
    return sorted(s for s in shas if re.fullmatch(r"[0-9a-f]{7,40}", s))


def build_sha_map(shas: list[str]) -> dict[str, str]:
    """Return old SHA -> new SHA of the same length, deterministic and collision-free."""
    mapping: dict[str, str] = {}
    used = set(shas)
    for sha in shas:
        salt = 0
        while True:
            new = hashlib.sha256(f"{sha}-{salt}".encode()).hexdigest()[: len(sha)]
            if new not in used:
                break
            salt += 1
        used.add(new)
        mapping[sha] = new
    return mapping


def rename_tokens(text: str, mapping: dict[str, str], token: str) -> str:
    """Replace each whole token (not part of a longer name), longest first so 'x-service' wins over 'x'."""
    for old in sorted(mapping, key=len, reverse=True):
        text = re.sub(rf"(?<!{token}){re.escape(old)}(?!{token})", mapping[old], text)
    return text


def shift_times(text: str) -> str:
    """Move every ISO timestamp and every OTLP *UnixNano value forward by SHIFT."""
    text = ISO.sub(lambda m: (datetime.fromisoformat(m.group(0)) + SHIFT).isoformat(), text)
    nanos = int(SHIFT.total_seconds()) * 1_000_000_000
    return NANO.sub(lambda m: f"{m.group(1)}{int(m.group(2)) + nanos}{m.group(3)}", text)


def reverse_lists(node: object) -> object:
    """Reverse every evidence and change list (never the request rows, whose order is time)."""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            value = reverse_lists(value)
            if key in REVERSED_KEYS and isinstance(value, list):
                value = list(reversed(value))
            out[key] = value
        return out
    if isinstance(node, list):
        return [reverse_lists(v) for v in node]
    return node


def transform_folder(src: Path, dst: Path, kinds: set[str], services: dict[str, str], shas: dict[str, str]) -> None:
    """Copy a fixtures folder and apply the chosen transforms to every scenario file."""
    shutil.copytree(src, dst)
    for path in dst.rglob("*.json"):
        if path.parent.name == "agentic":
            continue
        text = path.read_text(encoding="utf-8")
        if "services" in kinds:
            text = rename_tokens(text, services, "[A-Za-z0-9]")
        if "shas" in kinds:
            text = rename_tokens(text, shas, "[0-9a-f]")
        if "times" in kinds:
            text = shift_times(text)
        doc = json.loads(text)
        if "reverse" in kinds and path.name != "index.json":
            doc = reverse_lists(doc)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------
# LABELS THROUGH THE TRANSFORM
# --------------------------------------------------------------------

def find_event_index(folder: Path, scenario: str, change_id: str) -> int | None:
    """Return the position of the change event whose minted id is change_id in a Part II document."""
    doc = advanced_fixtures.load(folder.parent, scenario)
    for n, event in enumerate(doc.get("change_events") or []):
        if advanced_fixtures.mint_change_event(event) == change_id:
            return n
    return None


def map_label(label: dict, src: Path, kinds: set[str], services: dict[str, str], shas: dict[str, str]) -> dict:
    """Return the label with its expected change renamed the way the transform renamed the fixture."""
    expected = label["expected_change"]
    out = dict(label)
    if not expected or not kinds:
        return out
    if expected in shas:
        out["expected_change"] = shas[expected] if "shas" in kinds else expected
        return out
    # A Part II change without a SHA: its id is a digest of the raw event, so re-mint it from the transformed event.
    index = find_event_index(src, label["scenario"], expected)
    if index is None:
        raise KeyError(f'{label["scenario"]}: {expected} not found among the change events')
    raw = advanced_fixtures.load(src.parent, label["scenario"])["change_events"][index]
    text = json.dumps(raw)
    if "services" in kinds:
        text = rename_tokens(text, services, "[A-Za-z0-9]")
    if "shas" in kinds:
        text = rename_tokens(text, shas, "[0-9a-f]")
    if "times" in kinds:
        text = shift_times(text)
    out["expected_change"] = advanced_fixtures.mint_change_event(json.loads(text))
    return out


# --------------------------------------------------------------------
# RUNNING ONE SET
# --------------------------------------------------------------------

def point_adapters_at(folder: Path) -> None:
    """Make every fixture read come from folder (a <root>/fixtures directory) and drop the cached reads."""
    fixtures.REPO = folder.parent
    advanced_fixtures.find_advanced_dir = lambda _root: folder / "advanced"
    fixtures.catalogue.cache_clear()
    advanced_app.load_doc.cache_clear()
    advanced_app._evaluate_cached.cache_clear()
    observability._catalogue.cache_clear()


def run_set(client: TestClient, folder: Path, labels: list[dict]) -> list[dict]:
    """Run every labelled scenario on one fixture folder with the rules adapter; return the scored rows."""
    point_adapters_at(folder)
    store.reset()
    client.post("/api/config", json={**base.SRE, "key": "reasoning_adapter", "value": "rules"})
    rows = []
    for label in labels:
        try:
            inc, ms = base.run_scenario(client, label["scenario"])
            rows.append(base.score_case(label, inc, ms))
        except Exception as exc:  # noqa: BLE001 - a crash on a new input is a failed case, reported with its error
            rows.append({"scenario": label["scenario"], "expected": label["expected_change"] or "none",
                         "abstain": label["abstain"], "choice": f"ERROR {type(exc).__name__}: {exc}"[:160],
                         "correct": False, "baseline": None})
    return rows


# --------------------------------------------------------------------
# REPORT
# --------------------------------------------------------------------

def build_markdown(sets: list[dict], commit: str, started: str) -> str:
    """Return the robustness report from the measured rows (nothing typed by hand)."""
    lines = [
        "# Robustness: the attribution eval on inputs the rules were not built on", "",
        (f"> Written by `cd backend && uv run python -m app.ai.eval.robustness` at {started}, commit `{commit}` "
         "(+ uncommitted changes if any). Rules adapter. Labels are the team's own (`expected.json`), mapped through each "
         "transform; the sets are new inputs, not new ground truth."), "",
        "| Test set | What changed | Overall correct | Precision | Correct abstention | Recency baseline |",
        "|---|---|---|---|---|---|",
    ]
    for s in sets:
        sm, bl = s["summary"], s["baseline"]
        lines.append(f'| {s["name"]} | {s["about"]} | {base.format_ratio(sm["overall"])} | {base.format_ratio(sm["precision"])} | '
                     f'{base.format_ratio(sm["abstention"])} | {base.format_ratio(bl["overall"])} |')
    lines += ["", "## Failed cases", ""]
    failed = [(s["name"], r) for s in sets for r in s["rows"] if not r["correct"]]
    if not failed:
        lines.append("None.")
    for name, r in failed:
        lines.append(f'- {name} / {r["scenario"]}: expected `{r["expected"]}`, got `{r["choice"]}`')
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def main() -> None:
    """Build every test set, run the eval on each, print the table and write the evidence files."""
    parser = argparse.ArgumentParser(description="Attribution eval on regenerated and transformed fixtures")
    parser.add_argument("--seeds", type=int, nargs="*", default=DEFAULT_SEEDS)
    args = parser.parse_args()
    started = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    work = Path(tempfile.mkdtemp(prefix="cha-robust-"))
    labels = base.load_labels()
    services = build_stem_map(read_service_names(SHIPPED))
    shas = build_sha_map(collect_shas(SHIPPED))
    # STEP 1 + 2: the sets and their labels
    plan: list[tuple[str, str, Path, set[str]]] = []
    for seed in args.seeds:
        plan.append((f"seed {seed}", "organizers' generator, new seed", generate_seed(seed, work / f"seed{seed}"), set()))
    transforms = [("rename services", {"services"}), ("rename SHAs", {"shas"}), ("reverse lists", {"reverse"}),
                  ("shift +5 weeks", {"times"}), ("all four", {"services", "shas", "reverse", "times"})]
    for name, kinds in transforms:
        dst = work / name.replace(" ", "_").replace("+", "") / "fixtures"
        transform_folder(SHIPPED, dst, kinds, services, shas)
        plan.append((name, "shipped fixtures, " + ", ".join(sorted(kinds)), dst, kinds))
    if args.seeds:
        seed = args.seeds[0]
        dst = work / f"seed{seed}_all" / "fixtures"
        transform_folder(work / f"seed{seed}" / "fixtures", dst, {"services", "shas", "reverse", "times"}, services, shas)
        plan.append((f"seed {seed} + all four", "new seed and all four transforms", dst, {"services", "shas", "reverse", "times"}))
    # Labels are mapped before any run, while the adapters still read the shipped fixtures.
    mapped_sets = [[map_label(label, SHIPPED, kinds, services, shas) for label in labels] for _, _, _, kinds in plan]
    # STEP 3: run each set
    client = TestClient(app)
    sets = []
    for (name, about, folder, kinds), mapped in zip(plan, mapped_sets):
        rows = run_set(client, folder, mapped)
        summary, baseline = base.summarise(rows, "choice"), base.summarise(rows, "baseline")
        sets.append({"name": name, "about": about, "rows": rows, "summary": summary, "baseline": baseline})
        print(f'{name:<24} overall {base.format_ratio(summary["overall"]):<16} baseline {base.format_ratio(baseline["overall"])}')
        for r in rows:
            if not r["correct"]:
                print(f'    FAIL {r["scenario"]}: expected {r["expected"]}, got {r["choice"]}')
    point_adapters_at(SHIPPED)
    # STEP 4: evidence files
    commit = base.read_commit()
    OUT_JSON.write_text(json.dumps({"run_at": started, "commit": commit, "label": "rules adapter; team labels mapped through each transform",
                                    "sets": [{k: v for k, v in s.items() if k != "rows"} | {"failed": [r for r in s["rows"] if not r["correct"]]}
                                             for s in sets]}, indent=1, default=list), encoding="utf-8")
    OUT_MD.write_text(build_markdown(sets, commit, started), encoding="utf-8")
    print(f"wrote {OUT_MD}")
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
