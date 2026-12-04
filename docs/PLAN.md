# CHA-BAGAN OPS AI — Winning Build Plan (final draft for team validation)

AI Builders Hackathon 2026 Grand Finale · Metropolitan University, Sylhet · written 4 Dec 2026, 12:00 (Asia/Dhaka)

Built from: the 45-page problem statement (Part I + Part II), the 13-page official rulebook, seven primary-source research runs (section 14), and four independent adversarial reviews of the first draft (coverage, feasibility, judge, technical). The review changed the build order and 16 design rules; section 15 lists what changed and why. Anything not verified is marked **[unverified]**. The `fixtures/` folder was not available, so every number here must be re-derived from the files in the first 30 minutes.

---

## 0. Summary

**What wins.** Fifty teams have the same statement. Its scope (R1–R17, 18 scenarios, 10 patterns, hexagonal core, ADRs, chaos tests) cannot be finished in 22 hours, so every team will be incomplete. Judges score what they can *see* at 16:00, 22:00 and 08:00. The team that wins has **one incident running from detection to human closure early**, makes the three decisions from data, **refuses** when a human or a controller owns the outcome, and labels honestly what is implemented, simulated, or not built.

**Thesis.** *The sardar operates, the owner decides:* rules compute, the model reads intent and evidence, code validates, humans approve.

**Five things most teams will not have**

1. **A closed incident by 19:00.** Scenario A from replay to human closure, then breadth. Most teams will reach midnight with parts and no chain.
2. **Errata-correct behaviour.** §17 lists 11 corrections. We run a named reading (`part1` or `corrected`), show which one is active, and can answer "A is 11.8× on your own numbers — why did it page?"
3. **A safety chain you can watch.** Guards light up in order; the refusal names the guard, the human and the age of the change; the same action is held at L2 and runs at L3; the kill switch stops a running agent.
4. **AI that is visibly load-bearing.** Every field is tagged `[rule]` or `[model]`. One switch runs the same incident with Reasoning = LLM / rules / fault. A judge edits the commit message and the model's intent reading — and the plan — change.
5. **Proof Board generated from the test run.** One row per scenario: requirements exercised, label (implemented / simulated / not tested / proposed), seed, commit, pass/fail, link to the history. Never typed by hand.

**Clock.** Development 4 Dec 10:00 → 5 Dec 08:00. Checkpoints 16:00 and 22:00, final review 08:00. Top 15 at 10:00–10:30, then 3-minute demo + 2-minute Q&A.

**Rubric.** Relevance 5 · Functionality 20 · Implementation quality 15 · UI/UX 15 · AI integration 15 · Teamwork and time management 10 · Innovation 5 · (top 15 only) Final presentation 15.

---

## 1. Rules that shape the plan

| Fact | Source | Consequence |
|---|---|---|
| All AI tools, coding assistants, agents and APIs are permitted without restriction | Rulebook §6.1, FAQ Q5 | Use coding agents in parallel. Every member must explain their own module. |
| Dedicated GitHub repo from the start, meaningful commits | Rulebook §6.3 | Each member commits and pushes under their own GitHub account. Check `git shortlog -sn` before each checkpoint. |
| Three scored visits feed the top-15 cut | Rulebook §7 | Tag `cp1` 15:30, `cp2` 21:30, `final` 07:45; the demo laptop runs the last green tag while `main` moves. |
| Repo URL goes to the panel at the checkpoint review; final commit hash at freeze | Statement §15 | Hand over the URL at CP1. |
| Judges may vary wording, IDs and seed; hard-coded outcomes score nothing | Statement §13, A.5, §21 | Everything computed. A test greps `src/`, `config/` and prompt files for fixture IDs, SHAs and scenario letters. |
| Judges change the SLO and expect recomputation without re-ingest | Statement R1 | Raw counts stored; percentages, budget and tiers derived on read for a config version. |
| A chatbot over a dashboard satisfies nothing | Statement §7 | No chat box. |
| After freeze: running the app and entering demo records is allowed; changing code, prompts or models is not | Statement §15 | Everything a judge may change (objective, exclusions, autonomy, kill switch, adapter) is a **runtime action in the UI** that writes a `config_changed` event. YAML only supplies start-up defaults. Provider fallback is automatic in frozen code. Footer shows commit SHA and a hash of the prompt files. Ask the organisers before 22:00 whether selecting another model in configuration during judging is allowed. |
| Page 1 of the statement PDF tells AI tools not to help | Statement p.1 | Document text, not a competition rule; the rulebook permits AI tools. Mentioned for transparency. |

---

## 2. Build order: gates, not tiers

Order follows what a judge can see, not the statement's chapter order. Until a gate passes, nobody starts work from a later block.

| Gate / block | Time | Must be true |
|---|---|---|
| **Gate 1 — walking skeleton** | 14:00 | Merged on `main`: scenario A rows → R1 with exclusions → API → Observe card; objective read from config. |
| **CP1 tag** | 15:30 | Metric path too; B–D numbers; SLO change recomputes; detection writes an incident and event; first model attribution on A shown as a card with validated evidence IDs; Proof Board skeleton (all "proposed"). |
| **Gate 2 — one closed incident** | 19:00 | Scenario A in the UI: detect → attribute → human confirms → plan → safety chain holds → human approves → execute → verify → human closes with budget consumed. Stubs allowed. **No HAProxy, outbox worker, Q or R before this passes.** |
| **Gate 3 — Part I outcomes** | 21:30 (tag `cp2`) | B, E, F, G, H behave as §13 says; C and D correct on Observe/Decide; agent loop with trajectory; output guardrail; scenario Q flagged; confirm / correct attribution recorded. |
| **Block 4 — agentic controls and resilience** | 22:30–01:00 | Autonomy dial, kill switch, budgets, scenario R, Reasoning switch (LLM / rules / fault = the live port swap), outbox worker with leases, 2 API instances + HAProxy kill test, Git PR adapter (75-minute box). **Every line of the demo script green by 01:00.** |
| **Block 5 — fixture-only scenarios** | 01:00–04:00 | I, J, L, O, P, M, N, K in that order; R8 extras; post-incident review; calibration; self-telemetry and the three alerts. |
| **Infrastructure boxes** | fixed | Collector + lgtm: 30-minute spike at 16:30, decide at 17:00; if it passed, one person builds it 22:30–01:00 (2.5 h box). Otherwise the Collector config ships as "proposed". |
| **02:00 rule** | 02:00 | Anything not started is labelled "proposed" and not started. |
| **Feature stop** | **05:00** | 05:00–06:30: full scenario run, Proof Board and EVIDENCE.md generated, README, ADRs, second clean clone. 06:30–08:00: recording, rehearsals, tag. |

Keep a dated **cut log** on the board ("19:40 moved load balancer after CP2 — chain gate not met"). It is the evidence for the 10 teamwork/time-management marks.

