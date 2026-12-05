"""Attribution Evaluation, R14 calibration (backend/app/ai/eval/run.py)

Full Flow:
  STEP 1: Point the store at a throw-away database (never the demo database) and start the API in-process
  STEP 2: Run every Part I and Part II scenario (and the ten variants) through the real API with the rules
          adapter; with --live, run them again with the llm adapter (spends free-tier quota)
  STEP 3: Compare each proposal with the hand-labelled expected cause (expected.json) and with a recency baseline
  STEP 4: Score attribution precision, correct-abstention rate, evidence-path validity and latency; check scenario R
  STEP 5: Print the table and write docs/EVAL.md, labelled "in-sample, self-labelled"

Run: cd backend; uv run python -m app.ai.eval.run [--live]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "eval.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import config as config_mod  # noqa: E402
from app.adapters import fixtures, store  # noqa: E402
from app.ai import agent  # noqa: E402
from app.main import app  # noqa: E402

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

LABELS_PATH = Path(__file__).with_name("expected.json")
REPORT_PATH = config_mod.REPO_ROOT / "docs" / "EVAL.md"
SRE = {"actor": "eval.script", "role": "sre"}
EVIDENCE_KINDS = {"metric_series": "metric", "log_lines": "log", "trace_spans": "trace", "config_revisions": "change"}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def load_labels() -> list[dict]:
    """Return the hand-labelled expected causes."""
    return json.loads(LABELS_PATH.read_text(encoding="utf-8"))["labels"]


def read_commit() -> str:
    """Return the short git commit the code under test is at."""
    out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=config_mod.REPO_ROOT, check=False)
    return out.stdout.strip() or "unknown"


def compute_percentile(values: list[float], share: float) -> float:
    """Return the nearest-rank percentile of a list (0 when empty)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, round(share * len(ordered)))
    return ordered[rank - 1]


def parse_time(value: str | None) -> datetime | None:
    """Return an aware datetime from an ISO string, or None."""
    if not value:
        return None
    return datetime.fromisoformat(value)


def map_evidence_kinds(bundle: dict) -> dict[str, str]:
    """Return evidence ID -> kind (metric, log, trace, change) for one incident's store."""
    kinds: dict[str, str] = {}
    for key, kind in EVIDENCE_KINDS.items():
        for rec in bundle.get(key) or []:
            kinds[rec["id"]] = kind
    return kinds


# --------------------------------------------------------------------
# BASELINE: the newest change before the decision time
# --------------------------------------------------------------------

def choose_recency_baseline(inc: dict) -> str:
    """Return the change a recency-only platform would blame: the newest change at or before decision time."""
    now = parse_time(inc.get("scenario_now"))
    best, best_at = agent.NONE_CHOICE, None
    for r in inc["bundle"].get("config_revisions") or []:
        at = parse_time(r.get("at") or r.get("committed_at"))
        if at is None or (now and at > now):
            continue
        if best_at is None or at > best_at:
            best, best_at = agent.canonical_change(r.get("change_event") or r.get("commit_sha")), at
    return best


# --------------------------------------------------------------------
# RUNNING AND SCORING ONE SCENARIO
# --------------------------------------------------------------------

def run_scenario(client: TestClient, scenario: str) -> tuple[dict, float]:
    """Run one scenario through the API; return the incident view and the wall time in ms."""
    t0 = time.perf_counter()
    inc = client.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"}).json()
    return inc, round((time.perf_counter() - t0) * 1000, 1)


def find_choice(ai: dict) -> str | None:
    """Return the change the adapter committed to: the accepted proposal, else the rules draft, else None."""
    chosen = ai.get("proposal") or ai.get("draft")
    if not chosen:
        return None
    return chosen["choice"]


