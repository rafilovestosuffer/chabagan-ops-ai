# Missing-data lane, wave 2 (2026-12-05, about 04:45 Dhaka)

**Counts**
- **Extra checks:** 40/40 pass (`missing_data --skip-scenarios`, 80 s). This group is new in wave 2, so there is no before figure. It covers:
  - malformed OTLP (19 cases) and transport faults: wrong content type, protobuf, 5 MB, gzip header on a plain body; `/telemetry/pipeline` and `/telemetry/query` answered every time;
  - whole-file faults on B and J: empty, truncated, array, BOM, CRLF, 30 MB, and an index entry for a missing file. The list and the other scenarios kept working;
  - silent-number checks (row columns and metric label below).
- **Before (wave 1):** I alone had 24 crashes.
- **Scenario groups (B, D, G and J, M, P, stats-missing):** both runs hit the 420 s timeout, so there are no totals. 0 crashes were printed. Groups B–H and J–Q are still too slow at full size, even with cases sampled.

**My fixes in wave 2**
- `intake.py`:
  - Request rows with no `is_canary` / `mesh_rejected` value now get a gap line: the canary-route or mesh-rejected exclusion cannot apply to them.
  - A missing `attempt_number` now gets a gap: retries may count as user requests, so the indicator may be too high.
  - Two metric series with the same name and labels now get a gap: a label is missing and the metric path cannot tell which series is the whole edge.
- `adapters/advanced.py` `load` → `repair_shape`: a Part II document with a null window or null counters is handed to every reader in repaired form. It now ends in NEEDS_REVIEW with gap lines instead of 422 UNREADABLE_INPUT (checked on I).
- `classify.py`:
  - 19 Envoy flags from the research file added (FI, DI, UAEX, DF, NC, OM, DO, UDO, LR, UPE, DPE, SI, DT, UMSDR, RLSE, IH, NFCF, LH, DR).
  - Compound flags such as "UF,URX" are split and the first known flag is used (`pick_flag`).
  - New log-text rules for fault filter abort, ext_authz denied, DNS resolution failure, no cluster match and overload manager.
- Harness: faults on every scenario of an `--only` group are sampled, the DB is reset per case, and runs that end in review are not driven further. New flag `--skip-scenarios`.
- Tests: `test_intake.py` (12) and `test_no_fixture_literals.py` pass; `test_architecture.py`, `test_renamed_fixtures.py` and `test_telemetry.py` pass (31 together with `test_intake`). Ruff is clean. Eval **27/27**.

**For other owners**
- **Recovery planner (`recovery.py` / the planner):** D with the blamed change's `previous_value` null, dropped, `""` or a list still plans a rollback that writes that value. Refuse it and send the incident to review.
- **Part II, `ranking.py` (where a change gets its id):** J and M with the blamed change's `sha` dropped still blame a made-up `git-xxxx` id. Only a null sha goes to review.
- **Part II, M with counters dropped, null or empty:** the cited `CHG-*` ids do not resolve through `GET /api/incidents/{id}/evidence/{eid}`. Look at `controls.rerun_evidence` and how the bundle stores change records when there are no metrics.

**Not covered:** the full groups C, E, F, H, K, L, N, O, Q and two variants; `test_scenarios.py` and `test_part2_lifecycle.py` were not re-run this wave.
