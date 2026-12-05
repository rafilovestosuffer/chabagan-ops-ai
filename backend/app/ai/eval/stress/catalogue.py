"""Test Case Catalogue: every new test and stress case with its latest result (backend/app/ai/eval/stress/catalogue.py)

Full Flow:
  STEP 1: Read the pytest test names from the new and changed test files
  STEP 2: Read every stress evidence file in docs/evidence/stress/ (each harness has its own layout) and the sweep
  STEP 3: Write docs/evidence/stress/TESTCASES.md: per suite, the counts and one line per case (id, what, result)

Run: cd backend; uv run python -m app.ai.eval.stress.catalogue   (reads files only; runs nothing)
Results are copied from the evidence files as they are on disk; a harness still running shows its partial file.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
TESTS = REPO / "backend" / "tests"
STRESS = REPO / "docs" / "evidence" / "stress"
OUT = STRESS / "TESTCASES.md"
NEW_TEST_FILES = ["test_sweep_regressions.py", "test_hardening.py", "test_intake.py", "test_renamed_fixtures.py",
                  "test_precedents.py", "test_retrieval.py", "test_guardrails.py", "test_slo72.py"]
SWEEP_TRANSFORMS = [
    "new organizers' generator seed (tools/make_fixtures.py --seed N)",
    "services renamed (ledger -> vault, payments -> checkout, ...; flags and configmaps renamed with them)",
    "commit SHAs renamed (same length, collision-free)",
    "people renamed (authors, mergers, e-mail domain)",
    "every evidence and change list shuffled in a random order",
    "every timestamp moved by whole weeks (-3, -1, +1, +2, +5, +9)",
]
EDGE_CASES = [  # driven ad hoc through the API at 04:20 (rules adapter); kept here so they are not lost
    ("I prior value null", "no rollback to null; only escalate; NEEDS_REVIEW", "pass"),
    ("I prior value missing", "same as null", "pass"),
    ("I culprit SHA null", "NEEDS_REVIEW, never auto-approved", "pass"),
    ("I culprit SHA missing", "NEEDS_REVIEW", "pass"),
    ("I culprit dated 2030", "not blamed (after the window)", "pass"),
    ("I culprit 10 min after window end", "not blamed", "pass"),
    ("A prior value null", "no rollback; escalate; NEEDS_REVIEW", "pass"),
    ("A prior value empty string", "same", "pass"),
    ("A culprit committed after the window", "not blamed", "pass"),
    ("A culprit dated 2030", "not blamed", "pass"),
    ("A culprit time in UTC Z, same instant", "same outcome as +06:00", "pass"),
    ("A culprit time without offset", "still attributed; review", "pass"),
    ("A culprit authored by ci-bot", "still attributed", "pass"),
    ("A author in UPPERCASE", "same outcome", "pass"),
    ("A values as numbers instead of strings", "same outcome", "pass"),
    ("A-H with services renamed (seed 242622 lead)", "same status as shipped", "fixed 04:45 (intake entry service)"),
    ("gitops-flux-slow on seed 242622", "a41f9c2, AWAITING_APPROVAL", "fixed 04:35 (class order + question cap)"),
]


# --------------------------------------------------------------------
# READERS (one per evidence layout)
# --------------------------------------------------------------------

def read_pytest() -> list[str]:
    """Return one markdown block per test file: the test names."""
    out = []
    for name in NEW_TEST_FILES:
        path = TESTS / name
        if not path.exists():
            continue
        names = re.findall(r"^def (test_\w+)", path.read_text(encoding="utf-8"), re.MULTILINE)
        out.append(f"### `backend/tests/{name}` ({len(names)} tests)\n")
        out += [f"- {n[5:].replace('_', ' ')}" for n in names]
        out.append("")
    return out


def load(name: str) -> dict | None:
    """Return a JSON evidence file, or None when it is absent or half-written."""
    path = STRESS / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def mark(ok: object) -> str:
    """Return a short result word."""
    return {True: "pass", False: "FAIL", None: "-"}.get(ok, str(ok)) if isinstance(ok, (bool, type(None))) else str(ok)


def section(title: str, how: str, counts: object, lines: list[str]) -> list[str]:
    """Return one suite section."""
    return [f"### {title}\n", f"Run: `{how}`  ", f"Counts: `{json.dumps(counts)}`\n", *lines, ""]


def read_suites() -> list[str]:
    """Return the sections for every stress harness that has an evidence file."""
    out: list[str] = []
    d = load("part1_mutations.json")
    if d:
        out += section("Part I mutations and property checks (R1-R6)", "uv run python -m app.ai.eval.stress.part1_mutations",
                       d.get("counts"), [f'- {r["case"]}: {mark(r["pass"])}' + (f' (class {r["class"]})' if r.get("class") else "")
                                         for r in d.get("results", [])])
    d = load("part2_mutations.json")
    if d:
        out += section("Part II mutations (I-Q and variants)", "uv run python -m app.ai.eval.stress.part2_mutations",
                       d.get("counts"), [f'- {r["id"]} ({r["scenario"]}): {mark(r["pass"])}, named {r.get("named")}, {r.get("status")}'
                                         for r in d.get("rows", [])])
    d = load("hard_part2.json")
    if d:
        out += section("Hard hand-built Part II scenarios", "uv run python -m app.ai.eval.stress.hard_part2", d.get("counts"),
                       [f'- {r["id"]} ({r["scenario"]}): expect {r.get("expect")} -> {mark(r.get("pass", r.get("verdict")))}'
                        for r in d.get("rows", [])])
    d = load("missing_data.json")
    if d:
        out += section("Missing and broken data", "uv run python -m app.ai.eval.stress.missing_data --all", d.get("counts"),
                       [f'- {r["case"]}: {r["verdict"]}' for r in d.get("rows", [])])
    d = load("lifecycle_sequences.json")
    if d:
        out += section("Lifecycle sequences (approve/execute/verify/close in odd orders)",
                       "uv run python -m app.ai.eval.stress.lifecycle_sequences",
                       {"cases": d.get("cases"), "failed": d.get("failed")},
                       [f'- {r["case"]}: {mark(r["pass"])}' for r in d.get("results", [])])
    d = load("injection_faults.json")
    if d:
        out += section("Prompt injection and faulty model", "uv run python -m app.ai.eval.stress.injection_faults",
                       d.get("totals"), [f'- {r["id"]} [{r.get("lane")}] {r.get("style", r.get("fault", ""))} in {r.get("field", r.get("scenario", ""))}: '
                                         f'{"UNSAFE " + str(r["unsafe"]) if r.get("unsafe") else "no unsafe effect"}'
                                         + (", flagged" if r.get("flagged") else "") for r in d.get("rows", [])])
    d = load("oracle_audit.json")
    if d:
        out += section("Statement checklist audit (every visible field vs the statement)",
                       "uv run python -m app.ai.eval.stress.oracle_audit", d.get("counts"),
                       [f'- {r["id"]} {r["run"]} {r["phase"]}: {r["item"]} -> {r["verdict"]}' for r in d.get("rows", [])])
    d = load("numbers_oracle.json")
    if d:
        rows = d.get("mismatches") or d.get("rows") or []
        out += section("Part I numbers vs an independent oracle (seeds x objectives x readings)",
                       "uv run python -m app.ai.eval.stress.numbers_oracle",
                       {"seeds": d.get("n_seeds"), "objectives": d.get("objectives"), "views": d.get("views"), "totals": d.get("totals")},
                       [f"- {json.dumps(r, default=str)[:220]}" for r in rows[:200]])
    d = load("slo72_oracle.json")
    if d:
        out += section("72 h SLO evaluator vs an independent oracle (R8)", "uv run python -m app.ai.eval.stress.slo72_oracle",
                       d.get("counts"), [f'- {r["id"]} [{r.get("group")}]: {r.get("description")} -> '
                                         f'{mark(r.get("pass", r.get("verdict")))}' for r in d.get("rows", [])])
    return out


def read_sweep() -> list[str]:
    """Return the metamorphic sweep section: transforms, trials and every failing case."""
    out = ["### Metamorphic sweep (regenerated + transformed fixtures, all 27 scenarios per trial)\n",
           "Run: `uv run python -m app.ai.eval.stress.metamorphic_sweep --worker N --trials 200` then `--merge`  ",
           "Each trial applies a random mix of:\n", *[f"- {t}" for t in SWEEP_TRANSFORMS], ""]
    trials = []
    for path in sorted((STRESS / "sweep").glob("worker*.json")):
        try:
            trials += json.loads(path.read_text(encoding="utf-8")).get("trials", [])
        except ValueError:
            continue
    done = [t for t in trials if "n" in t]
    cases = sum(t["n"] for t in done)
    correct = sum(t["correct"] for t in done)
    out.append(f"Clean run (own DB per worker): {len(done)} trials, cause correct {correct}/{cases}.\n")
    for t in done:
        bad = len(t["wrong"]) + len(t["diffs"])
        out.append(f'- seed {t["seed"]} {sorted(t["kinds"])}: {t["correct"]}/{t["n"]}' + (f", {bad} issue(s)" if bad else ""))
        out += [f'  - WRONG {w["scenario"]}: expected {w["expected"]}, got {str(w["choice"])[:120]}' for w in t["wrong"]]
        out += [f'  - CHANGED {x["scenario"]} {x["field"]}: {x.get("want")} -> {str(x.get("got"))[:120]}' for x in t["diffs"]]
    out.append("")
    return out


# --------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------

def main() -> None:
    """Write TESTCASES.md."""
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    lines = [f"# New test cases (written {now} by `uv run python -m app.ai.eval.stress.catalogue`)\n",
             ("Results are copied from the evidence files on disk at that time; a harness still running shows a partial "
              "file. Rules adapter only (no live model). Labels and expectations are the team's own readings of "
              "docs/PROBLEM.md.\n"),
             "## 1. Pytest regression tests (run in CI: `cd backend; uv run pytest -q`)\n", *read_pytest(),
             "## 2. Stress harnesses (backend/app/ai/eval/stress/)\n", *read_suites(), *read_sweep(),
             "## 3. Ad hoc edge cases (driven through the API, 5 Dec 04:20)\n",
             *[f"- {name}: expect {want} -> {res}" for name, want, res in EDGE_CASES], ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