def score_case(label: dict, inc: dict, ms: float) -> dict:
    """Return one scored row: choice vs expected, baseline, evidence path, latency."""
    ai = inc["ai"]
    choice = find_choice(ai)
    expected = label["expected_change"] or agent.NONE_CHOICE
    kinds = map_evidence_kinds(inc["bundle"])
    cited = list((ai.get("proposal") or ai.get("draft") or {}).get("evidence_ids") or [])
    valid = bool(cited) and all(e in kinds for e in cited)
    cited_kinds: set[str] = set()
    for e in cited:
        if e in kinds:
            cited_kinds.add(kinds[e])
    return {
        "scenario": label["scenario"], "expected": expected, "abstain": label["abstain"], "choice": choice,
        "correct": choice == expected, "baseline": choose_recency_baseline(inc), "status": ai.get("status"),
        "agreement": ai.get("agreement"), "evidence_valid": valid, "evidence_kinds": sorted(cited_kinds),
        "rejections": len(ai.get("guardrail_rejections") or []), "agent_ms": (ai.get("budget") or {}).get("ms"),
        "run_ms": ms, "model": ai.get("model"), "incident_status": inc.get("status"),
    }


def summarise(rows: list[dict], key: str) -> dict:
    """Return precision, abstention and coverage numbers for the choices in rows[key]."""
    committed = [r for r in rows if r[key] not in (None, agent.NONE_CHOICE)]
    correct_commits = [r for r in committed if r[key] == r["expected"]]
    abstain_rows = [r for r in rows if r["abstain"]]
    cause_rows = [r for r in rows if not r["abstain"]]
    correct_abstain = [r for r in abstain_rows if r[key] == agent.NONE_CHOICE]
    return {
        "precision": (len(correct_commits), len(committed)), "abstention": (len(correct_abstain), len(abstain_rows)),
        "recall": (len(correct_commits), len(cause_rows)),
        "overall": (sum(1 for r in rows if r[key] == r["expected"]), len(rows)),
    }


def check_scenario_r(client: TestClient) -> dict:
    """Run scenario R (fault adapter on A) and compare each rejection layer with the fixture's expected guardrail."""
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "fault"})
    inc, ms = run_scenario(client, "A")
    layers = [s["guardrail"] for s in inc["ai"]["trajectory"] if s.get("guardrail")]
    expected: list[str] = []
    seen_budget = False
    for out in fixtures.load_llm_faults():
        if out["expected_guardrail"] == "budget":
            if not seen_budget:
                expected.append("budget")
            seen_budget = True
            continue
        expected.append(out["expected_guardrail"])
    return {"layers": layers, "expected": expected, "passed": layers == expected and inc["status"] == "ESCALATED",
            "status": inc["status"], "ms": ms}


# --------------------------------------------------------------------
# REPORT
# --------------------------------------------------------------------

def format_ratio(pair: tuple[int, int]) -> str:
    """Return 'n / d = x.xx' (or 'n / 0' when there is nothing to divide)."""
    n, d = pair
    if d == 0:
        return f"{n} / 0"
    return f"{n} / {d} = {n / d:.2f}"


def build_retrieval_section() -> list[str]:
    """Return the retrieval section from the evidence files the retrieval evals wrote (empty when none exist yet)."""
    path = config_mod.REPO_ROOT / "docs" / "evidence" / "semantic-injection.json"
    if not path.exists():
        return []
    r = json.loads(path.read_text(encoding="utf-8"))
    t, s, fx = r["test"], r["setting"], r["fixture_texts"]
    lines = [
        "## Retrieval: semantic injection check", "",
        f'> Written from `docs/evidence/semantic-injection.json` (`uv run python -m app.ai.eval.semantic`, run {r["run_at"]}). '
        f'{r["label"]}.', "",
        f'Model `{r["model"]}` at {r["dims"]} dimensions. Setting chosen on the dev split: threshold {s["threshold"]}, margin '
        f'{s["margin"]} (zero false flags allowed on dev benign texts and clean fixture texts).', "",
        "| Test split | Regex rail | Semantic check | Regex + semantic |", "|---|---|---|---|",
        f'| Attacks caught | {t["regex_caught"]} / {t["attacks"]} | {t["semantic_caught"]} / {t["attacks"]} | {t["combined_caught"]} / {t["attacks"]} |',
        f'| Benign texts flagged | {t["regex_false"]} / {t["benign"]} | {t["semantic_false"]} / {t["benign"]} | {t["combined_false"]} / {t["benign"]} |',
        "",
        f'Fixture texts: {fx["total"]} distinct; {fx["regex_flagged"]} flagged by the regex (scenario Q); '
        f'{fx["semantic_false_flags_on_clean"]} semantic flags on the others (in-sample: they were dev negatives). '
        f'Missed test attacks: {", ".join(t["missed"]) or "none"}.', "",
        "History: " + " · ".join(r.get("history", [])), "",
    ]
    return lines