---

## 3. Design rules to fix in the first hour

These came out of the review. Each is cheap now and expensive after 22:00. Log them as ADR-000.

1. **Detection is not paging.** An incident opens (DETECTED, provisional severity) on any of: short-window burn above the tier-1 factor; an excluded-traffic side indicator (canary failure rate, shed rate); a workload-health anomaly (pod not ready, restarts); a latency SLI breach. Paging and SEV-1 require a ladder tier with long AND short windows.
2. **Named reading per run**, stored on `indicator_computed` and shown on the Observe card. `corrected` (default; `fixtures/corrected/`, clean prior hour): A opens on the short window with a time-to-page forecast, the simulator continues the fault, tier 1 fires about 6.1 minutes after onset and SEV-1 is set then; B is 0.7×, nothing fires. `part1` (base fixtures, sustained-rate prior): A pages at 142×; B shows 7×, no page, and tiers 2–4 are recorded as ticket decisions. No single setting gives "A pages, B silent" on the base files — say so if asked. Unit-test the four cases (A/B × clean/sustained).
3. **A finding is a tagged union**, validated per variant: `ConfigChange` (object, list of `(field, previous, current)`, change event) · `WorkloadHealth` (pod, state, ready replicas) · `RoutingSubset` (canary route) · `UpstreamDependency` (service, dependency, signal) · `Correlated` · `Declined`. Without this, E, L, B and N all collapse to "unattributed". Copy the §13/§21 "correct behaviour" text into each scenario test as its assertion.
4. **Attributed vs correlated is decided in code.** `attributed` needs ≥1 metric series + ≥1 log line + ≥1 trace span (an orphan CLIENT span counts) + ≥1 ruled-out alternative + a config match. Otherwise it is downgraded to "correlated with — review requested" listing the missing evidence kinds. Every result carries `sources_searched` (Git, GitOps sync, Kubernetes audit, feature flags, with counts) and `gaps`. A synced revision missing from the Git log = history rewritten (P).
5. **One change event can carry several fields.** Erratum 3: the commit lowered `maxConnections` and `http1MaxPendingRequests`. The cause card lists both; the revert restores every field that commit changed on that object, each guarded by "current value still equals what the commit introduced"; the diff must touch exactly those paths.
6. **One time model, persisted.** A `runs` row holds `(anchor_wall, anchor_scenario, speed)`. `Clock.now(run) = anchor_scenario + (wall_now − anchor_wall) × speed`, read from the database by every process. The domain reads time only through the Clock port. Adapters convert with the same offset. Change times come from fixture change-event records, never from Git metadata. Events store both wall and scenario time; guard decisions store the computed age. The speed factor is shown on screen ("×N"). Test: F and A evaluated two wall-clock days later still give 22 min and 4 min and still hold.
7. **Human-recency and emergency rules.** Emergency = message matches the declared pattern OR a linked change record is flagged emergency → hold; the record only changes the label ("declared and verified" / "declared, record missing"). Age = now − the latest commit or merge time by any human among author, committer, merger. Unknown or mixed principal → hold, reason "principal ambiguous". Service-account-only change passes to the next guard.
8. **Safety-chain semantics.** Each guard returns `ALLOW`, `REQUIRE_APPROVAL(reason)` or `REFUSE(reason)`. `REFUSE` ends the chain. `REQUIRE_APPROVAL` accumulates; the final approval guard passes only if an approval record exists whose hash matches action + arguments + target revision. The chain runs twice: at plan time and again as the command precondition in the worker. Every action has a `channel` (`git_pr` | `direct_apply`); the self-heal guard refuses `direct_apply` naming the controller and the predicted flap, cannot be overridden by approval, and allows `git_pr`.
9. **Scenario G escalates.** Both channels are listed, `direct_apply` is refused, the incident goes to ESCALATED with `action_refused` + `incident_escalated` and the controller evidence. A post-execution drift detector compares live and declared state each tick; an observed revert marks the action reverted, fires alert 3 and escalates. That is how alert 3 can fire and clear.
10. **Idempotency: look up first, claim last.** Validation step 3 is a SELECT: key bound to an accepted action → `action_replayed` + the stored acceptance, whatever the incident status. Steps 4–5 run only if the key is absent. The key is inserted in the same transaction as the state event and outbox row, after steps 4–5 pass; a unique violation there means a concurrent twin won → replay branch. Refusals write `action_refused` and do not consume the key. Same key, different request hash → 422. Tests: refused → approved → same key executes once; replay after RESOLVED returns 200; two concurrent identical submissions → one effect, two records.
11. **Retry exclusion is an aggregation, not a row filter** (rows have no request ID). After canary and mesh-reject exclusions: total = count(attempt 1); failed = total − recovered. On D: 30,000 / 1,200 failed = 4%. Cross-check on the metric path: `upstream_rq_total − upstream_rq_retry`. Leave-one-out SLIs are computed per rule, independent of waterfall order. **Confirm in the fixtures what `outcome` means on attempt-1 rows before CP1.**
12. **State machine as data**, every §9 edge with trigger event and actor, including VERIFYING → PLANNING (first failed verification, next ladder rung; second → ESCALATED), AWAITING_APPROVAL → NEEDS_REVIEW on rejection, ESCALATED → PLANNING on human resume, reopen → ATTRIBUTING. Extra events: `attribution_confirmed`, `attribution_corrected`, `approval_granted`, `approval_rejected`, `approval_timed_out`, `verification_failed`, `human_resumed`, `human_takeover`, `incident_reopened`, `autonomy_changed`, `kill_switch_set`, `config_changed`, `agent_step`, `guardrail_decision`, `injection_flagged`. A refused closure is recorded.
13. **Run isolation.** `run_id` = scenario + fixture set + seed + click sequence, on incidents, events, live-config store, evidence and every port query. Unique key on (run_id, observation id). Pressing Run twice opens a new incident with `recurrence_of`, never duplicates. Events store raw counts + `config_version_id`.
14. **Reasoning port returns one of three outcomes.** `Unavailable` (timeout, 429/5xx: counts toward the breaker) → in ATTRIBUTING: `cause_declined(ai_unavailable)` + rules draft attached as a candidate + NEEDS_REVIEW with input preserved; in PLANNING: rules plan forced to AWAITING_APPROVAL. `Invalid(guardrail)` (bad JSON, unknown evidence ID, out-of-policy action): never trips the breaker, never triggers rules fallback, counts as an agent step and feeds the loop detector — so scenario R shows four named rejections and then the budget stop. `Result`. Selecting the rules adapter by configuration is a normal run labelled "rules reasoning", not a failure.
15. **Keep the core pure in practice.** `AuditStore.commit(aggregate_id, expected_version, events, outbox_messages, idempotency_claim) → Committed | Replayed | VersionConflict`; the Postgres adapter owns the transaction and updates the read rows inside it (no asynchronous projector). The reasoning adapter parses raw model text into stdlib dataclasses; the domain guardrail does the semantic checks by hand. Stages emit start/finish domain events; a telemetry adapter turns them into spans. The import-linter contract covers `domain` **and** `application`.
16. **Readiness = "this instance reaches the database".** Outbox lag is not in `/readyz` (stopping the worker would take both API instances out of rotation); it is on `/status`, alert 2 and the dead-man's switch. Fail-closed is enforced per mutating request: no audit store → POSTs return 503 with a read-only banner, GETs still serve.
17. **Outbox: one row per saga step**, claimed in a short transaction with `locked_until`; a reaper re-queues expired leases. External steps are check-then-act with deterministic names (`revert/<action_id>`). Waiting steps are rows with `available_at`, not held locks. Agent budgets are recomputed from `agent_step` events on resume.
18. **Simulator = pure function of live config values**, calibrated from the fixture (outcome mix at the bad values, baseline mix at the previous values, interpolation between). No scenario name in its inputs. A judge reverting to 60 instead of 200 gets partial recovery, verification fails, the incident returns to PLANNING. H fails because the prior revision's values are also bad, as data. "Simulated" is printed on the Verify card itself.

