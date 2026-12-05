# Statement oracle audit, wave 2 (5 Dec, rules adapter, temp DB)

Run: `cd backend; PYTHONUTF8=1 uv run python -m app.ai.eval.stress.oracle_audit`. Results: `docs/evidence/stress/oracle_audit.json`.

**Counts.** Clean run: 225 rows: 202 correct, 9 wrong, 2 missing, 8 vague. Now: 276 rows, after dropping the two recorded-decision rows and adding 51 new ones: 263 correct, 2 wrong, 6 missing, 5 vague.

## Regression (fix first)
- **A, part1 reading: no cause named any more.** Owner: Part I domain. `attribution.status: "declined"`, with the history line "no configuration change has a mechanism for pool_overflow". The hero case loses the object, field and a41f9c2 under the part1 reading; the corrected reading is still fine. This probably came with the new `distinguishing_metric` code. Fix the part1 mechanism match in `domain/attribution.py` (the maxConnections-only diff must count as a pool_overflow mechanism).

## Closed since the clean run
G (git_pr completes and ends RESOLVED, escalation recorded, no 500), A's distinguishing metric (corrected), E's `affected_user_requests: 12` plus `summary`, N's scope "routes", J correlated with the recent commit ruled out by mechanism.

## Remaining gaps, ranked
1. **N: the sentence contradicts the statement.** Owner: Part II. `severity_reason`: "latency SLI does not fire (threshold 300 ms, 5m burn 14.6x)". The statement wants "Latency SLI fires". The 5m and 30m latency burns are 14.6x and 14.7x, but the 1h is 7.3x, so no paired tier fires. Fix: count a short-window breach as the latency SLI firing, or use the latency objective's own tiers.
2. **D, part1: "12%" and "3" not shown.** Owner: Part I domain. `internal_error_rate: 0.111`, `rate_ratio: 2.78`. Fix: show the part1 numbers (12%, 12÷4 = 3) under that reading.
3. **B: no narrative.** Owner: AI. `ai.rules_narrative`: "no narrative". Judgement 2 is unanswered in one sentence. Fix: add a canary sentence to the rules narrative.
4. **G (corrected): flap range not quantified.** Owner: lifecycle+API. The text has "backoff" but neither "0.7%" nor "14%". Fix: add "a direct fix flaps between ~0.7% and 14%" to the self_heal reason.
5. **gitops-revert-conflict: field patch not explained.** Owner: lifecycle+API. Rationale: "restore every field a41f9c2 changed". Fix: say that a plain revert would also undo the EMERGENCY- commit.
6. **R8 evidence incomplete.** Owner: docs. `docs/EVIDENCE.md` lacks "no-data", "M-1007" and "OpenSLO", and `/api/proof` lacks M-1007. Fix: add the R8 rows.
7. **R10 variants and labels.** Owner: docs. `EVIDENCE.md` names none of the five variants, and has no "proposed" label.

## Frontend check (point 3 of your brief)
- **Distinguishing metric:** the console has no `distinguishing_metric` field. The statement only shows as a line in the amber "gaps/notes" box (`cards.tsx:257`), so a judge reads it as a gap.
- **`affected_user_requests`:** used nowhere in `frontend/`.
- **Latency:** shown only on `/observability` and in the slo72 card.
- **Retry numbers:** `internal_error_rate`, `rate_ratio` and `side_indicators` are rendered in `cards.tsx`.

## The three judgements, A–H corrected
1. **Is the number misleading?** Answered in `severity_reason` for all eight.
2. **Is the failing service broken?** Answered in `ai.rules_narrative` for all but B.
3. **Fix automatically or human?** Answered in `chain.ACT-1.decisions[].reason` for all eight.

## Newly checked and correct
- **Agentic and R14:** the four section-20 checks and the R14 correction reuse (`tests/test_agentic.py`, 9 passed, run on its own).
- **Additional checks:** changing the objective to 99% recomputes the same stored incident (burn 142→14.2, budget remaining 0.9836→0.9984); restart persistence holds (a fresh client reads the closure with `budget_consumed_failures: 4260`).
- **R7/R13:** `/api/telemetry/pipeline` shows degraded mode and the three faults; `R7_R13.md`.
- **R8–R17:** four tiers; the R12 two lights on M; the R13 alerts; R14 EVAL numbers and postmortem; the R15/R16 layers; R17 kill-test evidence and start-platform (nginx, 8001/8002, worker); readyz.
- **Submission documents:** README (every section listed in §15), `.env.example`, 5 ADRs (GitOps, outside the model), C4.

## Documents missing for submission
None missing. Only the `EVIDENCE.md` R8/R10 rows and its "proposed" label (gaps 6–7) are incomplete.
