Ledger S4: docs/PROBLEM.md pages 41-42 (Part II preamble, Section 17 errata 1-11, Section 18 R7-R14 and R17, and the Section 19 paragraph that starts on page 42) checked against docs/planning/PLAN.md on 2026-12-04.

Rows: 151. covered 108, partial 34, missing 8, contradicted 1. Quotes are copied from single lines of PROBLEM.md. "Conditional on the spike" = built only if the 16:30 Collector spike passes (plan §2).

| id | page | req | quote | status | plan ref | gap |
|---|---|---|---|---|---|---|
| PII-scope | 41 | Part II | The complete build is R1-R17 and scenarios A-H plus I-R. | covered | §2 gates, §5 | Every requirement and scenario has a block; the 02:00 rule can still demote Block 5 items to "proposed". |
| PII-stages | 41 | Part II | The workflow grows to eight stages | covered | §4 stage rail, §7 Pipes and Filters (Gate 1-2) | — |
| PII-agent | 41 | Part II | run by a bounded agent under human control | covered | §6 (Gate 3, Block 4) | — |
| E0-state | 41 | 17 | if the team states which one it used | covered | §3 rule 2, §4 Observe card (CP1) | — |
| E0-corrected | 41 | 17 | Part II checks use the corrected one (fixtures/corrected/) | covered | §3 rule 2 (corrected is default) | fixtures/ is not on the laptop yet (§13 item 4). |
| E1-7x | 41 | 17 | 0.7% is a 7× burn, outside 99.9%. | covered | §3 rule 2, §5 numbers B (CP1) | — |
| E1-nums | 41 | 17 | 4,242 failing canary requests + 18 of 25,758 stable (0.07%) = 4,260 / 30,000 | covered | §5 numbers B corrected (CP1) | — |
| E1-edge | 41 | 17 | 14.2%, edge burn 0.7× | covered | §3 rule 2, §5 numbers B | — |
| E2-cx | 41 | 17 | upstream_cx_overflow fires first and only queues | partial | §14.1 note | Recorded as a fact in the research note only; no rule tells the classifier or the Observe card to treat cx_overflow alone as queueing (latency evidence) and not as 503 evidence. |
| E2-pending | 41 | 17 | upstream_rq_pending_overflow counts the 503s (flag UO) | covered | §5 numbers A, §14.1 (Gate 2) | — |
| E3-alone | 41 | 17 | maxConnections 200→20 alone gives queueing, not fast 503s | partial | §3 rule 5, rule 18 | Rule 5 lists both fields, but the simulator (rule 18) interpolates one outcome mix over config values with no per-field effect, so a maxConnections-only change would still yield 503s instead of queueing. |
| E3-second | 41 | 17 | the same commit also lowered http1MaxPendingRequests | covered | §3 rule 5 (Gate 2 cause card) | — |
| E4-attempts | 41 | 17 | Failed attempts 3,600 / 32,400 = 11.1% | covered | §5 numbers D, §5 R3 (CP1, Gate 2-3) | — |
| E4-per | 41 | 17 | attempts per failed request 3 | covered | §5 numbers D, §5 R3 | — |
| E4-amp | 41 | 17 | (total − retry) ≈ 1.08× | covered | §5 numbers D, §3 rule 11 | — |
| E5-nolong | 41 | 17 | A 5-minute fixture has no long window | covered | §3 rule 2 (CP1) | — |
| E5-118 | 41 | 17 | with a clean prior 55 min the 1h burn is 11.8× (< 14.4×) | covered | §5 numbers A corrected, §3 rule 2 | — |
| E5-state | 41 | 17 | State the assumption used | covered | §3 rule 2, §4 Observe card | — |
| E6-sig | 41 | 17 | The long window gives significance | covered | §3 rule 1, §14.2 | — |
| E6-and | 41 | 17 | the short window (ANDed) | covered | §3 rule 1 | — |
| E6-reset | 41 | 17 | makes the alert reset quickly | partial | §14.2 note, §5 R13 | Stated only in the research note; no rule gives alert 1 a recovery condition (clears when the short window falls below the tier factor) or shows it. |
| E7-ut | 41 | 17 | deadline exceeded is 504 (UT) | covered | §14.1 table via §5 R2 (Gate 2) | — |
| E7-uh | 41 | 17 | ejection is the caller's outlier detection (503 UH) | covered | §14.1 table via §5 R2 (Gate 2) | — |
| E7-client | 41 | 17 | breaker in payments-api's sidecar | covered | §14.1 table (caller's sidecar) | — |
| E7-perpod | 41 | 17 | enforced per caller pod, so scaling 6→12 should reduce errors | missing | — | Nothing models per-caller-pod enforcement or the effect of caller replica count; the simulator's only inputs are config values. |
| E7-waypoint | 41 | 17 | unless the limit sits at a shared | partial | §14.1 note | enforcement_point exists only as a research-note idea; no rule says what changes at a shared waypoint (reporter, owner, scaling effect) and no block builds it. |
| E7-pool | 41 | 17 | upstream_cx_pool_overflow is a different breaker | missing | — | The plan never mentions upstream_cx_pool_overflow, so nothing stops the classifier reading it as the pool-limit signal the way Part I Appendix B does. |
| E7-urx | 41 | 17 | attempt exhaustion is URX | partial | §14.1 table | URX appears only as a suffix on the UF connect-failure row; there is no class for retry-attempt exhaustion. |
| E8-text | 41 | 17 | Istio's default access log is TEXT with RESPONSE_FLAGS | partial | §14.1 note, §7 ACL | The fact is recorded, but no adapter step parses a TEXT access-log line into response_flags; the plan assumes flags arrive as a field (unchecked, fixtures missing). |
| E8-ucuo | 41 | 17 | is UC, overflow is UO | covered | §14.1 table, §6 item 2 (Gate 2) | — |
| E8-client | 41 | 17 | CLIENT span belongs to payments-api | covered | §3 rule 4, §5 R9 (orphan CLIENT span) | Span owner is implied by "orphan CLIENT span", not written. |
| E8-server | 41 | 17 | the missing ledger-service SERVER span is evidence | covered | §3 rule 4, §5 R9 (Gate 2) | — |
| E8-rltag | 41 | 17 | x-envoy-ratelimited is not a span tag | covered | §5 numbers C (key on RL flag / mesh_rejected) | — |
| E8-429 | 41 | 17 | (spans carry RL, and 429 is configurable) | covered | §5 numbers C (not on 429) | — |
| E8-sample | 41 | 17 | Istio samples 1% of traces | covered | §3 rule 4 (gaps, downgrade), §14.1; scenario P in Block 5 | — |
| E8-stats | 41 | 17 | trims Envoy cluster stats, so handle | covered | §3 rule 4, §14.1 | Variant test missing: see R10-J-statsmissing. |
| E9-flap | 41 | 17 | Git holds the bad value, so the flap is ~0.7% ↔ 14% | covered | §3 rule 8, rule 9 (Gate 2 self-heal guard) | Refusal names "the predicted flap"; the two rates are not written but come from the simulator. |
| E9-backoff | 41 | 17 | with growing self-heal backoff | partial | §14.4 note | Backoff appears only in the research note's controller model; the Gate 2 self-heal guard's predicted-flap text and the §5 R11 reconciler line do not include it. |
| E9-canary | 41 | 17 | so also report canary health and shed rate | covered | §4 Observe card, §3 rule 1 | — |
| E9-shed | 41 | 17 | limited requests are real user failures | covered | §4 Observe card, §3 rule 1, §5 numbers C | — |
| E10-contra | 41 | 17 | Commit 02:01 / onset 02:05 contradicts a 02:00-02:05 window at 14.2% | covered | §5 R2 (soft timing, recorded as unknown; Gate 2) | — |
| E10-times | 41 | 17 | record commit, merge and sync times separately | covered | §5 R10 (Block 5), §3 rule 7 | Rule 7 needs commit and merge times at Gate 2, earlier than the Block 5 slot. |
| E11-22min | 41 | 17 | 22 min at 14.2% ≈ 7% of budget | covered | §5 numbers (§2 story), §10 demo 0:00 | — |
| E11-ticket | 41 | 17 | tiers 3-4 usually ticket | contradicted | §3 rule 2 | Rule 2 records tiers 2-4 as ticket decisions under part1, but the statement's ticket tiers are 3-4 only (tier 2, 6×, pages), so B at 7× on a sustained prior trips a page tier. |
| E11-a4 | 41 | 17 | A.4 code applies no exclusions | covered | §5 R1, §3 rule 11 | Plan computes with its own exclusion rules and does not reuse the A.4 snippet. |
| E11-4260 | 41 | 17 | use 4,260 | covered | §5 numbers A and B corrected | The 4,261 figure for the base B file is unchecked until fixtures arrive. |
| E11-30s | 41 | 17 | holds for Argo CD, not Flux | covered | §5 R11, §14.4 (two controller modes; Block 4) | — |
| E11-fx | 41 | 17 | the fx-rates trap is label normalisation | covered | §5 R2 (normalised labels, never name similarity; Gate 2) | — |
| R7-M-collector | 41 | R7 | Ingest all three signals through a real OpenTelemetry Collector | partial | §5 R7, §2 infrastructure boxes, §8 | Built only if the 16:30 spike passes (and dropped outright with three people); the fallback ships a Collector config labelled "proposed", which ingests nothing. Every other R7 row marked covered depends on this. |
| R7-M-otlp | 41 | R7 | through a real OpenTelemetry Collector (otlp and | covered | §5 R7 | Conditional on the spike (R7-M-collector). |
| R7-M-prom | 41 | R7 | prometheus receivers | covered | §5 R7, §14.3 | Conditional on the spike (R7-M-collector). |
| R7-M-memlimit | 41 | R7 | memory_limiter | covered | §5 R7 | Conditional on the spike (R7-M-collector). |
| R7-M-batch | 41 | R7 | batch | covered | §5 R7 | Conditional on the spike (R7-M-collector). |
| R7-M-resource | 41 | R7 | resource | covered | §5 R7 | Conditional on the spike (R7-M-collector). |
| R7-M-transform | 41 | R7 | transform for semconv | covered | §5 R7, §7 ACL, §14.3 | OTTL rename syntax unverified until the spike. |
| R7-M-tailsampling | 41 | R7 | tail_sampling keeping error traces | partial | §5 R7 | tail_sampling is in the pipeline but no policy is stated, so nothing says error traces are kept. |
| R7-M-backends | 41 | R7 | into one backend per signal | covered | §7 (otel-lgtm: Prometheus, Loki, Tempo) | Conditional on the spike (R7-M-collector). |
| R7-J-traceparent | 41 | R7 | Injected faults noticed: broken traceparent, split tail sampler, | partial | §5 R7, §14.3 | Only "detector logic on fixture data" is promised; the signal that marks a broken traceparent is undefined and no block or owner builds the detector. |
| R7-J-splitsampler | 41 | R7 | split tail sampler | partial | §5 R7, §14.3 | The note names live Collector metrics for a split sampler, but the plan builds only an unspecified fixture detector and labels the live version "proposed". |
| R7-J-exemplars | 41 | R7 | dropped exemplars | partial | §5 R7, §14.3 | No detection rule for dropped exemplars; whether exemplars survive the OTLP path at all is listed as unverified. |
| R7-J-outage | 41 | R7 | a 90 s Collector outage handled in labelled | covered | §5 R7, §14.3 (box 22:30-01:00) | Conditional on the spike (R7-M-collector). |
| R7-J-nodouble | 41 | R7 | degraded mode without double-counting | missing | — | The plan covers detecting and labelling the outage but not double-counting when buffered or re-sent data arrives after the Collector returns. |
| R8-M-72h | 42 | R8 | Evaluate SLOs over 72 h of 1-minute counters | covered | §5 R8 (Block 5) | — |
| R8-M-tiers | 42 | R8 | all four tiers | covered | §5 R1, §5 R8 | — |
| R8-M-resets | 42 | R8 | counter resets | covered | §5 R8, §14.2 (Block 5) | — |
| R8-M-gap | 42 | R8 | scrape gap | covered | §5 R8, §14.2 (Block 5) | — |
| R8-M-latency | 42 | R8 | a latency SLI | covered | §5 R8, §14.2, §3 rule 1 (Block 5) | — |
| R8-M-merchant | 42 | R8 | a per-merchant SLI | covered | §5 R8 (Block 5) | Named only; see R8-J-merchant for the visible part. |
| R8-M-lowtraffic | 42 | R8 | a low-traffic guard | partial | §5 R8 | Named only: the rule (minimum request count, what is reported below it) is undefined, and it must not hide a low-volume merchant at 100% failure. |
| R8-M-budgeting | 42 | R8 | Occurrences vs | covered | §5 R8, §14.2 (strategies; Block 5) | — |
| R8-M-export | 42 | R8 | OpenSLO or Prometheus-rule export | covered | §5 R8, §4 (API endpoint), §14.2 | — |
| R8-J-nodata | 42 | R8 | No-data alert during the gap | covered | §5 R8, §14.2 (Block 5) | — |
| R8-J-merchant | 42 | R8 | merchant M-1007 at 100% failure | partial | §5 R8 | A per-merchant SLI is computed, but no detection trigger or screen element surfaces one merchant failing inside a healthy aggregate (rule 1's triggers omit it). |
| R8-J-queueing | 42 | R8 | inside a healthy aggregate; queueing on latency before the first 503 | partial | §3 rule 1, §5 R8 | A latency SLI exists, but nothing detects or shows the latency breach as preceding the first 503, and the simulator has no queueing or latency output. |
| R9-M-query | 42 | R9 | Retrieve evidence by query (PromQL, LogQL, TraceQL or equivalent); join by | covered | §5 R9, §6 tools (Gate 2 fixture queries) | — |
| R9-M-traceid | 42 | R9 | trace_id, x-request-id, exemplars and normalised labels | partial | §5 R9, §6 tools | Joins are implied ("join failures reported as gaps") but no join key is named; trace_id as the log-to-span key is not stated. |
| R9-M-xrequestid | 42 | R9 | x-request-id | missing | — | x-request-id is not named anywhere as a join key (rule 11 only notes that request rows carry no request ID). |
| R9-M-exemplars | 42 | R9 | exemplars and normalised labels | missing | — | Exemplars appear only as an unverified pipeline question and a fault to detect, never as the metric-to-trace join. |
| R9-M-labels | 42 | R9 | normalised labels; bound its own query load | covered | §5 R2 (Gate 2) | — |
| R9-M-bound | 42 | R9 | bound its own query load | covered | §5 R9, §6 Budget (Block 4-5) | — |
| R9-J-links | 42 | R9 | Evidence links open the real query | covered | §4 Attribute card, §5 R9 (Gate 2) | — |
| R9-J-gaps | 42 | R9 | join failures reported as gaps | covered | §5 R9, §3 rule 4 | — |
| R9-J-orphan | 42 | R9 | orphan CLIENT spans used as evidence | covered | §3 rule 4, §5 R9 | — |
| R10-M-classify | 42 | R10 | Classify every 5xx/429 by response_flags × reporter | covered | §5 R2, §5 R10, §14.1 | — |
| R10-M-sources | 42 | R10 | four sources (Git, GitOps, Kubernetes audit, feature flags) | covered | §5 R10, §3 rule 4 (Block 5) | — |
| R10-M-rank | 42 | R10 | rank multiple | covered | §5 R2, §5 R10 | — |
| R10-M-mechanism | 42 | R10 | attribute by mechanism, not recency | covered | §5 R10 (scenario J, Block 5) | — |
| R10-M-principals | 42 | R10 | separate author, merger, bot and | covered | §3 rule 7, §5 R10 | — |
| R10-J-statsmissing | 42 | R10 | Variants: stats missing, HTTP/2, ambient waypoint, partial vs full | partial | §3 rule 4, §14.1 | Gap reporting exists, but no block or test runs the advanced/variants fixtures, and the behaviour when overflow counters are trimmed (attribute on flags or downgrade) is not stated. |
| R10-J-http2 | 42 | R10 | HTTP/2 | partial | §14.1 note | The classifier accepts upstream_rq_active_overflow, but the HTTP/2 variant (limit in http2MaxRequests, no HTTP/1 pending queue) is never named, mapped to a config field or tested. |
| R10-J-waypoint | 42 | R10 | ambient waypoint | partial | §14.1 note | enforcement_point is a research-note idea with no rule, block or test behind it. |
| R10-J-ejection | 42 | R10 | partial vs full | partial | §14.1 note and table | The note says default ejection is partial, but the classifier table has only the full-ejection UH row; there is no partial-ejection finding or discriminator. |
| R10-J-authorship | 42 | R10 | ejection, authorship ambiguity; emergency tied to a change-record | covered | §3 rule 7 (principal ambiguous) | — |
| R10-J-emergency | 42 | R10 | emergency tied to a change-record | covered | §3 rule 7 (linked change record) | — |
| R11-M-saga | 42 | R11 | Remediate through Git as a Saga | covered | §5 R11, §3 rule 17 (Block 4, 75 min) | — |
| R11-M-chain | 42 | R11 | Remediate through Git as a Saga: safety chain | covered | §5 R11, §3 rule 8 | — |
| R11-M-pr | 42 | R11 | revert PR | covered | §5 R11 (local git repo + pull_requests table) | The PR is a table row over a local repo, not a Git-host PR; be ready to explain. |
| R11-M-approval | 42 | R11 | human approval | covered | §5 R11, §3 rule 8 | — |
| R11-M-ci | 42 | R11 | and CI | partial | §5 R11 | "Check status" is a column in the PR table; nothing says what the check runs, who sets it, or what happens when it fails. |
| R11-M-sync | 42 | R11 | sync confirmed | covered | §5 R11, §14.4 (synced_revision) | — |
| R11-M-verify | 42 | R11 | verify, each step compensable | covered | §5 R11, §5 R12 | — |
| R11-M-compensable | 42 | R11 | each step compensable | covered | §5 R11 (compensations in reverse), §7 Command + Saga | — |
| R11-J-conflict | 42 | R11 | Revert conflict resolved as a field-level change | partial | §14.4, §3 rule 5 | §14.4 patches "the single YAML path" and asserts a one-line diff, which conflicts with rule 5 and erratum 3 (two fields); no test creates the conflict. |
| R11-J-syncwindow | 42 | R11 | Revert conflict resolved as a field-level change; sync window | partial | §5 R4, §5 R11, §14.4 | A sync-window guard and reconciler exist, but the outcome in a deny window (refuse, wait, or ask for manual sync) is undefined and untested. |
| R11-J-flux | 42 | R11 | a Flux-style 10-minute silent regression predicted | covered | §5 R11, §14.4, §3 rule 8 (Block 4) | — |
| R12-M-separate | 42 | R12 | Record cause removed and symptom resolved separately | covered | §5 R12, §4 Verify card (Gate 2) | — |
| R12-M-evaluator | 42 | R12 | using the R8 evaluator | covered | §5 R6 | — |
| R12-M-hold | 42 | R12 | with a hold period | covered | §5 R6, §4 Verify card | — |
| R12-J-metastable | 42 | R12 | Metastable retry storm (M) detected | covered | §5 R12 (Block 5) | — |
| R12-J-shed | 42 | R12 | a held load-shedding step | covered | §5 R12 (Block 5) | Load shedding is not a rung in §5 R4's ladder or a tool in §6; name the action type. |
| R12-J-noloop | 42 | R12 | instead of a loop | covered | §5 R12, §3 rule 12, §6 Budget | — |
| R13-M-traces | 42 | R13 | The platform emits its own OTel traces, metrics and logs | covered | §5 R13, §3 rule 15 (Block 4-5) | Export target in the lite profile is not stated. |
| R13-M-metrics | 42 | R13 | its own OTel traces, metrics and logs | partial | §5 R13, §4 health strip | Only spans are specified; platform metrics are implied by the health strip and "own SLO" but not planned as OTel metrics. |
| R13-M-logs | 42 | R13 | traces, metrics and logs | missing | — | OTel logs from the platform itself are not mentioned anywhere. |
| R13-M-spanstage | 42 | R13 | (a span per stage, tool call | covered | §5 R13, §3 rule 15 | — |
| R13-M-spantool | 42 | R13 | tool call | covered | §5 R13 | — |
| R13-M-spanllm | 42 | R13 | and LLM call), runs its own SLO and a dead-man's switch | covered | §5 R13, §14.3 (GenAI attributes) | — |
| R13-M-slo | 42 | R13 | runs its own SLO | partial | §5 R13 | "Own SLO on the same evaluator" names no indicator, objective or place on screen. |
| R13-M-deadman | 42 | R13 | a dead-man's switch | partial | §5 R13, §3 rule 16 | Named twice but not designed: who emits the heartbeat, who notices its absence, and what the operator sees. |
| R13-J-alert1 | 42 | R13 | The three 14B alerts firing and clearing | covered | §5 R13, §3 rules 1-2 (alert 1: page burn; Block 5) | Recovery condition: see E6-reset. |
| R13-J-alert2 | 42 | R13 | The three 14B alerts firing and clearing; labelled degraded mode | covered | §3 rule 16, §9 chaos test 04:00 (alert 2: worker stall / queue age) | — |
| R13-J-alert3 | 42 | R13 | 14B alerts firing and clearing | partial | §3 rule 9 | The drift detector fires alert 3, but rule 8 refuses every direct apply on a self-heal-owned object with no override, so no planned run has a controller revert a platform action; the clear condition is also undefined. |
| R13-J-backend | 42 | R13 | when a backend or the LLM is down | partial | §3 rule 16, §5 R7, §7 Circuit Breaker | Degraded labels exist for the audit store (read-only banner) and the Collector outage, but not for a telemetry backend (metrics, logs or traces) being down. |
| R13-J-llm | 42 | R13 | labelled degraded mode | covered | §4 AI-unavailable banner, §3 rule 14 (Block 4) | — |
| R17-M-two | 42 | R17 | Run the platform API as at least two instances behind a free local load balancer | covered | §5 R17 (Block 4) | — |
| R17-M-lb | 42 | R17 | (nginx, HAProxy, Traefik or Envoy) with health and readiness endpoints that reflect | covered | §7 load balancer (HAProxy), §14.6 | — |
| R17-M-health | 42 | R17 | with health and readiness endpoints that reflect | partial | §5 R17, §3 rule 16 | Only /readyz (and /status) are named; there is no separate health (liveness) endpoint. |
| R17-M-readiness | 42 | R17 | dependency state; the worker runs separately; idempotency keys and the outbox live | covered | §3 rule 16 (readiness = database reachable) | — |
| R17-M-worker | 42 | R17 | the worker runs separately | covered | §5 R17, §9 chaos test (Block 4) | — |
| R17-M-keys | 42 | R17 | idempotency keys and the outbox live | covered | §5 R17, §3 rule 10 | — |
| R17-M-outbox | 42 | R17 | in the shared store, so any instance can serve any request | covered | §5 R17, §3 rules 15 and 17 | — |
| R17-M-any | 42 | R17 | so any instance can serve any request | covered | §5 R17, §3 rule 6, §4 polling | — |
| R17-J-interval | 42 | R17 | it within its health-check interval, the UI keeps working, and a | partial | §7 load balancer | inter 2s fall 2 removes a dead instance after two failed checks (up to about 4 s), not within one check interval, and no redispatch is stated for requests sent to it meanwhile. |
| R17-J-ui | 42 | R17 | the UI keeps working | covered | §4 polling, §10 demo 2:30 (Block 4) | — |
| R17-J-once | 42 | R17 | replayed action is still applied once | covered | §3 rule 10, §5 R17 (Block 4 kill test) | — |
| R14-M-precision | 42 | R14 | Measure calibration (attribution precision, correct-abstention rate, evidence-path | partial | §5 R14 | The calibration panel shows one "k/n" figure; attribution precision is not defined as its own measure. |
| R14-M-abstention | 42 | R14 | correct-abstention rate | missing | — | Correct-abstention rate is not named or defined in the plan. |
| R14-M-evidencepath | 42 | R14 | evidence-path | missing | — | Evidence IDs are validated per result (rule 4), but no evidence-path validity rate is measured or shown. |
| R14-M-pir | 42 | R14 | generate a post-incident review | covered | §5 R14 (from the event stream; Block 5) | — |
| R14-M-reuse | 42 | R14 | reuse operator corrections | partial | §5 R14, §7 Data (corrections) | The plan says a stored correction changes a later decision but not how: no matching key, no point of application, no test. |
| R14-J-changed | 42 | R14 | One later decision visibly changed by an earlier correction | partial | §5 R14 | No screen element or demo step shows which decision changed and because of which correction. |
| S19-hex | 42 | 19 | Style: Hexagonal architecture (Ports and Adapters). | covered | §7 | — |
| S19-core | 42 | 19 | imports no framework, database driver, HTTP client, LLM SDK, telemetry client, Git or Kubernetes library | covered | §7 import-linter, §3 rule 15, §12 | — |
| S19-ports | 42 | 19 | ChangeEvent, Remediation, Reasoning, Notification, AuditStore, Clock (driven) and IncidentCommand (driving: API and UI) | covered | §7 ports | Ports are written when first used (§9 12:45). |
| S19-tel-fixture | 42 | 19 | Each telemetry port ships a fixture | covered | §7 adapters fixtures/ (Gate 1-2) | — |
| S19-tel-live | 42 | 19 | adapter and one live adapter (free, local) | partial | §7 adapters, §2 infrastructure boxes, §8 | The prometheus/loki/tempo live adapters exist only if the 16:30 spike passes; with three people they are removed and labelled "proposed". |
| S19-reason-llm | 42 | 19 | Reasoning ships an LLM adapter | covered | §7, §6 Provider (CP1) | — |
| S19-reason-rules | 42 | 19 | a deterministic rules adapter | covered | §7, §3 rule 14 (Block 4 switch) | — |
| S19-reason-fault | 42 | 19 | a fault adapter that replays fixtures/agentic/llm-faults.json | covered | §7, §3 rule 14 (Block 4, scenario R) | The file name is not cited in the plan. |
| S19-rem-sim | 42 | 19 | Remediation ships a simulated-cluster adapter | covered | §7 remediation_sim, §3 rule 18 (Gate 2) | — |
| S19-rem-git | 42 | 19 | a Git pull-request adapter | covered | §7 remediation_git_pr, §5 R11 (Block 4) | Local repo plus PR table stands in for a Git host. |
