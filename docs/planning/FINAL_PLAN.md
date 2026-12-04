# CHA-BAGAN OPS AI — final build plan (Fri 4 Dec evening → freeze Sat 5 Dec 08:00)

## Context

CP1 is done (tag `cp1`). Part I (R1–R6, scenarios A–H, R) works end to end on `main` with real logic and 24 passing tests.
Part II is **required** ("Both parts are required. The complete build is R1–R17 and scenarios A–H plus I–R",
`docs/PROBLEM.md:1895`) and none of it is on `main`. This plan comes from re-reading the full 45-page statement, the
organizers' files, our research notes, an audit of the code on `main`, and two independent reviews of the draft
(technical, and an adversarial judge check). It replaces `docs/planning/PLAN.md` (written 12:00, before the fixtures, for
another stack) as the plan we execute.

Scope rule (Rafi): **everything is built on `main` from the code on `main`. The other branch is not read, merged or
reused.** Second rule (Rafi): **the code must be easy to understand** (rules below).

Clock: CP2 visit 22:00 (tag `cp2` 21:30), freeze 08:00. Kept rule: **no new feature starts after 02:00**.

## What the cross-check found (facts that change the plan)

1. **The model is called inside the database write transaction** (`service.py:159-171`, up to 25 s): a kill-switch press, a second API instance or a worker would block and fail. Fixed first.
2. **"Held at L2, executed at L3" cannot be shown today:** `safety.build_plan` only emits roll_back, fall_back, quarantine, escalate (all L2). Scenario D gets a real L3 rung (`retry_with_backoff`: cap retries on one route; idempotent, reversible). Roll-back never becomes L3; every Git remediation stays L1 (statement 2135–2144).
3. **Fixing the `sync_window` guard alone changes nothing:** `guard_self_heal` refuses earlier in the chain, and Flux controllers have no `self_heal` key so they pass as unowned.
4. **Values a judge can call hard-coded:** `service.py:411` (`"200"`), `impact.py:56` (three service names), `safety.py:60` (scenario-E wording), `safety.py:124` (`"infra/mesh"`), `service.py:55` (emergency regex outside config), `main.py:143` and `observability.py:44` (catalogue from scenario "A"), `attribution.py:139` (sources fixed to "not searched").
5. **Missing from Part I:** PATCH severity / send back to review, reopen endpoint, journeys in the blast radius, an explicit manual-review state when the AI step fails, a real attribution correction (`service.py:292` is a no-op), a plan-edit control in the UI, a visible case of "executed action fails verification → stays open and escalates".
6. **AI role is too thin for 15 marks:** the model only reads commit intent. The statement names four places (`PROBLEM.md:832-839`) and says rule-only attribution fails (FAQ). `docs/EVAL.md` says "Not run yet".
7. **Fixture facts that contradict the statement's wording** and must be shown as gaps, not hidden: J has no 503 for any seed (latent limit, no incident); O has 15 alert logs and no "22"; P's scrape gap is six hours before the change; M has no retry series; N has no pod or probe data. Scenario R must run with the configured step budget of 12 (a 3-call cap would stop it before the loop guard).
8. **`main` has 9 commits, all by the leader.** Teamwork is 10 marks and judges question each member about their own part.
9. **Laptop has about 3.4 GB RAM free:** no Docker in the demo path.
10. **Team Submission Form** closes 24 h after the start (10:00 Sat); missing it is disqualification (`docs/organizers/SUBMISSION.md`). It was in no plan.
11. Stale docs: `HANDOFF.md` header and commit hashes, `docs/API_CONTRACT.md`, `EVAL.md`, `DEMO_SCRIPT.md`, `PRD.md`, `TASKS.md`.

## Decisions

- (Rafi, 19:10) R17 on native `nginx.exe` from nginx.org; Groq + extra Gemini keys typed into `backend/.env`, one Gemini key unused until judging; demo on this laptop.
- **Changed after the RAM check, approved with this plan:** for R7 use the native Collector binary instead of the Docker image: `otelcol-contrib_0.111.0_windows_amd64.tar.gz` from the OpenTelemetry Collector GitHub releases (size confirmed on the release page before downloading; about 100 MB expected). No Docker Desktop.
- nginx listens on **8080** (API instances 8001, 8002; frontend started with `API_URL=http://127.0.0.1:8080`). Our config is `deploy/nginx.conf`; the organizers' `stack/lb/nginx.conf` stays unmodified.
- Latency SLI: 300 ms / 98.5%, fast-burn detection rule in config, labelled "calibrated on seed 20261203, in-sample".
- Default processing mode stays `inline` (the request runs its own jobs through the same runner), so the existing tests and console keep working; `worker` mode is a separate process.

