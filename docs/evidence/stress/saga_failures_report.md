# Saga and execution failure stress test (5 Dec 06:30-07:05)

Harness: `backend/app/ai/eval/stress/saga_failures.py` (temp DB, `git_pr.DATA_DIR` patched to a temp folder, retrieval off, rules adapter).
Run: `cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off PYTHONPATH=. uv run python -m app.ai.eval.stress.saga_failures [worker] [case ...]`.
Results JSON: `docs/evidence/stress/saga_failures.json`. Git-saga cases use scenario I (roll_back via git_pr) and `gitops-sync-window`.

## Cases (before -> after fixes)
| Case | Statement | Before | After |
|---|---|---|---|
| ci_fails_escalates_and_closes_pr | R11 | pass | pass |
| retry_after_compensated_merge_does_not_claim_a_reverted_change | R11, R12 | **FAIL** | pass |
| merge_conflict_escalates_with_step_shown | R11 | pass | pass |
| pr_rejected_escalates (branch deleted before CI) | R11 | pass | pass |
| crash_after_merge_resumes_without_second_pr | R17, R11 | **FAIL** | pass |
| repeat_execute_one_pr_one_merge (same key replay; other key 409) | R5 | pass | not re-run |
| sync_window_pause_and_retry_no_second_merge | R11 | pass | not re-run |
| close_refused_without_verification | R6 | pass | not re-run |
| reopen_saga_action_needs_fresh_approval | R15 | pass | not re-run |
| kill_switch_while_saga_paused_refuses_resume | R16 | pass | not re-run |
| takeover_blocks_agent_lets_human_continue | R15 | pass | not re-run |
| budget_one_count_per_saga_action | R16 | pass | not re-run |
| worker_two_threads_apply_once (CHA_PROCESSING=worker) | R17 | pass | not re-run |
| worker_handler_raises_not_stuck | R17 | **FAIL** | pass |
| api_answers_without_worker | R17 | pass | not re-run |

## Bugs and fixes
1. **Undone merge replayed as synced (unsafe).** Sequence: I approve -> execute; `confirm_sync` raises (controller never reports) -> merge compensated by a revert commit -> ESCALATED. Human approves again, executes with a new key: saga replayed chain/PR/CI/merge as "already done" (keys kept in `saga_done`), confirmed sync of the undone merge, `action_executed`, VERIFYING. Repo main still held the bad value (10, revert wants 1024): platform claimed a fix that never reached the cluster.
   Fix: `backend/app/domain/saga.py` `finish_failed` drops the idempotency keys of compensated steps, so a retry runs every step again. After: main = 1024, a new merge, one execution.
2. **Crash mid-saga opened a second PR in a second repo.** Sequence: execute; the process dies after merge (exception escapes the job transaction); lease expires; next worker re-runs. The repo name (uuid) was chosen inside the job's transaction and rolled back, so the retry seeded a new repo: 2 repos, 2 merged PRs for one action.
   Fix: `backend/app/application/service.py` `_dispatch` names `gitops_repo` in the same transaction as the EXECUTING change and the outbox job (the `setdefault` in `_run_git_saga` then reuses it). After: 1 repo, 1 merge, 1 execution.
3. **A handler that raises killed the worker and left the incident in EXECUTING forever.** `runner.run_due` let the exception escape (worker process exits; restarted worker hits the same job every 30 s), no error in the incident history.
   Fix: `backend/app/application/runner.py` `run_due` catches, `record_failure` writes a `job_failed` event with the error per attempt; after `MAX_ATTEMPTS = 3` the job is parked (done, result `failed`) and an EXECUTING incident goes ESCALATED with the reason (audited transition).

## Tests added
`backend/tests/test_saga_failures.py`: `test_retry_after_compensation_runs_every_step_again` (domain only), `test_failing_job_is_retried_then_parked_and_escalated` (also checks `gitops_repo` is set at dispatch). Result: 2 passed (14.5 s). `import app.main` OK. Regression run `pytest -q tests/test_gitops.py tests/test_concurrency.py tests/test_saga_failures.py`: 26 passed (07:09).

## For other owners
- `backend/tests/test_part2_lifecycle.py` (and any test driving I / gitops-* through the API) writes Git repos into the shipped `backend/data/gitops-repo/` because nothing patches `git_pr.DATA_DIR`. Proposed: in `tests/conftest.py` set `git_pr.DATA_DIR` to a temp folder (or read an env var `CHA_GITOPS_DIR` in `adapters/git_pr.py` line 27).
- `adapters/store.py` `transaction()` catches `Exception` only: a `BaseException` (KeyboardInterrupt) inside a transaction closes the connection without ROLLBACK; harmless in a real crash, but in-process it held the write lock until GC (my harness saw a long stall). Proposed: `except BaseException` for the rollback branch.

## Not covered
Lowering autonomy to L0/L1 while a saga is mid-way (the saga runs inside one job, so there is no "between steps" for an automatic action except the sync-window pause); L2->L3 auto-run of a saga action; second verify after the symptom returns (verify only runs in VERIFYING, and a failed verify escalates; not exercised on a saga); a real Flux/Argo controller timeout loop (sync is simulated, timeout injected by raising).
