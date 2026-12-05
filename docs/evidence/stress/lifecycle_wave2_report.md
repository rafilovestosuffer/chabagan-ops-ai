# Lifecycle lane, wave 2 (5 Dec, ~04:50 Dhaka)

Run: `cd backend; PYTHONUTF8=1 uv run python -m app.ai.eval.stress.lifecycle_sequences [case_name ...]` (the full run takes about 15 min on 2 cores; you can pass case names to run only those).

## Counts
- Wave 1 after the coordinator's fixes: 91/94 (the coordinator's figure).
- Wave 2 new cases: 76/76 pass (74 in the first pass plus 2 for M evidence). They cover:
  - approval timeout: escalates, never auto-approves; a late execute gets 409; an approved incident is not escalated
  - POST /run with an Idempotency-Key: replay, different body gets 422, two threads create one incident
  - the state × action × role matrix for B, F, H, K, M, P, Q, gitops-revert-conflict and gitops-sync-window × sre, service_owner and an unknown role: no 500, and every refusal keeps the state
  - the fault adapter run
  - postmortem on RESOLVED, ESCALATED, NEEDS_REVIEW and AWAITING_APPROVAL
  - reopen twice
  - evidence re-run on A and I
  - history of an unknown ID
  - 40 incidents, then /incidents, /observability, /events, /status and /proof
- I have not rerun the whole harness (wave 1 plus wave 2) in one go since the coordinator's fixes.

## Fixes (mine)
- `application/controls.rerun_evidence` and `_find_record` (routed from the missing-data lane): an ID the attribution cites outside the evidence list now resolves. The search covers every record list in the bundle, and a `CHG-<sha>` ID matches `commit_sha` or `change_event`. When the record is gone, the response is 200 with `found: false` and a note that the source data is missing; it is never a 404 for an ID the incident cites. New case `case_evidence_without_metrics` (M with the metric counters removed): passes.
- I did not reproduce the exact missing-data input (counters null or empty at intake), because the intake mutation belongs to the other lane.

## For other owners
- I found no new (a) or (b) failure outside my files.
- slo.ladder minimum-request guard: the Part I agent has not named the parameter yet, so I passed nothing from `service.observe`. Proposal: a new `[slo] min_requests` key in platform.toml, passed as that parameter.

## Not covered
- Worker mode (`CHA_PROCESSING=worker`), including the kill switch between queue and apply and racing `run_due` calls.
- max_actions_per_hour: no L3-eligible fixture action found in time.
- A true L2→L3 auto-run and L0 mid-queue.
- Exclusion and window_days toggles at every state, and severity_changed events.
- The closure budget staying frozen after a config change.
- /api/events paging and filters (the route takes no filters).
- The tests/test_lifecycle_sequences.py file was not added.