## Code rules (every file touched tonight)

- One module = one job, with a 2-line docstring at the top saying what it does and which requirement it serves.
- Functions do one thing, about 40 lines at most, with plain names (`increase_over_window`, not `inc_w`). One statement per line; new lines stay under about 110 characters. No clever one-liners, no nested comprehensions.
- Comments say **why** (the statement rule or the fixture trap), never what the line does.
- Constants that a judge may change live in `backend/config/platform.toml`, never in code.
- Each new domain module is pure Python with no I/O, so its test reads like the statement: input rows → expected numbers.
- Subagent-written code is read and simplified by the builder before it lands; nothing lands that the owner cannot explain in two minutes.
- Phase 3 includes one readability pass (`/simplify`, quality only) over the files changed tonight, with the tests green before and after.

## Build order

Every step: `cd backend && uv run pytest -q` green → `/push`; UI steps also checked in the browser at 1440 and 390 px.
`test_every_fixable_scenario_resolves_end_to_end` stays green at every push; a step that is not green by its time is
reverted. A dated cut log is kept in `HANDOFF.md`.

### Phase 1 — now → 21:15, tag `cp2` 21:30

| # | Min | Step | Files | Proof |
|---|---|---|---|---|
| 0 | 5 | `DECISION_LOG.md` entry for this plan; GitHub issues with briefs for teammates (below) | `DECISION_LOG.md` | — |
| 1 | 10 | **Counter primitives**, then start two subagents in worktrees (new files only): reset-safe adjust, increase over a window, select series by labels | `domain/counters.py`, `tests/test_counters.py` | pod series with the reset gives a positive increase (naive gives −1,689,299) |
| S1 | bg | **72 h SLO evaluator (R8):** gap-aware windows + no-data alert, four tiers, Occurrences vs Timeslices, per-merchant SLI, low-traffic guard, latency SLI, OpenSLO + Prometheus-rule export | `domain/slo72.py`, `tests/test_slo72.py` | scenario I at 99.9%: burns 90.05 / 42.86 / 5.43 / 0.947 at point 4319; tier 1 first at 4300, tiers 2–4 never; nothing at 0.99; no-data exactly 3920–3921; M-1007 tier 1 at 4200; payout suppressed; Timeslices 4,287 of 4,317 |
| S2 | bg | **Advanced adapter + four-source ranking (R10, R9):** loads `fixtures/advanced/*.json` and variants and emits the bundle / attribution shape the console already reads; change events from git, gitops, k8s_audit, feature_flag with commit / merge / sync times and typed principals; classifier on `response_flags × reporter` over counters; ranking by mechanism with the discriminator named, look-back ≥ 3 h, `sources_searched` with counts; new finding kinds `latent_limit`, `latency_degradation`, `out_of_band_change`, `insufficient_evidence`; every evidence item carries `{backend, query, digest}` | `adapters/advanced.py`, `domain/changes.py`, `tests/test_advanced_attribution.py` | assertions for I, J, K, L, O, P, Q taken from `docs/research/fixtures-advanced-IM.md` and `-NQ.md` |
| 2 | 20 | **Model call out of the write transaction:** create-transaction → `reasoning.read` with no lock → decide-transaction that re-reads config (kill switch honoured within one step); `PRAGMA synchronous=NORMAL`; `list_incidents` selects columns instead of parsing every blob; fixture catalogue cached | `application/service.py`, `adapters/store.py`, `main.py` | new `test_writer_not_blocked_during_model_call`; 24 old tests |
| 3 | 35 | **The four agentic checks:** L3 rung on D (held at L2, runs after the operator sets L3); plan-edit control that sends `edited_args`, validates the keys, re-hashes and re-runs the chain (an old approval no longer counts); an edit to a too-low value fails verification and escalates; attribution correction that changes the finding and re-plans; every reasoning step written as an `agent_step` event and the trajectory built from events; kill switch pressed during a model call stops the run before the decide step | `domain/safety.py`, `application/service.py`, `ai/reasoning.py`, `config/platform.toml`, `components/incident/cards.tsx` | one test per `agentic_checks` line in `tests/acceptance/cases-part2.json` |
| 4 | 40 | **I–Q in the one console and lifecycle:** read and simplify S1 and S2, merge; `run_scenario` / `observe` / `view` dispatch on the fixture format; only a fixture reference and results are stored, never the 72 h counters; one new 72 h card (burn over time with gap and reset markers, merchants, latency) and a candidates table (rank, mechanism, discriminator, sources searched, gaps) | `application/service.py`, `main.py`, `frontend/app/page.tsx`, cards | browser: I shows tier 1 since 01:45 and two ranked candidates; objective 0.99 clears the tier; Q two flags + cause still found; K all four sources listed; L mesh exonerated; P "insufficient evidence"; J no incident, latent limit |
| 5 | 15 | Full pytest, CI green, browser walk, CP2 card, tag `cp2` | `docs/checkpoints/CP2.md` | — |