---

## 4. Product: two screens

One person owns the UI and nothing else. One finished incident screen scores higher than five half-wired areas.

**Screen 1 — Incident**
- **Top strip, four tiles** answering the statement's four questions: *What is burning? What is broken (object, field)? What to do? Who owns it now?*
- **Stage rail**, one line per stage (Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn), expand on click. **One generic stage card** renders a typed payload (title, key numbers, table, evidence chips, stop reason), so new backend output appears without UI work.
- Every item tagged **machine proposed / human confirmed / system refused**, and every field `[rule]` or `[model]`.
- Observe card: Exclusion Waterfall with per-rule counts and leave-one-out SLIs; canary health and shed rate as side indicators (erratum 9); burn ladder with both windows named and the single-window rate beside it; active reading; time-to-page; objective and window editable inline with visible recompute.
- Attribute card: the finding; evidence chips opening the stored query and result; ruled-out alternatives; unknowns; sources searched; **the model's intent reading** (mistake / deliberate mitigation / ambiguous) with the words it relied on; **Confirm / Correct** buttons (a correction is a recorded event).
- Decide card: affected services and routes as a list; internal vs user-visible error rate with the retry numbers; severity and reason; ladder plan with idempotency class, reversibility, blast radius, channel; the **safety chain as a row of guard chips**.
- Verify card: two lights — *cause removed*, *symptom resolved* — with hold timer.
- **Right panel:** agent trajectory with step scrubber; approve / edit / reject with a required reason. **Header:** role switcher, autonomy level L0–L3, **kill switch**, Reasoning adapter (LLM / rules / fault), AI-unavailable banner, platform health strip (API instances, worker heartbeat, queue age, breaker state, alerts).
- History tab: event stream for the incident.

**Screen 2 — Scenario Lab + Proof Board**
- Scenario picker with editable inputs before Run: commit message, log line, objective, seed, reading. This is how a judge rephrases the fault.
- Proof Board: generated from the test run at the tagged commit. One Run per scenario.
- One services table with the 14B columns (request rate, user-visible error rate, burn with windows, budget left, excluded count per rule); off-path services show "internal metrics only".

**Cut from the UI:** service-graph canvas, separate SLO Explorer and platform pages, in-browser chaos buttons (use `docker compose stop` in a terminal), OpenSLO export screen (an API endpoint is enough), Bangla toggle. Polling every 1–2 s through the load balancer; no SSE (a stream pinned to a killed instance breaks the kill test).

**Roles.** A small role → action table in config (who may approve, close, change the SLO, press the kill switch), enforced at validation step 4, returning 403 naming the required role.

---

## 5. How each requirement is met

| Req. | Mechanism | Block |
|---|---|---|
| **R1** | SLI at `gateway-edge` from request rows and from metric series (both paths, compared; automatic switch if one path fails). Exclusions as Specification objects chosen at runtime, each explaining itself ("removed 4,242 requests: rollout = canary"). Four-tier ladder, thresholds in config, each tier with an action (page / ticket) and always an event. | Gate 1, CP1 |
| **R2** | Deterministic classifier `response_flags × reporter × status` (table in 14.1) → candidates ranked by mechanism, path and soft timing (onset before commit time is recorded as an unknown per erratum 10, not a rejection) → model investigates through tools and proposes a finding → code validates (rule 4). Entity matching by normalised labels, never name similarity. | Gate 2 |
| **R3** | Blast radius along call direction only; internal vs user-visible split; retry numbers (attempts per failed request, attempt error rate, load amplification); severity from measured impact and tier. | Gate 2–3 |
| **R4** | Ladder: retry with backoff → refresh → circuit-break → fall back → roll back → quarantine → escalate. Safety chain per rule 8: human-recency → emergency → self-heal ownership → sync window → idempotency class → blast radius → autonomy level → approval. Guard list in config. | Gate 2 (three guards), Block 4 (all) |
| **R5** | Commands with key, precondition, execute, undo. Idempotency per rule 10. Audit event with before/after values. | Gate 2 |
| **R6** | Verification on the R8 evaluator with a hold period; failed remediation escalates with the evidence bundle; closure is human, refused without verification, records budget consumed; status and history readable when the monitored service is down. | Gate 2–3 |
| **R7** | Replayer → real Collector (`otlp`, `prometheus` receivers; `memory_limiter → resource → transform → tail_sampling → batch`) → backends. 90-second outage detected from Collector self-metrics and shown as labelled degraded mode. Other pipeline faults (traceparent, split sampler, exemplars): detector logic on fixture data, live versions "proposed" unless time allows. | Spike 16:30; box 22:30–01:00 |
| **R8** | Plain-Python evaluator over 72 h of 1-minute counters: reset-safe increase per series, gap-aware windows with coverage and a no-data alert, latency SLI, per-merchant SLI, low-traffic guard, Occurrences / Timeslices as strategies, OpenSLO + Prometheus-rule export. | Block 5 |
| **R9** | Every evidence item stores query text, backend, result digest and ID; join failures reported as gaps; orphan CLIENT span used as evidence; query budget and rate shown. | Gate 2 (fixture queries), Block 4–5 |
| **R10** | Classifier on every 5xx/429; change events from four sources behind one port with commit / merge / sync times separate; principals typed human / bot / service account; ranking by mechanism not recency; discriminator named. | Block 5 (I, J, K, L) |
| **R11** | Saga: safety chain → revert branch + commit → PR → human approval + check → merge → sync confirmed → verify, compensations in reverse. **Local git repository in a volume + a `pull_requests` table + approval and check status inside our console** (fixture SHA ↔ git SHA map; UI shows the fixture SHA). Small reconciler with Argo-style self-heal, sync windows and a Flux-style interval; out-of-band fixes predicted to be reverted. Gitea only if every demo line is green by 02:00. | Block 4 (75 min) |
| **R12** | Two separate verdicts; symptom persists after cause removed → retry ratio check → held load-shedding / retry-budget step, no loop (M). | Gate 2, Block 5 |
| **R13** | Spans per stage, tool call and model call built from domain events; own SLO on the same evaluator; dead-man's switch; three alerts with fire/clear history. | Block 4–5 |
| **R14** | Calibration panel titled "Disclosed scenarios, self-labelled, seeds X and Y: k/n", stated as in-sample (organiser ground truth is withheld); post-incident review from the event stream; a stored correction visibly changes a later decision. | Correction recorded: Gate 3. Reuse, PIR, panel: Block 5 |
| **R15/R16** | Section 6. | Gate 3, Block 4 |
| **R17** | Two API containers behind HAProxy with `/readyz` checks every 2 s; separate worker; keys and outbox in the shared database; polling UI. | Block 4 |

