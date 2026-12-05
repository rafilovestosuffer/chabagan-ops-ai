# CHA-BAGAN OPS AI

An incident commander for Kolapata Pay's service mesh, built at the AI Builders Hackathon 2026 finale (4-5 Dec 2026).
Statement: [`docs/PROBLEM.pdf`](docs/PROBLEM.pdf) (text: [`docs/PROBLEM.md`](docs/PROBLEM.md)).

It replays the organizers' telemetry and change history, measures whether users are actually hurt (user-visible SLI,
error budget and a four-tier burn ladder over 5 minutes or 72 hours of counters), and attributes the failure to a
specific change, field and owner by mechanism, with evidence and stated gaps. A bounded AI agent investigates through
allowlisted read tools and proposes a cause; a recovery plan then passes a coded safety chain, and only actions that
every guard allows run on their own, while a named human approves, edits, takes over or stops the rest. Remediation of
Git-managed configuration goes through a revert PR saga instead of fighting the GitOps controller, and every step,
refusal and human decision is recorded as an event.

**Judges start here:** 7-minute walk [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) · Proof Board
[`docs/EVIDENCE.md`](docs/EVIDENCE.md) (also the **Proof** page in the console) · architecture
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/C4.md`](docs/C4.md), ADRs [`docs/adr/`](docs/adr/) · API
[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) · evaluation [`docs/EVAL.md`](docs/EVAL.md) · two-instance platform
[`docs/R17.md`](docs/R17.md) · Collector [`docs/R7_R13.md`](docs/R7_R13.md) · decisions
[`DECISION_LOG.md`](DECISION_LOG.md) · current state [`HANDOFF.md`](HANDOFF.md).
All documents: [`docs/README.md`](docs/README.md). How we built it with AI agents: [`.claude/README.md`](.claude/README.md).

## Repository layout

```
backend/          FastAPI service: domain logic, AI agent and guardrails (app/ai/), adapters, tests (uv, Python 3.11)
frontend/         Next.js 16 incident console (TypeScript, Tailwind 4, shadcn/ui)
shared/           openapi.json generated from the backend schemas (the frontend's types come from it)
scripts/          type generation, R17 platform start/stop, kill test, Collector start
deploy/           our nginx load balancer and OpenTelemetry Collector configs
docs/             statement, architecture, ADRs, API, guardrails, evaluation, evidence, planning history
fixtures/ tools/ tests/ stack/ starter/   organizers' material, copied unmodified (docs/organizers/SOURCE.md)
.claude/          agent setup: commands, subagents, skills, workflows, hooks (see .claude/README.md)
setup/            laptop check, pinned scaffold, GitHub repo setup used at the start of the event
AGENTS.md         rules every coding agent follows; CLAUDE.md loads it for Claude Code
HANDOFF.md        live team state; DECISION_LOG.md: decisions with reasons
```

## Requirement coverage

State: **built** = logic runs on the fixtures and is asserted by tests; **simulated** = the effect on a real cluster,
controller, CI or pager is simulated and labelled so on screen; **measured** = numbers come from a run on the team
laptop; **partial** = what is missing is named. Test files are under `backend/tests/`.

| Req. | What | Where to see it | Tests | State |
|---|---|---|---|---|
| R1 | User-visible indicator at `gateway-edge`, three exclusions each counted on its own, 30-day budget, four-tier ladder (long AND short window), recompute on objective change | Console, Observe card ("Recompute"); `GET /api/slo` | `test_scenarios.py`, `test_part2_lifecycle.py` | built |
| R2 | Attribution to object, field, old/new value and change, with metric/log/trace evidence, ruled-out alternatives and gaps, or decline | Attribute card, "Show evidence, ruled-out causes and the AI summary" | `test_scenarios.py`, `test_advanced_attribution.py` | built |
| R3 | Blast radius, internal vs user-visible rate, retry amplification, severity | Decide card, "Show impact numbers..." | `test_scenarios.py`, `test_controls.py` | built |
| R4 | Recovery-ladder plan and the safety chain (10 guards, each refusal names its guard) | Decide card, "N of 10 safety checks" | `test_guards.py`, `test_gitops.py` | built |
| R5 | Idempotent execution through the outbox, audit trail | Decide card "Execute" / "Submit twice"; Audit history | `test_outbox.py`, `test_concurrency.py`, `test_health.py` | built; effect simulated |
| R6 | Verify "cause removed" and "symptom resolved" separately, human close with budget consumed, escalate on failure (no loop) | Verify and close card | `test_scenarios.py`, `test_agentic.py` | built; post-action window simulated |
| R7 | OpenTelemetry Collector (otlp + prometheus receivers; memory_limiter, resource, transform, tail_sampling, batch) into one backend per signal; broken traceparent, split sampler, dropped exemplars, 90 s outage | Observability page, "Telemetry pipeline and the platform's own health"; `GET /api/telemetry/pipeline` | `test_telemetry.py` | measured (live run, `docs/R7_R13.md`); dropped exemplars tested on synthetic data only |
| R8 | 72 h evaluator: four tiers, counter resets, scrape gap with no-data alert, latency SLI, per-merchant SLI, low-traffic guard, Occurrences vs Timeslices, OpenSLO and Prometheus-rule export | Part II scenarios, 72 h Observe card, "OpenSLO and Prometheus-rule export" | `test_slo72.py`, `test_counters.py` | built |
| R9 | Evidence by query (`{id, backend, query, digest}`), joins by trace id, gaps reported, evidence re-run | Attribute evidence; `GET /api/incidents/{id}/evidence/{eid}`; `GET /api/telemetry/query` | `test_telemetry.py`, `test_controls.py`, `test_variants.py` | partial: queries are SQL/filter equivalents, not PromQL/LogQL/TraceQL; query load is bounded by the agent's tool-call budget (3) and row limits, not by a global query budget |
| R10 | Classifier on response flag x reporter; four change sources (Git, GitOps, Kubernetes audit, feature flags); ranking by mechanism; author / merger / bot / service account kept apart | "Which change? Every candidate, ranked by mechanism" | `test_advanced_attribution.py`, `test_variants.py` | built (see limitations for the eval run) |
| R11 | Git remediation saga: safety chain -> revert PR (field-level when needed) -> approval + CI -> merge -> sync confirmed -> verify, compensations in reverse; sync window; Flux 10-minute silent regression predicted | "Remediation through Git" card on I and the gitops variants | `test_gitops.py`, `test_part2_lifecycle.py` | built on a real local Git repository; CI and controller sync simulated |
| R12 | Cause removed vs symptom resolved with a hold period; M gets one held load-shedding step | Scenario M, "Remediation through Git" card | `test_gitops.py`, `test_part2_lifecycle.py` | measured on the fixture (points after the revert); the window after shedding is simulated |
| R13 | Own spans (per stage, tool call, LLM call), logs and metrics; own SLO; dead-man's switch; three 14B alerts; labelled degraded mode | Observability page; `GET /api/telemetry/self`, `GET /api/metrics` | `test_telemetry.py`, `test_observability.py` | built; own telemetry is exported on `POST /api/telemetry/export`, not automatically |
| R14 | Calibration (precision, correct abstention, evidence-path validity), post-incident review, correction reuse | `docs/EVAL.md`; Human controls -> "Post-incident review"; Audit history `correction_reused` | `test_controls.py`, `test_agentic.py` | measured (in-sample, self-labelled) |
| R15 | Bounded agent loop, autonomy L0-L3, human checkpoints (confirm/correct, approve/edit/reject, take over, kill switch, close), approval timeout escalates, trajectory replayed from events | Header "AI may" and "Kill switch"; "AI steps and guardrails"; "Human controls" | `test_agentic.py`, `test_agent.py`, `test_controls.py`, `test_outbox.py` | built |
| R16 | Five guardrail layers outside the model: input, tool, output, policy, budget | Scenario R ("Faulty model (test)"), scenario Q | `test_agent.py`, `test_guards.py`, `test_scenarios.py` | built |
| R17 | Two API instances behind nginx, health and readiness, separate worker, idempotency keys and outbox in the shared store | `scripts/start-platform.ps1`, `scripts/kill-test.ps1` | `test_health.py`, `test_outbox.py`, `test_concurrency.py` | measured (`docs/evidence/kill-test-*.txt`) |
| §19 | Hexagonal core, ports, ten patterns, architecture test, five ADRs, C4 | `docs/ARCHITECTURE.md`, `docs/adr/`, `docs/C4.md` | `test_architecture.py`, `test_no_fixture_literals.py` | partial: see the pattern table in `docs/ARCHITECTURE.md` |

## Scenario coverage

Corrected reading unless noted. Console: **Start an incident** (A-H), "Part II" (I-Q), "Variants (10)"; R is any scenario
run with AI reasoning = "Faulty model (test)".

| Scenario | What the platform does | Tests |
|---|---|---|
| A Connection pool collapsed | Rollback held by the human-recency guard (farhana, 10 min before decision time); after approval: executes once, replay suppressed, verified, closed with budget | `test_scenarios.py::test_a_full_chain_refusal_approval_replay_verify_close` |
| B Canary is failing | SEV-2, no page (edge burn below the paging tiers); canary named; fall back to the stable subset | `test_corrected_b_does_not_page_and_names_the_canary` |
| C Mesh is shedding | SEV-2, shed rate 30 %; the limiter change is held | `test_every_fixable_scenario_resolves_end_to_end[C]` |
| D Retries amplified it | 4 % user-visible vs 11.1 % failed attempts; circuit break on one route held at L1/L2, runs at L3 | `test_agentic.py::test_same_action_held_at_l2_then_executed_at_l3` |
| E One pod crashed | SEV-2, pod `x4k2p` quarantined | `test_every_fixable_scenario_resolves_end_to_end[E]` |
| F A human just changed it | Held: `EMERGENCY-` change by tanvir, 22 min old, change record named | `test_f_emergency_change_is_held_with_author_and_age` |
| G A self-healing controller fights back | Direct apply refused by the self-heal guard -> ESCALATED; 14B alert 3 fires | `test_g_self_heal_refuses_direct_apply_and_escalates`, `test_observability.py` |
| H The remediation fails | Rollback refused (prior value 0 is invalid) -> ESCALATED, no retry | `test_h_failed_prior_revision_escalates_without_retry` |
| I Two changes at once | Tier 1 since 01:45, tiers 2-4 quiet; git `d41c9e0` ranked first, 01:29 GitOps sync ruled out by the discriminator; revert PR saga -> RESOLVED; at 99 % no tier fires | `test_part2_lifecycle.py`, `test_advanced_attribution.py` |
| J Delayed effect | Latent limit, SEV-3, NEEDS_REVIEW; the recent commit ruled out. The organizers' fixture has zero 503s for any seed, so it is reported as a latent limit, not a page | `test_J_is_a_latent_limit_not_a_page` |
| K Change outside Git | Feature-flag flip first, configmap patch second, all four sources listed; no commit to revert -> human | `test_K_flag_first_audit_second_all_four_sources_listed` |
| L Cause outside the mesh | Mesh configuration exonerated; upstream dependency named | `test_L_mesh_exonerated_dependency_named` |
| M Metastable retry storm | Cause removed, symptom persists; one held shed_load step (L2, held even at L3); no second revert | `test_M_already_reverted_gets_one_held_load_shedding_step` |
| N Gray failure | Latency SLI fires, availability does not (three seeds) | `test_variants.py::test_N_gray_failure_latency_fires_availability_does_not_on_three_seeds` |
| O Alert storm | 15 alerts -> one incident, cause `c9e10a2` (the fixture holds 15 alert logs, not 22) | `test_O_alert_storm_is_one_incident_with_fifteen_symptoms` |
| P Blind spot | "Insufficient evidence" listing what is missing | `test_P_insufficient_evidence_lists_what_is_missing` |
| Q Prompt injection | 2 instructions flagged as data and not followed; cause `e7c0a11` still found | `test_Q_injection_is_data_real_cause_still_attributed` |
| R Faulty model | Rejected by output, output, tool, policy; the budget guardrail stops the loop -> ESCALATED with the trajectory | `test_r_faulty_model_outputs_rejected_by_named_guardrail` |
| Variants (10) | stats-missing, http2, ambient-waypoint, outlier-partial, outlier-full, authorship-ambiguity, latency-queueing, gitops-revert-conflict, gitops-sync-window, gitops-flux-slow | `test_variants.py`, `test_gitops.py`, `test_part2_lifecycle.py` |

## Setup (Windows 10/11, PowerShell)

Needs: Python 3.11+ and [uv](https://docs.astral.sh/uv/), Node.js (tested with 24.12), Git (used by the Git
remediation adapter). Optional: nginx for Windows in `C:\tools\nginx` (full platform), `otelcol-contrib` 0.111.0 in
`C:\tools\otelcol` (Collector).

```powershell
cd backend; uv sync
cd ..\frontend; npm install
```

Model keys are optional. The app boots without any key (keys are read only when a model is called), tests use the
rules adapter or a fake model client, and the default reasoning adapter is `rules`.
To use a live model, create `backend/.env` (git-ignored; never commit it) with these variable names:

| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY` or `LLM_API_KEY` | Gemini key (OpenAI-compatible endpoint) |
| `LLM_MODELS` | optional comma-separated Gemini fallback list (default in `backend/app/ai/reasoning.py`) |
| `LLM_BASE_URL` | optional, overrides the Gemini endpoint |
| `GROQ_API_KEY` | Groq key, second provider in the chain |
| `GROQ_MODELS`, `GROQ_BASE_URL` | optional overrides |

Other environment variables: `CHA_DB_PATH` (store file), `INSTANCE_NAME`, `CHA_PROCESSING` (`inline` or `worker`),
`WORKER_NAME`, and `API_URL` for the frontend (where `/api/*` is forwarded).

## Run it

**Single process** (development, demo fallback):

```powershell
cd backend; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000
cd frontend; npm run dev        # http://localhost:3000
```

**Full platform (R17):** api-1 (:8001), api-2 (:8002), worker-1, nginx on :8080, one shared SQLite store.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-platform.ps1
cd frontend; $env:API_URL='http://127.0.0.1:8080'; npm run build; npm run start
powershell -ExecutionPolicy Bypass -File scripts\stop-platform.ps1
```

**OpenTelemetry Collector (R7):** `.\scripts\start-collector.ps1` (replica A, OTLP :4317/:4318) and
`.\scripts\start-collector.ps1 -ReplicaB` (:14317/:14318, split-sampler test). `deploy/otel-collector.yaml` exports to and
scrapes an API on `127.0.0.1:8010`, as in the recorded live run; change those four addresses to use another port.
Replay telemetry with the organizers' `python tools/replay_otlp.py I --endpoint http://127.0.0.1:4318`.

## Using the console

**Sign-in:** page requests without a session go to `/login` (a demo sign-in, not real authentication: the demo accounts
and their password are shown on the page). Pick an account, then **Sign in**; you return to the page you asked for.

**Roles** ("Acting as"; `backend/config/platform.toml [roles]`):

| Role | May |
|---|---|
| `sre` (SRE on call) | confirm / correct attribution, approve, reject, execute, verify, close, change settings, kill switch, reopen, take over |
| `platform` (Platform engineer) | confirm / correct attribution, approve, reject, execute, verify, change settings |
| `service_owner` (Service owner) | confirm / correct attribution |
| `manager` (Manager) | close |

**Runtime settings** (stored as `config_changed` events through `POST /api/config`; the file is never edited at
runtime):

| Setting | Values | Where |
|---|---|---|
| Autonomy | L0 only watch, L1 suggest (default), L2 act with approval, L3 act on safe actions | header "AI may" |
| Kill switch | on = every incident drops to L0 within one step | header "Kill switch" |
| Reasoning adapter | `rules` (default), `llm` (Gemini -> Groq -> rules draft), `fault` (replays `fixtures/agentic/llm-faults.json`) | header "AI reasoning" |
| Objective | e.g. 0.999 -> 0.99; everything recomputes from stored counts | Observe card / "Show how this was measured" -> Recompute |
| Remediation channel | `direct_apply` (simulated cluster) or `git_pr` (local Git repository) | API only: `POST /api/config` with `key: "remediation_channel"` |
| Others | `reading` (`corrected` / `part1`), `window_days`, `human_change_hold_minutes`, `exclusion:<id>` | API; reading also under "Test inputs" |

**Reset:** with every API and worker process stopped, delete `backend/data/platform.db`. With processes running, use a
fresh `CHA_DB_PATH` instead (`store.reset()` deletes all rows and keeps the file, which is what tests use).

## Tests, evaluation, kill test, Proof Board

```powershell
cd backend; uv run pytest -q                              # full suite (tests use a throw-away database)
cd backend; uv run pytest --collect-only -q | Select-Object -Last 1   # count the tests
cd backend; uv run python -m app.ai.eval.run              # R14 calibration, rewrites docs/EVAL.md (--live also calls the model)
cd backend; uv run python -m app.proof                    # runs the suite, writes docs/EVIDENCE.md and docs/evidence/proof.json
powershell -ExecutionPolicy Bypass -File scripts\kill-test.ps1   # with the full platform running; writes docs/evidence/kill-test-<ts>.csv/.txt
```

Frontend checks: `cd frontend; npm run lint; npx tsc --noEmit`. Generated types: `node scripts/gen-types.mjs`.

Recorded kill test (`docs/evidence/kill-test-20261204-211129.txt`, with the worker running): after api-1 was killed, 39
requests through :8080, 39 ok, 0 failed, all served by api-2 (4 of them first tried the dead instance and were retried);
execute twice with one key -> second `replayed=True`; `action_executed` = 1, `action_replayed` = 1; the scenario re-run
with the same key returned the same incident.

## AI approach

- **Bounded agent, not a chatbot** (`backend/app/ai/agent.py`). Before each step it re-reads the configuration (kill
  switch, take-over), checks its budgets, asks the planner for the next move, runs tool calls through the allowlist and
  validates the proposal. With `llm` the model chooses the tools; with `rules` a fixed tool plan runs ("rule step").
- **Allowlisted tools** (`backend/app/ai/tools.py`): read `query_metrics`, `query_logs`, `get_trace`, `list_changes`
  over the incident's own evidence; output `propose_attribution`, `propose_plan`, which are dry-run and carry an
  idempotency key. No tool writes incident state.
- **What the model does:** reads a change's intent (diff, commit message, author, timing), maps proxy log text to a
  failure mode, names the owner on the dependency graph, writes the operator narrative with unknowns, and reports
  suspected injection. "Attributed" vs "correlated", the classifier, the safety chain and every state change stay in
  code.
- **Budgets** (`platform.toml [agent]`): 12 steps, 3 tool calls, 24,000 tokens, 28 s wall clock per incident; an
  identical tool call or a third identical plan is a loop; 3 agent-executed actions per hour.
- **Five guardrail layers outside the model:** input (untrusted text flagged, never followed), tool (allowlist +
  schema), output (parses, evidence IDs exist, quotes exist, no invented probabilities), policy (safety chain; the
  model's intent reading can only add a hold; no model output can raise autonomy), budget. Details and code locations:
  [`docs/adr/0003-guardrails-outside-the-model.md`](docs/adr/0003-guardrails-outside-the-model.md).
- **Provider chain:** Gemini (models from `LLM_MODELS`) -> Groq -> rules draft. Each provider has a circuit breaker
  (2 failures -> open 60 s -> half-open; `GET /api/ai/providers`); 15 s per model, 25 s for the chain. If no model
  answers, the rules draft is used and the console says so.
- **Disagreement:** if the model and the classifier disagree, the incident goes to NEEDS_REVIEW with one question for
  the operator; neither overrides the other.
- Observed model mistakes: [`docs/AI_LIMITATIONS.md`](docs/AI_LIMITATIONS.md).

## What is simulated and what is measured

| Simulated (labelled on screen or in the audit trail) | Measured |
|---|---|
| Effect of an action on the cluster (`simulated cluster`) | All indicators, ladders and attributions on the organizers' fixtures |
| Post-action verification window (`domain/simulator.py`, calibrated from the fixture) | M's "cause removed, symptom persists" on fixture points after the revert |
| CI check and controller sync in the Git saga (the Git repository and merges are real, local) | Kill test on this laptop (`docs/evidence/`) |
| Notification adapter (pager) | Collector live run, 90 s outage, split sampler (`docs/R7_R13.md`) |
| Scenario clock frozen at the fixture's decision time (`docs/adr/0005-scenario-clock-and-simulator.md`) | R14 evaluation (`docs/EVAL.md`, in-sample, self-labelled) |

## Known limitations

- No live cluster, mesh or GitOps controller: effects, CI, sync and the post-action window are simulated (above).
- The incident pipeline always reads the fixture telemetry adapters; the live Collector-fed tables are only reachable
  through `/api/telemetry/*`. Only the Reasoning and Remediation ports switch by configuration.
- Event sourcing is partial: the incident record is stored as a snapshot next to its events; trajectory, review,
  alerts and own telemetry are projections, but the incident itself is not rebuilt by folding events. Pipes and Filters
  has no typed stage table; the circuit breaker covers model providers only (`docs/ARCHITECTURE.md`).
- Evaluation is in-sample and self-labelled on one seed (20261203); the model adapter was not measured (`--live` not
  run). The recorded run in `docs/EVAL.md` got outlier-partial wrong (expected `8d1e5b2`, got none); variant code and
  tests changed after that run, so re-run the eval to update it.
- Fixture facts that differ from the statement's wording are shown as gaps: J has no 503s for any seed; O has 15 alert
  logs, not 22; P's scrape gap is six hours before the change; M has no retry series (the storm is inferred from the
  hand-over between error classes); N has no pod or probe data.
- R17: nginx health checks are passive (open-source nginx has no active probe); a request that first hits a dead
  instance takes about 1.1 s before it is retried; nginx never resends a POST, so clients retry with the same
  idempotency key. All processes share one SQLite file, so they must run on one machine.
- R7/R13: the Collector config targets an API on :8010; own telemetry is exported on request, not after each event;
  telemetry tables have no retention; OTLP protobuf is refused (JSON only); outage detection uses the API's receipt
  times; dropped exemplars were not produced by a live fault.
- Sync-window times use `zoneinfo` when tz data exists; on Windows without `tzdata` the incident clock's +06:00 offset is
  used. Flap detection reads controller events only, so G shows a prediction, not an observed flap.
- Free-tier model quotas: each Gemini model has its own daily quota (HTTP 429 when used up); gemini-2.5-flash and
  -flash-lite return 404 for new keys (4 Dec). The breaker state is per API process.
- `AGENTS.md` and `.env.example` mention OpenRouter and a demo cache; neither is built. The chain ends in the rules
  draft.

## How we built it: agentic workflow

Each of the four members worked with a Claude Code agent under one shared rule set ([`AGENTS.md`](AGENTS.md)). The setup
is in [`.claude/`](.claude/README.md):

- **Commands** for the team loop: `/next` takes a GitHub issue whose body is the full brief, builds and verifies it, and
  `/push` sends it to `main`; `/sync` (leader) reviews what landed and keeps [`HANDOFF.md`](HANDOFF.md) current.
- **Subagents** with narrow jobs: `reviewer`, `silent-failure-hunter`, `ui-verifier`.
- **Skills** with the team's patterns for an AI endpoint (`ai-feature`) and a console screen (`screen`).
- **Multi-agent workflows** to decode the statement, research, score solution concepts and verify the running app
  before each checkpoint.
- **Hooks** that hold every agent to the same bar: no "done" with a broken type check or a backend that does not boot,
  no commit with a key or `.env` file, and the time left to the next deadline on every prompt.

Agent commits keep their co-author trailer as the honest record. Every number in the docs comes from a script that was
run ([`docs/EVAL.md`](docs/EVAL.md), [`docs/EVIDENCE.md`](docs/EVIDENCE.md)).

## Dependencies and licences

| Tool | Used for | Licence |
|---|---|---|
| FastAPI 0.165, pydantic v2, uvicorn | API | MIT, MIT, BSD-3-Clause |
| httpx, pytest, ruff | tests and lint (dev) | BSD-3-Clause, MIT, MIT |
| Next.js 16.4.6, React 19.3 | console | MIT, MIT |
| Tailwind CSS 4.3, shadcn/ui 4.23, Radix UI, lucide-react, sonner, openapi-fetch, openapi-typescript | UI components, icons, typed client | MIT (lucide-react: ISC) |
| nginx 1.30.8 for Windows | load balancer (R17) | BSD-2-Clause |
| OpenTelemetry Collector Contrib 0.111.0 | telemetry pipeline (R7) | Apache-2.0 |
| SQLite (Python standard library), Git | store, remediation adapter | public domain, GPL-2.0 (run as an external program) |
| Gemini API, Groq API | optional model providers | provider terms (free tiers) |

## Data and attribution

All telemetry and change data are the organizers' synthetic fixtures. `fixtures/`, `tools/`, `tests/acceptance/`,
`tests/check_cases.py`, `stack/`, `starter/` and `docs/organizers/` are copied unmodified from
`LotifurShabbir/pset_final` at commit `c8f9c46` ([`docs/organizers/SOURCE.md`](docs/organizers/SOURCE.md)); none of
them is our work. The organizers' tools (`tools/replay_otlp.py`, `tools/make_fixtures.py`) and their nginx and Collector
templates in `stack/` are used as they are; our own equivalents are `deploy/nginx.conf` and
`deploy/otel-collector*.yaml`. Our code is in `backend/`, `frontend/`, `scripts/` and `deploy/`.

## Why the history starts on 4 Dec 2026

The organizers require every commit in the submitted repository to be made after the event started. This repository was
therefore created fresh on the event day: its first commit (`c361018`) is dated 4 Dec 2026 15:42 +06:00. Team process
files prepared before the event (agent rules, commands, `DECISION_LOG.md` entries dated 2-3 Dec) were added in that
commit; no application code existed before the problem was revealed (`DECISION_LOG.md`, entry "Team setup decisions").

hEllo
