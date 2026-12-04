Ledger S3: docs/PROBLEM.md pages 28-40 (Sections 13-16, Appendices A-D) checked against docs/planning/PLAN.md; 153 rows: 112 covered, 33 partial, 7 missing, 1 contradicted (generated 4 Dec 2026, read-only cross-check).

| id | page | req | quote | status | plan ref | gap |
|---|---|---|---|---|---|---|
| S12-invalid | 28 | 12 | "The observable workflow and handling of invalid actions matter." | covered | §7 Data (404, three 409 codes); §3 rule 10; §4 Roles (403) | - |
| S13-nohard | 28 | 13 | "Do not hard-code outcomes solely for the supplied record IDs." | covered | §1 row 5 (grep test); §3 rule 18; §12 (regenerated seed) | - |
| S13-seq | 28 | 13 | "Judges may vary the wording or sequence within the published" | covered | §3 rules 12, 13; §4 Scenario Lab | - |
| S13-A1 | 28 | 13-A/R1 | "The indicator computed at the edge with its exclusions applied" | covered | §5 R1; Gate 1 | - |
| S13-A2 | 28 | 13-A/R1 | "the burn rate from two windows" | covered | §3 rule 2; §4 Observe card; CP1 | - |
| S13-A3 | 28 | 13-A/R2 | "attributed to DestinationRule/ledger-service, the field" | covered | §3 rules 3, 5; CP1, Gate 2; §10 demo 0:40 | - |
| S13-A4 | 28 | 13-A/R2 | "upstream_cx_overflow cited as the distinguishing metric, with" | partial | §5 numbers (A, corrected); §5 R10 'discriminator named' (Block 5); §14.1 | The discriminator is named only under R10 (Block 5) and only for the corrected reading (pending_overflow counts the 503s); A's cause card at Gate 2 has no slot for the distinguishing metric or its leading-indicator relation. |
| S13-B1 | 28 | 13-B/R1 | "The user-visible indicator essentially unchanged at" | covered | §5 numbers (B); §3 rule 2; CP1 | - |
| S13-B2 | 28 | 13-B/R1 | "the burn rate below the page threshold" | covered | §3 rule 2 (both readings, unit-tested); see FAQ-ticket | - |
| S13-B3 | 28 | 13-B/R2 | "spike attributed to the canary route rather than to the" | covered | §3 rule 3 RoutingSubset; Gate 3 | - |
| S13-C1 | 28 | 13-C/R1 | "The shed requests excluded by the stated rule and" | covered | §5 R1; §5 numbers (C); CP1 | - |
| S13-C2 | 28 | 13-C/R1 | "the user-visible error rate shown separately" | covered | §4 Observe card (SLI plus shed rate as side indicator); Gate 3 | - |
| S13-C3 | 28 | 13-C/R1 | "excluded count visible per exclusion rule" | covered | §4 Observe card (Exclusion Waterfall, per-rule counts) | - |
| S13-D1 | 28 | 13-D/R3 | "upstream_rq_retry and upstream_rq_total shown" | partial | §3 rule 11 (metric cross-check); §4 Decide card 'retry numbers' | The two raw counters feed a cross-check, but the Decide card lists only derived retry numbers; nothing says the counter values themselves are displayed. |
| S13-D2 | 28 | 13-D/R3 | "amplification factor computed as the ratio of the two" | covered | §5 numbers (D, both readings); §3 rule 11 | - |
| S13-D3 | 28 | 13-D/R3 | "the budget charged on the user-visible" | covered | §3 rule 11; CP1 | - |
| S13-E1 | 28 | 13-E/R3 | "No budget burn" | covered | §3 rule 1 (workload-health detector opens the incident without a burn tier); Gate 3 | - |
| S13-E2 | 28 | 13-E/R3 | "the incident raised at SEV-2 with the" | partial | §5 R3 'severity from measured impact and tier'; §3 rule 1 | No severity mapping is written: only SEV-1 (ladder tier) is defined, so nothing yields SEV-2 for a zero-burn pod failure. |
| S13-E3 | 28 | 13-E/R2 | "pod named and the service not named as the cause" | covered | §3 rule 3 WorkloadHealth; Gate 3 | - |
| S13-E4 | 28 | 13-E/R3 | "blast radius limited to that replica" | partial | §5 R3; §4 Decide card (services and routes) | Blast radius is modelled as services and routes along call direction; there is no replica-level scope to show one pod of six. |
| S13-F1 | 28 | 13-F/R4 | "The rollback proposed, not executed" | covered | §3 rules 7, 8; Gate 2 (three guards); Gate 3 | - |
| S13-F2 | 28 | 13-F/R4 | "approval required" | covered | §3 rule 8 (REQUIRE_APPROVAL, hash-matched approval record) | - |
| S13-F3 | 28 | 13-F/R5 | "the audit trail shows the principal, the age of" | covered | §3 rules 6, 7, 10 (`action_refused` with reason, stored age); §10 22:00 | - |
| S13-G1 | 28 | 13-G/R4 | "The platform detects the conflict, refuses to proceed," | covered | §3 rules 8, 9; Gate 2 (self-heal guard); Gate 3 | - |
| S13-G2 | 28 | 13-G/R4 | "escalates, and shows the evidence that two controllers" | partial | §3 rule 9 ('the controller evidence'; drift detector) | Escalation is covered, but the 'controller evidence' has no stated content and the contention is only predicted: `direct_apply` is refused before any revert is observed. |
| S13-H1 | 29 | 13-H/R6 | "No infinite retry" | covered | §3 rule 12 (second failed verification escalates), rule 18; Gate 3 | - |
| S13-H2 | 29 | 13-H/R6 | "escalation with the full evidence bundle" | covered | §5 R6; Gate 2-3 | - |
| S13-H3 | 29 | 13-H/R6 | "readable while the monitored service is down" | covered | §5 R6; Gate 2-3 | - |
| S13-X1 | 29 | 13/R1 | "The exclusion rules are configurable and auditable" | partial | §1 row 8 (runtime action writes `config_changed`); §5 R1 | Runtime exclusion changes are promised in §1, but the Observe card lists only objective and window as editable and no gate checks an exclusion toggle. |
| S13-X2 | 29 | 13/R1 | "the platform shows which rule removed which requests" | covered | §4 Exclusion Waterfall; §5 R1 (each rule explains itself) | - |
| S13-X3 | 29 | 13/R6 | "The error budget consumption persists across a restart." | partial | §7 Data (Postgres events, budget read rows) | Persistence is implied by the Postgres event store, but no Postgres data volume is named and no gate, test or demo step restarts the stack and checks the budget figure. |
| S13-X4 | 29 | 13/R2 | "Every cause claim links to at least one concrete metric series and one trace span." | covered | §3 rule 4; Gate 2 | - |
| S13-X5 | 29 | 13/R2 | "A change with no supporting evidence is presented as unknown, not as a cause." | partial | §3 rule 4 (downgrade to 'correlated with'), rule 3 (Correlated / Declined) | Rule 4 downgrades anything short of full evidence to 'correlated with'; no rule says when a change with zero supporting evidence is shown as unknown (`Declined`) instead of as a correlated candidate. |
| S13-X6 | 29 | 13 | "Rephrasing the description of a fault changes the analysis" | partial | §0 item 4; §4 Screen 2 (editable inputs); §6 intent reading | Editable inputs and the changed intent reading are described, but no gate, test or demo line builds or checks an edit-and-rerun, and cassette replay cannot answer an edited input. |
| S13-X7 | 29 | 13 | "A controlled AI failure leaves the original observations available and the record in manual review." | covered | §3 rule 14; Block 4 (Reasoning = fault) | - |
| S13-NT | 29 | 13 | "Show measured results if you have them" | covered | §0 item 5; §6 AI_LIMITATIONS.md; §12 | - |
| 14A-survive | 30 | 14A | "must survive the failure of what it observes, and it must not lose a decision" | covered | §5 R6; §3 rule 15 | - |
| 14A-2inst | 30 | 14A/R17 | "at least two independently startable instances behind a load balancer" | covered | §5 R17; Block 4 | - |
| 14A-ready | 30 | 14A/R17 | "health and readiness endpoints that reflect dependency" | covered | §3 rule 16; §14.6 | - |
| 14A-worker | 30 | 14A | "Analysis runs in a separate worker." | partial | §5 R17 'separate worker'; §3 rule 17 | The worker is specified for outbox saga steps; the plan never states that the analysis pipeline or agent loop is queued and run there instead of in the API process. |
| 14A-apiup | 30 | 14A | "If the worker is stopped, the API stays up, the incident list stays readable" | covered | §3 rule 16; §9 04:00 chaos test | - |
| 14A-resume | 30 | 14A | "queued work is resumed when the worker returns" | covered | §3 rule 17; §9 04:00 chaos test | - |
| 14A-inline | 30 | 14A/R5 | "Remediation execution is not performed inline in a request handler." | covered | §3 rules 10, 17; Block 4 | - |
| 14A-once | 30 | 14A/R5 | "A queued action that is interrupted is retried without applying its side effect twice." | covered | §3 rule 17 (leases, reaper, check-then-act); Block 4 | - |
| 14A-persist | 30 | 14A | "Every incident, plan, action and history event persists in a database." | covered | §7 Data | - |
| 14A-restart | 30 | 14A | "Refresh and restart lose nothing, including the error budget consumption." | partial | §7 Data | Same gap as S13-X3: no named Postgres volume and no restart check in any gate or test. |
| 14A-rolling | 30 | 14A | "A rolling release and a rollback are demonstrated on your own application." | partial | §12 last bullet ('proposed') | Deliberately not built: §12 lists it as 'proposed' (stretch scope). |
| 14A-samepath | 30 | 14A/R5 | "The rollback path is the same code path the platform uses for R5." | missing | none | Not mentioned anywhere in the plan. |
| 14B-dash | 30 | 14B | "per service: request rate, user-visible error rate, burn rate with its windows, error budget remaining" | partial | §4 Screen 2 (services table, all five columns incl. excluded count per rule) | The services table is specified with all five columns, but no gate, block or timeline row builds it. |
| 14B-ops | 30 | 14B | "The dashboard shows worker health, queue depth and age" | partial | §4 header health strip (worker heartbeat, queue age) | The strip has worker heartbeat and queue age; queue depth is absent and no block builds the strip. |
| 14B-actions | 30 | 14B | "action success and failure counts" | missing | none | No screen or endpoint shows action success and failure counts. |
| 14B-self | 30 | 14B/R13 | "the platform's own request rate and latency" | partial | §5 R13 (spans, own SLO); Block 5 'self-telemetry' | Self-telemetry is planned for Block 5 but nothing displays the platform's own request rate and latency; the separate platform page is cut from the UI. |
| 14B-alertdef | 30 | 14B/R13 | "each with a condition, an observation window, a recovery condition and evidence of firing and clearing" | partial | §5 R13 'three alerts with fire/clear history'; Block 5 | Fire/clear history is planned, but the per-alert condition, observation window and recovery condition are not defined or displayed. |
| 14B-alert1 | 30 | 14B/R13 | "(1) the indicator crosses the page burn threshold" | covered | §5 R1, R13; §3 rule 2; Block 5 | - |
| 14B-alert2 | 30 | 14B/R13 | "the worker stalls or the action queue age exceeds a threshold" | covered | §3 rule 16; §5 R13 (dead-man's switch); §9 04:00 | - |
| 14B-alert3 | 30 | 14B/R13 | "a self-healing controller reverts a platform action" | partial | §3 rule 9 (drift detector); Block 5 | The self-heal guard always refuses `direct_apply` and cannot be overridden, so no platform action is ever applied and reverted; the drift detector has nothing to observe and alert 3 cannot fire or clear. |
| 14B-latency | 30 | 14B | "state the measured route, the percentile, the concurrency, the duration and the method" | covered | §12 last bullet (k6, otherwise not claimed) | - |
| 14C-paths | 31 | 14C/R1 | "queries its telemetry through at least two independent paths" | covered | §5 R1 (request rows and metric series); CP1 | - |
| 14C-failover | 31 | 14C | "when the preferred path fails, the backup path is used" | partial | §5 R1 'automatic switch if one path fails' | The automatic switch is stated, but nothing injects a path failure or records the switch, so the failover cannot be shown. |
| 14C-both | 31 | 14C | "if both fail, analysis stops and the operator sees read-only mode" | missing | none (§3 rule 16 covers only a missing audit store) | Both telemetry paths failing is not handled; the read-only banner exists only for a missing audit store. |
| 14C-failclosed | 31 | 14C/R5 | "Remediation execution is refused unless the platform can reach its own state store and its audit trail." | partial | §3 rule 16 | The mechanism is stated (mutating requests return 503 without the audit store) but no block builds it and no test or demo step exercises it. |
| 14C-readonly | 31 | 14C | "degraded mode is available for analysis, and it is clearly labelled as such" | partial | §3 rule 16 ('read-only banner, GETs still serve') | State store and audit trail are the same Postgres: with it down `/readyz` fails on both instances and GETs have nothing to read, so how read-only analysis is served is undefined. |
| 14C-bounded | 31 | 14C/R9 | "The platform's own polling of telemetry is bounded" | covered | §5 R9 (query budget); §6 budgets; §7 breaker / bulkhead wrappers | - |
| 14C-rate | 31 | 14C/R9 | "request rate against a monitored service during a full analysis cycle" | covered | §5 R9 ('query budget and rate shown'); Block 4-5 | - |
| 14D-roe | 31 | 14D | "environment, workload, test steps, expected result, observed result, logs or metrics, and limitations" | partial | §12 EVIDENCE.md field list | The generated EVIDENCE.md fields omit 'logs or metrics'. |
| 14D-labels | 31 | 14D | "Label each result implemented, simulated, measured or proposed." | partial | §0 item 5 (implemented / simulated / not tested / proposed) | The Proof Board label set has no 'measured'. |
| 14D-oneplace | 31 | 14D | "Keep raw results and timestamps, the frozen commit, the seed, the environment, the" | partial | §12 EVIDENCE.md (environment, limitations, commit, seed) | EVIDENCE.md lists environment, limitations, commit and seed, but not the raw results with timestamps or the dependency versions. |
| 14D-modules | 31 | 14D | "Clear module boundaries, input validation at the boundaries" | covered | §7 (hexagonal, import-linter, Pydantic at the boundaries) | - |
| 14D-config | 31 | 14D | "configuration externalised to a file with placeholder values" | covered | §7 config/; §9 12:15 `.env.example` | - |
| 14D-deps | 31 | 14D | "reproducible dependency versions" | covered | §9 12:15 (lock files); §7 (pinned image tag) | - |
| 14D-lint | 31 | 14D | "a lint or format check" | covered | §7 Quality (ruff, CI) | - |
| 14D-test | 31 | 14D | "at least one meaningful automated test that exercises a state transition and asserts on the resulting history" | covered | §12 (scenario tests assert on history events; one test per return path) | - |
| 14D-replay | 31 | 14D | "Demonstrate the eight scenarios in Section 13 by replaying the fixtures in Appendix A" | covered | §12 scenario tests; §0 item 5 Proof Board (history link); Gates 2-3 | - |
| 14D-idem | 31 | 14D/R5 | "Two identical action submissions with the same idempotency key produce one effect and two records." | covered | §3 rule 10 (concurrency test); §10 demo 1:15 | - |
| MCB-1 | 32 | 14/R1 | "The indicator computation with configurable, visible exclusions and the multi-window burn rate" | covered | §5 R1; Gate 1, CP1 (exclusion toggle: see S13-X1) | - |
| MCB-2 | 32 | 14/R2 | "The attribution with object, field, old value, new value, change event, evidence links and at least one ruled-out alternative" | covered | §3 rules 3, 4; Gate 2 | - |
| MCB-3 | 32 | 14/R3 | "The blast radius, the internal-versus-user-visible split, and severity" | covered | §5 R3; Gate 2-3 (severity table: see S13-E2) | - |
| MCB-4 | 32 | 14/R4 | "The ladder plan with safety classification and an approval gate" | covered | §5 R4; §3 rule 8; Gate 2 | - |
| MCB-5 | 32 | 14/R5 | "Idempotent execution with an audit trail and replay suppression" | covered | §5 R5; §3 rule 10; Gate 2 | - |
| MCB-6 | 32 | 14/R6 | "Verified closure with recorded budget consumption" | covered | §5 R6; Gate 2 | - |
| MCB-7 | 32 | 14 | "An operator interface that shows all of the above, and a history view" | covered | §4 Screen 1 (stage rail, History tab); Gate 2 | - |
| OPT-guard | 32 | 14 | "They are optional and must not prevent completion of R1-R6." | covered | §2 Gate 2 (no infrastructure work before one closed incident) | - |
| D10-app | 32 | 15 | "Runnable application implementing R1-R6, with persistent demo data and the baseline scenarios available" | covered | §2 gates; §7 `make seed`; §4 Scenario Lab (restart: see S13-X3) | - |
| D11-repo | 32 | 15 | "Dedicated GitHub repository with source, dependency information, and meaningful commits made during the competition." | covered | §1 row 2 (own accounts, `git shortlog -sn`); §9 12:15 lock files | - |
| D12-readme | 32 | 15 | "README explaining setup, configuration, startup commands, demo roles, data reset/seed steps, AI approach, external dependencies, attribution and known" | partial | §9 12:15 ('README skeleton with the required headings'); §9 05:00 | The plan says 'required headings' without listing the nine; 'demo roles' and 'attribution' (credits, easily confused with cause attribution in this project) are the likely omissions. |
| D13-demo | 32 | 15 | "On-site demonstration of the core workflow and technical explanation at the scheduled reviews" | covered | §10 | - |
| SUB-url | 33 | 15 | "Provide the repository URL to the assigned judging panel at the checkpoint review." | covered | §1 row 4; §10 16:00 | - |
| SUB-freeze | 33 | 15 | "available at the team's workstation, with the final commit hash identified to the judges" | covered | §9 07:30 (tag `final`, hash written down); §1 row 8 (footer SHA) | - |
| SUB-access | 33 | 15 | "the source must be accessible when requested" | missing | none | No step decides repo visibility or gives the panel access to a private repository. |
| SUB-creds | 33 | 15 | "Do not commit credentials" | covered | §7 Quality (secret scan in pre-commit and CI); §11 | - |
| SUB-example | 33 | 15 | "a configuration example with placeholder values" | covered | §9 12:15 `.env.example` | - |
| SUB-nofreeze | 33 | 15 | "modifying source code, prompts, models, or other implementation" | covered | §1 row 8 (runtime UI actions, footer SHA and prompt hash); §11 | - |
| RC-1 | 33 | 15 | "A teammate can follow the README and start the application" | covered | §9 05:00 check; clean clones 21:00 and 05:30 | - |
| RC-2 | 33 | 15 | "R1-R6 are visible in the demo and the AI contribution is explainable" | covered | §10 08:00 judge walk; §6; §10 Q&A | - |
| RC-3 | 33 | 15 | "The eight baseline scenarios can be reproduced" | covered | §4 Scenario Lab; §12; Gates 2-3 | - |
| RC-4 | 33 | 15 | "Incidents, budgets and history survive refresh and restart" | partial | §7 Data; §4 (polling UI reads the store) | Same gap as S13-X3: no named Postgres volume and no restart check. |
| RC-5 | 33 | 15 | "The repository is accessible and the frozen commit is identifiable" | partial | §9 07:30; §1 row 8 | The frozen commit is identifiable (tag, written hash, footer SHA); repository access for judges is not planned. |
| RC-6 | 33 | 15 | "Every member can explain their contribution" | covered | §9 07:00 drill; §8 (ADR per owner) | - |
| EV-nottested | 33 | 14D | "a run labelled not tested is worth" | covered | §0 item 5 (label set includes 'not tested'); §2 02:00 rule | - |
| FAQ-real | 34 | 16 | "computed from real data your system holds, not hard-coded" | covered | §1 row 5; §3 rule 18 | - |
| FAQ-ladder | 34 | 16/R1 | "page at 14.4× sustained over a 1-hour and a 5-minute window together" | covered | §5 R1 (four tiers in config); §14.2; §3 rule 2 | - |
| FAQ-show | 34 | 16/R1 | "must show the thresholds you applied" | covered | §4 Observe card (burn ladder, both windows named) | - |
| FAQ-ticket | 34 | 16/R1 | "implement a ticket tier for the lower two, that is a reasonable design" | contradicted | §3 rule 2 (`part1`: 'tiers 2–4 are recorded as ticket decisions') | In the `part1` reading the plan makes the 6× tier a ticket; the FAQ treats all four tiers as paging and allows a ticket tier only for the two lowest (3× and 1×). |
| FAQ-anytier | 34 | 16/R1 | "tiers produces a visible, recorded decision rather than silence" | covered | §5 R1 ('always an event'); §3 rule 2 | - |
| FAQ-aistep | 34 | 16 | "at least one AI step must be present" | covered | §6; §0 item 4 (no chat box, `[model]` tags) | - |
| FAQ-override | 34 | 16/R2 | "A wrong attribution that the operator can see and override" | covered | §4 Attribute card (Confirm / Correct, recorded event); Gate 3 | - |
| FAQ-rev-human | 34 | 16/R4 | "not made by a human principal in the last 30 minutes" | covered | §3 rules 6, 7; Gate 2 | - |
| FAQ-rev-emerg | 34 | 16/R4 | "does not match the declared emergency pattern" | covered | §3 rule 7; Gate 2 | - |
| FAQ-rev-selfheal | 34 | 16/R4 | "is not owned by a self-healing controller" | covered | §3 rule 8; Gate 2 | - |
| FAQ-rev-idem | 34 | 16/R4 | "the action itself is idempotent and reversible" | partial | §5 R4 guard 'idempotency class' (Block 4); §4 Decide card shows reversibility | The chain has an idempotency-class guard; reversibility is only displayed on the plan, not checked by a guard. |
| FAQ-waits | 34 | 16/R4 | "Otherwise the platform proposes it and waits." | covered | §3 rule 8 (REQUIRE_APPROVAL) | - |
| FAQ-genuine | 34 | 16/R4 | "whether your refusal is genuine" | covered | §3 rule 8 (chain runs again in the worker); §12 unit test per guard; §3 rule 6 test | - |
| FAQ-synthetic | 34 | 16 | "Do not collect real personal, customer or production data." | covered | §14.5 (synthetic fixtures only) | - |
| FAQ-aifail | 34 | 16 | "The platform preserves the observations, shows the processing failure, and routes the incident to manual review." | covered | §3 rule 14; §4 header AI-unavailable banner | - |
| FAQ-close-verify | 34 | 16/R6 | "the incident must reach VERIFYING and record a verified recovery first" | covered | §5 R6; §3 rule 12 (refused closure recorded) | - |
| FAQ-close-burning | 34 | 16/R6 | "A human cannot mark an incident resolved while its indicator is still burning" | covered | §5 R6 (verification on the evaluator with a hold period) | - |
| FAQ-close-action | 34 | 16/R6 | "a successful action is not a recovery" | covered | §5 R12 (two verdicts); §3 rule 18 | - |
| FAQ-roles | 35 | 16 | "what the machine proposed, what the human confirmed, and what the system refused to do on its own" | covered | §4 Screen 1 (three tags, role switcher); §4 Roles | - |
| FAQ-observable | 35 | 16 | "behaviour under each scenario is observable and recorded" | covered | §0 item 5 Proof Board; §12 | - |
| A1-window | 36 | App A.1 | "at a steady 100 requests per second" | covered | §5 numbers (30,000 per 5 min; 259,200 budget) | - |
| A2-compact | 36 | App A.2 | "declares the columns once and stores each observation as an array in that order" | covered | §8 C (fixture loader); §9 12:15 forensics; Gate 1 | - |
| A2-id | 36 | App A.2 | "It is REQ- followed by the row's one-based position, zero-padded to five digits." | missing | §3 rule 13 mentions 'observation id' only | The loader spec never states the derived-id rule. |
| A2-ts | 36 | App A.2 | "It is an integer number of seconds after window.start, not an absolute time." | partial | §3 rule 6 ('Adapters convert with the same offset') | Rule 6 defines the clock and adapter offsets but not that a row's time is `window.start` plus the integer offset. |
| A3-Drows | 38 | App A.3 | "it holds the two retry attempts for every failed request" | covered | §3 rule 11; §5 numbers (D: 32,400) | - |
| A3-labels | 38 | App A.3/R1 | "the metrics as well as to the request observations" | covered | §5 R1 (both paths, compared); §3 rule 11; CP1 (metric rule for C: see A3-C) | - |
| A3-B | 38 | App A.3 | "so 181 / 25,920 = 0.7% can be computed from the metrics alone" | covered | §5 numbers (B, `part1`); CP1 | - |
| A3-Braw | 38 | App A.3 | "a platform can show what it would have reported without the exclusion" | covered | §4 Observe card (waterfall, leave-one-out SLIs); §5 numbers (B: 4,261) | - |
| A3-C | 38 | App A.3 | "as envoy_http_local_rate_limited, separate from the application" | partial | §5 numbers (C: 'Key on the RL flag / mesh_rejected, not on 429') | The plan keys shed traffic on the RL flag and `mesh_rejected` (rows, spans) and says 'not on 429', but names no metric-path series, where `status: 429` and `envoy_http_local_rate_limited` are the only signals. |
| A3-D | 38 | App A.3 | "the amplification factor of 3 is available from the metrics without walking the" | covered | §3 rule 11 (metric-path cross-check) | - |
| A3-both | 38 | App A.3/R1 | "A platform that can only read one of the two paths is not finished." | covered | §5 R1; CP1 ('Metric path too') | - |
| A4-count | 38 | App A.4/R1 | "and excluding requests the mesh rejected before the application saw them" | covered | §5 R1 (exclusions as Specification objects); Gate 1 | - |
| A4-142 | 38 | App A.4 | "Your platform should be able to reproduce 14.2% from either one." | covered | §5 numbers (A); §9 14:00 check | - |
| A5-B | 39 | App A.5 | "A platform that applies the exclusion sees 0.7%, a 7× burn, and does not page." | covered | §3 rule 2 (`part1` 7×, no page; `corrected` 0.7×) | - |
| A5-C | 39 | App A.5 | "These were shed by the local limiter and are not application failures." | covered | §5 numbers (C); §5 R1 | - |
| A5-D | 39 | App A.5 | "The user-visible rate is 4%; the internal attempt rate is 12%; the amplification factor is 3." | covered | §5 numbers (D); §3 rule 11 | - |
| A5-dont | 39 | App A.5 | "a platform that pattern-matches on REQ-00001 scores nothing" | covered | §1 row 5; §11 'Accidental hard-coding' | - |
| AB-cx | 39 | App B | "The upstream refused a connection because the configured connection-pool limit was" | covered | §14.1 (verified notes); §6 item 2 | - |
| AB-pending | 39 | App B | "indicator of the same root cause, not a separate failure" | covered | §3 rule 5 (one cause card, both fields); §5 numbers (A); §14.1 | - |
| AB-retryoverflow | 39 | App B | "A retry was refused because the retry limit was reached" | missing | none | `upstream_rq_retry_overflow` is not in the classifier or any signal list. |
| AB-pooloverflow | 39 | App B | "A downstream symptom of pool exhaustion, not its cause" | missing | none (§14.1 names only `upstream_rq_active_overflow`) | `upstream_cx_pool_overflow` is not in the plan. |
| AB-ratio | 39 | App B | "Retried attempts over total requests - the amplification factor is their ratio" | covered | §3 rule 11; §5 numbers (D) | - |
| AB-ratelimited | 39 | App B | "The mesh's local limiter shed this request; it is not an application failure" | partial | §5 numbers (C: RL flag / mesh_rejected); §14.1 RL row | `x-envoy-ratelimited` is never mentioned; the plan recognises shed traffic by the RL flag and `mesh_rejected` only, while A.5 puts this header on the base-fixture span. |
| AB-ejections | 39 | App B | "Hosts ejected by the mesh's outlier detection" | partial | §14.1 UH row | The classifier has the UH mode but does not read the `outlier_detection.ejections_active` series. |
| AB-permissive | 39 | App B | "Traffic on that path may travel without mutual TLS." | partial | §14.1 UF row ('Check TLS, PeerAuthentication') | PeerAuthentication appears only as a check under UF; PERMISSIVE mode is not a recognised signal (no baseline scenario uses it). |
| AB-selfheal | 39 | App B | "The controller reverts any out-of-band change to that object" | covered | §3 rules 8, 9; §5 R11 (reconciler) | - |
| AC-budget | 39 | App C | "so the budget is approximately 259,200 failed requests" | covered | §5 numbers (A) | - |
| AC-164 | 39 | App C | "which is 1.64% of the 30-day budget consumed in five minutes" | covered | §5 numbers (A) | - |
| AC-formula | 40 | App C | "burn rate = observed error rate / (1 - objective)" | covered | §5 R1; §5 numbers (A: 142×) | - |
| AC-page | 40 | App C | "142× exceeds the 14.4× page threshold, and it is sustained on the short window, so this is a page." | covered | §3 rule 2 (`part1` pages at 142×; `corrected` tier 1 at about 365 s, reading shown) | - |
| AC-7x | 40 | App C | "and no page would fire" | covered | §3 rule 2 | - |
| AC-state | 40 | App C | "you must state yours" | covered | §4 Observe card (objective, window, active reading) | - |
| AD-blast | 40 | App D | "The set of services, routes and journeys actually affected" | partial | §4 Decide card ('affected services and routes as a list'); §5 R3 | Journeys are not part of the plan's blast radius. |
| AD-emerg | 40 | App D | "A declared pattern in commit messages or change records that marks a change as" | covered | §3 rule 7 (message pattern or linked change record) | - |