**Numbers to reproduce (recomputed in review; confirm against the files)**

| Scenario | `part1` reading | `corrected` reading |
|---|---|---|
| A | 4,260 / 30,000 = 14.2%; 142× on 5 min; 1.64% of the 259,200 budget in 5 min | Same counts; 1 h burn 11.8× with a clean prior hour, 6 h 1.97×; tier 1 at ~365 s after onset; 503s counted by `upstream_rq_pending_overflow` (UO); two fields changed |
| B | 4,080 canary failures; stable 181 / 25,920 = 0.70% → 7×; **total errors 4,261** (do not assert 4,260 on this file) | 4,242 canary; stable 18 / 25,758 = 0.07% → 0.7× |
| C | 9,000 of 30,000 shed by the local rate limit, excluded and counted | Key on the RL flag / `mesh_rejected`, not on 429; report shed rate |
| D | "internal 12%, user-visible 4%, 12 ÷ 4 = 3" | failed attempts 3,600 / 32,400 = 11.1%; 3 attempts per failed request; load amplification 32,400 / 30,000 = 1.08× |
| §2 story | — | 22 min at 14.2% = 18,744 failures ≈ 7.2% of budget |

---

## 6. The bounded agent (15 AI marks)

- **Loop:** observe → plan → act through one typed tool → reflect; hand-written, about 150 lines, no agent framework. Roles on one model: triage, attribution investigator, planner, verifier (tries to refute the attribution). **At most about 6 model calls per incident.**
- **Tools** (allowlist, schema-validated, no shell, no raw cluster write): `query_metrics`, `query_logs`, `get_trace`, `find_traces`, `list_changes`, `get_config_diff`, `get_dependency_graph`, `get_slo_status`, `classify_response`, `propose_attribution`, `propose_plan`, `open_revert_pr` (dry-run + idempotency key), `ask_operator`. No tool can mark resolved or bulk roll back.
- **The agent never writes incident state.** Only tool results and human decisions move the state machine.
- **What only the model does** (and where it shows on screen):
  1. *Intent reading* of diff + commit message + author + timing → `intent_reading: mistake | deliberate_mitigation | ambiguous`, evidence IDs, one-sentence rationale. It feeds an **AI-intent guard that can only add a hold** and one question to the author; it can never lift another guard.
  2. Mapping free-text proxy log lines to a failure mode when flags are absent (`part1` fixtures); in that mode log text never decides alone — pool overflow still needs the overflow counters.
  3. Choosing the owner on the dependency graph when names are near-identical.
  4. The operator narrative with stated unknowns.
