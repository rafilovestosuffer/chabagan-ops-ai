"""Proof Board (backend/app/proof.py) — run with `uv run python -m app.proof` from backend/.

Full Flow:
  STEP 1: Run the whole test suite once with a JUnit report (nothing is typed by hand)
  STEP 2: Map every test to the requirement or scenario it proves, with a label: implemented, simulated or measured
  STEP 3: Write docs/EVIDENCE.md and docs/evidence/proof.json (served by GET /api/proof) with the commit, the time,
          the environment and the pass/fail of each test
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "docs" / "evidence" / "proof.json"
OUT_MD = ROOT / "docs" / "EVIDENCE.md"

# requirement -> (what the statement asks, label, test-name fragments that prove it). A test may prove several rows.
REQUIREMENTS = [
    ("R1", "User-visible indicator, exclusions, burn ladder, recompute on objective change", "implemented",
     ["test_part1_counts_match", "test_objective_change_recomputes", "test_corrected_b_does_not_page"]),
    ("R2", "Attribution with evidence, ruled-out causes, decline when unsure", "implemented",
     ["test_a_full_chain", "test_rephrased_commit_message", "test_I_both_changes_ranked", "test_P_insufficient_evidence"]),
    ("R3", "Blast radius, retry numbers, severity", "implemented", ["test_every_fixable_scenario", "test_severity_override"]),
    ("R4", "Recovery-ladder plan through the safety chain (Chain of Responsibility)", "implemented",
     ["test_guards.py", "test_f_emergency_change", "test_g_self_heal", "test_emergency_guard_names",
      "test_approving_an_action_a_guard_refused"]),
    ("R5", "Idempotent execution, audit, one effect per key", "implemented",
     ["test_a_full_chain", "test_worker_mode_queues", "test_same_idempotency_key_runs", "test_two_identical_submissions"]),
    ("R6", "Verify cause removed and symptom resolved; human close; escalate on failure", "simulated",
     ["test_h_failed_prior_revision", "test_edited_plan_executes", "test_reopen_keeps", "test_an_invalid_transition"]),
    ("R7", "OpenTelemetry Collector, three backends, pipeline faults, degraded mode", "measured",
     ["test_three_signals", "test_broken_traceparent", "test_split_tail_sampler", "test_exemplars_dropped", "test_collector_outage"]),
    ("R8", ("72 h SLO evaluator: four tiers, counter resets, no-data alert during the scrape gap, latency SLI (queueing "
            "before the first 503), merchant M-1007 at 100% failure inside a healthy aggregate, low-traffic guard, "
            "Occurrences vs Timeslices, OpenSLO and Prometheus-rule export"), "implemented",
     ["test_slo72.py", "test_counters.py"]),
    ("R9", "Evidence by query, joins, gaps, re-run", "implemented",
     ["test_queries_return_evidence", "test_metric_evidence_queries_the_incident_window", "test_postmortem_and_evidence_rerun"]),
    ("R10", ("Four change sources (git, GitOps, k8s audit, feature flags), ranking by mechanism not recency, principals; "
             "variants: stats missing, HTTP/2, ambient waypoint, outlier ejection (partial and full), authorship "
             "ambiguity, latency queueing, GitOps flux-slow, revert conflict and sync window"), "implemented",
     ["test_advanced_attribution.py", "test_variants.py"]),
    ("R11", "Git remediation saga, sync window, Flux regression, field-level revert", "simulated",
     ["test_gitops.py", "test_revert_conflict_is_a_field_level", "test_sync_window_pauses", "test_I_pages_on_tier1"]),
    ("R12", "Cause removed vs symptom resolved with the R8 evaluator; held load shedding for M", "measured",
     ["test_m_cause_removed", "test_M_already_reverted"]),
    ("R13", "Own telemetry, own SLO, dead-man's switch, the three 14B alerts", "implemented",
     ["test_own_spans", "test_self_view", "test_metrics_endpoint", "test_page_and_self_heal_alerts", "test_worker_alert"]),
    ("R14", "Calibration, post-incident review, correction reuse", "measured",
     ["test_a_later_decision_is_changed", "test_postmortem_and_evidence_rerun", "test_operator_correction_changes",
      "test_precedents.py"]),
    ("R15", "Bounded agent, autonomy levels, human checkpoints, trajectory", "implemented",
     ["test_agentic.py", "test_take_over", "test_taken_over", "test_model_uses_tools", "test_kill_switch"]),
    ("R16", "Guardrails outside the model: input, tool, output, policy, budget", "implemented",
     ["test_paraphrased_injection", "test_tool_not_on_allowlist", "test_unknown_evidence_id", "test_probability_and_invented",
      "test_r_faulty_model", "test_step_budget", "test_identical_tool_call", "test_breaker_opens",
      "test_model_adapter_dying", "test_guardrails.py", "test_redteam.py", "test_retrieval.py"]),
    ("R17", "Two API instances, load balancer, separate worker, shared outbox and keys", "measured",
     ["test_health.py", "test_outbox.py", "test_writer_not_blocked", "test_worker_crash_mid_job"]),
    ("Arch", "Hexagonal core, ports, no fixture identifiers in code", "implemented",
     ["test_architecture.py", "test_no_fixture_literals.py", "test_renamed_services_shas"]),
]


def run_suite() -> tuple[list[dict], str]:
    """STEP 1: pytest with a JUnit XML report; returns one row per test and pytest's summary line."""
    report = Path(tempfile.mkdtemp()) / "junit.xml"
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", f"--junitxml={report}"], cwd=ROOT / "backend",
                          capture_output=True, text=True, encoding="utf-8")
    summary = (done.stdout.strip().splitlines() or ["no output"])[-1]
    rows = []
    for case in ET.parse(report).getroot().iter("testcase"):
        failed = case.find("failure") is not None or case.find("error") is not None
        rows.append({"file": case.get("classname", "").split(".")[-1] + ".py", "name": case.get("name"),
                     "seconds": float(case.get("time") or 0), "passed": not failed})
    return rows, summary