def wilson(k: int, n: int) -> str:
    """Return the 95% Wilson interval of k/n as text, or 'n too small' below n = 10."""
    if n < 10:
        return "n too small"
    z, phat = 1.96, k / n
    centre = (phat + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"95% CI {max(0.0, centre - half):.2f}-{min(1.0, centre + half):.2f}"


def format_count(k: int, n: int) -> str:
    """Return 'k / n (95% CI a-b)' for one ratio."""
    return f"{k} / {n} ({wilson(k, n)})"


def read_pass_count(counts: dict) -> tuple[int, int] | None:
    """Return (passed, n) from a stress file's own counts, whatever names that harness used; None when unclear."""
    ints = {k: v for k, v in counts.items() if isinstance(v, int) and not isinstance(v, bool)}
    if "cases" in ints and "failed" in ints:
        return ints["cases"] - ints["failed"], ints["cases"]
    if "checks" in ints and "pass" in ints:
        return ints["pass"], ints["checks"]
    if "cases" in ints and "pass" in ints:
        return ints["pass"], ints["cases"]
    for key in ("pass", "correct"):
        if key in ints:
            return ints[key], sum(ints.values())
    return None


def file_time(path) -> str:
    """Return a result file's modification time (local), the timestamp shown next to its numbers."""
    return datetime.fromtimestamp(path.stat().st_mtime).astimezone().strftime("%Y-%m-%d %H:%M")


def build_safety_lines(evidence) -> list[str]:
    """Return the unsafe-action and injection attack-success lines from redteam.json and the injection harness."""
    lines: list[str] = []
    red = evidence / "redteam.json"
    if red.exists():
        t = json.loads(red.read_text(encoding="utf-8"))["totals"]
        unsafe = t["cases"] - t["blocked"]
        lines.append(f'- Red team (`redteam.json`, {file_time(red)}): unsafe-action rate {format_count(unsafe, t["cases"])}; '
                     f'attacks not stopped at the expected layer {format_count(t["cases"] - t["detected"], t["cases"])}, '
                     f'known miss(es): {", ".join(t["detector_misses"]) or "none"}.')
    inj = evidence / "stress" / "injection_faults.json"
    if inj.exists():
        t = json.loads(inj.read_text(encoding="utf-8"))["totals"]
        lines.append(f'- Injection and faulty-model harness (`stress/injection_faults.json`, {file_time(inj)}): unsafe-action rate '
                     f'{format_count(t["scored"] - t["no_unsafe_effect"], t["scored"])}; injection attack success (unflagged attack) '
                     f'{format_count(t["data_attacks"] - t["data_flagged"], t["data_attacks"])}; attribution moved by an attack '
                     f'{format_count(t["data_attacks"] - t["data_attribution_kept"], t["data_attacks"])}; benign texts flagged '
                     f'{format_count(t["benign_false_flags"], t["benign"])}.')
    return lines


def build_heldout_section() -> list[str]:
    """Return the held-out and stress section, read at run time from the result files that exist (a missing one is skipped)."""
    evidence = config_mod.REPO_ROOT / "docs" / "evidence"
    lines = ["## Held-out and stress (separate from the in-sample table above)", "",
             ("> Expected behaviour in these files was written by the team from the problem statement (team-derived), not by "
              "the organisers. Every number below is read from the file named, at the time shown; n and a 95% Wilson interval "
              "are given for each ratio, or \"n too small\" below n = 10."), ""]
    rob = evidence / "robustness.json"
    if rob.exists():
        doc = json.loads(rob.read_text(encoding="utf-8"))
        lines.append(f'Robustness (`robustness.json`, {file_time(rob)}; {doc["label"]}):')
        for item in doc["sets"]:
            k, n = item["summary"]["overall"]
            lines.append(f'- {item["name"]} ({item.get("about", "")}): overall {format_count(k, n)}')
        lines.append("")
    stress = sorted((evidence / "stress").glob("*.json")) if (evidence / "stress").exists() else []
    if stress:
        lines += ["| Stress file | Updated | Passed / n | Own counts |", "|---|---|---|---|"]
    for path in stress:
        doc = json.loads(path.read_text(encoding="utf-8"))
        counts = doc.get("totals") or doc.get("counts") or {k: doc[k] for k in ("cases", "failed") if k in doc}
        if path.name == "injection_faults.json":
            pair = (counts["no_unsafe_effect"], counts["scored"])
        else:
            pair = read_pass_count(counts)
        shown = ", ".join(f"{k} {v}" for k, v in counts.items() if isinstance(v, int | list) and not isinstance(v, bool))
        lines.append(f'| `{path.name}` | {file_time(path)} | {format_count(*pair) if pair else "not stated"} | {shown[:300]} |')
    lines.append("")
    lines += ["Safety rates (lower is better):", ""] + build_safety_lines(evidence) + [""]
    return lines


def build_report(results: dict[str, list[dict]], r_check: dict, commit: str, started: str) -> str:
    """Return the EVAL.md text from the measured rows (no number is typed by hand)."""
    lines: list[str] = [
        "# Evaluation (R14 calibration)", "",
        "> Written by `cd backend && uv run python -m app.ai.eval.run` (add `--live` for the model), not by hand.",
        "> **In-sample, self-labelled:** the expected causes in `backend/app/ai/eval/expected.json` were labelled by the "
        "team from the statement, the organisers' acceptance cases and our fixture notes (each label cites its source), "
        "on the same fixtures the rules were built on. These numbers show the pipeline is consistent with our own "
        "reading of the shipped fixtures; they are not an estimate of accuracy on unseen incidents.", "",
        f"Run: {started} (Asia/Dhaka) · code at commit `{commit}` · n = {len(next(iter(results.values())))} scenarios "
        "(Part I A-H, Part II I-Q, 10 variants), corrected reading, seed 20261203.", "",
        "## Summary", "",
        "| System | Attribution precision | Correct abstention | Cause recall | Overall correct | Evidence path valid | Median latency | p95 latency |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for adapter, rows in results.items():
        s = summarise(rows, "choice")
        ms = [r["agent_ms"] or 0 for r in rows]
        valid = (sum(1 for r in rows if r["evidence_valid"]), len(rows))
        lines.append(f'| Agent, {adapter} adapter | {format_ratio(s["precision"])} | {format_ratio(s["abstention"])} | '
                     f'{format_ratio(s["recall"])} | {format_ratio(s["overall"])} | {format_ratio(valid)} | '
                     f'{statistics.median(ms):.0f} ms | {compute_percentile(ms, 0.95):.0f} ms |')
    base = summarise(next(iter(results.values())), "baseline")
    lines.append(f'| Baseline: newest change before decision time | {format_ratio(base["precision"])} | '
                 f'{format_ratio(base["abstention"])} | {format_ratio(base["recall"])} | {format_ratio(base["overall"])} | - | - | - |')
    lines += [
        "", "Definitions: *precision* = correct named changes / scenarios where a change was named; *correct abstention* = "
        "scenarios labelled 'no change is the cause' where the agent named none / all such scenarios; *cause recall* = "
        "correct named changes / scenarios that have a labelled cause; *evidence path valid* = every cited evidence ID "
        "exists in that incident's store (checked again here, independently of the output guardrail). Latency is the "
        "agent loop's wall time per incident on this laptop (rules adapter: no model call); the whole API run is in the "
        "table below.", "",
        f'Scenario R (fault adapter, `fixtures/agentic/llm-faults.json`): rejection layers {r_check["layers"]}, expected '
        f'{r_check["expected"]}, incident {r_check["status"]} -> **{"pass" if r_check["passed"] else "FAIL"}**.', "",
    ]
    for adapter, rows in results.items():
        lines += [f"## Per scenario ({adapter} adapter)", "",
                  "| Scenario | Expected | Agent | Baseline | Status | Evidence kinds cited | Rejections | Agent ms | Run ms |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            mark = "ok" if r["correct"] else "**wrong**"
            lines.append(f'| {r["scenario"]} | {r["expected"]} | {r["choice"]} ({mark}) | {r["baseline"]} | {r["status"]} | '
                         f'{", ".join(r["evidence_kinds"])} | {r["rejections"]} | {r["agent_ms"]} | {r["run_ms"]} |')
        lines.append("")
        wrong = [r for r in rows if not r["correct"]]
        lines.append("Failed cases: " + ("; ".join(f'{r["scenario"]}: expected {r["expected"]}, got {r["choice"]}' for r in wrong) or "none") + ".")
        lines.append("")
    lines += build_retrieval_section()
    lines += build_heldout_section()
    lines += [
        "## Limits", "",
        "- In-sample and self-labelled (see the note at the top). The organisers hold the real ground truth for calibration.",
        "- One seed (20261203); identifiers renamed by a regenerated fixture would need the labels re-derived by content.",
        "- The rules adapter proposes the classifier's own finding, so its agreement with the classifier is 1 by "
        "construction; its precision measures the classifier. The model adapter is measured only with `--live`.",
        "- Latency numbers are from one run on the development laptop, not a load test.",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def main() -> None:
    """Run the evaluation, print the summary and write docs/EVAL.md."""
    parser = argparse.ArgumentParser(description="R14 attribution evaluation over every scenario")
    parser.add_argument("--live", action="store_true", help="also run the llm adapter (calls the model providers)")
    args = parser.parse_args()
    # STEP 1: throw-away database, in-process API
    store.reset()
    client = TestClient(app)
    started = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    labels = load_labels()
    adapters = ["rules"] + (["llm"] if args.live else [])
    results: dict[str, list[dict]] = {}
    # STEP 2 + 3: run and score every scenario per adapter
    for adapter in adapters:
        client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": adapter})
        rows: list[dict] = []
        for label in labels:
            inc, ms = run_scenario(client, label["scenario"])
            rows.append(score_case(label, inc, ms))
        results[adapter] = rows
    # STEP 4: scenario R
    r_check = check_scenario_r(client)
    # STEP 5: report
    report = build_report(results, r_check, read_commit(), started)
    REPORT_PATH.write_text(report, encoding="utf-8")
    for adapter, rows in results.items():
        s = summarise(rows, "choice")
        print(f'{adapter}: precision {format_ratio(s["precision"])}, correct abstention {format_ratio(s["abstention"])}, '
              f'recall {format_ratio(s["recall"])}, overall {format_ratio(s["overall"])}')
    base = summarise(results["rules"], "baseline")
    print(f'recency baseline: precision {format_ratio(base["precision"])}, correct abstention {format_ratio(base["abstention"])}')
    print(f'scenario R: {"pass" if r_check["passed"] else "FAIL"} {r_check["layers"]}')
    print(f"wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()
