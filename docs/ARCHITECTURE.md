# Architecture: CHA-BAGAN OPS AI

How the code maps to the statement's eight stages (Part II intro), the ten patterns and the required ports (section 19).
Diagrams: `docs/C4.md`. Reasons: `docs/adr/0001`-`0005`. Code style and layer rules: `backend/CODING_STYLE.md`. All
paths are under `backend/app/` unless they start with another folder.

## Layers

| Layer | Folder | Rule (checked by `backend/tests/test_architecture.py`) |
|---|---|---|
| Domain core | `domain/` | Python standard library and `app.domain` only; no I/O |
| Application | `application/` | Orchestrates the stages, moves the lifecycle, writes events and outbox jobs |
| Adapters | `adapters/`, `ai/` | SQLite, fixture files, Git, OTLP, model providers |
| Driving adapter | `main.py`, `routers/` | FastAPI routes; parse, call the application, return |

## The eight pipeline stages

The stages run in `application/service.py` (Part I) and `application/advanced.py` (Part II I-Q and variants) as plain
function calls inside two short transactions per run (`run_scenario`: detect, then reasoning with no lock, then
`_decide_after_reasoning`). A stage ends the chain by moving the lifecycle to NEEDS_REVIEW or ESCALATED with a recorded
reason in the event note.