def map_requirements(tests: list[dict]) -> list[dict]:
    """STEP 2: each requirement row lists the tests whose file or name matches one of its fragments."""
    out = []
    for req, what, label, fragments in REQUIREMENTS:
        proof = [t for t in tests if any(f in t["name"] or f == t["file"] for f in fragments)]
        out.append({"requirement": req, "what": what, "label": label, "tests": proof,
                    "passed": sum(t["passed"] for t in proof), "total": len(proof)})
    return out


def git_commit() -> str:
    done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "backend"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return done.stdout.strip() + (" + uncommitted changes" if dirty else "")


def write_outputs(rows: list[dict], summary: str) -> dict:
    """STEP 3"""
    board = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": git_commit(),
             "environment": f"Python {platform.python_version()} on {platform.system()} {platform.release()}",
             "summary": summary, "requirements": rows,
             "labels": {"implemented": "logic runs on the fixtures and is asserted by the tests",
                        "simulated": "the effect on a real cluster or controller is simulated and labelled so on screen",
                        "measured": "numbers come from a run on this laptop (fixtures, kill test, Collector, eval)",
                        "proposed": "designed and written up but not built; no row above carries this label"}}
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(board, indent=1), encoding="utf-8")
    lines = ["# EVIDENCE — Proof Board", "",
             f"Generated by `cd backend && uv run python -m app.proof` at {board['generated_at']} (UTC), commit {board['commit']}, "
             f"{board['environment']}. Pytest: {summary}. Nothing in this file is typed by hand.", "",
             "| Req. | What the statement asks | Label | Tests passed | Tests |", "|---|---|---|---|---|"]
    for r in rows:
        names = ", ".join(f'`{t["name"]}`' for t in r["tests"][:6]) + (f" and {r['total'] - 6} more" if r["total"] > 6 else "")
        lines.append(f'| {r["requirement"]} | {r["what"]} | {r["label"]} | {r["passed"]}/{r["total"]} | {names} |')
    lines += ["", "Labels: " + "; ".join(f"**{k}** = {v}" for k, v in board["labels"].items()) + ".", "",
              "Measured runs outside pytest: `docs/evidence/kill-test-*.txt` (R17), `docs/R7_R13.md` (Collector live run), "
              "`docs/EVAL.md` (R14 calibration, in-sample, self-labelled)."]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return board


def main() -> None:
    tests, summary = run_suite()
    board = write_outputs(map_requirements(tests), summary)
    print(f"{summary}; wrote {OUT_MD.relative_to(ROOT)} and {OUT_JSON.relative_to(ROOT)} at commit {board['commit']}")


if __name__ == "__main__":
    main()
