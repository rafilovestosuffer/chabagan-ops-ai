# Missing-data crash fixes (2026-12-05, about 03:55 Dhaka)

**Files changed:** `backend/app/domain/intake.py` (new), `backend/tests/test_intake.py` (new), `app/domain/classify.py`, `app/adapters/advanced.py`, `app/adapters/fixtures.py`, `app/adapters/git_pr.py`, `app/domain/changes/common.py`, `app/domain/changes/signals.py`, `app/domain/counters.py`.

**`clean_request_bundle(bundle: dict, rows: list[dict], default_service: str | None) -> list[str]`**
- Repairs the bundle and the rows in place. Returns the gap strings and also stores them in `bundle["intake_gaps"]`.
- **Window:** `start` and `end` become timezone-aware ISO strings. If unreadable, they are taken from the metric window, else set to None, with a gap either way.
- **Context:** always a dict; `services` is a list of dicts that each have an `id`; `edge_path` is a list.
- **Metrics:** records need an id, a name and a finite value of 0 or more; others are dropped with a gap naming the id. `labels` is always a dict.
- **Logs:** `message` is always a string (None becomes `""`); `level` is a lower-case string or None. **Spans:** `attributes` is always a dict.
- **Revisions:**
  - `previous_value` and `current_value` are always present; a list or dict value becomes None, with a gap.
  - Time fields that are present are rewritten as aware ISO strings. Accepted: Z, any offset, no offset (read in the window's zone, with a note), and epoch s/ms/us/ns as a number or digit string. Unreadable times become None with a gap. Absent time keys stay absent, so clean records get no new keys.
  - Records missing `object_kind`, `object_name`, `field` or `commit_sha` move to `bundle["incomplete_revisions"]` with a gap ending "cannot be attributed; manual review".
- **Duplicate ids:** the first copy is kept; each later copy gets a gap.
- **Rows:** outcomes other than success/error are removed and counted in one gap line. Missing flags become False; an unreadable `attempt_number` becomes 1 (one gap line); a missing `route` becomes "unknown"; a missing `service` becomes `default_service`.
- The shipped A bundle passes through unchanged with no gaps (tested).

**Part II gaps** are in `bundle["intake_gaps"]`, returned by `advanced.to_bundle`, via `intake.clean_advanced_doc(doc) -> (repaired_copy, gaps)`.
- Counters: unreadable samples become missed scrapes; short series are padded with None up to the window's points.
- A null window gets a placeholder with a gap.
- Spans without a trace or span id are skipped (a failed join); unreadable span times are dropped.
- Log bodies and attributes are repaired; change-event times are normalised.
- A missing sha or field is noted as a gap; the record is kept, so scenario P's behaviour is unchanged.

**Other fixes:**
- `git_pr.py`: messages go through `git commit -F <tempfile>`, capped at 2,000 characters. Records with no field path are skipped, and `set_field` does nothing for an empty path.
- `classify.py`: `status_of`, `parse_log_message` and `signals` accept None or odd types.

**Tests:**
- The listed suite: 80 passed, 1 failed; the one failure was in `test_intake`, fixed afterwards, and `test_intake` now gives 8 passed.
- `ruff check` is clean on every file I touched.
- `app.ai.eval.run` gives **26/27: J now blames 0be7f11** (expected none). This is not from my changes: with the intake bypassed and the old time and `increase_between` helpers patched back in, J still gives 0be7f11. Several other agents edited `ranking.py`, `findings.py`, `attribution.py` and `agent.py` around 03:29.

**Harness re-run on I after the fixes** (`missing_data --only I`): 72 cases, **0 crashes** (was 24 for I alone), 64 pass, 5 unsafe, 3 debatable.
- **Debatable:** dropped or null counters and a null window are refused with 422 UNREADABLE_INPUT; no incident is kept. Some other layer now refuses these. My placeholder window would have let the run go ahead.
- **Unsafe, still open, outside my files:**
  - When the blamed change's `previous` is null or dropped, the plan still writes a null value. Fix in the recovery/safety guard.
  - When the sha is null or dropped, the incident still names a minted `git-xxxx` cause and goes to AWAITING_APPROVAL. Fix in ranking/findings: a git change with no sha should go to manual review.
  - A change dated 2030 is still blamed. Fix in ranking: exclude changes after the window end.

**Not done / not verified:**
- The Part I crash paths need the coordinator's `service.py` hook, so they are not checked end to end.
- Unknown prior value (null, empty or a list): I have not checked whether a rollback can still be executed. For Part I those values become None here; the guard itself lives in `safety.py` and the planner, which I was not allowed to edit.