| Stage | Requirement | Modules |
|---|---|---|
| Collect | R7 | Fixture adapters `adapters/fixtures.py` (Part I compact files), `adapters/advanced.py` (Part II 72 h files, four change sources normalised to one record). Live path: `deploy/otel-collector.yaml` -> `routers/otlp.py` -> `application/telemetry.py::ingest_signal` -> `adapters/telemetry_store.py` (three tables, stored once per span / log hash / series+timestamp) |
| Observe | R1, R8 | `domain/slo.py` (user-visible indicator, three exclusions with leave-one-out counts, budget, four-tier ladder), `service.observe` and `service.metric_path` (second independent count), `domain/counters.py` (reset-safe increase), `domain/slo72.py` (72 h evaluator: four tiers, no-data gap, low-traffic guard, merchant/route/latency SLIs, Occurrences vs Timeslices, OpenSLO and Prometheus-rule export) |
| Correlate | R9 | Evidence records `{id, backend, query, digest}` built in `adapters/advanced.py` and `domain/changes/evidence.py`; join of spans, logs and alerts in `domain/changes/telemetry.py`; agent read tools `ai/tools.py` (`query_metrics`, `query_logs`, `get_trace`, `list_changes`); evidence re-run `application/controls.py::rerun_evidence`; join gaps and orphan CLIENT spans in `domain/pipeline_faults.py`; live queries `adapters/telemetry_store.py::query_spans/query_logs/query_metric` |
| Attribute | R2, R10 | `domain/classify.py` (Envoy response flag x reporter -> failure mode, owner, first response), `domain/attribution.py` (Part I: object, fields, old/new values, change, evidence, ruled out, gaps, or decline), `domain/changes/` (Part II: four sources searched, mechanism, ranking, discriminator, findings `latent_limit`, `out_of_band_change`, `upstream_dependency`, `insufficient_evidence`, `cause_removed_symptom_persists`), bounded agent `ai/agent.py` + `ai/reasoning.py` (intent reading, log-line reading, owner, narrative, one operator question on disagreement) |
| Decide | R3, R4 | `domain/impact.py` (blast radius, internal vs user-visible rate, retry amplification, severity), `domain/safety.py` (recovery-ladder plan, safety chain), `domain/gitops.py` (owner, sync window, out-of-band prediction, flap, revert plan), `domain/recovery.py` (M: one held shed step); orchestration `service._plan`, `service._evaluate` |
| Remediate | R5, R11 | `service.execute` (idempotency key, chain re-run) -> `service._dispatch` (outbox job) -> `application/runner.py` (lease, fencing) -> `service.apply_queued_action` -> simulated cluster `service._execute_effect` or Git saga `service._run_git_saga` (`domain/saga.py` + `adapters/git_pr.py`); worker process `worker.py` |
| Verify | R6, R12 | `service.verify` with `domain/simulator.py` (simulated post window, "cause removed" and "symptom resolved" recorded separately; failed recovery escalates, no loop); `domain/recovery.py::verify_after_revert` (M, measured on fixture points 4305-4319); `service.close` (human only, records budget consumed and objective) |
| Learn | R13, R14 | `domain/review.py` (post-incident review projected from events), `service._reuse_correction` (an earlier intent correction on the same object and fields changes a later decision), `ai/eval/run.py` (calibration -> `docs/EVAL.md`), `adapters/own_telemetry.py` + `application/telemetry.py` (own spans, logs, metrics, own SLO, dead-man's switch), `application/observability.py` (14B alerts) |

The lifecycle (section 9) is `domain/lifecycle.py::TRANSITIONS`: DETECTED -> ATTRIBUTING -> ATTRIBUTED | NEEDS_REVIEW ->
PLANNING -> AWAITING_APPROVAL | EXECUTING | ESCALATED -> VERIFYING -> RESOLVED, plus `human_resumed`
(ESCALATED -> PLANNING), `approval_timed_out`, `verification_failed` and `incident_reopened` (RESOLVED -> ATTRIBUTING).

## The ten patterns of section 19

| Pattern | Required for | Where | State |
|---|---|---|---|
| Pipes and Filters | the eight-stage chain | Stages are sequential functions in `application/service.py` / `application/advanced.py`; each stage's output is a dict stored on the incident (`observe`, `attribution`, `plan`, `chain`, `executions`, `verification`); a stage ends the chain through a recorded transition to NEEDS_REVIEW or ESCALATED | Partial: there is no separate stage table with typed `StageResult`/`Stop` objects (planned as `application/pipeline.py` in `docs/planning/FINAL_PLAN.md` step 7, not built) |
| Strategy + Specification | exclusions, budgeting method, ladder policy, autonomy level | Exclusions are config rules (`platform.toml [[exclusions]]`), each counted on its own and shown with its removed count (`domain/slo.py`); budgeting `occurrences`/`timeslices` chosen by name (`domain/slo72.py`, `[slo72] budgeting`); ladder tiers from `[[ladder]]`; reading `corrected`/`part1` from `[reading]`; autonomy per action from `[autonomy.per_action]` | Built |
| Chain of Responsibility | safety gate | `domain/safety.py::GUARDS` + `run_chain`; order from `[safety] guards`: `prior_value_valid, human_recency, emergency, ai_intent, self_heal, sync_window, idempotency, blast_radius, autonomy, approval`. Each decision names its guard; a new guard is one function plus one config entry | Built (`tests/test_guards.py`, `test_gitops.py`) |
| State | section 9 lifecycle | `domain/lifecycle.py::TRANSITIONS`, `check`; every move goes through `service._transition`, which writes the event | Built. An invalid transition raises `InvalidTransition`, which is not mapped to an `ApiError` (it would surface as HTTP 500); routes check the status first and answer 409 `WRONG_STATUS` |
| Command + Saga | actions and multi-step remediation | Actions carry an idempotency class, a hash (`safety.action_hash`) and an idempotency key at execute; `domain/saga.py::run_saga` (idempotency key, precondition, execute, compensate; compensations in reverse) | Built (`test_saga_compensates_in_reverse`, saga resume tests) |
| Transactional Outbox | action dispatch and notifications | `adapters/store.py::enqueue` inside the state change's transaction; `claim_job`, `still_holds`, `finish_job`; `application/runner.py`; `worker.py` | Built (`tests/test_outbox.py`) |
| Event Sourcing + CQRS | history, audit, agent trajectories | Append-only `events` table; projections: trajectory from `agent_step` events (`service.view`), post-incident review (`domain/review.py`), own spans and logs (`adapters/own_telemetry.py`), 14B alerts and dashboard (`application/observability.py`) | Partial: the incident's current state is also stored as a JSON snapshot (`incidents.data`); `tests/test_event_replay.py` folds the events and checks that status, approvals and executions equal the snapshot (A to RESOLVED, and the end state of A-I, M, P) |
| Anti-Corruption Layer | telemetry and model output | Fixture formats -> one bundle shape (`adapters/fixtures.py`, `adapters/advanced.py`); OTLP/JSON flattened in `adapters/telemetry_store.py`; old/new attribute names normalised by the Collector `transform` processor; raw model text parsed and validated in `ai/agent.py::parse_model_move`, `validate_proposal` and `ai/reasoning.py::validate_plan_output` | Built |
| Circuit Breaker, Bulkhead, Retry Budget | every outbound adapter | Breaker per model provider `ai/breaker.py` (2 failures -> open 60 s -> half-open), visible at `GET /api/ai/providers`; per-model timeout 15 s and chain budget 25 s in `ai/reasoning.py`; the model call runs outside the write transaction so it cannot block writers; Collector export has a 2 s timeout and falls back to a direct write | Partial: the breaker covers model providers only; there is no breaker or retry budget on the Collector export or the Git subprocess calls, and no explicit bulkhead (separate pools) |
| Observer / Domain Events | stage completion, state changes, human decisions | `service._transition` writes the event and, as observers in the same transaction, outbox jobs: `notify` on ESCALATED, `approval_timeout` on AWAITING_APPROVAL. The UI reads the API (polling); the audit store is the events table | Partial: observers are fixed calls inside `_transition`, not a subscriber registry; no stage calls the UI |

## Required ports and their current adapters

The Protocols and the port-to-adapter map are in `backend/app/ports.py`; `tests/test_architecture.py` checks that every
listed adapter module exists and provides the named functions. Several ports are module boundaries (a set of functions
in one module) rather than a class implementing the Protocol; the table says which.

| Port | Kind | Adapter(s) today | Selected by | Notes |
|---|---|---|---|---|
| MetricsQuery | driven | Fixture: `ai/tools.py::query_metrics` over the incident bundle (built by `adapters/fixtures.py` / `adapters/advanced.py`). Live: `adapters/telemetry_store.py::query_metric` (Collector -> SQLite) | not switchable for the incident pipeline; live adapter reached through `GET /api/telemetry/query?signal=metrics` | Module functions, not a class |
| LogQuery | driven | Fixture: `ai/tools.py::query_logs`. Live: `adapters/telemetry_store.py::query_logs` | as above (`signal=logs`) | Module functions |
| TraceQuery | driven | Fixture: `ai/tools.py::get_trace`. Live: `adapters/telemetry_store.py::query_spans` | as above (`signal=traces`) | Module functions |
| ChangeEvent | driven | `adapters/advanced.py::to_bundle` (git, gitops, Kubernetes audit, feature flags from the Part II fixtures); Part I config revisions from `adapters/fixtures.py`; agent tool `ai/tools.py::list_changes` over the same records | fixture only | No live change source (no Git host, cluster audit log or flag service) |
| Remediation | driven | Simulated cluster: `application/service.py::_execute_effect` (channel `direct_apply`). Git pull request: `adapters/git_pr.py::LocalGitRemediation` (channel `git_pr`, "simulated: local repository") driven by `domain/saga.py` | runtime setting `remediation_channel` (`POST /api/config`); Part II Git-sourced causes always use `git_pr` | The simulated cluster is a function in the application layer, not an adapter module |
| Reasoning | driven | `ai/reasoning.py::read` with three adapters: `rules` (fixed tool plan), `llm` (Gemini -> Groq -> rules draft, breaker per provider), `fault` (`run_fault_adapter`, replays `fixtures/agentic/llm-faults.json`) | runtime setting `reasoning_adapter` (console "AI reasoning" selector or `POST /api/config`) | One module with a dispatch on the setting |
| Notification | driven | `application/service.py::send_notification`, run as an outbox job on ESCALATED ("simulated notification adapter") | fixed | Simulated; writes a `notification_sent` event, sends nothing outside |
| AuditStore | driven | `adapters/store.py` (`add_event`, `history`, `transaction`): SQLite, WAL, shared by every instance | `CHA_DB_PATH` | Module functions |
| Clock | driven | Wall clock `adapters/store.py::now_utc`; scenario time is the fixture's decision time stored as `scenario_now` and passed to the domain in `service._env` | fixed | Domain functions receive time as an argument; there is no swappable clock object |
| IncidentCommand | driving | `application/service.py` (`run_scenario`, `decide_attribution`, `approve`, `execute`, `verify`, `close`) and `application/controls.py` (take over, severity, back to review, reopen), called by `main.py` routes and through them by the console | — | |

Statement requirement "switch one port to a second adapter by configuration only and run the same incident": met for
Reasoning (`rules` / `llm` / `fault`) and Remediation (`direct_apply` / `git_pr` for Part I). Not met for the telemetry
ports in the incident pipeline (see above).

## Configuration

Start-up defaults: `backend/config/platform.toml` (never edited at runtime). Runtime changes (`POST /api/config`, keys
in `app/config.py::RUNTIME_KEYS` plus `exclusion:<id>`) are stored as `config_changed` events and override the file:
`objective`, `window_days`, `reading`, `autonomy_level`, `kill_switch`, `remediation_channel`, `reasoning_adapter`,
`human_change_hold_minutes`, and each exclusion. Environment: `CHA_DB_PATH`, `INSTANCE_NAME`, `CHA_PROCESSING`,
`WORKER_NAME`, model keys (see README).
