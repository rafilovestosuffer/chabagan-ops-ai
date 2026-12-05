# Part I stress, wave 2

Run: `cd backend && PYTHONUTF8=1 uv run python -m app.ai.eval.stress.part1_mutations` (writes `docs/evidence/stress/part1_mutations.json`).

**Counts.** Before wave 2: 101/108 (7 failures, all class c). After: 161/166, with 0 class a and 0 class b; the 5 remaining are class c. The first pass of the new cases found 3 class a failures; all 3 are fixed.

**Checks run.** The eval scored 27/27. The six named test files: 95 passed. The 14 newest tests were written after that run and were run on their own: 14 passed. The circuit-break fix (`safety._add_retry_caps`) came after the full run, so only its own test covers it. The eval run rewrote `docs/EVAL.md`.

**New cases:**
- windows of 2, 10, 30 and 60 min in both readings (ladder, budget, paging)
- services renamed; a failing service off the edge path
- A+C, A+E, B+D
- odd field values
- two commits; a revert that landed before the window
- a change mid-window with the errors starting at 0 s or -10 s
- modes UH, UF, UT, NR, DC, URX and an unknown flag
- mechanism cases from the mesh research note
- recency trap; two plausible causes
- the shipped part1 files A, C, D, F
- 4 mutated cases driven from detection to closure, checking the budget at closure

**Fixes:**
- `attribution._dominant`: one crashed pod no longer hides a larger pool overflow (A+E).
- `attribution.find_early_onset`, called from `find_failures_before`: a failure that is already at full rate in 5-second buckets before the change rules the change out.
- `attribution.find_superseded`: a change that was reverted or overwritten later is not the cause, so no second rollback is proposed.
- `attribution._candidates`: honours `timing_check`. With "note" (part1 reading) the timing contradiction goes into notes and part1 A stays attributed.
- `attribution.MECHANISMS`, `mechanism_reason`, `mechanism_of` and `read_quantity`: a mode-to-mechanism table (UO, UH with outlierDetection, UT, UF, FI/DI, NR, RL, URX, canary) and values with units ("50ms", "1e3", "unlimited"). The finding now carries `mechanism`.
- `attribution.attribute`: two live candidate changes put the incident in review; the canary finding gets a `statement`.
- `attribution.MODE_METRICS` and `describe_overflow_metrics`: `upstream_rq_active_overflow`, `upstream_rq_retry_overflow` and `upstream_cx_pool_overflow` added.
- `impact.retry_numbers`: new `summary` sentence (11.1% / 4% / 3 / 1.08x).
- `slo`:
  - `minimum_requests`: too few requests never fire a tier.
  - `find_data_problem`: 0 minutes or impossible counts go into `data_problem`.
  - `check_objective`: an objective of 1 or more raises a clear ValueError.
- `safety._add_retry_caps`: no circuit-break is proposed when the previous value is unknown.
- 20 new tests in `tests/test_hardening.py`.

**For other owners:**
- `application/service.observe` should pass the tier `minimum_requests` once it lives in config. For now `slo.ladder` computes it from the objective, with no parameter.

**Remaining class c:**
- lower-case or bracketed EMERGENCY messages
- quarantine against the human-change and emergency guards

**Not covered:** FI, DI and retry overflow through the API, and the remaining flags in the missing-data agent's new classify table.
