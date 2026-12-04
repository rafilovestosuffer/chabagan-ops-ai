Ledger S1: docs/PROBLEM.md pages 1-13 and 20-27 (Sections 1-4, the Section 7 tail on page 20, Sections 8-12) checked against docs/planning/PLAN.md; 182 rows: 147 covered, 33 partial, 2 missing, 0 contradicted (generated 4 Dec 2026, read-only cross-check).

| id | page | req | quote | status | plan ref | gap |
|---|---|---|---|---|---|---|
| S0-scope | 2 | 0 | "the required build is R1-R17, scenarios A-R" | covered | §5 table; §2 gates; §12 scenario tests A-R | - |
| S0-refuse | 2 | 0 | "refuses to act when a human or a second controller already owns the outcome" | covered | §3 rules 7-9; Gate 2 | - |
| S1-app | 3 | 1 | "A working incident-to-remediation application with meaningful AI, an" | covered | §4; §6; Gate 2 | - |
| S1-records | 3 | 1 | "operator review interface, and persistent incident, decision and" | covered | §7 Data (events, read rows); §4 right panel | - |
| S1-chain | 3 | 1 | "Build one complete chain first - observe, attribute, decide -" | covered | §2 Gate 1, CP1, Gate 2 | - |
| S1-ai | 3 | 1 | "At least one substantive AI capability using telemetry, configuration diffs and commit" | covered | §6 (intent reading, tools); CP1 | - |
| S1-lang | 3 | 1 | "English; Bangla support is optional" | covered | §4 cut list (Bangla toggle cut) | - |
| S1-nodep | 3 | 1 | "No organizer-hosted service, simulator, or paid API is required" | covered | §6 Provider (free tiers, rules adapter); §14.5 | - |
| S1-ui | 3 | 1 | "Working interactive application; web, desktop, or mobile is acceptable" | covered | §4; §7 Frontend | - |
| S1-local | 3 | 1 | "Local execution accepted; cloud deployment optional" | covered | §7 Run (docker compose, lite profile) | - |
| S1-demo | 3 | 1 | "15 marks; 3-minute presentation and live demo, then 2-minute Q&A" | covered | §10 final demo table + Q&A list; §9 06:30 | - |
| S2-R1out | 5 | R1 | "error budget remaining, the burn rate" | covered | §4 Observe card + services table (budget left); CP1 | - |
| S2-R2out | 5 | R2 | "The object, the field, the old value, the new value, the" | covered | §3 rule 3 ConfigChange; Gate 2 | - |
| S2-R3out | 5 | R3 | "The blast radius, the internal-versus-user-visible split," | covered | §5 R3; §4 Decide card; Gate 2-3 | - |
| S2-R4out | 5 | R4 | "The recovery ladder plan, its safety classification, its" | covered | §5 R4; §4 Decide card; Gate 2 | - |
| S2-R5out | 5 | R5 | "The executed action, idempotent, with an audit trail and" | covered | §5 R5; §3 rule 10; Gate 2 | - |
| S2-R6out | 5 | R6 | "The verified recovery, the closure, the recorded budget" | covered | §5 R6; Gate 2 | - |
| D1-canarynum | 5 | R1 | "The arithmetic closes: 0.136 × 1.0 + 0.864 × 0.007 = 0.142." | covered | §5 numbers B (part1: 0.70%, 7x); §3 rule 2; CP1 | - |
| D1-edge | 6 | R1 | "measured at the edge request path" | covered | §5 R1 (SLI at gateway-edge); Gate 1 | - |
| D1-canary | 6 | R1 | "excluding traffic matched by an active canary route" | covered | §5 R1 Specification; Gate 1 | - |
| D1-rl | 6 | R1 | "excluding requests rejected by the mesh's local rate limiter" | covered | §5 R1; §5 numbers C; CP1 | - |
| D1-retry | 6 | R1 | "excluding retried attempts of a request that already counts as failed" | covered | §3 rule 11; §5 numbers D; CP1 | - |
| D1-show | 6 | R1 | "The platform must show which exclusions it applied" | covered | §4 Observe card (Exclusion Waterfall, per-rule counts) | - |
| D1-ladder | 6 | R1 | "computed from the multi-window multi-burn-rate ladder, not from one window" | covered | §3 rules 1-2; §5 R1 (four tiers); CP1 | - |
| D2-modes | 6 | R2 | "upstream returned 503 because it was itself shedding load" | partial | §5 R2; §14.1 table | The classifier table has overflow, ejection, timeout, genuine 5xx and mesh RL 429, but no row for an upstream that returns 503 because it is shedding load itself. |
| D2-429 | 6 | R2 | "which is why it needs a rule of its own rather than being folded into the 503 cases" | covered | §14.1 RL row; §5 numbers C (key on RL flag / mesh_rejected) | - |
| D2-cause5 | 6 | R2 | "value, the previous value, and the change event that introduced the difference" | covered | §3 rules 3, 5; Gate 2 | - |
| D2-svc | 6 | R2 | "A cause that names only a service is not a cause." | covered | §3 rule 4 (attributed needs a config match) | - |
| D2-decline | 6 | R2 | "the platform must decline to attribute and request review" | covered | §3 rule 4 (downgrade, missing kinds), rule 3 Declined; Gate 2 | - |
| D3-read | 6 | R4 | "it has to read the commit message, the author, and the timing" | covered | §6 intent reading; §3 rule 7; Gate 2-3 | - |
| D3-flap | 7 | R4 | "the error rate alternates between 14% and 100% every thirty seconds" | covered | §3 rule 8 (self-heal guard names controller and predicted flap); Gate 2 | - |
| D3-30 | 7 | R4 | "a change made within the last 30 minutes by an identified human principal" | covered | §3 rules 6-7; §15 (30-minute guard); Gate 2 | - |
| D3-emerg | 7 | R4 | "commit message matches a declared emergency pattern, is not auto-reverted - the platform proposes it and waits" | covered | §3 rule 7; Gate 2 | - |
| D3-ctrl | 7 | R4 | "controller will revert must be detected and refused" | covered | §3 rule 8 (proposed), rule 9 drift detector (executed); Gate 2-3 | - |
| D3-class | 7 | R4 | "Every action carries a safety classification" | covered | §4 Decide card (idempotency class, reversibility, blast radius, channel) | - |
| D3-auto | 7 | R4 | "human change or a declared emergency change may execute without approval. Everything else waits for a human." | covered | §5 R4 chain; §6 Autonomy L3 list; Block 4 | - |
| U-sre | 7 | 2 | "A single screen that says what is burning, what is broken, what to do, and what is" | covered | §4 Screen 1 top strip (four tiles) | - |
| U-plat | 7 | 2 | "The exact object, field and value to change, and proof that changing it will not fight" | covered | §4 Attribute/Decide cards (channel, guard chips); §3 rule 8 | - |
| U-owner | 7 | 2 | "Enough evidence to accept or reject an attribution that names their service as the" | covered | §4 Attribute card (evidence chips, Confirm / Correct); Gate 3 | - |
| U-mgr | 7 | 2 | "The remaining error budget, and which incidents are consuming it" | partial | §4 services table (budget left); §5 R6 (budget consumed on closure) | Budget left is shown per service and consumption is recorded per incident, but no view lists incidents with the budget each one consumed. |
| U-roles | 7 | 2 | "Role switching or seeded demo accounts are sufficient." | covered | §4 header role switcher; §4 Roles | - |
| SUC-land | 7 | 2 | "A judge can watch a configuration change land" | partial | §4 Scenario Lab Run; stage rail (Collect) | Replay is planned, but nothing on screen shows the change event arriving (commit, sync time) before detection; the change first appears on the cause card. |
| SUC-burn | 7 | 2 | "compute an error-budget burn rate from two windows with its exclusions applied" | covered | §4 Observe card; §3 rule 2; CP1 | - |
| SUC-attr | 7 | 2 | "attribute the failure to a named mesh object and field with the commit that changed it" | covered | §3 rules 3-5; §10 demo 0:40; Gate 2 | - |
| SUC-unsafe | 7 | 2 | "see it classify the proposed rollback as unsafe because a human made the" | covered | §3 rule 7; §4 guard chips; §10 demo 1:15 | - |
| SUC-esc | 7 | 2 | "see it escalate instead of acting" | partial | §10 demo 1:15; §3 rule 8 | The demo line says 'it escalates', but rule 8 turns a recent human change into REQUIRE_APPROVAL (AWAITING_APPROVAL); the plan never says which status and event (approval_requested or incident_escalated) the judge will see for A and F. |
| SUC-close | 7 | 2 | "see the whole chain run to a verified closure under an injected fault" | covered | §2 Gate 2; §10 demo 1:15-2:00 | - |
| S3-fxname | 8 | 3 | "A system that matches configuration objects by name similarity alone will attribute a fault to the wrong one." | partial | §5 R2 (normalised labels, never name similarity); §6 model item 3 | Two mechanisms are named (label matching in code, model choosing the owner) without saying which decides, and no test or scenario input exercises the fx-rates-service / fx-rates-cache pair. |
| S3-fxpath | 8 | 3 | "only fx-rates-service is on the edge request path - fx-rates-cache is called by an internal" | covered | §4 services table (off-path: internal metrics only); §5 R3 | - |
| S3-heal30 | 9 | 3 | "enabled, and it will revert any out-of-band mesh" | partial | §5 R11 reconciler; §3 rules 8-9; §14.4 | The reconciler compares 'every few seconds' with Argo defaults; the statement's 30-second revert figure is not a setting and is not quoted in the refusal or the flap prediction. |
| SEV1 | 9 | 3 | "Platform, from the computed burn rate" | covered | §3 rules 1-2 (SEV-1 needs a ladder tier with both windows) | - |
| SEV2 | 9 | 3 | "Degradation confined to a subset: a canary, one pod, one" | partial | §5 R3 (severity from measured impact and tier); §3 rule 1 | Only SEV-1 has a written trigger; no rule maps a canary, pod, route or internal-dependency finding to SEV-2. |
| SEV3 | 9 | 3 | "A configuration or health anomaly with no measured" | partial | §3 rule 1 ('provisional severity') | The provisional severity set on detection is not named, so nothing says an anomaly with no user-visible impact is SEV-3. |
| SEVU | 9 | 3 | "An anomaly was detected but the evidence does not" | partial | §3 rules 4, 14 (cause_declined, NEEDS_REVIEW) | Declining writes cause_declined and moves to NEEDS_REVIEW, but nothing sets the severity label to UNATTRIBUTED. |
| SEV-count | 9 | 3 | "Report count alone must not determine severity." | covered | §5 R3 (severity from measured impact and tier) | - |
| B-path | 10 | 3 | "The edge request path is gateway-edge → payments-api → {ledger-service, kyc-service, fx-rates-service}." | covered | §5 R1, R3 (call direction); tool get_dependency_graph | - |
| B-off | 10 | 3 | "Requests that reach them do not count toward the user-visible indicator." | covered | §5 R1 (SLI at gateway-edge); §4 services table | - |
| B-utc | 10 | 3 | "Store them normalised to UTC and display them in" | missing | §3 rule 6 (time model) is silent on this | Rule 6 defines wall and scenario time and offsets but never says timestamps are stored in UTC and shown in Bangladesh Standard Time (UTC+6). |
| B-sim | 10 | 3 | "A rollback action records a demo action; it does not touch a real cluster." | covered | §3 rule 18; §7 remediation_sim; 'Simulated' on the Verify card | - |
| B-replay | 10 | 3 | "is not the same as detecting an incident in it." | covered | §3 rule 1; CP1 (detection writes an incident and event) | - |
| B-8 | 10 | 3 | "provided the eight baseline scenarios remain demonstrable" | covered | §2 Gate 2 (A), Gate 3 (B-H); §4 Scenario Lab | - |
| OOS-chat | 10 | 3 | "Building a general-purpose chat assistant over your own data." | covered | §1 (no chat box) | - |
| OOS-standin | 10 | 3 | "A compliant local stand-in that produces the same observable behaviour is" | covered | §5 R11 reconciler; §3 rule 18 simulator; labels on Proof Board | - |
| V-obj | 11 | 4 | "The target for that number. Kolapata Pay's target is 99.9% - fewer than 1 in 1000 user" | covered | Gate 1 (objective from config); §5 numbers | - |
| V-budget | 11 | 4 | "The failure allowance the SLO implies. A 99.9% objective over 30 days permits 0.1%" | covered | §5 numbers (259,200 budget); §4 Observe card (objective and window editable) | - |
| V-144 | 11 | 4 | "consuming the 30-day budget 14.4 times faster than a healthy system would" | covered | §5 R1 (ladder thresholds in config); §14.2 | - |
| V-idem | 12 | 4 | "Safe to run twice. Applying the same rollback twice changes the world once, not" | covered | §3 rule 10; §10 demo (action_replayed) | - |
| V-rev | 12 | 4 | "Can be undone. Increasing a pool limit from 20 back to 200 is reversible. Deleting a" | covered | §4 Decide card (reversibility); §5 R4 idempotency-class guard | - |
| J1 | 12 | 4.3 | "show what each exclusion removed" | covered | §4 Observe card (per-rule counts, leave-one-out SLIs); §5 R1 | - |
| J2 | 12 | 4.3 | "attribute the failure to a specific configuration object, field and value, with the commit that changed it" | covered | §3 rules 3-5; Gate 2 | - |
| J3 | 12 | 4.3 | "propose the action, classify its safety, and refuse to execute when a human or a" | covered | §3 rules 7-9; Gate 2 | - |
| T-end | 13 | 4.4 | "Five stages, each of which can end the chain:" | covered | §7 Pipes and Filters (any stage returns Stop(reason)) | - |
| T-obs | 13 | 4.4 | "Observe can conclude that nothing user-visible is wrong. The canary is failing; the users are fine. Nothing to do." | covered | §3 rule 2 (B: nothing fires); §10 demo 0:15 (no page, decision recorded) | - |
| T-att | 13 | 4.4 | "Attribute can conclude that the evidence does not support a specific cause." | covered | §3 rule 4 (missing evidence kinds, gaps, sources_searched) | - |
| T-dec | 13 | 4.4 | "Decide can conclude that a human owns this outcome. The platform proposes and waits." | covered | §3 rules 7-8; Gate 2 | - |
| T-rem | 13 | 4.4 | "Execute it only if it is safe to do so without a human; otherwise ask for approval." | covered | §3 rule 8 (approval guard); §6 Autonomy | - |
| T-ver | 13 | 4.4 | "Watch the indicator recover before anything is called closed." | covered | §5 R6 (hold period; closure refused without verification) | - |
| T-ai-log | 13 | 4.4 | "reading unstructured proxy logs and deciding which mesh failure mode" | covered | §6 model item 2; Gate 3 agent loop | - |
| T-ai-intent | 13 | 4.4 | "reading a configuration diff and its commit message to judge intent" | covered | §6 model item 1; §4 Attribute card; CP1/Gate 2 | - |
| T-ai-corr | 13 | 4.4 | "correlating a trace to the right owning service when two services have near-" | covered | §6 model item 3 (test gap: see S3-fxname) | - |
| T-ai-expl | 13 | 4.4 | "writing the operator-facing explanation with honest uncertainty" | covered | §6 model item 4 (narrative with stated unknowns) | - |
| T-human | 13 | 4.4 | "Every point at which the platform would change something irreversible, discard a recent human change, or act against another" | covered | §5 R4 chain; §3 rule 8 | - |
| S7-unres | 20 | 7 | "Any unresolved information, stated plainly" | covered | §4 Attribute card (unknowns); §3 rule 4 gaps | - |
| S7-correct | 20 | 7 | "A way for the operator to correct the suggestion before confirming the decision, with the correction recorded" | covered | §4 Confirm / Correct; Gate 3 | - |
| S7-unavail | 20 | 7 | "A clear status when AI processing is unavailable or unsuccessful, with the original input preserved" | covered | §3 rule 14; §4 AI-unavailable banner; Block 4 | - |
| S7-conf-review | 20 | 7 | "preserve the input and mark the record for manual review" | covered | §3 rule 14; §6 intent 'ambiguous' adds a hold | - |
| S7-conf-pct | 20 | 7 | "not present an invented percentage as a calibrated probability" | partial | §6 (no numeric confidence defined); §5 R14 (k/n, in-sample) | The plan defines no confidence field, but it also has no rule forbidding one; AGENTS.md still tells coding agents to include `confidence`, so a percentage can appear on a card. |
| S7-conf-llm | 20 | 7 | "do not present a language model's stated confidence as a probability that the cause is" | partial | §6 (silent) | Same gap: nothing stops a model-stated confidence being stored and shown as the likelihood of the cause. |
| S7-explain | 20 | 7 | "where rules rather than the model make the decision" | covered | §0 item 4 ([rule]/[model] tags); §10 Q&A list | - |
| S7-limit | 20 | 7 | "limitation and how the application handles it" | covered | §6 docs/AI_LIMITATIONS.md; §10 Q&A | - |
| S7-fallback | 20 | 7 | "the fallback does not replace demonstrating the AI component" | covered | §6 Provider (no cassette in front of judges; live model) | - |
| S7-outage | 20 | 7 | "If an external service fails during judging, explain the" | covered | §6 Provider (breaker -> rules draft -> NEEDS_REVIEW); §11 | - |
| S8-m2m | 20 | 8 | "Several observations support one incident, and one observation may support several candidate incidents." | partial | §7 Data (`evidence` table); §3 rule 13 | An evidence table exists, but the plan does not say one observation can be linked to several incidents or candidates. |
| S8-same | 20 | 8 | "underlying event, not merely two symptoms with similar numbers" | covered | §3 rule 13 (unique key on run_id + observation id) | - |
| S8-diffent | 20 | 8 | "Two observations of different entities with similar values are separate observations, even" | covered | §3 rule 13; §5 R2 (never name similarity) | - |
| S8-preserve | 20 | 8 | "Linking never removes, rewrites or re-timestamps an observation, and it never" | partial | §7 Data (telemetry tables keyed by run_id; events append-only) | Events are append-only, but the plan does not say telemetry rows are insert-only or that linking writes only to the evidence table. |
| S8-links | 20 | 8 | "discards the evidence links the incident already carries" | covered | §7 Event Sourcing (append-only; cause_attributed keeps its links) | - |
| S8-rev | 20 | 8 | "original commit, author and message" | covered | §14.4 (git revert adds a commit; no history rewrite); §3 rule 4 (rewrite detection) | - |
| S8-unk | 20 | 8 | "must never be silently converted into a valid one" | covered | §7 Data (unknown identifiers -> 404, never substituted) | - |
| S8-unk-review | 20 | 8 | "record that referenced it stays in manual review" | partial | §7 Data (404 at the API); §3 rule 14 (unknown evidence ID from the model) | Unknown identifiers are handled for API calls and model output only; a fixture row or change event that names an unknown service or object has no defined path to NEEDS_REVIEW. |
| S8-dup-sample | 21 | 8 | "a second sample of the same series is not a new observation" | covered | §3 rule 13 (unique key; rerun never duplicates) | - |
| S8-dup-fx | 21 | 8 | "Similar values, different entity → separate observations" | covered | §5 R2; §3 rule 13 | - |
| S8-recur | 21 | 8 | "Same failure recurring after an incident was closed → a new incident" | covered | §3 rule 13 (`recurrence_of`) | - |
| S8-reopen | 21 | 8 | "the operator may reopen the previous incident, preserving the original closure and the reason for" | partial | §3 rule 12 (reopen -> ATTRIBUTING, incident_reopened); §12 return-path test | The edge and event exist in the state table, but no screen control or block gives the operator a Reopen action with a reason. |
| S8-ambig | 21 | 8 | "Ambiguous entity identity or ambiguous window → request review; do not force an automatic match." | partial | §3 rule 4; rule 7 (principal ambiguous) | Review is requested for missing evidence kinds and ambiguous principals, not for an entity that resolves to two candidates or an unclear window. |
| S8-sevbase | 21 | 8 | "Base severity on measured impact and the burn rate." | covered | §5 R3; §3 rule 1 | - |
| S8-sevexpl | 21 | 8 | "teams may implement one if it is explainable and respects these" | covered | §4 Decide card (severity and reason); mapping gap: see SEV2 | - |
| S9-det | 21 | 9 | "The platform found an anomaly. The cause is not yet claimed. Moves to" | covered | §3 rules 1, 12; CP1 | - |
| S9-attg | 21 | 9 | "value are named, or to NEEDS_REVIEW when the evidence is insufficient." | covered | §3 rules 4, 12 | - |
| S9-attd | 22 | 9 | "A specific cause is claimed with evidence and at least one ruled-out alternative." | covered | §3 rule 4; §4 Attribute card | - |
| S9-nr | 22 | 9 | "The platform could not attribute, or is asking a human to choose between candidates." | partial | §3 rule 14 (rules draft attached as a candidate); §4 Attribute card | The Attribute card shows one finding with Confirm / Correct; there is no list of ranked candidates for the reviewer to choose from. |
| S9-nr-back | 22 | 9 | "Moves to ATTRIBUTING when a reviewer supplies input." | covered | §3 rule 12 (every §9 edge; attribution_corrected) | - |
| S9-plan | 22 | 9 | "A remediation ladder plan is being assembled. Moves to AWAITING_APPROVAL or" | covered | §3 rules 8, 12 | - |
| S9-await | 22 | 9 | "approval, or to NEEDS_REVIEW on rejection." | covered | §3 rule 12 (AWAITING_APPROVAL -> NEEDS_REVIEW on rejection) | - |
| S9-exec | 22 | 9 | "An approved action is being applied. Moves to VERIFYING on completion." | covered | §3 rule 12; §5 R11 saga | - |
| S9-ver | 22 | 9 | "it recovers, or back to PLANNING when it does not." | covered | §3 rules 12, 18 | - |
| S9-res | 22 | 9 | "Reached only from VERIFYING, and only when a closure record exists." | covered | §3 rule 12; §5 R6 | - |
| S9-esc-in | 22 | 9 | "PLANNING or EXECUTING when the platform refuses or cannot proceed, or from" | partial | §3 rules 9, 12, 14; §6 Budget | §6 says a budget or loop stop 'escalates' and rule 14 ends scenario R with a budget stop, without naming the status; if that happens in ATTRIBUTING, ESCALATED is not an allowed entry (the table gives NEEDS_REVIEW). |
| S9-T1 | 22 | 9 | "A verification that does not recover the indicator returns the incident to PLANNING with a recorded reason." | covered | §3 rule 12 (verification_failed), rule 18 | - |
| S9-T2 | 22 | 9 | "An escalation returns to PLANNING when a human resumes ownership, with the escalating reason preserved." | partial | §3 rule 12 (ESCALATED -> PLANNING, human_resumed) | The edge and event are in the state table, but no screen control lets a human resume an ESCALATED incident (scenario G ends there in the demo), and no gate builds it. |
| S9-T3 | 22 | 9 | "A reopened incident returns to ATTRIBUTING, preserving the original closure and the reason for reopening." | covered | §3 rule 12 (control gap: see S8-reopen) | - |
| S9-T4 | 23 | 9 | "An incident cannot reach RESOLVED without a recorded verification and a recorded closure." | covered | §5 R6; §3 rule 12 | - |
| S9-T5 | 23 | 9 | "refused, and the refusal is recorded." | covered | §3 rule 12 (a refused closure is recorded) | - |
| S9-T6 | 23 | 9 | "A closure records the recovery and the budget consumed" | covered | §5 R6; Gate 2 | - |
| S9-T7 | 23 | 9 | "Preserve prior history." | covered | §7 Event Sourcing (append-only, replay test) | - |
| S9-T8 | 23 | 9 | "Do not silently reset timestamps or remove the previous resolution entry." | covered | §7 Event Sourcing; §3 rule 6 (both times stored) | - |
| S9-sep | 23 | 9 | "separate from decision state - what a human has decided" | covered | §4 tags (machine proposed / human confirmed / system refused); §6 (agent never writes state) | - |
| S9-notconf | 23 | 9 | "A successfully generated attribution is not automatically a confirmed cause." | covered | §2 Gate 2 (human confirms); attribution_confirmed event | - |
| S9-notrec | 23 | 9 | "A successfully executed action is not automatically a confirmed recovery." | covered | §4 Verify card (two lights); §5 R6, R12 | - |
| S9-fields | 23 | 9 | "Each meaningful decision records: event type, timestamp, actor or role, affected record ID, and a short note or before/after values." | covered | §3 rules 6, 12; §5 R5 | - |
| S9-ev-ind | 23 | 9 | "The indicator, exclusions and burn rate are recomputed" | covered | §3 rules 2, 13 (indicator_computed with reading, raw counts, config version) | - |
| S9-ev-attr | 23 | 9 | "A cause is claimed, with evidence links" | covered | §3 rule 4; §5 R9 | - |
| S9-ev-sev | 23 | 9 | "Severity is set or changed, with the reason" | partial | §4 Decide card (severity and reason); §3 rule 2 ('SEV-1 is set then') | severity_changed is never named and only the SEV-1 change is described; with no severity mapping (SEV2) the reason text has no source. |
| S9-ev-exec | 23 | 9 | "An approved action is applied, with before/after values" | covered | §5 R5 (audit event with before/after values) | - |
| S9-ev-replay | 23 | 9 | "A duplicate submission was received and suppressed" | covered | §3 rule 10; §10 demo 1:15 | - |
| S9-ev-refused | 23 | 9 | "An action was declined, with the reason" | covered | §3 rules 8-10 (action_refused with guard reason) | - |
| S9-ev-rest | 23 | 9 | "A human closed the incident" | covered | §3 rule 12 (base §9 events plus extras); §12 tests assert history events | - |
| S9-persist | 23 | 9 | "Data should persist across page refreshes and application restarts using a database or documented local storage method." | covered | §7 Store (PostgreSQL); §7 Data | - |
| S10-mean | 24 | 10 | "Preserve their meaning even if your implementation uses different names or combines" | covered | §7 Data; §3 rules 3, 11; §4 Decide card | - |
| S10-unk | 24 | 10 | "Unknown identifiers should not be silently converted to valid services, mesh objects or owners." | covered | §7 Data (404, never substituted) | - |
| S10-cfg | 24 | 10 | "hotfix: cap ledger upstream connections during freeze" | covered | §6 rules-vs-model on scenario A; §10 demo 0:40 | - |
| S10-path | 25 | 10 | "comes from the service directory and the route configuration, not from the commit message" | covered | §5 R3; tool get_dependency_graph | - |
| S10-weigh | 25 | 10 | "the platform must treat it as evidence, weigh it against the timing and the author's" | covered | §6 intent reading (diff + message + author + timing); §3 rule 7 | - |
| S10-say | 25 | 10 | "recorded emergency declaration, and say which reading it took" | covered | §4 Attribute card (intent reading with the words it relied on); rule 7 labels | - |
| S10-pattern | 25 | 10 | "scenario is EMERGENCY- prefixed commit messages" | covered | §3 rule 7 (declared pattern; guard config) | - |
| S10-syn | 25 | 10 | "Use synthetic identities." | covered | §14.5 (synthetic fixtures only) | - |
| S10-secret | 25 | 10 | "Do not hard-code secrets." | covered | §7 Quality (secret scan); §9 12:15 (.env.example) | - |
| S10-attrib | 25 | 10 | "Document external or generated data and attribute reused resources." | partial | §9 12:15 ('README skeleton with the required headings') | The README headings are not listed, and nothing names a section for fixture origin, generated data (regenerated seed, cassette) and reused images or libraries. |
| S11-services | 25 | 11 | "Return the service directory, owning team and edge-path" | partial | §4 services table (14B columns; off-path note) | The services table has rates, burn and budget but no owning-team column and no explicit on-edge-path flag. |
| S11-slo | 25 | 11 | "Return each service's objective, window, exclusion rules" | covered | §4 Observe card; §5 R1 (config) | - |
| S11-obs | 25 | 11 | "List request observations, metric series, log lines and" | partial | §4 evidence chips (stored query and result); §5 R9 | Observations are reachable only through evidence chips; nothing lists the stored observations for a window. |
| S11-list | 25 | 11 | "List incidents; filters may include severity, status," | partial | §4 (two screens; no incident list) | No incident list or filter is planned; incidents are reached one at a time from the Scenario Lab. |
| S11-get | 25 | 11 | "Show the indicator, attribution, evidence, blast radius," | covered | §4 Screen 1 (stage rail, History tab) | - |
| S11-attr | 25 | 11 | "Confirm an attributed cause, or decline and request" | partial | §4 Attribute card (Confirm / Correct) | A human can confirm or correct, but there is no human 'decline and request review' action that sends an ATTRIBUTED incident to NEEDS_REVIEW. |
| S11-patch | 25 | 11 | "Change severity with a reason, or move an incident back" | missing | §4; §4 Roles (approve, close, change the SLO, kill switch) | No human action changes severity with a reason or moves an incident back to review; the role table does not list either. |
| S11-plans | 25 | 11 | "Create a remediation plan from the recovery ladder" | covered | §5 R4; Gate 2 | - |
| S11-appr | 25 | 11 | "Approve, reject or escalate a plan or a single action" | partial | §4 right panel (approve / edit / reject with a required reason) | Approve and reject exist; a human 'escalate' choice is absent (rule 12 has human_takeover as an event only). |
| S11-act | 25 | 11 | "Execute an approved action; must be idempotent on" | covered | §3 rule 10; §5 R5 | - |
| S11-ver | 25 | 11 | "Record a verified recovery, or return the incident to" | covered | §5 R6; §3 rule 12 | - |
| S11-close | 26 | 11 | "consumed. Refuses if no verification is recorded" | covered | §5 R6; §3 rule 12 | - |
| S11-rev | 26 | 11 | "Return configuration revisions for a repository path," | covered | §5 R10 (ChangeEvent port); tool list_changes; §3 rule 4 sources_searched | - |
| S11-hist | 26 | 11 | "Return the decision history for an incident, plan or" | covered | §4 History tab; Proof Board link to the history | - |
| S11-invalid | 26 | 11 | "The observable workflow and handling of invalid actions matter." | covered | §7 Data (404, three 409 codes); §4 Roles (403); rule 10 | - |
| S11-async | 26 | 11 | "keep the stored observation visible while processing and let the client" | covered | §4 (polling every 1-2 s); §3 rule 14 (input preserved) | - |
| S12-ok | 26 | 12 | "POST /incidents/INC-004/attribution" | partial | §4 Attribute card (Confirm / Correct; 'a correction is a recorded event') | The worked request is a human submitting object, field, values, change event and a ruled_out list; the plan does not say the Correct action accepts that structure or validates it (unknown object -> 404, rule 4 checks). |
| S12-ruled | 26 | 12 | "ledger-service pod failure: all 8 replicas Ready, no restarts in window" | covered | §3 rule 4 (>=1 ruled-out alternative); §4 Attribute card | - |
| S12-fail | 27 | 12 | "The platform must refuse, keep the incident in its current state, and record the refusal with its reason." | covered | §3 rule 10 (action_refused, key not consumed) | - |
| S12-22 | 27 | 12 | "identified human principal 22 minutes earlier" | covered | §3 rule 6 (test: F still 22 min); rule 7 | - |
| E1 | 27 | 12 | "Explain which field needs correction" | partial | §7 Backend (Pydantic at the boundaries) | Input validation is implied by Pydantic, but the plan does not say the 400/422 response names the field in the statement's error body; FastAPI's default 422 body has a different shape. |
| E2 | 27 | 12 | "State that the referenced record was not found; do not" | covered | §7 Data (unknown identifiers -> 404, never substituted) | - |
| E3 | 27 | 12 | "State the permission required and who holds it" | covered | §4 Roles (403 naming the required role) | - |
| E4 | 27 | 12 | "Explain that approval is missing, name the approver" | partial | §7 Data (three distinct 409 codes); §3 rule 8 | A distinct code exists, but the plan does not say the response names the approver role or confirms the prior state is kept. |
| E5 | 27 | 12 | "Explain the conflict, name the current status, and retain" | partial | §7 Data (three distinct 409 codes); §3 rule 12 | A distinct code exists, but naming the current status in the response is not stated. |
| E6 | 27 | 12 | "Name the human, the time of their change, and the state" | partial | §0 item 3 (refusal names the guard, the human and the age); §7 Data | The refusal names the human and the age, not the time of the change, the status the incident is left in, or an offer of review. |
| E7 | 27 | 12 | "State that a verification must be recorded first" | covered | §5 R6; §3 rule 12 (refused closure recorded) | - |
| E8 | 27 | 12 | "Return the original outcome and record the replay; do" | covered | §3 rule 10 (action_replayed + stored acceptance) | - |
| E9-ai | 27 | 12 | "Preserve the input and show manual-review options" | covered | §3 rule 14 (cause_declined(ai_unavailable), rules draft, NEEDS_REVIEW) | - |
| E9-tel | 27 | 12 | "AI or telemetry source unavailable" | partial | §5 R1 (switch paths if one fails); §5 R7 (degraded mode); §7 breaker | AI unavailability has a defined path; when a metrics, log or trace source is unavailable the plan has no defined result (input preserved, manual-review options) beyond switching the R1 path. |
| E-409x3 | 27 | 12 | "hit: missing approval, wrong current status, or a recent human change" | covered | §7 Data (three distinct 409 error codes) | - |
| S12-shape | 27 | 12 | "<what the caller can act on>" | partial | §7 Data (error codes only) | Error codes are planned, but the three-field error body (error, message, detail) is not stated anywhere. |
| S12-order | 27 | 12 | "field presence and type, then identifier resolution, then idempotency, then authorisation and approval, then state preconditions" | covered | §3 rule 10; §4 Roles (step 4) | - |
| S12-late | 27 | 12 | "incident has since moved on to VERIFYING or RESOLVED" | covered | §3 rule 10 (test: replay after RESOLVED returns 200) | - |
