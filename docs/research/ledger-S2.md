Ledger S2: covers docs/PROBLEM.md pages 14-20 (Section 4.6 first-hour steps on page 14, Section 5 R1-R3, Section 6 R4-R6 and the completion boundary, Section 7 AI integration and human review, and the Section 8 "Record identity" paragraphs that start on page 20), checked against docs/planning/PLAN.md on 4 Dec 2026 (read-only cross-check).

Quotes are copied from single lines of PROBLEM.md. Rows: 131. covered 101, partial 27, missing 3, contradicted 0. Status is strict: "covered" needs a concrete mechanism in the plan and a gate/block that builds it.

| id | page | req | quote | status | plan ref | gap |
|---|---|---|---|---|---|---|
| FH-table | 14 | 4.6 | "Create a table with one row per request: timestamp, route, outcome, attempt number, canary flag, mesh-rejection flag." | covered | §2 Gate 1; §9 12:45 (row DTO) | - |
| FH-without | 14 | 4.6 | "the number you would have got without each exclusion" | covered | §4 Observe card (leave-one-out SLIs); §3 rule 11 | - |
| FH-burn2w | 14 | 4.6 | "From your indicator and the SLO, over a long window and a short window." | covered | §3 rules 1-2; §4 Observe card; §2 CP1 | - |
| FH-nohard | 14 | 4.6 | "the exclusions, the windows and the SLO should be values in configuration, not constants in code" | covered | §1 row 6; §5 R1; §2 Gate 1 | - |
| R1-every-svc | 14 | R1 | "The platform computes, for every service on the edge request path, the service level indicator defined in Decision 1" | partial | §5 R1; §4 Screen 2 services table | §5 R1 computes the SLI at `gateway-edge` only; the per-service table appears in §4 but no gate or block builds it. |
| R1-ex-canary | 14 | R1 | "excluding traffic matched by an active canary route" | covered | §5 R1; §5 numbers B; §2 Gate 1 | - |
| R1-ex-rl | 14 | R1 | "excluding requests rejected by the mesh's" | covered | §5 R1; §5 numbers C; §14.1 RL row | - |
| R1-ex-retry | 14 | R1 | "excluding retried attempts of a request that already counts as failed" | covered | §3 rule 11; §5 numbers D | - |
| R1-budget30 | 14 | R1 | "It maintains a 30-day error budget per service" | covered | §1 row 6 (budget derived on read); §5 numbers (259,200 budget) | - |
| R1-ladder | 14 | R1 | "rate using the multi-window multi-burn-rate ladder rather than a single window" | covered | §3 rule 1; §5 R1; §2 CP1 | - |
| R1-offpath | 14 | R1 | "notification-service, have no user-visible indicator to compute and are reported on internal metrics instead." | partial | §4 Screen 2 services table | The table only prints "internal metrics only"; which internal metrics are reported and which block builds the table are not stated. |
| R1-tiers4 | 14 | R1 | "This statement fixes the four tiers." | covered | §5 R1 (four-tier ladder, config); §14.2; §2 CP1 | - |
| R1-thr-shown | 14 | R1 | "the thresholds you applied" | partial | §4 Observe card; §5 R1 | Thresholds live in config, but no card is said to display the applied threshold factor for each tier. |
| R1-142 | 14 | R1 | "Tier 1 fires at 14.4×, so a 142× burn clears every tier." | covered | §3 rule 2 (`part1` reading; `corrected` explained); §5 numbers A | - |
| R1-show-excl | 15 | R1 | "it must show which exclusions it applied, how many requests each one removed," | covered | §4 Observe card (Exclusion Waterfall); §5 R1 | - |
| R1-loo | 15 | R1 | "and the indicator it would have computed without each exclusion" | covered | §4 Observe card; §3 rule 11 (leave-one-out per rule) | - |
| R1-cfg | 15 | R1 | "The objective, the budget window, the ladder thresholds and the exclusion rules must live in configuration, not in" | covered | §5 R1; §7 config/; §1 row 8 | - |
| R1-recompute | 15 | R1 | "decisions recompute from the same stored data, without a code change and without re-ingesting the telemetry." | covered | §1 row 6; §3 rule 13 (raw counts + config_version_id); §2 CP1 | - |
| R1-J1-ind | 15 | R1 | "See the current indicator, the error budget remaining, and the burn rate with both windows named." | covered | §4 Observe card; §2 Gate 1 | - (indicator part) |
| R1-J1-budget | 15 | R1 | "the error budget remaining" | partial | §4 Screen 2 services table ("budget left") | Budget remaining is only a column of the unscheduled Screen 2 table; the Observe card list omits it. |
| R1-J1-windows | 15 | R1 | "the burn rate with both windows named" | covered | §4 Observe card (both windows named); §2 CP1 | - |
| R1-J2-unch | 15 | R1 | "See that a canary failing 100% of its requests leaves the user-visible indicator essentially unchanged" | covered | §5 numbers B; §2 CP1 and Gate 3; §10 demo 0:15 | - |
| R1-J2-src | 15 | R1 | "see the canary identified as the source of the" | covered | §5 R1 (explain: "rollout = canary"); §3 rule 3 RoutingSubset | - |
| R1-J3 | 15 | R1 | "See the requests removed by each exclusion counted separately, with the indicator recomputed without each exclusion." | covered | §4 Observe card; §3 rule 11 | - |
| R1-J4-both | 15 | R1 | "See the burn rate computed from a long window and a short window together" | covered | §3 rule 1; §4 Observe card | - |
| R1-J4-single | 15 | R1 | "see a single-window rate shown beside it" | covered | §4 Observe card ("single-window rate beside it") | - |
| R1-J5 | 15 | R1 | "Change the objective or the window in configuration and see the burn rate and the tier decisions move accordingly" | covered | §4 Observe card (editable inline); §1 row 8; §2 CP1; §10 16:00 | - |
| R1-DONT-widget | 15 | R1 | "Do not present a dashboard widget's number as your indicator. Read the raw series and apply the exclusions yourself." | covered | §5 R1 (request rows and metric series) | - |
| R1-DONT-retry | 15 | R1 | "Do not treat a retried attempt as an" | covered | §3 rule 11 | - |
| R1-IN | 15 | R1 | "a series of requests, each with a timestamp, a route, a response outcome, an attempt number, and flags" | covered | §9 12:15 (fixture forensics), 12:45 (row DTO) | - |
| R2-trigger | 15 | R2 | "When an indicator crosses its threshold, the platform attributes a cause." | covered | §3 rule 1; §5 R2; §2 Gate 2 | - |
| R2-names5 | 15 | R2 | "An attributed cause names the control-plane object, the field within that object, its" | covered | §3 rule 3 ConfigChange; §3 rule 5 | - |
| R2-ev3 | 15 | R2 | "Every attribution links to concrete evidence: at least one metric series, at" | covered | §3 rule 4; §5 R9 | - |
| R2-modes4 | 15 | R2 | "upstream connection-pool overflow, host ejection, deadline exceeded, and a genuine" | covered | §5 R2 (classifier); §14.1 table (UO, UH, UT, no flag) | - |
| R2-limit | 15 | R2 | "It must also distinguish "the upstream failed" from "the upstream is rejecting us because of a limit we configured"." | covered | §14.1 (UO at source, no destination record); §5 R2 | - |
| R2-rl-header | 15 | R2 | "shedding is a separate case, because the limiter answers 429 rather than 503, and it carries the x-envoy-ratelimited header." | partial | §14.1 RL row; §5 numbers C | RL is a separate class keyed on the RL flag / `mesh_rejected`; the `x-envoy-ratelimited` header is never named as evidence. |
| R2-decline | 15 | R2 | "the platform must decline to attribute, say why, and request human review" | covered | §3 rule 3 (`Declined`); §3 rule 4 (downgrade, gaps); §2 Gate 2 | - |
| R2-nearest | 15 | R2 | "name the nearest service it recognises." | covered | §5 R2 (normalised labels, never name similarity) | - |
| R2-J1 | 16 | R2 | "an attribution that names the object, the field, the old value, the new value and the commit that changed it" | covered | §3 rules 3, 5; §4 Attribute card; §10 demo 0:40 | - |
| R2-J2 | 16 | R2 | "See the evidence links open the specific metric series, log line and trace span the claim rests on." | covered | §4 Attribute card (evidence chips open stored query and result); §5 R9 Gate 2 | - |
| R2-J3 | 16 | R2 | ""the upstream is overflowing its connection pool" from "the upstream is down", with the distinguishing metric named" | partial | §5 R10 ("discriminator named", Block 5); §14.1; §5 numbers A | Naming the discriminator is scheduled only in Block 5 (after 01:00) and the Attribute card has no distinguishing-metric field. |
| R2-J4 | 16 | R2 | "See the platform decline to attribute in a scenario where the evidence is genuinely insufficient, with the missing evidence named." | partial | §3 rules 3, 4 | The mechanism exists, but no gate, scenario or demo line names the scenario in which a decline is shown to judges. |
| R2-DONT-svc | 16 | R2 | "Do not name a service as the cause when the evidence points at a configuration object inside another team's service." | covered | §3 rule 3; §14.1 owner column | - |
| R2-DONT-corr | 16 | R2 | "evidence supports only a correlation - say "correlated with" and request review." | covered | §3 rule 4 | - |
| R2-IN | 16 | R2 | "the configuration repository's history for the candidate objects" | covered | §6 tools (`list_changes`, `get_config_diff`); §3 rule 6 | - |
| R3-svc-routes | 16 | R3 | "The platform determines which services, routes and user-visible journeys are affected" | covered | §4 Decide card; §5 R3; §2 Gate 2-3 | - (services and routes part) |
| R3-journeys | 16 | R3 | "user-visible journeys" | missing | - | The plan lists affected services and routes only; user-visible journeys are never mentioned. |
| R3-users | 16 | R3 | "how many users actually see a failure" | partial | §5 R3; §4 Decide card | The plan gives a user-visible error rate, not a count of user-visible failures / users affected. |
| R3-split | 16 | R3 | "It separates the internal error" | covered | §5 R3; §4 Decide card; §5 numbers D | - |
| R3-amp | 16 | R3 | "computes the retry amplification factor from observed counters" | covered | §5 R3 (retry numbers); §3 rule 11 (counter cross-check) | - |
| R3-once | 16 | R3 | "internally amplified failures are not charged to" | covered | §3 rule 11 | - |
| R3-sev | 16 | R3 | "based on measured impact and burn rate rather than on how loud the" | covered | §5 R3; §3 rule 1 | - |
| R3-J1-list | 16 | R3 | "See the affected set as a list of services and routes" | covered | §4 Decide card | - |
| R3-J1-count | 16 | R3 | "with the user-visible request count and the user-visible error rate" | partial | §4 Decide card | The Decide card lists error rates and retry numbers; the user-visible request count is not on it. |
| R3-J2-side | 16 | R3 | "See the internal error rate and the user-visible error rate side by side" | covered | §4 Decide card; §5 numbers D; §2 Gate 3 | - |
| R3-J2-counters | 16 | R3 | "with the retry amplification factor and the counters it was derived from" | partial | §4 Decide card; §3 rule 11 | The factor is shown; the source counters are used in a cross-check but are not said to be displayed. |
| R3-J3 | 16 | R3 | "a single crashed pod among six healthy replicas produce a SEV-2 with the pod named, not a SEV-1 that pages" | covered | §3 rule 1; §3 rule 3 WorkloadHealth; §2 Gate 3 (E) | - |
| R3-J4-sev1 | 16 | R3 | "See a SEV-1 assigned when the burn rate crosses the page threshold" | covered | §3 rules 1-2 | - |
| R3-J4-thr | 16 | R3 | "with the threshold shown" | partial | §4 Decide card ("severity and reason") | Same gap as R1-thr-shown: the page threshold is not said to be displayed next to the severity. |
| R3-DONT-retry | 17 | R3 | "Do not charge internally retried failures to the error budget as separate user-visible failures." | covered | §3 rule 11 | - |
| R3-DONT-loud | 17 | R3 | "Do not raise severity because a service logged a large number of" | covered | §5 R3 (severity from measured impact and tier) | - |
| R3-DONT-widen | 17 | R3 | "services that merely share a namespace, a team or a dependency in the other direction" | covered | §5 R3 (call direction only) | - |
| R3-IN | 17 | R3 | "the request series and the retry counters for the window, and the dependency graph between services" | covered | §6 tools (`get_dependency_graph`); §3 rule 11 | - |
| R4-ladder-src | 17 | R4 | "Actions are drawn from an ordered ladder, and each proposal names the ladder level it sits at" | covered | §5 R4; §4 Decide card | - |
| R4-levels7 | 17 | R4 | "circuit-break, fall back, roll back, quarantine, or escalate to a human." | covered | §5 R4 (same seven levels) | - |
| R4-class3 | 17 | R4 | "an idempotency class (idempotent, non-idempotent or irreversible), a reversibility assessment, and a blast" | covered | §4 Decide card; §5 R5 | - |
| R4-autocond | 17 | R4 | "Only actions that are idempotent, reversible and not targeting a recent human or emergency change may proceed without human approval" | partial | §5 R4 guard list; §3 rule 8; §6 Autonomy L3 | The guard chain has no reversibility guard, and the idempotency-class guard is only built in Block 4. |
| R4-held | 17 | R4 | "else is held for approval with the reason stated." | covered | §3 rule 8 (`REQUIRE_APPROVAL(reason)`) | - |
| R4-selfheal | 17 | R4 | "changed, the proposal must be held with an explanation, not executed." | covered | §3 rules 8, 9; §2 Gate 2 | - |
| R4-J1 | 17 | R4 | "See the proposed plan with the ladder level named on each action, ordered least to most invasive." | covered | §4 Decide card; §5 R4 | - |
| R4-J2 | 17 | R4 | "See a non-idempotent action held with the approval requirement and the reason." | partial | §5 R4 (idempotency-class guard, Block 4) | No scenario, gate or demo line shows a non-idempotent action being held; the guard is Block 4 only. |
| R4-J3 | 17 | R4 | "refuse to act on a mesh object while a self-healing controller owns it, naming the controller and the conflict" | covered | §3 rules 8, 9; §2 Gate 2-3 (G); §10 22:00 | - |
| R4-J4 | 17 | R4 | "See a plan that refuses to roll back a change made by a human minutes ago, and states why." | covered | §3 rules 6, 7; §2 Gate 2-3 (F) | - |
| R4-DONT-restart | 17 | R4 | "Do not offer a plan whose first step is "restart the service that looks broken"." | covered | §5 R4 (no restart on the ladder); §3 rule 14 (out-of-policy action = Invalid); §14.1 | - |
| R4-DONT-prev | 17 | R4 | "Do not treat an action as safe because a previous run of it succeeded." | partial | §3 rule 8 (chain runs at plan time and as worker precondition) | The chain re-runs per action, but no rule or test states that prior success is never an input to the safety classification. |
| R4-DONT-norev | 17 | R4 | "propose an action that has no reversibility assessment." | covered | §4 Decide card; §6 tools (`propose_plan` schema-validated) | - |
| R4-IN | 17 | R4 | "Required input: the attribution from R2 and the blast radius from R3." | covered | §7 pipeline stages; §2 Gate 2 order | - |
| R5-exec | 17 | R5 | "The platform executes approved remediations." | covered | §5 R5; §2 Gate 2 | - |
| R5-idem | 17 | R5 | "replaying the same request must not apply the side effect twice" | covered | §3 rule 10 | - |
| R5-record | 17 | R5 | "execution must be recorded with the action, the actor, the timestamp, the evidence that justified it and the outcome." | partial | §5 R5 ("Audit event with before/after values"); §3 rule 12 | The audit event is specified with before/after values only; actor, justifying evidence IDs and outcome are not listed as fields. |
| R5-30min | 17 | R5 | "human principal within the last 30 minutes, or one whose commit message matches the declared emergency pattern." | covered | §3 rule 7; §3 rule 6 | - |
| R5-observe | 17 | R5 | "the platform must observe the indicator returning to its target before it" | covered | §5 R6; §5 R12; §4 Verify card | - |
| R5-J1 | 18 | R5 | "Watch an approved rollback execute and appear in the audit trail with its evidence." | partial | §2 Gate 2; §4 History tab; §5 R5 | Execution and the History tab are gated, but the action's audit event is not said to carry its evidence (see R5-record). |
| R5-J2-noeffect | 18 | R5 | "Watch the same action submitted twice and see the second submission have no additional effect" | covered | §3 rule 10; §10 demo 1:15 | - |
| R5-J2-recorded | 18 | R5 | "with the replay recorded rather than silently dropped" | covered | §3 rule 10 (`action_replayed`) | - |
| R5-J3 | 18 | R5 | "Watch the platform refuse to revert a recent human change, with the author and the age of the change shown." | covered | §0 item 3; §3 rules 6, 7; §10 22:00 (F) | - |
| R5-J4 | 18 | R5 | "Watch a recovery that did not restore the indicator leave the incident open rather than closed." | covered | §3 rules 12, 18; §2 Gate 3 (H) | - |
| R5-DONT-unappr | 18 | R5 | "Do not execute an unapproved non-idempotent action." | covered | §3 rule 8 (approval hash, re-checked in the worker) | - |
| R5-DONT-resolve | 18 | R5 | "Do not mark an incident resolved on the success of an action rather than on the recovery of the indicator." | covered | §5 R6, R12; §6 tools (no tool can mark resolved) | - |
| R5-DONT-history | 18 | R5 | "Do not lose the prior history when an action is applied." | covered | §7 Event Sourcing (append-only events) | - |
| R5-IN | 18 | R5 | "Required input: an approved plan from R4 and a target indicator." | covered | §3 rule 8; §5 R6 | - |
| R6-8 | 18 | R6 | "Against the eight baseline scenarios in Section 13, driven by the fixtures in Appendix A" | partial | §2 Gate 2 (A), Gate 3 (B, E-H; C, D on Observe/Decide) | Only A is gated to run the complete chain to closure; the plan does not state the terminal state expected for each of B-H, and fixtures were not available when it was written. |
| R6-chain | 18 | R6 | "the incident closed with the recovery recorded and" | covered | §2 Gate 2 | - |
| R6-budget | 18 | R6 | "the error budget consumption stated" | covered | §2 Gate 2; §5 R6 | - |
| R6-fail-esc | 18 | R6 | "A second run, in which the remediation itself fails, must escalate rather than loop." | covered | §3 rule 12; §5 R6; §2 Gate 3 (H) | - |
| R6-survive | 18 | R6 | "If the monitored service is down, the platform's own status and history must remain readable," | partial | §5 R6 (one clause) | Stated as a clause only: no scenario, step or test defines how the monitored service is taken down and what the judge then sees. |
| R6-J1 | 18 | R6 | "Watch the full chain run end to end on an injected fault, from injection to closure." | covered | §2 Gate 2; §4 Scenario Lab | - |
| R6-J2 | 18 | R6 | "Watch a failed remediation escalate with the evidence bundle, rather than retrying indefinitely." | covered | §5 R6; §3 rule 12 | - |
| R6-J3 | 18 | R6 | "Watch the platform keep serving its own status and history while the monitored service is completely down." | partial | §5 R6 (one clause) | Same gap as R6-survive: no demo step or test for "monitored service completely down" (the R17 kill test stops our own API, not the monitored service). |
| R6-J4 | 18 | R6 | "See the error budget consumption for the incident recorded alongside the closure." | covered | §2 Gate 2; §5 R6 | - |
| R6-DONT-close | 18 | R6 | "Do not close an incident whose indicator has not recovered." | covered | §5 R6; §3 rule 12 (refused closure recorded) | - |
| R6-DONT-inj | 18 | R6 | "Do not treat a failed injection as a failed platform - the platform must report the fault it is watching." | missing | - | The plan never says how a run reports the fault it is watching separately from platform health (for example an injection that produces no fault, or a fault that takes the service down). |
| R6-DONT-hist | 18 | R6 | "Do not discard the prior incident history when a new fault is injected." | covered | §3 rule 13 (run isolation, `recurrence_of`) | - |
| R6-IN | 18 | R6 | "Required input: the fault-injection harness and the eight baseline scenarios." | covered | §4 Scenario Lab; §8 owner B (scenario test harness); §3 rule 18 | - |
| CB-all6 | 18 | 6 | "All six capabilities are required." | covered | §2 Gates 1-3 (R1-R6 by `cp2`) | - |
| CB-static | 18 | 6 | "A static screen, a notebook alone, or a chatbot that cannot drive the observe → attribute" | covered | §1 row 7 (no chat box); §4 | - |
| AI-logs | 19 | 7 | "Reading unstructured logs and matching them to mesh failure modes." | partial | §6 "What only the model does" item 2 | Active only when flags are absent (`part1` fixtures); no gate builds it and no screen location is given. |
| AI-diff | 19 | 7 | "Reading a configuration diff and reasoning about intent." | partial | §6 item 1; §4 Attribute card; §10 demo 0:40 | Mechanism is concrete, but no gate in §2 or §9 names the intent reading or the AI-intent guard; "surrounding discussion" is not an input. |
| AI-owner | 19 | 7 | "Correlating a trace to the right owner." | partial | §6 item 3; §5 R2 | One line; no screen location, no gate, and §5 R2 says entity matching is done in code by normalised labels. |
| AI-narr | 19 | 7 | "Producing the operator-facing causal narrative with calibrated uncertainty." | partial | §6 item 4 | "Operator narrative with stated unknowns" has no card in §4 and no gate. |
| AI-notcoding | 19 | 7 | "Using an AI coding assistant during development does not, by itself, demonstrate AI integration in the application." | covered | §6 (in-app agent); §0 item 4 | - |
| AI-nochat | 19 | 7 | "A general chat interface that can answer questions about the incident but cannot drive the workflow" | covered | §1 row 7 | - |
| AI-fig4-fallback | 19 | 7 | "one is the fallback when the model is unavailable, the other is" | covered | §3 rule 14; §2 Block 4 (fault adapter) | - |
| AI-fig4-refuse | 19 | 7 | "the refusal to act on its own." | covered | §6 (agent never writes incident state; policy guardrail); §3 rule 8 | - |
| AI-show-ev | 19 | 7 | "The evidence supporting an important suggestion, linkable back to the metric series, log line or trace span it came from" | covered | §4 Attribute card; §5 R9 | - |
| AI-show-unres | 20 | 7 | "Any unresolved information, stated plainly" | covered | §4 Attribute card (unknowns); §3 rule 4 (`gaps`) | - |
| AI-show-correct | 20 | 7 | "A way for the operator to correct the suggestion before confirming the decision, with the correction recorded" | covered | §4 Attribute card (Confirm / Correct); §2 Gate 3 | - |
| AI-show-status | 20 | 7 | "A clear status when AI processing is unavailable or unsuccessful, with the original input preserved" | covered | §3 rule 14; §4 header (AI-unavailable banner); §2 Block 4 | - |
| AI-conf-review | 20 | 7 | "If the model cannot confidently interpret the evidence, preserve the input and mark the record for manual review." | covered | §3 rules 4, 14; §6 item 1 (`ambiguous` adds a hold) | - |
| AI-conf-pct | 20 | 7 | "an invented percentage as a calibrated probability, and do not present a language model's stated confidence as a probability" | partial | §6 (categorical `intent_reading`); §5 R14 | The plan shows no percentage, but never states the rule; the repo default in AGENTS.md ("Include `confidence`") could put a model-stated number on screen. |
| AI-explain | 20 | 7 | "Identify the model or service you used, what it takes as input, what it produces, and where rules rather than" | covered | §10 Q&A answers; §4 `[rule]` / `[model]` tags | - |
| AI-limit | 20 | 7 | "limitation and how the application handles it" | covered | §6 `docs/AI_LIMITATIONS.md`; §10 Q&A | - |
| AI-fallback | 20 | 7 | "workflow that do not need a language model, but the fallback does not replace demonstrating the AI component." | covered | §6 Provider (live model for judges, one project reserved, no cassette) | - |
| AI-outage | 20 | 7 | "If an external service fails during judging, explain the" | covered | §6 Provider (designed path shown); §11 row 3 | - |
| S8-many | 20 | 8 | "Several observations support one incident, and one observation may support several candidate incidents." | missing | - | The `evidence` table's shape is not given; nothing says one observation can be linked to several incidents. |
| S8-same | 20 | 8 | "Two observations of different entities with similar values are separate observations, even" | covered | §3 rule 13 (unique key on run_id + observation id) | - |
| S8-preserve | 20 | 8 | "Linking never removes, rewrites or re-timestamps an observation, and it never" | partial | §3 rule 13; §7 Data; §14.3 (time shift keeps original time) | No statement or test that observations are immutable once linked. |
| S8-evlinks | 20 | 8 | "discards the evidence links the incident already carries." | partial | §7 Event Sourcing; §3 rule 12 (reopen) | Events are append-only, but nothing says evidence links survive re-attribution, correction or reopen. |
| S8-rev | 20 | 8 | "A configuration revision linked as the cause of an incident remains in the repository history with its" | covered | §5 R11 (revert is a new commit through a PR); §14.4 | - |
| S8-unknown | 20 | 8 | "An unknown service, mesh object, repository path or incident identifier must never be silently converted into a valid one." | covered | §7 Data (unknown identifiers → 404, never substituted); §5 R2 | - |
| S8-unknown-review | 20 | 8 | "record that referenced it stays in manual review." | partial | §7 Data; §3 rule 14 | 404 and `Invalid(guardrail)` reject the unknown ID, but the plan does not say the referencing record is reported as unknown and kept in NEEDS_REVIEW. |