Fallback: if the 72 h card is not done by 21:00, I–Q ship as API + tests + the candidates table, and the tag goes out on time.

**On screen at 22:00.** Pre-run: A resolved with budget, F held, G escalated, Q flagged and attributed, I with two ranked candidates. Live: D held at L2 → L3 → executes → two lights → human closes; objective 99.9 → 99% on I; kill switch during a run; submit twice → `action_replayed`; fault adapter stops R on the budget. Then the commit list by member, the CP2 card and the "real / simulated / not built" list.

### Phase 2 — 22:15 → 02:00 (last feature starts)

| # | Min | Step | Proof |
|---|---|---|---|
| 6 | 30 | **R17 on Windows:** `scripts/start-platform.ps1` / `stop-platform.ps1` (`.venv\Scripts\python.exe -m uvicorn`, two instances, nginx from `C:\tools\nginx` because the repo path has a space), `deploy/nginx.conf` (`max_fails=1 fail_timeout=5s`, `proxy_next_upstream error timeout http_502 http_503`), `/api/readyz` = read-and-write probe of the store, `scripts/kill-test.ps1` writing `docs/evidence/kill-test-<ts>.csv`; idempotency key on scenario run | kill api-1 mid-incident: console keeps polling, same key replays once, exactly one `action_executed` |
| 7 | 70 | **Outbox + runner + worker** in three revertable commits: `outbox` table written with the state event in one transaction; lease claim by `UPDATE … RETURNING` under `BEGIN IMMEDIATE`, fenced completion; idempotency row inserted at request time; `python -m app.worker`; `workers` heartbeat row; alert 2 real; `events.patch` column so folding the events rebuilds the incident; reset by `DELETE`, never by unlinking the file. `application/pipeline.py` = one `STAGES` table (Collect, Observe, Correlate, Attribute, Decide, Remediate, Verify, Learn) with `StageResult | Stop(reason)` wrapping the existing functions, not eight new modules. **Stop rule 23:50:** if not green, keep step 2 and run the agent step in an embedded thread | `test_claim_is_exclusive`, `test_lease_expiry_no_double_effect`, `test_replay_fold_equals_state`; stop the worker → alert 2 fires, API stays up, work resumes |
| 8 | 60 | **Bounded agent (R15/R16, AI marks):** `ai/agent.py` + `ai/tools.py`; the model picks read-only tools from an allowlist with argument schemas (≤ 3 tool calls), then returns `propose_attribution`: finding choice, **log-line → failure-mode reading**, **owner on the dependency graph**, intent, operator narrative with unknowns, suspected injection; code validates evidence IDs and agreement with the classifier, else NEEDS_REVIEW with one operator question; budgets (steps, tool calls, tokens, wall clock, actions per hour, identical-plan loop), kill switch and autonomy read before each step; `min_step_interval_ms`; dry-run on write tools; rules adapter = fixed tool plan labelled "rule step"; fault adapter replays `llm-faults.json` at PLANNING so the budget breach ends in ESCALATED; Groq in the provider chain; breaker per provider (2 failures → open 60 s → rules draft → explicit manual-review state) | R: output, output, tool, policy, budget then ESCALATED with trajectory; `test_kill_switch_stops_running_agent`; a paraphrased injection changes nothing |
| 9 | 40 | **Human controls + Part I leftovers:** take over a running agent, approval timeout → ESCALATED (queued job), correction stored by signature and reused on a later incident ("changed by correction #n", R14), PATCH severity / back to review, reopen (closure kept), journeys from a route map in config, objective change writes `indicator_computed`, closure stores its objective, time of change in the `RECENT_HUMAN_CHANGE` detail, evidence re-run endpoint `GET /api/evidence/{id}` with the query count shown against its budget | one test each |
| 10 | 40 | **GitOps (R11/R12):** `domain/gitops.py` (sync windows, Argo self-heal with backoff, Flux interval as owner, flap and 10-minute regression predicted); self-heal guard allows when a deny window covers the app and the sync-window guard then holds with "window ends 04:00"; emergency shown with its change-record ID; `domain/saga.py`: safety chain → revert (field-level patch when a plain revert would undo another commit) → PR → approval + CI check → merge → sync confirmed → verify, compensations in reverse; local-git adapter `adapters/git_pr.py` only if started by 01:15, labelled "simulated: local repository"; M verified with the evaluator over points 4305–4319 ("measured on fixture"): cause removed, symptom persists, one held load-shedding step, no second revert | tests for the three gitops variants, M, `test_saga_compensates_in_reverse` |
| 11 | 30 | **R10 variants + latency-queueing + N** (subagent lane, tests from `docs/research/fixtures-variants.md`): stats-missing ("not exported", not zero), http2 (`http2MaxRequests`, not the red-herring field), ambient-waypoint (enforcement point; do not scale the caller), outlier partial / full, authorship ambiguity (audit `kubectl edit`); latency before the first 503; N: latency fires, availability does not, on three seeds | one test per variant |
| 12 | 25 | **Rename-proofing, started before 02:00:** the seven literals derived from data or config; runtime fixture-root setting; scenario suite run on `tools/make_fixtures.py --seed <other>`; grep test for fixture IDs and SHAs in `app/` and prompts; `app/ports.py` Protocols + architecture test (AST walk of `app/domain`) | suite green on a second seed |

