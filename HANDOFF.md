# HANDOFF — live team state (AI Builders Hackathon 2026 finale)

Updated: 2026-12-04 21:05 (Asia/Dhaka). Facts only; each "done" item names its evidence.

## Current focus
CHA-BAGAN OPS AI (statement: `docs/PROBLEM.md` / `docs/PROBLEM.pdf`). Plan in execution: `docs/FINAL_PLAN.md`. Next deadline: **CP2 at 22:00** (card `docs/checkpoints/CP2.md`), then freeze 08:00; no new feature after 02:00. Build mode (Rafi, 14:00): Claude on the leader's laptop builds; teammates check, test, explain and commit docs/tests from their own accounts.

## Checkpoints
| Checkpoint | Time | Status | Tag |
|---|---|---|---|
| CP1 understanding, planning, initial development | 4 Dec 16:00 | tagged (c871db7, A–H verified) | `cp1` |
| CP2 core functionality | 4 Dec 22:00 | tagged 21:05 (Part I + Part II I–Q, 79 tests) | `cp2` |
| CP3 completion (code freeze) | 5 Dec 08:00 | – | `freeze` |

## Verified (with evidence)
- Repo (MAIN hackathon repo, Rafi 15:44): https://github.com/rafilovestosuffer/chabagan-ops-ai (private, fresh history from 2026-12-04 15:4x: organizers require every commit after 15:00). Teammates shahedtheboss and Nabil421-t invited. The old repo cha-bagan-ops-ai holds pre-15:00 commits: do not submit it.
- Fixtures copied unmodified from the organizers (`docs/organizers/SOURCE.md`); Part I counts match `tests/acceptance/cases-part1.json`.
- Backend (`9672b1a`): R1 indicator with 3 exclusions, leave-one-out, both readings, 4-tier ladder, budget; metric path; R2 classifier + attribution with evidence, ruled-out alternatives, gaps; R3 blast radius, retry numbers, severity; R4 plan + 8-guard safety chain; R5 idempotent execution with replay record; R6 verify (two lights, simulated) and closure with budget; lifecycle as a table; scenario R fault adapter with guardrails; injection flagging. `cd backend && uv run pytest -q` → 15 passed (`dcbc6a3`).
- Scenario outcomes (corrected reading): A AWAITING_APPROVAL (human-recency hold: farhana, 10 min); B SEV-2 canary, no page; C SEV-2 shed rate 30%, limiter change held; D 4% user-visible vs 11.1% attempts; E SEV-2 pod x4k2p; F held, tanvir, 22 min, EMERGENCY-; G direct apply refused by self-heal guard → ESCALATED after confirm; H rollback refused (prior value 0) → ESCALATED.
- All of A–H checked end to end through the API (4 Dec 15:55, `536b458`): A–F confirm/approve → execute once → replay suppressed → verify (both lights) → close RESOLVED; G refused by self_heal → ESCALATED; H refused by prior_value_valid → ESCALATED. Fixed B/D/E verification and E confirm. Regression test `test_every_fixable_scenario_resolves_end_to_end`; `uv run pytest -q` → 21 passed. Live model takes 8–21 s per scenario: per-model timeout 15 s, chain budget 25 s, progress banner in the console.
- Live LLM (`dcbc6a3`): Gemini via the OpenAI-compatible endpoint, fallback chain gemini-3.5-flash → gemini-2.5-flash → flash-lite (gemini-flash-latest returned 503 "high demand"); answered on A in about 7–10 s. It read A's "hotfix" as deliberate_mitigation (recorded in `docs/AI_LIMITATIONS.md`); new `ai_intent` guard lets the model only add a hold. Key in git-ignored `backend/.env`. Console checked in the browser at 14:30 with reasoning=llm on A (INC-002): model card, author question and the ai_intent hold all shown.
- 14B observability (`bb1fa0b`): `/observability` page + `GET /api/observability` (schema `backend/app/schemas.py`, types generated). Per-service indicator of the latest replayed window (equals the console on A and B, recomputes on objective change), platform health (worker, queue and alert 2 marked "Not built yet": no 14A worker/queue), API p50/p95 per route from middleware, alerts 1 and 3 fire/clear from stored events. `uv run pytest -q` → 24 passed; lint + tsc clean; checked in the browser at 1440 and 390 px.
- Frontend (`cf931b5`): one incident console, checked in the browser on scenario A (http://localhost:3000).
- Phase 1 of `docs/FINAL_PLAN.md` done (4 Dec 17:00–21:05): model call outside the write lock (`b1f0910`); agentic checks L2→L3, edited plan, kill switch mid-run, intent correction, trajectory from `agent_step` events (`eb311d9`, `74bbf64`, `tests/test_agentic.py`); counters + R8 72 h evaluator (`16a878e`, `c00fc12`, `tests/test_slo72.py`); four-source change ranking + Part II adapter (`85f6a8a`, `tests/test_advanced_attribution.py`); I–Q and variants in the one lifecycle (`e2d50e9`, `tests/test_part2_lifecycle.py`); candidates card (`cd6bf3f`). `uv run pytest -q` → 79 passed. Browser-checked I and K at desktop and 375 px.
- Part II outcomes (rules adapter): I SEV-1 tier 1 since 01:45, roll_back d41c9e0 held for approval → RESOLVED end to end; J SEV-3 latent limit, NEEDS_REVIEW; K flag flip first, configmap second, NEEDS_REVIEW; L upstream dependency, mesh exonerated; M already reverted → "cause removed, symptom persists", no plan; N latency, SEV-3; O 15 alerts → 1 incident, c9e10a2; P insufficient evidence; Q e7c0a11 with 2 injection flags.

## Not yet verified / not built
- Not built: R7 Collector, R11 Git PR saga + real sync-window guard (I's roll-back still runs as direct apply), R13 spans/own SLO/alert 2, R14 calibration and correction reuse, R17 two instances + nginx, outbox/worker, bounded agent loop. Weak variants: gitops-revert-conflict, ambient-waypoint, gitops-flux-slow, outlier-partial (details in `docs/checkpoints/CP2.md`). Fixture notes: `docs/research/fixtures-advanced-IM.md`, `-NQ.md`, `fixtures-variants.md`, `fixtures-72h-counters.md`, `fixtures-generator.md` (J has zero 503s for any seed: attribute it as a latent limit).
- Proof Board / EVIDENCE.md, ADRs, C4 diagram, README sections still to fill.

## How to run
- Backend: `cd backend; uv sync; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000` (DB: `backend/data/platform.db`, delete it to reset).
- Frontend: `cd frontend; npm install; npm run dev` → http://localhost:3000.

## Next steps (order)
1. 22:00 CP2 visit from `docs/checkpoints/CP2.md` ("Live now" click path).
2. Phase 2 of `docs/FINAL_PLAN.md` (22:15–02:00): R17 nginx + 2 instances + kill test; outbox + worker + alert 2; bounded agent loop (Groq/Gemini); human controls; GitOps saga (fixes M and the gitops variants); R10 variants; rename-proofing.
3. Phases 3–5: proof board, EVIDENCE.md, eval, ADRs, C4, README; tag `freeze` 07:55; Team Submission Form before 10:00 Sat (Rafi).

## Open questions / blockers (Rafi)
- Teammates' GitHub usernames (invites). Revoke the Gemini key pasted in chat after the event.
- Ask organizers: may the reasoning adapter be switched in the UI during judging (it is a runtime setting, not a code change)?

## Dead ends (don't retry)
- gemini-2.5-flash and gemini-2.5-flash-lite: 404 "no longer available to new users" (checked 4 Dec 16:05). Each Gemini model has its own free-tier daily quota (429 when used up; resets 14:00 Dhaka). Fallback order now 3.5-flash → 3.5-flash-lite → 3-flash-preview → 3.1-flash-lite → flash-lite-latest; A–H all answered at 16:10 (4–12 s). Avoid bulk test runs with reasoning=llm.
- Rerunning the 12:50 workflows: both finished later (results in `docs/research/`).

## Log
- 2026-12-04 17:00–21:05: final plan approved and Phase 1 built (agentic checks, R8 evaluator, R10 ranking, I–Q in the console); tag `cp2`.
- 2026-12-04 ~14:20: live LLM wired and verified on A; ai_intent guard; 15 tests.
- 2026-12-04 12:25–14:15: statement read in full; fixtures obtained; repo created; plan cross-checked (`docs/research/plan-crosscheck.md`); backend core + console built and pushed.
- 2026-12-03: kit built and tested.