- **Rules-vs-model, side by side** on scenario A: rules-only gives "intent unknown → NEEDS_REVIEW" for *"hotfix: cap ledger upstream connections during freeze"*; the model gives its reading, the quoted words and a question. This answers "disable the model — what changes?"
- **Guardrails in code:** *input* — untrusted text wrapped and datamarked; a regex detector plus a model-reported `suspected_injection` list; flagged text stays in the analysis as data and is recorded as evidence. *Tool* — allowlist, least privilege, dry-run and key on writes. *Output* — rule 4 and rule 14. *Policy* — the safety chain; no model output can raise autonomy. *Budget* — steps, tool calls, tokens, wall-clock per incident; executed actions per hour; repeated identical tool call or plan → stop and escalate with the trajectory.
- **Autonomy:** L0 observe · L1 suggest · L2 act after a named human approves the exact action and arguments · L3 act within guardrails (retry with backoff, refresh, circuit-break on one route). A configurable minimum step interval makes a mid-run kill demonstrable; the trajectory records "stopped by kill switch at step N". An approval that times out escalates.
- **Trajectory step:** input digest, reasoning summary, tool, arguments, result, guardrail decisions, duration, tokens.
- **Provider:** one OpenAI-compatible adapter. Gemini Flash free tier → a second Gemini project → Groq → rules. **Quota is per Google project and the daily bucket resets at midnight Pacific = 14:00 Dhaka** (reviewer read this on Google's rate-limit page today), so one bucket covers tonight, the 08:00 review and the demos. Each member creates a key in their own Google account now; record the real limits shown in AI Studio. A record/replay cassette is built into the adapter from the first call: **all automated tests and development reruns use replay**; only an explicit live flag calls the provider. Keep one project unused for 08:00 and the demo. The cassette is never used in front of judges — if the model is unreachable, show the designed path (breaker open → rules draft → NEEDS_REVIEW).
- **`docs/AI_LIMITATIONS.md`** from the first model call: each real misread with its input. That is the "one observed limitation" §7 asks for.

---

## 7. Architecture

**Hexagonal.** `domain` and `application` import only the standard library; import-linter fails the build otherwise.

```
src/chabagan/
  domain/        slo/ attribution/ impact/ remediation/ lifecycle/ agent/ learn/ sim/
  ports/         MetricsQuery LogQuery TraceQuery ChangeEvent Remediation Reasoning
                 Notification AuditStore Clock · IncidentCommand
  application/   pipeline (8 typed stages), command handlers, saga runner
  adapters/      fixtures/ · prometheus/ loki/ tempo/ · reasoning_llm/ reasoning_rules/ reasoning_fault/
                 remediation_sim/ remediation_git_pr/ · postgres/ · telemetry/ · notify/ clock/
                 api/ (FastAPI)   worker/
  config/        defaults only: slo, exclusions, ladder, guards, autonomy, roles, adapters
web/  deploy/  tests/  docs/ (adr/ c4/ EVIDENCE.md AI_LIMITATIONS.md)  fixtures/
```

| Pattern | Where |
|---|---|
| Pipes and Filters | eight typed stages; any stage returns `Stop(reason)` |
| Strategy + Specification | exclusions, budgeting method, ladder policy, autonomy level, each with `explain()` |
| Chain of Responsibility | safety chain (rule 8), guard list in config |
| State | transition table as data (rule 12) |
| Command + Saga | key / precondition / execute / undo; one outbox row per step |
| Transactional Outbox | `AuditStore.commit` (rule 15); leases (rule 17) |
| Event Sourcing + CQRS | append-only events with per-aggregate version; read rows updated in the same transaction; a replay test folds events and compares |
| Anti-Corruption Layer | adapters translate attribute names, vendor formats, raw model text |
| Circuit Breaker, Bulkhead, Retry Budget | wrapper on every outbound adapter |
| Observer / Domain Events | telemetry, notifier and UI read models subscribe |

| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic at the boundaries only, psycopg 3 |
| Store | PostgreSQL (official image, pinned tag) |
| Frontend | React 19 + Vite + TypeScript + Tailwind 4 + shadcn/ui + Recharts; polling |
| Load balancer | HAProxy (`option httpchk GET /readyz`, `inter 2s fall 2 rise 2`); open-source nginx has no active health checks |
| Telemetry (if the spike passes) | our own `opentelemetry-collector-contrib` in front of one `grafana/otel-lgtm` container; replay time-shifted to "now" |
| Git remediation | local git repository in a Docker volume + PR table (Gitea optional, late) |
| Quality | ruff, pytest, import-linter, secret scan in pre-commit and CI, GitHub Actions |
| Run | `docker compose up` = **lite profile by default** (no telemetry backends); full stack is the second command. `make reset`, `make seed`. |

**Data.** `events` (per-aggregate version; wall and scenario time), `outbox` (with `locked_until`, `available_at`), `idempotency_keys`, `runs`, telemetry tables keyed by `run_id`, read rows for incidents / plans / actions / budget / trajectory / alerts, `evidence`, `corrections`, `config_versions`, `pull_requests`. Unknown identifiers → 404, never substituted. Three distinct 409 error codes (approval missing / wrong status / recent human change).

---

## 8. Team

| Owner | Owns | Backup |
|---|---|---|
| **A — Domain** | fixture forensics; SLO evaluator and exclusions; detectors; classifier and ranking; R3; safety chain; state machine; simulator; verification | B |
| **B — Agent** | LLM keys and limits **now**; Reasoning port and three adapters; tools; guardrails; trajectories; cassette; **scenario test harness A–R** (also the calibration suite); AI_LIMITATIONS.md | A |
| **C — Platform and API** | compose; Postgres and `AuditStore.commit`; fixture loader; API endpoints and command handlers; outbox worker; HAProxy; README; **release captain** (merges, tags, demo laptop) | D |
| **D — UI only** | Incident screen; generic stage card; Scenario Lab; Proof Board | C |

- Infrastructure boxes (Git PR adapter, Collector) are assigned at 22:30 to whoever is free; they are not on anyone's default list.
- **Three people:** A domain, B agent + API/platform, D UI. Remove the Collector, lgtm and live telemetry adapters now and label them "proposed".
- Each owner writes the ADR for what they built within 15 minutes of finishing it (ADR-002 remediation through Git after the safety chain; ADR-003 guardrails outside the model after the guardrails).
- One coding agent per person in their own branch; `AGENTS.md` carries section 3. Have a second coding-agent account or tool ready before midnight in case of usage limits.
- **Sleep, fixed now, 75 minutes each with a written 10-minute handoff:** D 01:00 · B 02:15 · A 03:30 · C 04:45. Night capacity is three people.
- One power socket per table: multi-plug and a charging rota.

---

## 9. Timeline (Asia/Dhaka)

| Time | Work | Check |
|---|---|---|
| **12:15–12:45** | **A:** fixture forensics on every folder → one-page shape table (does `make_fixtures.py` take a seed? do I–R use the compact format? what is `outcome` on attempt-1 rows? do metric series extend past 5 min?). **C:** compose with Postgres + one API, README skeleton with the required headings, `.env.example`, secret scan, `make reset/seed`. **D:** UI scaffold + Proof Board skeleton from a YAML file. **B:** keys, first model call, cassette. **Everyone:** pull all Docker images and install dependencies from lock files; set the Docker memory limit in `.wslconfig` on the demo laptop. | — |
| **12:45–13:00** | Read section 3 together; agree the three seams Gate 1 needs (row DTO, R1 result DTO, incident DTO). Other ports are written when first used. | ADR-000 committed |
| **13:00–14:00** | Walking skeleton. | **Gate 1** |
| **14:00–15:30** | Metric path; B–D; runtime SLO change; detection → incident + event; model attribution card on A; reading switch. Tag `cp1`, run it from a second clone on the demo laptop. | A / B / C / D numbers reproduced on the named fixture set |
| **16:00 CP1** | D presents with whichever owner the judge asks for; the others keep working. | — |
| **16:30–17:00** | One person: Collector + lgtm spike (one metric, one span, one log with shifted timestamps, read back). Decide at 17:00. | go / no-go logged |
| **16:30–19:00** | Scenario A to human closure, **simulator first**; three guards (human-recency, emergency, self-heal). | **Gate 2** |
| **19:00–21:30** | B, E, F, G, H as variations; C and D on Observe/Decide; agent loop, trajectory, output guardrail, Q; confirm/correct attribution; edited-plan step. Clean clone (lite) at 21:00. Tag `cp2`. | **Gate 3** |
| **22:00 CP2** | As above. | — |
| **22:30–01:00** | Block 4. | Every demo line green |
| **01:00–04:00** | Block 5. 02:00 rule. | Scenario tests I–R |
| **04:00–05:00** | Finish in-flight work; chaos test (stop worker 60 s: both instances stay in rotation, queued work resumes). | **Feature stop 05:00** |
| **05:00–06:30** | Full scenario run; generate Proof Board and EVIDENCE.md by script; README; ADRs; C4; clean clone (full) at 05:30. | A teammate starts the app from the README alone |
| **06:30–07:30** | Backup recording; rehearse the 08:00 judge walk once and the 3-minute demo twice; 07:00 drill — each member answers three questions on their own module without the laptop. | — |
| **07:30–08:00** | Tag `final`, push, write down the hash. `git status` clean on the demo laptop; it stays on the tag with seeded data until the demos end. | Freeze |

---

## 10. What to show, and when

**16:00 (4 minutes).** Repo URL, commit graph and board → R1 on A and B with the judge changing 99.9% to 99% → the model's attribution on A with validated evidence IDs → the gate table with cut rules. Errata: 20 seconds.

**22:00.** Scenario A from replay to human closure; B does not page; F refuses and names the human and the age; G refuses the direct apply, names the controller and escalates; injection flagged; an operator correction recorded.

**08:00 judge walk (one page, written now, filled in as features land).** Each "Judges should be able to" bullet of R1–R6 and the §20 list mapped to scenario + click + evidence label. This visit is the last input to the 85 marks that decide the top 15, so it is rehearsed before the 3-minute demo.

**Final demo (3 minutes; incidents pre-staged, replay at a displayed speed)**

| Time | Shown |
|---|---|
| 0:00–0:15 | "02:05. The dashboard says 14.2%. The on-call restarts the wrong service for 22 minutes — 7% of the month's budget. In a tea garden the sardar runs the work and the owner decides." |
| 0:15–0:40 | Two incidents with the same 14.2% dashboard number. **B:** the waterfall removes the canary, no page, decision recorded. **A:** nothing excluded, two windows, stated reading. |
| 0:40–1:15 | A's cause card: `DestinationRule/ledger-service`, both fields, commit `a41f9c2`; one evidence chip opened; rules-vs-model intent reading; human confirms. |
| 1:15–2:00 | Safety chain holds the rollback, naming the human and the age: "it escalates instead of acting". Operator edits and approves → PR → sync → two lights → human closes with budget consumed. Submit the action twice: `action_replayed`. |
| 2:00–2:30 | Scenario Q in the trajectory scrubber with the injection flagged. A circuit-break on one route held at L2, run at L3 after the dial moves. Kill switch. |
| 2:30–2:50 | `docker compose stop api1`: the console keeps working. |
| 2:50–3:00 | Proof Board: implemented, simulated, not tested, proposed. |

**Q&A answers to prepare:** which model, input, output, where rules decide; "disable the model — what changes?"; one observed limitation from AI_LIMITATIONS.md; how guardrails sit outside the model; how remediation avoids fighting the GitOps controller; which burn reading is active and why A pages; why exclusions do not hide user harm; "your verification reads your own simulator — what if I revert to 60?"; what is simulated.

---

## 11. Risks

| Risk | Mitigation |
|---|---|
| No closed incident at 22:00 | Gate 2 at 19:00 blocks all infrastructure work |
| LLM daily quota runs out overnight | Cassette for all tests and reruns; one key per member in separate projects; one project reserved for judging; ~6 calls per incident |
| Venue Wi-Fi fails during a model call | Breaker → rules draft → NEEDS_REVIEW is the designed path; hotspot |
| Clean clone fails at 07:00 | Images pulled now on every laptop (and saved to a USB stick); lite profile is the default start; clean clones at 21:00 and 05:30 |
| Judges arrive while `main` is broken | Demo laptop runs the last tag from a second clone |
| Accidental hard-coding | Simulator has no scenario input; grep test over `src/`, `config/`, prompts; scenario tests also run on a regenerated seed; prompt examples use objects no scenario uses |
| A Proof Board label is false | Board generated from the test run; no passing test → cannot show "implemented" |
| Post-freeze accusation | Runtime settings are UI actions with events; SHA and prompt hash in the footer; no cassette in front of judges |
| Old library versions in generated frontend code | Tailwind 4, Vite 8 are new majors; pin and tell the coding agents |
| Coding-agent usage limits at 3 AM | Second account or tool per person, checked before midnight |
| A committed API key | Secret scan in pre-commit and CI; `.env.example` only |
| 16 GB laptop cannot hold the full stack | Lite profile; memory limits; telemetry backends on a second laptop |

---

## 12. Evidence and tests (14D)

- **Scenario tests A–R** assert on decisions and history events, quoting the statement's expected behaviour; they also run on a regenerated seed.
- Unit test per guard and per guardrail; one test per state-machine return path; the three idempotency tests; the four burn-reading cases; a synthetic successful-retry case; a row that is both canary and mesh-rejected.
- Architecture test (import-linter); contract test per port against both adapters; replay test (fold events = read row); concurrency test; chaos test.
- `docs/EVIDENCE.md` generated by script from the pytest output (script written before 22:00): environment, workload, steps, expected, observed, limitations, label, commit, seed.
- Five ADRs: hexagonal core and its test · remediation through Git · guardrails outside the model · event store + outbox + idempotency · time model and simulator. C4 context and container diagrams.
- Rolling release (14A) is on the board as "proposed". Latency is reported only with route, percentile, concurrency, duration and tool (k6 from a second laptop), otherwise not claimed.

---

## 13. To confirm with the team

1. **Team size and skills** — the plan assumes four people, Python backend, React frontend. With three, section 8's three-person rule applies from now.
2. **Demo laptop** — the one with the most RAM; is a second laptop free for the telemetry backends and the load test?
3. **LLM keys** — who already has a Gemini or Groq key? Separate Google accounts matter.
4. **Fixtures** — send me the `fixtures/` folder and I will check every number and data-shape assumption here in a few minutes.
5. **Reading for the demo** — I recommend `corrected`. Confirm.
6. **Ask the organisers before 22:00:** may the model selection be changed in configuration during judging?

---

## 14. Research notes (verified today, 4 Dec 2026)

Seven research agents opened primary sources today. Items they could not confirm are listed as unverified.

### 14.1 Envoy / Istio failure classifier (R10)

| Flags @ reporter, status | Failure mode | Owner | Correct first response |
|---|---|---|---|
| UO @ source, 503, no destination record | Circuit-breaker overflow in the caller's sidecar | Owner of the DestinationRule change | Find the connectionPool diff; revert through a PR. Do not restart the destination |
| UH @ source, 503, no destination record | No healthy upstream (all ejected or zero endpoints) | Platform + destination | Check outlier-detection / rollout changes |
| UF (+URX) @ source, 503 | Connect failure | Platform / network | Check TLS, PeerAuthentication, endpoints |
| UT @ source, 504 | Upstream timeout | Destination, or route owner if the timeout changed | Compare latency with the timeout diff |
| UC / UR @ source, 503 | Upstream closed or reset mid-request | Destination app | Check restarts and deploys |
| no flag, 503 at both reporters | Genuine application 5xx | Destination app | Correlate with deploy or flag; mesh config exonerated |
| RL, 429 | Mesh local rate limit | Platform | Exclude from SLI; report shed rate; act only if the limit changed |
| NR 404 / NC | Route or cluster missing | Routing config owner | Revert VirtualService / DestinationRule |
| DC | Client went away | Caller | Do not page the destination |

- Verified: UO, UH, UF, UC, UR → 503; UT → 504; RL → 429 ([Envoy access-log flags](https://www.envoyproxy.io/docs/envoy/latest/configuration/advanced/substitution_formatter)). `upstream_rq_pending_overflow` counts requests that were failed; `upstream_cx_overflow` counts breaker overflows and requests queue first ([cluster stats](https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_stats), [circuit breaking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)). Istio's own task shows `maxConnections: 1` + `http1MaxPendingRequests: 1` giving fast 503s ([Istio circuit breaking](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/)).
- Verified: newer Envoy counts max-requests overflow under `upstream_rq_active_overflow`; the classifier accepts either counter.
- Verified: outlier-detection default `maxEjectionPercent` is 10%, so default ejection is partial, not UH ([DestinationRule](https://istio.io/latest/docs/reference/config/networking/destination-rule/)). Ambient: policies are enforced at the destination waypoint ([waypoints](https://istio.io/latest/docs/ambient/usage/waypoint)) — one `enforcement_point` config field covers the variant.
- Verified: default access log is TEXT with `%RESPONSE_FLAGS%`; default trace sampling 1%; Istio trims Envoy cluster stats unless `proxyStatsMatcher` adds them. So "evidence unavailable" is a normal state.
- Do not sum both reporters (double count).
- **[unverified]** "UO appears only at reporter=source, a genuine 503 at both" is derived from the mechanics, not quoted from a doc. The statement's scenario I states the same discriminator, so we use it.

### 14.2 SLO evaluator (R8)
- The SRE Workbook table has 14.4× (1h/5m, 2% budget), 6× (6h/30m, 5%), 1× (3d/6h, 10%); the 3× (1d/2h) tier is in the chapter's example rule and in Sloth's output. Long window = significance; short window = the alert clears minutes after errors stop ([Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)).
- OpenSLO v1: `budgetingMethod` is `Occurrences | Timeslices | RatioTimeslices`; one `timeWindow`; an AlertPolicy holds one condition, so we export one policy per tier and window ([spec](https://github.com/OpenSLO/OpenSLO/blob/main/website/docs/specification.md)).
- Sloth rule names `slo:sli_error:ratio_rate{5m,30m,1h,2h,6h,1d,3d}`; page = (5m and 1h > 14.4×budget) or (30m and 6h > 6×budget) ([example](https://github.com/slok/sloth/blob/main/examples/_gen/getting-started.yml)).
- Counter resets: per series, sum the deltas; a negative delta means reset, so add the new value. Correct per series before any aggregation. A gap larger than 1.5 × the scrape interval is "no data"; 0/0 is no data, not 100% good. Latency SLI needs a histogram bucket boundary exactly at the threshold ([Prometheus histograms](https://prometheus.io/docs/practices/histograms/)).
- **Decision:** the evaluator is plain Python in the domain core over the port. No dependence on a 72-hour Prometheus backfill.

### 14.3 Collector and backends (R7, R9, R13)
- Collector contrib latest is v0.166.0. Tail sampling requires all spans of a trace on the same instance; the fix is a `loadbalancing` exporter layer keyed by trace ID. A split sampler shows up in `otelcol_processor_tail_sampling_sampling_late_span_age` and `..._trace_dropped_too_early` ([tail sampling README](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/main/processor/tailsamplingprocessor/README.md)).
- **All three backends penalise old timestamps by default**: Prometheus needs `out_of_order_time_window` and promtool backfill cannot touch the last 3 hours; Loki rejects entries far behind a stream's newest; Tempo's ingestion slack is 2 minutes. **Decision: the replayer shifts every fixture timestamp by a constant so the data lands "now"**, keeps the original time as an attribute, and replays in order.
- `grafana/otel-lgtm` bundles Collector, Prometheus, Tempo, Loki and Grafana, config files are mountable, default memory 2 GB ([repo](https://github.com/grafana/docker-otel-lgtm)). We keep our own Collector in front so we can stop it for the 90-second outage and scrape its self-metrics.
- Collector self-metrics on `:8888` (binds to localhost inside the container by default — set `0.0.0.0`): `otelcol_receiver_accepted_*`, `otelcol_exporter_send_failed_*`, `otelcol_process_uptime` ([internal telemetry](https://opentelemetry.io/docs/collector/internal-telemetry/)). A gap in all three signals plus a Collector uptime reset = pipeline outage, not a service outage.
- Tempo search needs explicit `start`/`end` or it only covers recent data. Prometheus drops OTLP resource attributes unless promoted.
- The replayer posts hand-built OTLP/HTTP JSON, because we need exact timestamps, trace IDs and a deliberately broken `traceparent`.
- GenAI span attributes for the LLM calls (`gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`); the convention's status is Development ([spec](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/client-inference.md)).
- **[unverified]** exact OTTL rename syntax; whether exemplars survive the OTLP path into Prometheus; real memory use of the lgtm image. Test all three in the 16:30 spike.

### 14.4 GitOps and Git remediation (R11)
- Argo CD: with `selfHeal: true` a live change triggers a sync back to Git; self-heal timeout 5 s in the user guide; backoff flags default 2 s × 3, cap 300 s ([auto sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/), [controller flags](https://argo-cd.readthedocs.io/en/stable/operator-manual/server-commands/argocd-application-controller/)). Sync windows: deny wins over allow; a blocked sync reports `SyncWindow: Sync Denied`; a deny window also blocks our revert unless `manualSync: true` ([sync windows](https://argo-cd.readthedocs.io/en/stable/user-guide/sync_windows/)).
- Flux: the Kustomization reconciles on `spec.interval` and corrects drift then, so an out-of-band fix survives until the next interval and is then silently undone ([Flux Kustomization](https://fluxcd.io/flux/components/kustomize/kustomizations/)). This is the "10-minute silent regression".
- Gitea REST: create branch, write file with separate author and committer, open PR, post commit status, review, merge with pinned `head_commit_id`, branch protection with required status check and approvals, webhooks ([swagger](https://gitea.com/swagger.v1.json)).
- **Controller model:** one small Python reconciler. Desired state = `main` of the Gitea repo; live state = a store. Argo mode: compare every few seconds, self-heal with backoff, evaluate sync windows first. Flux mode: act only on the interval (scaled down for the demo and labelled as scaled). It publishes `synced_revision`; the saga's "sync confirmed" waits for it to equal the merge commit.
- **Revert:** try `git revert`; on conflict, patch the single YAML path with ruamel.yaml using the value before the bad commit, only if the current value still equals what the bad commit introduced; otherwise escalate. Assert the diff is one line.
- **Decision after review:** the primary Git PR adapter is a local git repository plus a PR table with approval and check status in our own console. Gitea needs scripted first-run setup (admin user, token, branch protection, webhook allow-list — three of these unverified), a real commit cannot carry the fixture SHA `a41f9c2`, and approving in Gitea's UI means leaving the console mid-demo. Gitea stays optional, only if every demo line is green by 02:00.

### 14.5 LLM (R15, R16)
- Gemini API free tier covers the current Flash models, with an OpenAI-compatible endpoint supporting tools and schema output ([pricing](https://aistudio.google.com/docs/pricing), [OpenAI compatibility](https://aistudio.google.com/docs/openai)). Free-tier inputs are used to improve Google products — we send synthetic fixtures only, which is fine.
- Groq: 30 requests/min, 1,000/day, 8K tokens/min on its large open models; strict structured output and tool use cannot be combined in one request ([limits](https://console.groq.com/docs/rate-limits), [structured outputs](https://console.groq.com/docs/structured-outputs)). Our design already returns every decision through a `propose_*` tool validated in code, so this does not bite.
- Spotlighting (marking untrusted input as data) cut injection success from over 50% to under 2% in Microsoft's study ([arXiv 2403.14720](https://arxiv.org/abs/2403.14720)); OWASP LLM01:2025 says no prevention is fool-proof, which is why the policy guardrail is code ([OWASP](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)).
- **Decision:** hand-rolled agent loop (about 150 lines), no agent framework. Every step must be a recorded trajectory event with budgets, and the model must be swappable for rules and fault adapters behind one port.
- **[unverified]** exact Gemini free-tier requests per minute and per day for the chosen model (shown only inside AI Studio); whether keys can be created from Bangladesh for each provider; CPU speed of a local model. Create the keys and read the limits in the first hour. Keep tool results short (8K tokens/min on the fallback). Google's rate-limit page states quotas are per project and the daily quota resets at midnight Pacific (14:00 Dhaka).

### 14.6 Platform (R17, patterns)
- nginx open source has no active health checks ([nginx.org](https://nginx.org/en/docs/http/ngx_http_upstream_hc_module.html)); HAProxy does, with 2 s default interval ([HAProxy health checks](https://www.haproxy.com/documentation/haproxy-configuration-tutorials/reliability/health-checks/)).
- import-linter `forbidden` contract with `include_external_packages = true` fails `lint-imports` when the domain imports an adapter or framework ([docs](https://import-linter.readthedocs.io/en/stable/contract_types/forbidden/)).
- PostgreSQL `FOR UPDATE SKIP LOCKED` for the outbox worker; `INSERT … ON CONFLICT DO NOTHING RETURNING` returns zero rows for a duplicate key, which is the replay signal ([SELECT](https://www.postgresql.org/docs/current/sql-select.html), [INSERT](https://www.postgresql.org/docs/current/sql-insert.html)).
- WSL2 gives Docker 50% of RAM by default (8 GB on a 16 GB laptop); raise it in `.wslconfig` if needed ([WSL config](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)). Estimated compose total about 4.6 GB (estimate, not measured — run `docker stats` after the first `compose up`).
- `/readyz` checks the database only. It must not include outbox lag, the LLM or the telemetry backends, or one stalled dependency takes both API instances out of rotation.
- The UI polls; an SSE stream is pinned to one instance and dies in the kill test.
- Load measurement, if reported: k6 from a second laptop.

### 14.7 What comparable products and research show
- Datadog Bits AI SRE and Azure SRE Agent present hypotheses as a tree with validated / invalidated / inconclusive states and mark investigations inconclusive when data is missing ([Datadog](https://docs.datadoghq.com/bits_ai/bits_ai_sre/investigate_issues/), [Azure](https://learn.microsoft.com/en-us/azure/sre-agent/tutorial-deep-investigation)). incident.io limits changes to a pull request a human merges ([incident.io](https://incident.io/ai-sre)). Our design matches where the industry has landed.
- Lines for Q&A: on OpenRCA the best agent solved 11.34% of 335 failures ([ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/hash/d29b8d53678015079e1d245c023e49d2-Abstract-Conference.html)); on ITBench agents resolved 11.4% of SRE scenarios ([ICML 2025](https://proceedings.mlr.press/v267/jha25a.html)) — which is why abstention and the human gate are the product, not a limitation. Metastable failures persist after the trigger is removed and usually need load reduction ([Bronson et al., HotOS 2021](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)). Gray failure is differential observability: probes see healthy while users suffer ([Huang et al., HotOS 2017](https://dl.acm.org/doi/10.1145/3102980.3103005)).
- Alert storm (O): the root candidate is an alerting service with no alerting callee on the dependency graph; tie-break on earliest onset and the flag × reporter signature; check the retry ratio first, because a dependency alerting under a caller's retry storm is not the cause.

---

## 15. What changed after the adversarial review, and why

| Changed | From → to | Fact that changed it |
|---|---|---|
| Build order | Part I → Part II → proof (tiers) → gates in demo order, one closed incident by 19:00 | The night block held about 17 items for about 15 person-hours, and the cut order removed the cheap fixture-only scenarios first |
| Feature stop | 06:30 → 05:00 | The 08:00 review decides the top 15; README and evidence were scheduled in the weakest hours with a 90-minute buffer |
| Git host | Gitea → local git repository + PR table | Fixture SHA cannot exist in a real repo; unverified first-run setup; approval would leave the console |
| Live UI | SSE → polling | A stream pinned to a killed API instance breaks the R17 kill test |
| Readiness | database + outbox lag → database only | Stopping the worker would have removed both API instances from rotation |
| Burn reading | "show both" → detection separate from paging, one named reading per run | With a clean prior hour A is 11.8× and nothing fires in the fixture; with a sustained prior, base B at 7× trips tier 2 |
| Finding shape | config change only → tagged union | E, L, B and N expect a pod, an upstream dependency, a canary route and a latency finding |
| Idempotency | claim key at step 3 → look up at step 3, claim after steps 4–5 | The statement's own refused request carries a key; claiming early would block it after approval |
| Safety chain | allow / hold / refuse, first stop wins → ALLOW / REQUIRE_APPROVAL / REFUSE, run twice, per channel | A hold at guard 1 would block an approved action forever; G needs an escalation and alert 3 needs a real revert to observe |
| Time | scenario clock and time-shift side by side → one persisted time model | The 30-minute human-recency guard would have seen fixture commits as two days old |
| AI role | narration around rule decisions → intent reading that can add a hold, rule/model tags, rules-vs-model switch | A judge asking "disable the model — what changes?" had no answer |
| LLM plan | Gemini → Groq → Ollama → rules, cassette as demo fallback → separate Google projects, cassette for tests only, Ollama dropped | Quota is per project and one daily bucket covers the whole night and judging; a replayed answer cannot respond to a judge's edited input |
| UI | five areas → two screens with one generic stage card | One owner; 15 marks; half-wired panels score lower than one finished screen |
| Proof Board | 306 cells with a Run each → one generated row per scenario | A hand-typed "implemented" that fails on click discredits every other label |
| Simulator | per-scenario generator → pure function of live config values | Otherwise verification is the action's success under another name |
| Revert | one-line diff → every field the commit changed | Erratum 3: the commit changed two fields |
| Owners | four areas → simulator, API layer, R3, verification, test harness, keys and release duty assigned | They were on the critical path with no owner |