Parallel lanes (subagents and teammates, disjoint files): **R7** native Collector → `routers/otlp.py` receivers → three SQLite tables, dedupe by `(trace_id, span_id)`, fault detectors (broken traceparent, split sampler, dropped exemplars as a join gap, 90 s outage as labelled degraded mode); **R13** spans per stage / tool / model call projected from events, own SLO, `/api/metrics` scraped by the Collector as the dead-man's signal; **R14** post-incident review from the event stream.

**Cut order if late (first cut first):** live Collector (ship config + detectors on fixture data, "proposed") → local-git adapter → take-over → rolling release (not started) → OTel export → dead-man's switch → Timeslices / OpenSLO in the UI → 14C failover toggle. **Never cut:** steps 6, 7, 8 and the guard fixes in step 10.

### Phase 3 — 02:00 → 05:00: proof, no new features

Contract tests per port (fixture vs live, rules vs fault, simulated vs Git); chaos test (kill worker and model adapter mid-incident, nothing lost or duplicated); two concurrent identical submissions → one effect, two records; `uv run python -m app.ai.eval` writes `docs/EVAL.md` (attribution precision, correct-abstention rate, evidence-path validity; in-sample, self-labelled); **Proof Board and `docs/EVIDENCE.md` generated by script from the pytest run** (label implemented / simulated / measured / proposed, seed, commit, environment) with a `/proof` page and a "Judge checks" drawer (bullet → scenario → link); readability pass; `ui-verifier`, `reviewer`, `silent-failure-hunter` passes and fixes.

### Phase 4 — 05:00 → 06:30: documents

README (setup, configuration, start commands, demo roles, reset/seed, AI approach, dependencies, attribution, known limitations, what is simulated, why the repo history starts at 15:42); five ADRs in `docs/adr/` (hexagonal core and its test; remediation through Git without fighting the controller; guardrails outside the model; events + outbox + idempotency on SQLite; scenario clock and simulator); C4 context and container diagrams; `docs/API_CONTRACT.md` from the real `/openapi.json`; `docs/DEMO_SCRIPT.md`; stale templates filled or deleted; clean clone started from the README on a second laptop.

### Phase 5 — 06:30 → 07:55: freeze

`/hack-verify`, `/demo-check`, two rehearsals, `HANDOFF.md` final, tag `freeze` 07:55, commit hash written down for the judges, **Team Submission Form submitted**.

## Requirement coverage (final cross-check)

