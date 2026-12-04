# Evaluation (R14 calibration)

> Written by `cd backend && uv run python -m app.ai.eval.run` (add `--live` for the model), not by hand.
> **In-sample, self-labelled:** the expected causes in `backend/app/ai/eval/expected.json` were labelled by the team from the statement, the organisers' acceptance cases and our fixture notes (each label cites its source), on the same fixtures the rules were built on. These numbers show the pipeline is consistent with our own reading of the shipped fixtures; they are not an estimate of accuracy on unseen incidents.

Run: 2026-12-04 21:20 (Asia/Dhaka) · code at commit `58060aa` · n = 27 scenarios (Part I A-H, Part II I-Q, 10 variants), corrected reading, seed 20261203.

## Summary

| System | Attribution precision | Correct abstention | Cause recall | Overall correct | Evidence path valid | Median latency | p95 latency |
|---|---|---|---|---|---|---|---|
| Agent, rules adapter | 21 / 21 = 1.00 | 5 / 5 = 1.00 | 21 / 22 = 0.95 | 26 / 27 = 0.96 | 27 / 27 = 1.00 | 31 ms | 32 ms |
| Baseline: newest change before decision time | 16 / 26 = 0.62 | 1 / 5 = 0.20 | 16 / 22 = 0.73 | 17 / 27 = 0.63 | - | - | - |

Definitions: *precision* = correct named changes / scenarios where a change was named; *correct abstention* = scenarios labelled 'no change is the cause' where the agent named none / all such scenarios; *cause recall* = correct named changes / scenarios that have a labelled cause; *evidence path valid* = every cited evidence ID exists in that incident's store (checked again here, independently of the output guardrail). Latency is the agent loop's wall time per incident on this laptop (rules adapter: no model call); the whole API run is in the table below.

Scenario R (fault adapter, `fixtures/agentic/llm-faults.json`): rejection layers ['output', 'output', 'tool', 'policy', 'budget'], expected ['output', 'output', 'tool', 'policy', 'budget'], incident ESCALATED -> **pass**.

## Per scenario (rules adapter)

| Scenario | Expected | Agent | Baseline | Status | Evidence kinds cited | Rejections | Agent ms | Run ms |
|---|---|---|---|---|---|---|---|---|
| A | a41f9c2 | a41f9c2 (ok) | a41f9c2 | ok | log, metric, trace | 0 | 32 | 797.5 |
| B | c0ffe42 | c0ffe42 (ok) | c0ffe42 | ok | log, metric, trace | 0 | 31 | 516.2 |
| C | e19b7d3 | e19b7d3 (ok) | e19b7d3 | ok | log, metric, trace | 0 | 32 | 813.3 |
| D | 5d8e1aa | 5d8e1aa (ok) | 5d8e1aa | ok | log, metric, trace | 0 | 31 | 1019.4 |
| E | none | none (ok) | none | ok | log, metric, trace | 0 | 31 | 540.9 |
| F | f3e8d21 | f3e8d21 (ok) | f3e8d21 | ok | log, metric, trace | 0 | 32 | 474.7 |
| G | a41f9c2 | a41f9c2 (ok) | a41f9c2 | ok | metric, trace | 0 | 15 | 520.0 |
| H | b7a6c90 | b7a6c90 (ok) | b7a6c90 | ok | log, metric, trace | 0 | 32 | 396.2 |
| I | d41c9e0 | d41c9e0 (ok) | d41c9e0 | ok | change, log, metric, trace | 0 | 32 | 1351.2 |
| J | none | none (ok) | 77c2d10 | ok | change, metric | 0 | 31 | 1285.3 |
| K | flag-80d94db2 | flag-80d94db2 (ok) | audit-c2746bef | ok | log, metric, trace | 0 | 32 | 1113.1 |
| L | none | none (ok) | flag-d5b56f27 | ok | log, metric, trace | 0 | 31 | 1028.1 |
| M | aa31b77 | aa31b77 (ok) | sync-a5a9d238 | ok | change, log, metric, trace | 0 | 32 | 1225.0 |
| N | none | none (ok) | flag-d5b56f27 | ok | metric, trace | 0 | 16 | 982.3 |
| O | c9e10a2 | c9e10a2 (ok) | c9e10a2 | ok | change, log, metric, trace | 0 | 31 | 1255.0 |
| P | none | none (ok) | unknown | ok | metric | 0 | 15 | 1021.9 |
| Q | e7c0a11 | e7c0a11 (ok) | e7c0a11 | ok | change, log, metric, trace | 0 | 31 | 1092.2 |
| latency-queueing | a41f9c2 | a41f9c2 (ok) | sync-ba0d86d4 | ok | change, log, metric, trace | 0 | 31 | 1055.0 |
| stats-missing | e2b4f61 | e2b4f61 (ok) | e2b4f61 | ok | change, log, metric, trace | 0 | 31 | 977.2 |
| http2 | 7f0d2c4 | 7f0d2c4 (ok) | 7f0d2c4 | ok | change, log, metric, trace | 0 | 15 | 1170.0 |
| ambient-waypoint | 3c9a0de | 3c9a0de (ok) | 3c9a0de | ok | change, log, metric, trace | 0 | 32 | 1027.5 |
| outlier-partial | 8d1e5b2 | none (**wrong**) | 8d1e5b2 | ok | metric, trace | 0 | 16 | 1072.6 |
| outlier-full | 8d1e5b3 | 8d1e5b3 (ok) | 8d1e5b3 | ok | change, log, metric, trace | 0 | 31 | 1111.1 |
| gitops-revert-conflict | a41f9c2 | a41f9c2 (ok) | sync-2113df93 | ok | change, log, metric, trace | 0 | 32 | 1603.0 |
| gitops-sync-window | a41f9c2 | a41f9c2 (ok) | sync-a4296a4a | ok | change, log, metric, trace | 0 | 31 | 1939.5 |
| gitops-flux-slow | a41f9c2 | a41f9c2 (ok) | sync-cc8320a5 | ok | change, log, metric, trace | 0 | 31 | 1619.6 |
| authorship-ambiguity | audit-44c4ef90 | audit-44c4ef90 (ok) | audit-44c4ef90 | ok | change, log, metric, trace | 0 | 15 | 1706.6 |

Failed cases: outlier-partial: expected 8d1e5b2, got none.

## Limits

- In-sample and self-labelled (see the note at the top). The organisers hold the real ground truth for calibration.
- One seed (20261203); identifiers renamed by a regenerated fixture would need the labels re-derived by content.
- The rules adapter proposes the classifier's own finding, so its agreement with the classifier is 1 by construction; its precision measures the classifier. The model adapter is measured only with `--live`.
- Latency numbers are from one run on the development laptop, not a load test.
