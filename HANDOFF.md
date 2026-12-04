# HANDOFF — live team state (AI Builders Hackathon 2026 finale)

Updated: 2026-12-04 14:30 (Asia/Dhaka). Facts only; each "done" item names its evidence.

## Current focus
CHA-BAGAN OPS AI (statement: `docs/PROBLEM.md` / `docs/PROBLEM.pdf`). Next deadline: **CP1 at 16:00** (tag `cp1` at 15:40). Build mode (Rafi, 14:00): Claude on the leader's laptop builds; teammates check, test, explain and commit docs/tests from their own accounts.

## Checkpoints
| Checkpoint | Time | Status | Tag |
|---|---|---|---|
| CP1 understanding, planning, initial development | 4 Dec 16:00 | tagged (c871db7, A–H verified) | `cp1` |
| CP2 core functionality | 4 Dec 22:00 | – | `cp2` |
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

## Not yet verified / not built
- Part II: scenarios I–Q adapter (72 h counters, change events from 4 sources), R8 evaluator, R7 Collector, R9 queries, R11 Git PR saga, R13 own telemetry and alerts, R14 calibration, R17 two instances + nginx. Fixture notes: `docs/research/fixtures-advanced-IM.md`, `-NQ.md`, `fixtures-variants.md`, `fixtures-72h-counters.md`, `fixtures-generator.md` (J has zero 503s for any seed: attribute it as a latent limit).
- Proof Board / EVIDENCE.md, ADRs, C4 diagram, README sections still to fill.

## How to run
- Backend: `cd backend; uv sync; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000` (DB: `backend/data/platform.db`, delete it to reset).
- Frontend: `cd frontend; npm install; npm run dev` → http://localhost:3000.

## Next steps (order)
1. 15:00–15:40 CP1 prep: README, CP1 card, tag `cp1`; teammates invited and each runs the app from the README.
2. CP2 (22:00): Part II I–Q on the 72 h counters (R8 evaluator, R10 four sources), R17 nginx + 2 instances + kill test, kill switch mid-run, L2→L3 demo, edited plan, Proof Board generated from pytest.

## Open questions / blockers (Rafi)
- Teammates' GitHub usernames (invites). Revoke the Gemini key pasted in chat after the event.
- Ask organizers: may the reasoning adapter be switched in the UI during judging (it is a runtime setting, not a code change)?

## Dead ends (don't retry)
- gemini-2.5-flash and gemini-2.5-flash-lite: 404 "no longer available to new users" (checked 4 Dec 16:05). Each Gemini model has its own free-tier daily quota (429 when used up; resets 14:00 Dhaka). Fallback order now 3.5-flash → 3.5-flash-lite → 3-flash-preview → 3.1-flash-lite → flash-lite-latest; A–H all answered at 16:10 (4–12 s). Avoid bulk test runs with reasoning=llm.
- Rerunning the 12:50 workflows: both finished later (results in `docs/research/`).

## Log
- 2026-12-04 ~14:20: live LLM wired and verified on A; ai_intent guard; 15 tests.
- 2026-12-04 12:25–14:15: statement read in full; fixtures obtained; repo created; plan cross-checked (`docs/research/plan-crosscheck.md`); backend core + console built and pushed.
- 2026-12-03: kit built and tested.
