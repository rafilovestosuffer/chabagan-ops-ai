# HANDOFF — live team state (AI Builders Hackathon 2026 finale)

Updated: 2026-12-04 22:00 (Asia/Dhaka). Facts only; each "done" item names its evidence.

## Current focus
CHA-BAGAN OPS AI (statement: `docs/PROBLEM.md` / `docs/PROBLEM.pdf`). Plan in execution: `docs/FINAL_PLAN.md`. CP2 visit 22:00 (card `docs/checkpoints/CP2.md`); next: code freeze 09:00 Sat 5 Dec; no feature freeze before it (Rafi, 23:40). Build mode (Rafi, 14:00): Claude on the leader's laptop builds; teammates check, test, explain and commit docs/tests from their own accounts.

## Checkpoints
| Checkpoint | Time | Status | Tag |
|---|---|---|---|
| CP1 understanding, planning, initial development | 4 Dec 16:00 | tagged (c871db7, A–H verified) | `cp1` |
| CP2 core functionality | 4 Dec 22:00 | tagged on 91b0d8a (commit 20:38; Part I + Part II I–Q, 79 tests) | `cp2` |
| CP3 completion (code freeze) | 5 Dec 09:00 | – | `freeze` |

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

- Phase 2–3 built 21:00–22:00 (Rafi: no commit or push 21:00–22:00; local commits a4fdb27..d7fe575 carry 21:03–21:22 times, the rest committed after 22:00):
  - R17: nginx 1.30.8 on 8080 → api-1 8001 / api-2 8002, worker-1 (`scripts/start-platform.ps1`); kill test with the worker: 39/39 ok through 8080, 1 `action_executed`, 1 `action_replayed` (`docs/evidence/kill-test-*`); alert 2 fired 40 s after the worker was killed, API stayed up.
  - Outbox + worker (`app/application/runner.py`, `app/worker.py`, `CHA_PROCESSING=inline|worker`), approval timeout, notify on ESCALATED.
  - R11/R12: Git saga (`domain/saga.py`, `adapters/git_pr.py`, local repo in `backend/data/gitops-repo*`); I approve → PR revert opened, CI, merged, sync confirmed, handed to Verify (browser-checked); revert-conflict = field patch; sync-window pauses and escalates ("window ends 04:00"); M = cause removed, symptom persists, one held shed_load step.
  - R7/R13 (`routers/otlp.py`, `adapters/telemetry_store.py`, `domain/pipeline_faults.py`, `docs/R7_R13.md`), R15/R16 bounded agent (`ai/agent.py`, `ai/tools.py`, `ai/breaker.py`), R14 eval (`docs/EVAL.md`, rules adapter, in-sample, self-labelled), human controls + post-incident review + correction reuse.
  - Rename-proofing: `tests/test_no_fixture_literals.py`, ports + `tests/test_architecture.py`; model disagreement → NEEDS_REVIEW with one question.
  - Proof Board: `cd backend; uv run python -m app.proof` → `docs/EVIDENCE.md`, `docs/evidence/proof.json`, `GET /api/proof`, page `/proof` (browser-checked 1440 and 375 px).
  - Chaos/concurrency (`tests/test_concurrency.py`): two identical executes at once → 1 effect, 1 replay; worker crash mid-job rolls back, next worker applies once; a crashing model adapter used to return 500 and lose the run — fixed (`reasoning.call_model_safely`), the incident goes to a human with the error shown.
  - `uv run pytest -q` → 169 passed (22:00).

## Not yet verified / not built
- Not checked yet: `npm run build` on the current frontend; full browser walk A–R after the 22:00 commits; live LLM run (Groq/extra Gemini keys not in `backend/.env` yet); clean clone on a second laptop. Fixture notes: `docs/research/fixtures-advanced-IM.md`, `-NQ.md`, `fixtures-variants.md`, `fixtures-72h-counters.md`, `fixtures-generator.md` (J has zero 503s for any seed: attribute it as a latent limit).
- README, ADRs 0001–0005, C4, ARCHITECTURE, API_CONTRACT, DEMO_SCRIPT: being written by a docs agent (22:00), to be reviewed.

## How to run
- Backend: `cd backend; uv sync; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000` (DB: `backend/data/platform.db`, delete it to reset).
- Frontend: `cd frontend; npm install; npm run dev` → http://localhost:3000.

## Next steps (order)
1. Commit and push tonight's work after 22:00; CI green.
2. Review the docs agent's output; frontend `npm run build`; browser walk A–R at 1440 and 390 px; readability pass (no new features after 02:00).
3. Phases 4–5: proof board, EVIDENCE.md, eval, ADRs, C4, README; tag `freeze` 08:55; Team Submission Form before 10:00 Sat (Rafi).

## Open questions / blockers (Rafi)
- Teammates' GitHub usernames (invites). Revoke the Gemini key pasted in chat after the event.
- Ask organizers: may the reasoning adapter be switched in the UI during judging (it is a runtime setting, not a code change)?

## Dead ends (don't retry)
- gemini-2.5-flash and gemini-2.5-flash-lite: 404 "no longer available to new users" (checked 4 Dec 16:05). Each Gemini model has its own free-tier daily quota (429 when used up; resets 14:00 Dhaka). Fallback order now 3.5-flash → 3.5-flash-lite → 3-flash-preview → 3.1-flash-lite → flash-lite-latest; A–H all answered at 16:10 (4–12 s). Avoid bulk test runs with reasoning=llm.
- Rerunning the 12:50 workflows: both finished later (results in `docs/research/`).

## Log
- 2026-12-05 00:05: no feature freeze, code freeze 09:00 (Rafi). Model chain: per-model timeout 15 → 12 s; a model that returns 429 rests 10 min, one that times out rests 2 min (`breaker.rest_model`), so a hung or out-of-quota model no longer eats the 25 s budget (A then answered live in 5 s, O in 29 s; 4 Dec 23:58). "AI unavailable" banner shortened to one line with raw errors under Details (browser-checked on INC-012). Still needed: `GROQ_API_KEY` in `backend/.env` (Rafi) — Gemini free tier returned 503s/timeouts on several models tonight.
- 2026-12-04 22:25–23:05: cross-check of every scenario and variant (A–H both readings, I–Q, 10 variants, fault adapter): 90 incidents driven through the API to their end state and opened in the console. Fixed: console crash on a missing failure mode or plan field (plus a per-card error boundary); 500 when confirming K (non-Git cause in the revert plan); L/N/P stuck in review after confirm; approval of a guard-refused action parked H in AWAITING_APPROVAL; Close button shown where the API refuses. Hero flow A clicked end to end. CI green on dfdcfca, 171 tests.
- 2026-12-04 21:00–22:00: R17 platform, outbox worker, Git saga, R7/R13, bounded agent, human controls, rename-proofing, Proof Board, chaos tests; 169 tests.
- 2026-12-04 17:00–21:05: final plan approved and Phase 1 built (agentic checks, R8 evaluator, R10 ranking, I–Q in the console); tag `cp2`.
- 2026-12-04 ~14:20: live LLM wired and verified on A; ai_intent guard; 15 tests.
- 2026-12-04 12:25–14:15: statement read in full; fixtures obtained; repo created; plan cross-checked (`docs/research/plan-crosscheck.md`); backend core + console built and pushed.
- 2026-12-03: kit built and tested.
