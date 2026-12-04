# ADR 0004: Events, transactional outbox and idempotency keys on one SQLite store in WAL mode

Status: accepted (4 Dec 2026, commits `b87b0c0`, `a4fdb27`, `f0d2a3e`). Statement R5, R17, section 19 (Transactional
Outbox, Event Sourcing + CQRS, Command), 14A/14B.

## Context

R17 requires at least two API instances behind a local load balancer, a separate worker, and idempotency keys and the
outbox in a shared store, "so any instance can serve any request", and a killed instance must not lose or double an
action. The demo laptop is Windows 10 with about 3.4 GB of free RAM and no Docker (`docs/planning/FINAL_PLAN.md`, finding 9).

## Decision

One SQLite file (`backend/data/platform.db`, or `CHA_DB_PATH`) is the shared store for api-1, api-2 and worker-1.
`adapters/store.py` opens every connection with `journal_mode=WAL`, `busy_timeout=10000` and `synchronous=NORMAL`, and
writes only inside `store.transaction()`, which starts with `BEGIN IMMEDIATE` (one writer at a time across processes;
readers never block).

Tables (`store.SCHEMA`): `incidents` (current record as JSON plus status and version), `events` (append-only history),
`idempotency_keys`, `settings` (runtime configuration), `outbox`, `workers` (heartbeats). The tables of the live
telemetry adapter (`adapters/telemetry_store.py`: `otel_spans`, `otel_logs`, `otel_metric_points`, `otel_ingest`) live
in the same file.

1. **Events.** Every state change writes its history event in the same transaction (`service._transition` ->
   `store.add_event`). Refusals are recorded too: an `ApiError` raised inside a transaction commits the refusal event
   without saving the state change (`commit_on_raise`). Nothing in `events` is updated or deleted, except by the demo
   reset.
2. **Transactional outbox.** An action is not executed by the request that approves it. `service._dispatch` inserts an
   `apply_action` job with the EXECUTING transition in one transaction (`store.enqueue`). Escalation writes a `notify`
   job and AWAITING_APPROVAL writes a delayed `approval_timeout` job the same way (`service._transition`). The job
   exists if and only if the state change committed.
3. **Lease and fencing.** `store.claim_job` takes the oldest due job, or a job whose lease expired, under
   `BEGIN IMMEDIATE` and stamps `lease_owner` and `lease_until` (30 s, `runner.LEASE_SECONDS`). `runner.run_job` opens
   one transaction, checks `store.still_holds` (the job is still claimed by this worker), runs the handler and marks the
   job done. A worker that died mid-job loses its lease; the next claim runs the job again, and the fencing check plus
   the handler's own state check (`apply_queued_action` acts only in EXECUTING) keep the effect at one.
4. **Idempotency keys.** `POST /api/incidents/{id}/actions` requires `idempotency_key`; the key, a request hash and the
   outcome are stored with the effect. A second submit with the same key returns the original outcome with
   `replayed: true` and writes `action_replayed`; the same key on a different action is 422 `KEY_REUSED`.
   `POST /api/scenarios/{id}/run` accepts an `Idempotency-Key` header: the key is reserved before the run starts, so a
   retried submit through the balancer returns the first incident (`Idempotent-Replayed: true`) and a concurrent twin
   gets 409 `RUN_IN_PROGRESS`.
5. **Processing modes.** `[runtime] processing = "inline"` (default, tests, single process): the request runs the jobs
   it created before answering. `CHA_PROCESSING=worker` (set by `scripts/start-platform.ps1`): `python -m app.worker`
   runs them and writes a heartbeat every 5 s; 14B alert 2 fires when the heartbeat is older than 30 s or the oldest due
   job is older than 60 s (`platform.toml [observability]`).
6. **Projections.** The agent trajectory (`agent_step` events), the post-incident review (`domain/review.py`), the
   platform's own spans and logs (`adapters/own_telemetry.py`) and the three 14B alerts
   (`application/observability.py`) are computed from the event stream on read.
7. **Readiness.** `GET /api/readyz` reads the audit trail and takes the write lock with a rolled-back probe write; it
   answers 503 naming `state_store` when the store is missing or locked (`routers/health.py`, `store.probe_store`).
8. **Reset.** `store.reset()` deletes every row and keeps the file, so other processes that hold a connection keep
   working. Deleting `backend/data/platform.db` also resets, but only with every process stopped.

Evidence: `backend/tests/test_outbox.py` (`test_claim_is_exclusive_between_workers`, worker mode applies once,
`test_lease_expiry_reruns_the_job_without_a_second_effect`, approval timeout escalates and never approves, kill switch
after queueing stops an automatic action); `backend/tests/test_concurrency.py` (two identical submissions at the same
moment give one effect and two records; a worker that crashes mid-job is rolled back and the next worker applies the
job once; a model adapter that dies mid-run leaves the incident with a human); `backend/tests/test_health.py` (readiness, run idempotency key);
`backend/tests/test_scenarios.py::test_every_fixable_scenario_resolves_end_to_end` (execute twice -> replayed);
measured kill test `docs/evidence/kill-test-20261204-211129.txt` (api-1 killed mid-incident: 39 of 39 requests through
8080 answered by api-2, 4 retried from dead api-1, second execute `replayed=True`, `action_executed` = 1,
`action_replayed` = 1, scenario re-run with the same key returned the same incident).

## Why SQLite

- It ships with Python (no extra driver, no server process), which keeps the laptop's RAM for the API, worker, nginx,
  Collector and browser.
- WAL mode gives many readers with one writer across processes on one machine, which is the shape of this deployment
  (two API instances, one worker, all local).
- `BEGIN IMMEDIATE` makes "claim a job" and "write state + outbox" atomic without extra locking code.

## Consequences

- All processes must run on one machine (a shared file, not a network database). This meets "free, local" but is not a
  multi-host deployment.
- Writers are serialised; the model call was moved out of the write transaction for this reason (`b1f0910`).
- The incident's current state is stored as a JSON snapshot next to its events. The trajectory, review, alerts and own
  telemetry are rebuilt from events, but the incident record itself is not rebuilt by folding the event stream, and
  there is no replay test that compares a fold with the stored state.
- nginx resends GETs to the other instance but never resends a POST that reached an instance; a client retry with the
  same idempotency key is the protection against a double effect (`docs/R17.md`).

## Alternatives rejected

- PostgreSQL or Redis in Docker: no Docker on the demo laptop and not enough free RAM.
- An in-memory queue in the API process: lost on a kill, and not shared between two instances.
- A message broker (RabbitMQ, Kafka): one more server to run and explain, for a queue of a few jobs per incident.
