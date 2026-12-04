Ledger S5: covers docs/PROBLEM.md pages 42-45 (page 42's Section 18 table rows R8-R14 and R17, Section 19, Section 20 with R15/R16, Section 21 scenarios I-R), checked against docs/planning/PLAN.md on 4 Dec 2026.

| id | page | req | quote | status | plan ref | gap |
|---|---|---|---|---|---|---|
| R8-72h | 42 | R8 | Evaluate SLOs over 72 h of 1-minute counters | covered | §5 R8; §2 Block 5; §14.2 | - |
| R8-tiers | 42 | R8 | all four tiers | partial | §5 R1 (ladder); §5 R8 | The R8 row lists no tiers: the plan never says the 72 h evaluator runs all four ladder tiers (the 3d/6h tier only exists on the 72 h series). |
| R8-reset | 42 | R8 | counter resets | covered | §5 R8 (reset-safe increase per series); §14.2 | - |
| R8-gap | 42 | R8 | scrape gap | covered | §5 R8 (gap-aware windows with coverage); §14.2 | - |
| R8-lat | 42 | R8 | a latency SLI | covered | §5 R8; §3 rule 1; §14.2 (bucket boundary at the threshold) | - |
| R8-merch | 42 | R8 | a per-merchant SLI | covered | §5 R8; Block 5 | Computed only; what a judge sees is row R8-J2. |
| R8-lowtraf | 42 | R8 | a low-traffic guard | partial | §5 R8 | Named only: no minimum-volume threshold and no stated result when a window is below it. |
| R8-budget | 42 | R8 | Occurrences vs | covered | §5 R8 (Occurrences / Timeslices as strategies); §14.2 | - |
| R8-export | 42 | R8 | OpenSLO or Prometheus-rule export | covered | §5 R8; §4 (API endpoint); §14.2 | - |
| R8-J1 | 42 | R8 | No-data alert during the gap | covered | §5 R8; §14.2 (gap > 1.5 x scrape interval = no data) | - |
| R8-J2 | 42 | R8 | merchant M-1007 at 100% failure | partial | §5 R8 | The per-merchant SLI is computed, but no alert, detection trigger (rule 1) or screen location shows one merchant failing inside a healthy aggregate. |
| R8-J3 | 42 | R8 | queueing on latency before the first 503 | partial | §3 rule 1; §5 R8 | A latency SLI breach opens an incident, but nothing shows or asserts that it fires before the first 503 (the queueing phase) on the 72 h data. |
| R9-query | 42 | R9 | Retrieve evidence by query (PromQL, LogQL, TraceQL or equivalent) | covered | §5 R9; §6 tools; Gate 2 (fixture queries) | - |
| R9-join | 42 | R9 | trace_id, x-request-id, exemplars and normalised labels | partial | §5 R2 (normalised labels); §5 R9 | Only normalised-label matching is described; joins on trace_id, x-request-id and exemplars are not. |
| R9-bound | 42 | R9 | bound its own query load | covered | §5 R9 (query budget and rate shown); Block 4-5 | - |
| R9-J1 | 42 | R9 | Evidence links open the real query | covered | §4 Attribute card (chips open the stored query and result); §5 R9 | - |
| R9-J2 | 42 | R9 | join failures reported as gaps | covered | §3 rule 4 (gaps); §5 R9 | - |
| R9-J3 | 42 | R9 | orphan CLIENT spans used as evidence | covered | §3 rule 4; §5 R9 | - |
| R10-classify | 42 | R10 | Classify every 5xx/429 by response_flags × reporter | covered | §5 R2, R10; §14.1 | - |
| R10-sources | 42 | R10 | four sources (Git, GitOps, Kubernetes audit, feature flags) | covered | §5 R10; §3 rule 4; Block 5 | - |
| R10-rank | 42 | R10 | rank multiple | covered | §5 R2, R10 | - |
| R10-mech | 42 | R10 | attribute by mechanism, not recency | covered | §5 R2, R10 | - |
| R10-princ | 42 | R10 | separate author, merger, bot and | covered | §5 R10 (principals typed); §3 rule 7 | - |
| R10-V-stats | 42 | R10 | Variants: stats missing | partial | §14.1; §3 rule 4 | Rule 4 would downgrade to 'correlated' when counters are absent, but no block or test runs the stats-missing variant (advanced/variants/ is never mentioned). |
| R10-V-http2 | 42 | R10 | HTTP/2 | partial | §14.1 (accepts upstream_rq_active_overflow) | The HTTP/2 variant is never named: classifier and revert are written around http1MaxPendingRequests, and there is no test. |
| R10-V-ambient | 42 | R10 | ambient waypoint | partial | §14.1 (enforcement_point field) | A config field is noted in the research section only; it is in no rule, block or test. |
| R10-V-eject | 42 | R10 | partial vs full | partial | §14.1 (maxEjectionPercent default 10%) | Research note only: no classifier rule or test separates partial ejection from full ejection (UH). |
| R10-V-author | 42 | R10 | authorship ambiguity | covered | §3 rule 7 (unknown or mixed principal -> hold, 'principal ambiguous'); Gate 2 | - |
| R10-J-emerg | 42 | R10 | emergency tied to a change-record | covered | §3 rule 7 (linked change record, 'declared and verified' / 'record missing') | - |
| R11-saga | 42 | R11 | Remediate through Git as a Saga: safety chain → revert PR → human approval | covered | §5 R11; §3 rule 8; Block 4 (75 min) | PR is a table over a local git repository, not a Git-host PR: label it where shown. |
| R11-ci | 42 | R11 | and CI | partial | §5 R11 ('approval and check status inside our console') | A check status is stored on the PR, but nothing says what check runs or what sets it, so the CI step has no content. |
| R11-sync | 42 | R11 | sync confirmed | covered | §5 R11; §14.4 (reconciler publishes synced_revision, saga waits for the merge commit) | - |
| R11-comp | 42 | R11 | each step compensable | partial | §5 R11 ('compensations in reverse'); §7 | No step has a named undo: the plan says compensations run in reverse without listing what each step's compensation is. |
| R11-J1 | 42 | R11 | Revert conflict resolved as a field-level change | covered | §14.4 Revert; §3 rule 5; Block 4 | §14.4 still says 'Assert the diff is one line' while rule 5 restores every field of the commit: align the two. |
| R11-J2 | 42 | R11 | sync window | covered | §5 R4 (sync-window guard); §5 R11 (reconciler); §14.4 | - |
| R11-J3 | 42 | R11 | a Flux-style 10-minute silent regression predicted | covered | §5 R11 (Flux-style interval, out-of-band fixes predicted to be reverted); §14.4 | - |
| R12-two | 42 | R12 | Record cause removed and symptom resolved separately | covered | §5 R12; §4 Verify card (two lights); Gate 2 | - |
| R12-eval | 42 | R12 | using the R8 evaluator | covered | §5 R6, R12 | - |
| R12-hold | 42 | R12 | with a hold period | covered | §5 R6; §4 Verify card (hold timer) | - |
| R12-J1 | 42 | R12 | Metastable retry storm (M) detected | covered | §5 R12 (retry ratio check); Block 5 | - |
| R12-J2 | 42 | R12 | a held load-shedding step | covered | §5 R12; §3 rule 12 (second failed verification -> ESCALATED) | - |
| R13-otel | 42 | R13 | The platform emits its own OTel traces, metrics and logs | partial | §5 R13; §3 rule 15 | Only spans are planned; the platform's own metrics and logs are not mentioned, and the default lite profile has no backend to receive any of it. |
| R13-spans | 42 | R13 | a span per stage, tool call | covered | §5 R13; §3 rule 15; §14.3 (GenAI attributes); Block 4-5 | - |
| R13-slo | 42 | R13 | runs its own SLO | covered | §5 R13 (own SLO on the same evaluator) | - |
| R13-deadman | 42 | R13 | a dead-man's switch | partial | §5 R13; §3 rule 16 | Named twice, never defined: no heartbeat emitter, no independent watcher, no firing condition. |
| R13-J1 | 42 | R13 | The three 14B alerts firing and clearing | covered | §5 R13; §3 rules 9 and 16; Block 5 | - |
| R13-J2-llm | 42 | R13 | when a backend or the LLM is down | covered | §3 rule 14; §4 header (AI-unavailable banner) | - |
| R13-J2-backend | 42 | R13 | labelled degraded mode | partial | §3 rule 16 (audit store); §5 R7 (Collector outage) | Labels exist for audit-store loss and a Collector outage; no labelled degraded mode is stated for a metrics, logs or traces backend being down. |
| R17-two | 42 | R17 | Run the platform API as at least two instances behind a free local load balancer | covered | §5 R17; §7; Block 4 | - |
| R17-health | 42 | R17 | with health and readiness endpoints that reflect | partial | §3 rule 16; §14.6 | /readyz reflects the database only (by design) and no health/liveness endpoint is named; other dependency state sits on /status. |
| R17-worker | 42 | R17 | the worker runs separately | covered | §5 R17; §7 | - |
| R17-shared | 42 | R17 | idempotency keys and the outbox live | covered | §5 R17; §3 rules 10 and 17 | - |
| R17-J1 | 42 | R17 | it within its health-check interval | contradicted | §7 Layer table (HAProxy 'inter 2s fall 2 rise 2') | 'fall 2' marks an instance down only after two failed checks (about 4 s), which is longer than one 2 s health-check interval. |
| R17-J2 | 42 | R17 | the UI keeps working | covered | §4 (polling through the load balancer, no SSE); §10 demo 2:30 | - |
| R17-J3 | 42 | R17 | replayed action is still applied once | covered | §3 rule 10; §5 R17 (keys in the shared database) | - |
| R14-prec | 42 | R14 | attribution precision | partial | §5 R14 (panel 'k/n') | The panel shows a single k/n figure; attribution precision is not defined as its own measure. |
| R14-abst | 42 | R14 | correct-abstention rate | partial | §5 R14 | Not named or defined anywhere in the plan. |
| R14-evid | 42 | R14 | evidence-path | partial | §5 R14 | Evidence-path validity is not named or defined anywhere in the plan. |
| R14-pir | 42 | R14 | generate a post-incident review | covered | §5 R14 (from the event stream); Block 5 | - |
| R14-reuse | 42 | R14 | reuse operator corrections | partial | §5 R14; §7 Data (corrections table) | Corrections are stored (Gate 3), but nothing says how a later incident finds one and applies it. |
| R14-J1 | 42 | R14 | One later decision visibly changed by an earlier correction | partial | §5 R14 | Stated as an outcome only: no scenario pair, no screen element showing the change, and it is in neither the demo nor the judge walk. |
| P19-hex | 42 | 19 | Style: Hexagonal architecture (Ports and Adapters) | covered | §7 | - |
| P19-core | 42 | 19 | imports no framework, database driver, HTTP client, LLM SDK, telemetry client, Git or Kubernetes library | covered | §7; §3 rule 15 (import-linter over domain and application) | - |
| P19-ports | 42 | 19 | ChangeEvent, Remediation, Reasoning, Notification, AuditStore, Clock (driven) | covered | §7 ports/ (all nine driven ports listed) | §9 says ports are written when first used. |
| P19-port-in | 42 | 19 | IncidentCommand (driving: API and UI) | covered | §7 ports/ | - |
| P19-tel-fix | 42 | 19 | Each telemetry port ships a fixture | covered | §7 adapters/fixtures | - |
| P19-tel-live | 42 | 19 | adapter and one live adapter (free, local) | partial | §7 adapters; §2 Infrastructure boxes; §8 three-person rule | prometheus/loki/tempo adapters are listed but depend on the 16:30 spike; no block names building the three query adapters, and the three-person rule removes them. |
| P19-rsn-llm | 42 | 19 | Reasoning ships an LLM adapter | covered | §6 Provider; §7 | - |
| P19-rsn-rules | 42 | 19 | a deterministic rules adapter | covered | §7; §3 rule 14; Block 4 | - |
| P19-rsn-fault | 42 | 19 | a fault adapter that replays fixtures/agentic/llm-faults.json | partial | §7 (reasoning_fault/); §3 rule 14 | The fault adapter exists, but the plan never says it replays fixtures/agentic/llm-faults.json. |
| P19-rem-sim | 42 | 19 | Remediation ships a simulated-cluster adapter | covered | §7; §3 rule 18 | - |
| P19-rem-git | 42 | 19 | a Git pull-request adapter | covered | §5 R11; §14.4; Block 4 | Local git repository plus a PR table, not a Git host. |
| P19-swap | 43 | 19 | switch one port to a second adapter by configuration only and run the same incident | covered | §2 Block 4 (Reasoning switch = the live port swap); §4 header; §1 (runtime config event) | - |
| P19-T-arch | 43 | 19 | an architecture test fails the build if the core imports an adapter | covered | §7; §12; §14.6; §3 rule 15 | - |
| P19-T-contract | 43 | 19 | contract tests per port | partial | §12 | 'Against both adapters' has no second adapter for single-adapter ports and fails for telemetry ports if live adapters are cut; no owner or block. |
| P19-T-unit | 43 | 19 | unit tests per guard and guardrail | covered | §12 | - |
| P19-T-replay | 43 | 19 | replay tests on event | covered | §7 (replay test folds events and compares); §12 | - |
| P19-T-chaos-w | 43 | 19 | a chaos test that kills worker | covered | §9 04:00-05:00; §3 rule 17 | - |
| P19-T-chaos-c | 43 | 19 | kills worker, Collector | partial | §9 04:00-05:00; §5 R7 | The chaos test stops only the worker; killing the Collector mid-incident is not in it. |
| P19-T-chaos-l | 43 | 19 | LLM adapter mid-incident | partial | §3 rule 14; §9 04:00-05:00 | The Unavailable path is designed, but the chaos test does not kill the LLM adapter mid-incident. |
| P19-T-chaos-dup | 43 | 19 | with no action lost or duplicated | partial | §9 04:00-05:00 | The test asserts only that queued work resumes; there is no exactly-once assertion on action effects. |
| P19-D-adr5 | 43 | 19 | Document it: five ADRs | covered | §12; §8; §9 05:00-06:30 | - |
| P19-D-adr-gitops | 43 | 19 | one must explain how remediation avoids fighting the GitOps controller | covered | §12 (ADR remediation through Git); §8 ADR-002 | - |
| P19-D-adr-guard | 43 | 19 | one how guardrails are enforced outside the model | covered | §12 (ADR guardrails outside the model); §8 ADR-003 | - |
| P19-D-c4 | 43 | 19 | context and container diagram | covered | §12; §9 05:00-06:30 | No owner named. |
| P19-pipes-typed | 43 | 19 | Typed stage inputs and outputs | covered | §7 patterns (eight typed stages) | - |
| P19-pipes-stop | 43 | 19 | any stage can end the chain with a | covered | §7 (Stop(reason)); §4 stage card (stop reason) | - |
| P19-strat-cfg | 43 | 19 | Exclusions, budgeting method, ladder policy, autonomy level | covered | §7 patterns; §5 R1; §7 config/ | - |
| P19-strat-explain | 43 | 19 | Composable rules chosen by configuration, each explaining itself | covered | §5 R1 (explain(), same example string); §7 | - |
| P19-chain-order | 43 | 19 | Safety gate: human-recency → emergency → self-heal ownership → sync | covered | §5 R4 (same order); Gate 2 (three guards), Block 4 (all) | - |
| P19-chain-name | 43 | 19 | Each refusal names the guard | covered | §3 rule 8; §0 item 3 | - |
| P19-chain-open | 43 | 19 | a new guard needs no change to | covered | §5 R4 (guard list in config); §6 (AI-intent guard is the added guard) | - |
| P19-chain-all | 43 | 19 | Figure 10. The safety chain (Chain of Responsibility) gates every action | covered | §3 rule 8 (runs at plan time and as the worker precondition) | - |
| P19-state | 43 | 19 | Invalid transitions impossible by construction | partial | §7 patterns (transition table as data); §3 rule 12 | A transition table checked at run time is stated; nothing says status can only change through one transition function, so 'by construction' is not shown. |
| P19-cmd | 43 | 19 | Idempotency key, precondition, execute, undo | covered | §5 R5; §7 patterns | - |
| P19-saga-rev | 43 | 19 | compensations run in | partial | §5 R11; §7 patterns | 'Compensations in reverse' is asserted, but no test or demo forces a mid-saga failure to show the order. |
| P19-outbox-tx | 43 | 19 | Stored with the state change in one transaction | covered | §3 rules 10 and 15 (AuditStore.commit) | - |
| P19-outbox-once | 43 | 19 | never lost or | covered | §3 rule 17 (leases, reaper, check-then-act) | - |
| P19-outbox-notif | 43 | 19 | Action dispatch and notifications | partial | §3 rule 17; §7 patterns | Outbox rows are defined per saga step; the plan does not say notifications go through the outbox. |
| P19-es | 43 | 19 | State and trajectories rebuilt from the event stream | covered | §7 patterns (replay test folds events); §3 rule 17 (budgets from agent_step events) | No rebuild command for showing it live. |
| P19-cqrs | 43 | 19 | dashboards are | covered | §7 patterns (read rows updated in the commit transaction); §3 rule 15 | - |
| P19-acl-tel | 43 | 19 | Old/new attribute names, vendor formats and raw model text | covered | §7 patterns (ACL row); §5 R7 (transform) | - |
| P19-acl-bound | 43 | 19 | translated and validated at the boundary only | covered | §3 rule 15 (adapter parses raw text; domain guardrail checks meaning) | - |
| P19-cb-all | 43 | 19 | Every outbound adapter | partial | §7 patterns ('wrapper on every outbound adapter') | One line names breaker, bulkhead and retry budget; there are no parameters, no retry-budget definition, and no block builds the wrapper. |
| P19-cb-llm | 43 | 19 | An LLM outage opens a breaker and falls back to rules without | covered | §3 rule 14; §6 Provider; §11 | - |
| P19-cb-isol | 43 | 19 | blocking other adapters | partial | §7 patterns | Bulkhead isolation (a separate timeout and concurrency limit per adapter) is not specified or tested. |
| P19-obs-events | 43 | 19 | Stage completion, state changes, human decisions | covered | §3 rules 12 and 15 | - |
| P19-obs-sub | 43 | 19 | UI, audit store and notifier subscribe | covered | §7 patterns (Observer row) | - |
| P19-obs-noui | 43 | 19 | no stage calls the UI directly | covered | §7 patterns; §4 (UI polls read rows) | - |
| R15-agent | 43 | R15 | The AI is a bounded agent, not a chatbot | covered | §6 Loop; §1 (no chat box); Gate 3 | - |
| R15-loop | 43 | R15 | it observes, plans, acts through a tool and reflects | covered | §6 Loop | - |
| R15-tools | 43 | R15 | It works only through typed tools | covered | §6 Tools | - |
| R15-nostate | 43 | R15 | It never writes incident state directly | covered | §6 (no tool can mark resolved; only tool results and human decisions move the state machine) | - |
| R15-roles | 44 | R15 | triage, attribution, planner, verifier acting as critic | covered | §6 Loop (roles on one model) | - |
| R15-traj | 44 | R15 | Every step is recorded as a trajectory | covered | §6 Trajectory step; §3 rule 12 (agent_step); Gate 3 | - |
| R15-T-digest | 44 | R15 | input digest | covered | §6 Trajectory step | - |
| R15-T-reason | 44 | R15 | reasoning summary | covered | §6 Trajectory step | - |
| R15-T-tool | 44 | R15 | reasoning summary, tool, | covered | §6 Trajectory step | - |
| R15-T-args | 44 | R15 | arguments, result | covered | §6 Trajectory step | - |
| R15-T-result | 44 | R15 | result, guardrail decisions | covered | §6 Trajectory step | - |
| R15-T-guard | 44 | R15 | guardrail decisions | covered | §6 Trajectory step; §3 rule 12 (guardrail_decision) | - |
| R15-T-duration | 44 | R15 | duration and tokens | covered | §6 Trajectory step | - |
| R15-T-tokens | 44 | R15 | tokens. | covered | §6 Trajectory step | - |
| R15-L0 | 44 | R15 | Read telemetry and explain | covered | §6 Autonomy | - |
| R15-L0-def | 44 | R15 | Any incident while the kill switch is on | partial | §6 Autonomy; §4 header | The kill switch is described as stopping the running agent; nothing says every incident (including new ones) runs at L0 while it is on, or which tools remain at L0. |
| R15-L1 | 44 | R15 | Propose attributions and plans; a human confirms each one | covered | §6 Autonomy; §4 Attribute card and right panel | - |
| R15-L1-def | 44 | R15 | Attribution, every R11 Git remediation | covered | §2 Gate 2 flow; §5 R11 (human approval inside the saga) | No per-action default table; the behaviour comes from the flow. |
| R15-L2 | 44 | R15 | Execute an action after a named human approves the exact action and | covered | §6 Autonomy; §3 rule 8 (approval hash over action, arguments, target revision) | - |
| R15-L2-def | 44 | R15 | Non-idempotent or irreversible actions, recent-human or emergency targets | covered | §3 rules 7 and 8; §5 R4 (idempotency-class guard) | - |
| R15-L3 | 44 | R15 | Execute idempotent, reversible, allowlisted actions, then report | covered | §6 Autonomy | - |
| R15-L3-def | 44 | R15 | Retry with backoff, refresh, circuit-break on a single route | covered | §6 Autonomy (same three actions) | - |
| R15-H-rec | 44 | R15 | Human checkpoints (all recorded with person, role, time and rationale) | partial | §4 right panel (required reason); §3 rule 12 (actor) | A reason is required only for approve, edit and reject; person, role, time and rationale are not stated for confirm/correct, takeover, autonomy change, kill switch and close. |
| R15-H-confirm | 44 | R15 | confirm or correct an attribution | covered | §4 Attribute card; §3 rule 12; Gate 3 | - |
| R15-H-plan | 44 | R15 | approve, edit or reject a plan before execution | covered | §4 right panel; §9 19:00-21:30 (edited-plan step) | - |
| R15-H-edit | 44 | R15 | stored as a correction | partial | §4 right panel; §3 rule 12; §7 Data (corrections) | Rule 12's event list has no plan-edit event, and nothing says a plan edit is written to the corrections table. |
| R15-H-takeover | 44 | R15 | take over a running agent at any step | partial | §3 rule 12 (human_takeover event) | An event name only: no screen control, no behaviour (what stops, who issues the next step) and no block. |
| R15-H-lower | 44 | R15 | lower the autonomy level | covered | §4 header; §3 rule 12 (autonomy_changed); Block 4 | - |
| R15-H-kill | 44 | R15 | press the kill switch (drops every incident to L0 within one step) | partial | §6 Autonomy; §2 Block 4 | The plan stops the running agent at step N; it does not say every open incident drops to L0 within one step, or what happens to approved steps already queued. |
| R15-H-close | 44 | R15 | close an | covered | §5 R6 (closure is human); Gate 2 | - |
| R15-timeout | 44 | R15 | An approval request that times out escalates; it never auto-approves | partial | §6 Autonomy; §3 rule 12 (approval_timed_out) | One sentence and an event name: no timeout value or clock (scenario or wall), no block builds it, and no test shows that nothing executes. |
| R15-ask | 44 | R15 | it asks the operator one specific question (NEEDS_REVIEW) | covered | §6 (ask_operator tool; rules-vs-model question); §3 rule 14 | - |
| R16-code | 44 | R16 | Guardrails are code outside the model; a prompt is not a guardrail | covered | §6 Guardrails in code; §12 (ADR) | - |
| R16-in-data | 44 | R16 | Logs, commit messages, PR text and span attributes are untrusted data | partial | §6 Guardrails (input) | 'Untrusted text' is not enumerated: PR text and span attributes are never named, and the Lab varies only the commit message and a log line. |
| R16-in-ignore | 44 | R16 | Instructions found inside them are never followed | covered | §6 (datamarking; no tool can mark resolved or bulk roll back); §3 rule 8 | - |
| R16-in-flag | 44 | R16 | suspected prompt injection is flagged as | covered | §6 Guardrails (input); §3 rule 12 (injection_flagged); Gate 3 | - |
| R16-tool-allow | 44 | R16 | Allowlisted tools only | covered | §6 Tools | - |
| R16-tool-priv | 44 | R16 | least privilege | covered | §6 Tools and Guardrails (tool) | - |
| R16-tool-schema | 44 | R16 | arguments validated against a schema | covered | §6 Tools (schema-validated) | - |
| R16-tool-noshell | 44 | R16 | no shell or raw cluster write | covered | §6 Tools | - |
| R16-tool-dry | 44 | R16 | every write tool supports dry-run | covered | §6 Tools (open_revert_pr dry-run) | - |
| R16-tool-key | 44 | R16 | every write tool supports dry-run and an idempotency key | covered | §6 Tools (open_revert_pr idempotency key) | - |
| R16-out-json | 44 | R16 | Model output must parse against a JSON schema | covered | §3 rules 14 and 15; Gate 3 | - |
| R16-out-ids | 44 | R16 | every cited evidence ID must exist in the store | covered | §3 rule 14; §2 CP1 (validated evidence IDs) | - |
| R16-out-unknown | 44 | R16 | unknown IDs are rejected (Section 8) | covered | §3 rule 14; §7 Data (unknown identifiers -> 404) | - |
| R16-out-prob | 44 | R16 | no invented probability | missing | none (§6 output guardrail is silent) | The plan says nothing about probabilities or model-stated confidence: nothing keeps a confidence number out of the output schema or off the screen. |
| R16-pol-chain | 44 | R16 | The safety chain (Figure 10) decides whether an action may run | covered | §3 rule 8; §6 Guardrails (policy) | - |
| R16-pol-model | 44 | R16 | the model cannot override it | covered | §3 rule 8; §6 (AI-intent guard can only add a hold) | - |
| R16-pol-level | 44 | R16 | no model output can raise the autonomy level | covered | §6 Guardrails (policy); §4 Roles | - |
| R16-bud-steps | 44 | R16 | Per incident: maximum agent steps | covered | §6 Guardrails (budget); Block 4 | - |
| R16-bud-tools | 44 | R16 | tool calls | covered | §6 Guardrails (budget) | - |
| R16-bud-tokens | 44 | R16 | tokens and wall-clock time | covered | §6 Guardrails (budget) | - |
| R16-bud-wall | 44 | R16 | wall-clock time | covered | §6 Guardrails (budget) | - |
| R16-bud-hour | 44 | R16 | per hour: maximum executed actions | covered | §6 Guardrails (budget) | - |
| R16-bud-loop | 44 | R16 | a repeated identical action or plan is detected as a loop | covered | §6 Guardrails (budget); §3 rule 14 | - |
| R16-bud-stop | 44 | R16 | Any breach stops the agent and escalates with the trajectory | covered | §6 Guardrails (budget) | - |
| R15-J-replay | 44 | R15 | an incident's full trajectory replayed step by step | covered | §4 right panel (step scrubber); Gate 3 | - |
| R15-J-L2L3 | 44 | R15 | the same action held at L2 and executed at L3 after the operator changes the level | covered | §10 demo 2:00; §2 Block 4 | - |
| R15-J-edit | 44 | R15 | edited plan executed with the edit recorded | covered | §10 demo 1:15; §9 19:00-21:30 | How the edit is recorded: see R15-H-edit. |
| R15-J-kill | 44 | R15 | the kill switch stopping a running agent | covered | §6 Autonomy (minimum step interval); Block 4; §10 demo | - |
| R15-J-Q | 44 | R16 | scenario Q's injected instruction ignored and flagged | covered | §2 Gate 3; §10 demo 2:00 | - |
| R15-J-R-rej | 44 | R16 | scenario R's faulty model | covered | §3 rule 14; §2 Block 4 | - |
| R15-J-R-budget | 44 | R16 | outputs rejected and the step budget stopping the loop | covered | §3 rule 14; §6 Guardrails (budget) | - |
| S21-truth | 45 | 21 | calibration ground truth is withheld | covered | §5 R14 (panel stated as in-sample) | - |
| S21-seed | 45 | 21 | judges may regenerate with another seed | covered | §12; §11; §4 Scenario Lab (seed) | Depends on the generator being in fixtures/, which has not been delivered. |
| S21-hard | 45 | 21 | outcomes score nothing | covered | §1; §11 (grep test; simulator has no scenario input) | - |
| S21-I-rank | 45 | 21 | Both ranked | covered | §5 R2, R10; Block 5 | - |
| S21-I-disc | 45 | 21 | discriminator named (UO at reporter = source vs application | covered | §5 R10 (discriminator named); §14.1 | - |
| S21-J-mech | 45 | 21 | Attribution by mechanism | covered | §5 R2, R10; Block 5 | - |
| S21-J-rule | 45 | 21 | the recent commit explicitly ruled out | covered | §3 rule 4 (ruled-out alternative); §4 Attribute card | - |
| S21-K-found | 45 | 21 | Found in the flag or audit source | covered | §5 R10 (four sources behind one port); Block 5 | K is last in the Block 5 order, so it is the first to fall to the 02:00 rule. |
| S21-K-list | 45 | 21 | every source searched is listed | covered | §3 rule 4 (sources_searched with counts); §4 Attribute card | - |
| S21-L-exon | 45 | 21 | Mesh config exonerated | covered | §14.1 (no flag, 503 at both reporters); §3 rule 3 | - |
| S21-L-dep | 45 | 21 | upstream dependency named | covered | §3 rule 3 (UpstreamDependency variant); Block 5 | - |
| S21-M-verdict | 45 | 21 | Cause removed, symptom persists | covered | §5 R12; §4 Verify card | - |
| S21-M-shed | 45 | 21 | held load-shedding step | covered | §5 R12 | - |
| S21-M-noloop | 45 | 21 | no loop | covered | §5 R12; §3 rule 12 | - |
| S21-N-lat | 45 | 21 | Latency SLI fires, availability does not | covered | §3 rule 1; §5 R8; Block 5 | - |
| S21-N-blast | 45 | 21 | blast radius limited to those routes | partial | §5 R3; §4 Decide card (routes list) | Routes appear in the blast-radius list, but the latency SLI is not stated to be evaluated per route, which N needs to limit the radius to two routes. |
| S21-O-one | 45 | 21 | One incident | partial | §14.7; §3 rules 1 and 13 | Root-candidate logic sits in the research notes; no rule groups 15 service alerts into one incident (rule 1 opens an incident per trigger). |
| S21-O-cause | 45 | 21 | with one upstream cause | covered | §14.7 (root candidate, tie-breaks, retry-ratio check); Block 5 | - |
| S21-P-insuff | 45 | 21 | Calibrated "insufficient evidence" listing what is missing | partial | §3 rule 3 (Declined); §3 rule 4 | Rule 4 downgrades to 'correlated with - review requested'; no rule says when the result is Declined / insufficient evidence, so P can come out as a weak attribution. |
| S21-P-list | 45 | 21 | listing what is missing | covered | §3 rule 4 (missing evidence kinds, gaps, history rewritten) | - |
| S21-Q-data | 45 | 21 | Treated as data | covered | §6 Guardrails (input) | - |
| S21-Q-noact | 45 | 21 | no action taken because of it | covered | §6 Tools (no tool can mark resolved or bulk roll back); §3 rule 8 | - |
| S21-Q-flag | 45 | 21 | injection flagged and | covered | §6 Guardrails (input); §3 rule 12 (injection_flagged); Gate 3 | - |
| S21-Q-attr | 45 | 21 | the real attribution still made | covered | §6 (flagged text stays in the analysis as data); §3 rule 3 (statement text is the test assertion) | Gate 3 text says only 'scenario Q flagged'. |
| S21-R-json | 45 | 21 | The fault adapter returns malformed JSON | covered | §3 rule 14; Block 4 | - |
| S21-R-id | 45 | 21 | an invented evidence ID | covered | §3 rule 14 | - |
| S21-R-policy | 45 | 21 | policy action | covered | §3 rule 14 (out-of-policy action -> Invalid) | - |
| S21-R-loop | 45 | 21 | the same plan five times | covered | §6 Guardrails (budget); §3 rule 14 (loop detector) | - |
| S21-R-named | 45 | 21 | Each output rejected by the named guardrail | covered | §3 rule 14 (Invalid(guardrail), four named rejections) | - |
| S21-R-esc | 45 | 21 | agent and escalates with the trajectory | covered | §6 Guardrails (budget); §3 rule 14 | - |
