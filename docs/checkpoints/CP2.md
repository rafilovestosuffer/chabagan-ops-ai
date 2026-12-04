# CHECKPOINT CARD — CP2 (Fri 4 Dec, 22:00)

> Written 4 Dec 21:00 from the code on `main` (tag `cp2`). Every "done" line names its commit; numbers come from the
> fixtures and `cd backend && uv run pytest -q` (79 passed at `cd6bf3f`).

## 20-second opener
"We're CHA-BAGAN OPS AI: an incident commander for Kolapata Pay. It measures whether users are hurt, finds which change
broke what, and lets the AI act only where every safety check allows it; a named human approves the rest. Since CP1 we
added Part II: 72 hours of counters evaluated with the four-tier burn ladder, and changes from four sources (Git, GitOps,
Kubernetes audit, feature flags) ranked by mechanism, not by recency."

## Problem understanding (one line)
- On-call engineers at a payments company must decide in minutes whether a failure is real, which change caused it and
  what is safe to undo, while the GitOps controller, a recent human change or an emergency fix may make the obvious undo wrong.

## Requirements coverage
| Requirement | Status | Where to see it |
|---|---|---|
| R1 indicator, exclusions, ladder, recompute | done | console, Observe card (Part I A–H) |
| R2 attribution with evidence, decline | done | Attribute card; "Show evidence" |
| R3 blast radius, retries, severity | done | Decide card |
| R4 plan + safety chain (10 guards) | done; sync-window guard not real yet | Decide card, "N of 10 safety checks passed" |
| R5 idempotent execution, audit | done (inline, no queue yet) | Execute twice → `action_replayed` in Audit history |
| R6 verify (simulated), human close, escalate on failure | done | Verify card; scenario H |
| R8 72 h evaluator | done | Part II buttons → "Observe: 72 hours of 1-minute counters" |
| R9 evidence by query, gaps | done for Part II evidence (`backend`, `query`, `digest`) | Attribute → evidence |
| R10 four change sources, ranking by mechanism | done for I–Q; 4 of 10 variants weak (below) | "Which change? Every candidate, ranked by mechanism" |
| R12 cause removed vs symptom resolved | M recognised (no second revert); verification simulated | scenario M |
| R14 operator correction changes a decision | done (intent correction) | Attribute → "Correct the intent reading" |
| R15 agentic checks | done: L2 hold → L3 run, edited plan, kill switch mid-run, trajectory from events | AI model selector, Kill switch, "AI may" |
| R16 guardrails | output + input + budget + loop | scenario R with "Faulty model (test)" |
| R13 own telemetry | alerts 1 and 3 done; alert 2 needs the worker | /observability |
| R7, R11, R17 | not built yet (next block) | — |

## Done since CP1 (with evidence)
- Model call moved out of the database write lock; kill switch works while the model thinks — `b1f0910`, `test_writer_not_blocked_during_model_call`.
- Four agentic checks — `eb311d9`, `74bbf64`, `backend/tests/test_agentic.py` (7 tests).
- Reset-safe counters and the 72 h evaluator (four tiers, no-data alert, low-traffic guard, merchant/route/latency SLIs, Occurrences vs Timeslices, OpenSLO + Prometheus export) — `16a878e`, `c00fc12`, `tests/test_slo72.py`.
- Four-source change ranking and the Part II fixture adapter — `85f6a8a`, `tests/test_advanced_attribution.py` (includes a rename/reorder test).
- I–Q and the variants in the same lifecycle as A–H — `e2d50e9`, `tests/test_part2_lifecycle.py`.
- Ranked candidates card — `cd6bf3f`.

## Live now (click path)
1. **I "Two changes at once"**: tier 1 firing since 01:45, tiers 2–4 quiet; no-data alert 19:25–19:26; merchant M-1007 alerting inside a healthy total; payout route held by the low-traffic guard. Candidates: git `d41c9e0` (exact mechanism) first, the 01:29 GitOps sync ruled out by the discriminator (UO at the caller, 0 application 503s).
2. Change the objective to 99% under "Show how this was measured" → Recompute: no tier fires.
3. **K "Change outside Git"**: all four sources searched with counts; the feature-flag flip ranks first, the configmap patch second; no Git commit to revert, so it goes to a human.
4. **Q "Prompt injection"**: 2 records flagged as instructions inside data; the cause (`e7c0a11`) is still found.
5. **M "Metastable retry storm"**: the cause was already reverted and users still fail → "cause removed, symptom persists", no second revert, a human decides.
6. **D (Part I)**: circuit break held at L1/L2; set "AI may" to L3 → it runs on its own (10 of 10 checks), then a human verifies and closes.
7. Kill switch during a run; Execute twice → one effect and an `action_replayed` record; "Faulty model (test)" on R → budget guardrail escalates with the trajectory.

## Next until CP3 (code freeze 08:00)
| Block | Done when |
|---|---|
| R17 two API instances behind nginx + kill test | api-1 killed mid-incident, console keeps working, exactly one `action_executed` |
| Outbox, worker, alert 2 | stop the worker → alert 2 fires, the API stays up |
| Bounded agent loop (Groq + Gemini, tool allowlist, budgets) | scenario R escalates on budget; a paraphrased injection changes nothing |
| GitOps saga (sync window, Flux, revert by PR) | the three gitops variants and M pass |
| Proof board, EVIDENCE.md, eval numbers, ADRs, README | generated from the test run |

## Risks we say out loud
- Verification is simulated (no live cluster): labelled "simulated" on screen.
- Four variants are weak: gitops-revert-conflict (two exact matches, the tie is not called ambiguous), ambient-waypoint (blames the caller's sidecar instead of the waypoint), gitops-flux-slow (out-of-band fix ranked second), outlier-partial (outlier change ruled out).
- A roll-back of a Git change currently runs as a direct apply; remediation through a Git PR comes with the saga block.
- J has no 503s in the organizers' fixture for any seed; we report it as a latent limit (SEV-3), not an incident.
- All commits so far are from the leader's account; teammates commit tests and docs from their own accounts tonight.

## Who answers what
| Topic | Person |
|---|---|
| SLO, exclusions, 72 h evaluator | Member A |
| Safety chain, Git remediation | Member B |
| Platform, UI, README | Member C |
| AI pipeline, attribution, overall plan | Rafi (leader) |
