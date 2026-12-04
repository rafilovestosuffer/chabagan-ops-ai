# ADR 0005: Scenario clock and simulator

Status: accepted (4 Dec 2026). Statement section 3 (a local stand-in is allowed), section 17 errata 5 and 11, R6, R12.

## Context

There is no live mesh, cluster or GitOps controller. The organizers ship recorded fixtures instead:

- Part I (`fixtures/`, `fixtures/corrected/`): five minutes of columnar request observations per scenario A-H, plus
  metric series, proxy log lines, trace spans, config revisions and a `context` with the decision time.
- Part II (`fixtures/advanced/`, `fixtures/advanced/variants/`): 72 hours of 1-minute cumulative counters, change events
  from four sources, spans, logs and alerts for I-Q and ten variants.
- `fixtures/agentic/llm-faults.json` for scenario R.

The safety guards depend on time ("a human changed this 10 minutes ago", "the deny window ends at 04:00"), and Verify
needs a window of data after the action, which no fixture contains for Part I.

## Decision

1. **Fixtures are replayed unmodified.** `adapters/fixtures.py` (Part I) and `adapters/advanced.py` (Part II) read the
   organizers' files and turn them into one bundle shape. Any file with the same shape works, including a seed
   regenerated with `tools/make_fixtures.py`. Only a fixture reference and results are stored for Part II; the 72 h
   counters are never copied into the incident record.
2. **Scenario clock.** Each incident has `scenario_now` = the fixture's `context.decision_time` (or the end of its
   window). Every guard and the GitOps assessment read time from `scenario_now` (`service._env`), so "10 minutes since
   the human change" and "deny window ends 04:00" are measured against the fixture, not the laptop clock. Events carry
   both `ts` (wall clock, `store.now_utc`) and `scenario_ts`. Wall-clock time is used only for platform behaviour:
   approval timeouts (10 min), outbox leases, worker heartbeats, the agent's wall-clock budget and own telemetry.
3. **Stated readings for short fixtures.** A 5-minute fixture has no long burn window. `[reading]` in
   `platform.toml` selects `corrected` (prior period clean; erratum 5) or `part1` (observed rate sustained), and the
   active reading is shown on every indicator.
4. **Simulated cluster for Part I effects.** `service._execute_effect` sets the action's fields on a per-incident
   `live_config` and records before and after values, labelled `simulated: true` and "(simulated cluster)".
5. **Simulated post-action window.** `domain/simulator.py::error_ratio` is a pure function of the live configuration
   values: at the bad value it returns the observed ratio, at or above the healthy value it returns the baseline
   (`[simulator] baseline_error_ratio = 0.0007`, from 18 / 25,758 stable requests in the corrected fixture), linear in
   between, 0 means full outage. It takes no scenario name, so restoring a different value gives a different result.
   `post_window` builds a 5-minute window at the same request rate; Verify compares its burn with the objective and
   records "cause removed" and "symptom resolved" separately. Canary fall-back (B) and pod quarantine (E) use the
   fixture's own stable-subset or remaining-replica rates. All of these are labelled "simulated" on the Verify card.
6. **Measured where the fixture allows it.** Scenario M's verification does not use the simulator for the revert: the
   R8 evaluator measures the fixture points after the recorded revert (`domain/recovery.py::verify_after_revert`,
   points 4305-4319, labelled "measured on fixture"): cause removed, symptom persists. Only the window after the
   proposed load-shedding step is simulated at the baseline, because the fixture has no data after it.
7. **Simulated adapters at the edges.** Notification (`service.send_notification`, "simulated notification adapter"),
   CI and controller sync in the Git saga (`adapters/git_pr.py`) are simulated and say so in the audit trail.

## Consequences

- The platform's decisions (indicator, ladder, attribution, ranking, safety chain, saga order) run on real recorded
  data; only the effect of an action on the cluster and the minutes after it are simulated.
- A judge can change the objective, an exclusion, the reading, the commit message or the proxy log text and see the
  analysis recompute from stored data (`Test inputs` in the console, `POST /api/config`).
- The scenario clock is frozen at the decision time: nothing in a replayed incident moves forward on its own, so time-
  based recovery (for example waiting for a sync window to end) is handed to a human instead of being simulated.
- The simulator's linear interpolation is a modelling choice, not a measurement; a restored value between "bad" and
  "healthy" gives an estimated ratio.

## Alternatives rejected

- A kind or k3d cluster with Istio and Argo CD: not possible on the demo laptop (no Docker, about 3.4 GB free RAM), and
  the organizers' fixtures are the scored data anyway.
- Using the laptop clock for guards: "10 minutes ago" would be wrong for every replay after the first hour.
- Hard-coding each scenario's verification outcome: the statement says hard-coded outcomes score nothing; the simulator
  takes only configuration values.