| Requirement | State on `main` | Finished by |
|---|---|---|
| R1 indicator, exclusions, ladder, recompute | built | step 9 (recompute event, closure objective) |
| R2 attribution with evidence, decline | built (rules + model intent) | step 8 (model reads logs, owner, narrative) |
| R3 blast radius, retries, severity | built | step 9 (journeys, PATCH severity) |
| R4 ladder plan + safety chain | built, `sync_window` no-op | steps 3, 10 |
| R5 idempotent execution, audit | built | step 7 (queued, not inline), Phase 3 concurrency test |
| R6 verify, close, escalate on failure | built | step 3 (failed-verification path shown), step 9 (reopen) |
| R7 Collector, pipeline faults | not built | lane; else config + detectors, labelled "proposed" |
| R8 72 h evaluator | not built | S1, step 4 |
| R9 evidence by query, gaps | partial | S2, step 9 |
| R10 classifier, four sources, ranking | Part I only | S2, step 11 |
| R11 Git saga, sync window, Flux | not built | step 10 |
| R12 cause removed vs symptom resolved | built (simulated) | step 10 (M, measured) |
| R13 own telemetry, three alerts | alerts 1 and 3 | step 7 (alert 2), lane (spans, own SLO, dead-man) |
| R14 calibration, review, correction reuse | not built | step 9, Phase 3 eval, lane |
| R15 agent loop, autonomy, human checkpoints | partial | steps 3, 8, 9 |
| R16 five guardrail layers | output + input built | step 8 |
| R17 two instances, LB, worker | not built | steps 6, 7 |
| §19 hexagon, ports, ten patterns, tests, ADRs, C4 | domain is stdlib-only | steps 7, 12, Phases 3–4 |
| Scenarios A–H, R | built and tested | — |
| Scenarios I, J, K, L, O, P, Q | not built | S2, step 4 |
| Scenarios M, N and the ten variants | not built | steps 10, 11 |
| 14B dashboard · 14D evidence labels | built · not built | step 7 · Phase 3 |

## Teammates (own accounts, real commits on `main` tonight)

Issues with full briefs are created in step 0 and built with `/next`:
- **Member A:** tests for the Part I gaps (C shed rate, D retry numbers, E pod named, G flap evidence, H history readable while down, budget survives restart); owns and explains SLO, exclusions and the 72 h evaluator.
- **Member B:** architecture test (passes today: `app/domain` imports only stdlib), guard unit tests incl. three distinguishable 409s; owns and explains the safety chain and Git remediation; ADR 2.
- **Member C:** CP2 card, README, judge-walk page, C4, ADRs 1 and 5, second-laptop clean-clone check at 21:00 and 05:30; owns and explains platform and UI.
- Each has a five-line explain sheet for their module by 21:30 (`/explain-my-part`), not at 05:00. No builder work is committed under a teammate's name unless they ran it and can explain it.

## Reused from `main`, not rebuilt

`safety.run_chain`, `action_hash` and the guard registry (a new guard = one function + one config line); `lifecycle.TRANSITIONS`; `store.transaction` with `commit_on_raise` for recorded refusals; `reasoning._llm_call` (OpenAI-compatible, so Groq is a base URL + key) and `validate_plan_output` (layer order for R); `simulator.error_ratio`; `slo.burn_factor` / `ladder` / `budget`; `classify.MODES`, `normalise_service`; organizers' `tools/make_fixtures.py`, `tools/replay_otlp.py`, `stack/otel-collector.yaml`, `stack/lb/nginx.conf` as the template.

## Verification

- `cd backend && uv run pytest -q` after every step; CI on every push; `node scripts/gen-types.mjs --check`; `cd frontend && npm run lint && npx tsc --noEmit && npm run build`.
- Browser: every scenario A–R and each variant once in the console (1440 and 390 px); observability and proof pages.
- Platform: `scripts/start-platform.ps1` → `scripts/kill-test.ps1`; stop and restart the worker; demo runs on `npm run build && npm run start`.
- Model: A, I, Q once each with reasoning = llm, then rules, then fault; provider unreachable → breaker → rules draft → manual review.
- Second seed and renamed identifiers: scenario assertions still pass.
- Clean clone from the README on a second laptop.

## Only Rafi can do

Type the Groq and extra Gemini keys into `backend/.env`; close MATLAB / LM Studio / spare browsers before the demo; submit the Team Submission Form before 10:00 Sat; ask the organizers (a) may the reasoning adapter be switched in the UI during judging, (b) is J meant to show no 503s; give judges access to the private repo when asked; get the members without commits working from their own accounts now.
