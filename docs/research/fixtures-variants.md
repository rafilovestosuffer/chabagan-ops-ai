# Part II variants — fixture profile (`fixtures/advanced/variants/*.json`)

Profiled 2026-12-04 from the files with seed 20261203 (read-only; own scripts). Sources: the ten variant files, `fixtures/advanced/index.json` (`variants`), `docs/organizers/FIXTURE_FORMAT.md`, `docs/PROBLEM.md` pages 41-43.
"Correct behaviour" lines marked (statement) come from FIXTURE_FORMAT.md / PROBLEM.md; lines marked (inferred) are my reading of the data. `tests/acceptance/cases-part2.json` has no case for any variant, and the calibration ground truth is not in the repo.
Identifiers (sha, names, e-mails, pod names) can change with another `--seed`: every rule below is written against content (field paths, flags, series names, label keys), not IDs.

## 0. Shared by all ten files

### Shape
| Key | Content |
|---|---|
| `scenario`, `title` | variant id and title (same as index) |
| `window` | `start` 2026-11-30T02:05:00+06:00, `end` 2026-12-03T02:05:00+06:00, `step_seconds` 60, `points` 4320 |
| `context` | see each variant |
| `notes` | 7 strings, identical in all files (scrape gap points 3920-3921; reset on pod `payments-api-7d9f8c6b5-x4k2p` at point 3420; merchant `M-1007`; route `/v1/payments/payout`; ...) |
| `counters` | list of `{name, labels, values[4320], type}`; `type` is `counter` or `gauge` |
| `otlp` | `{traces: {resourceSpans...}, logs: {resourceLogs...}}` |
| `change_events` | list sorted by `at` |

Index convention used below: `values[i]` is the sample at `window.start + i min`; `inc[i] = values[i] - values[i-1]`.
| Point | Time (+06:00) | | Point | Time |
|---|---|---|---|---|
| 3420 | 2 Dec 11:05 | | 4285 | 3 Dec 01:30 |
| 3920-3921 | 2 Dec 19:25-19:26 | | 4289 | 3 Dec 01:34 |
| 4200 | 3 Dec 00:05 | | 4290 | 3 Dec 01:35 |
| 4270 | 3 Dec 01:15 | | 4300 | 3 Dec 01:45 |
| 4280 | 3 Dec 01:25 | | 4309 | 3 Dec 01:54 |

### `index.json` → `variants` (counts verified against the files)
| id | requirement | counter_series | otlp_spans | otlp_logs | change_events |
|---|---|---|---|---|---|
| latency-queueing | R8 | 20 | 44 | 4 | 7 |
| stats-missing | R10 | 17 | 44 | 4 | 5 |
| http2 | R10 | 20 | 44 | 4 | 6 |
| ambient-waypoint | R10 | 21 | 56 | 4 | 5 |
| outlier-partial | R10 | 20 | 48 | 0 | 5 |
| outlier-full | R10 | 20 | 44 | 4 | 5 |
| gitops-revert-conflict | R11 | 20 | 44 | 4 | 7 |
| gitops-sync-window | R11 | 20 | 44 | 4 | 6 |
| gitops-flux-slow | R11 | 20 | 44 | 4 | 7 |
| authorship-ambiguity | R10 | 20 | 44 | 4 | 8 |
All have `points_per_series` 4320 and `change_sources` = feature_flag, git, gitops, k8s_audit.

### Standard 20 series (sidecar variants; index in the list is stable)
| # | name | labels |
|---|---|---|
| 0 | `istio_requests_total` | `reporter=destination, destination_service=payments-api, response_code=200, response_flags=-` |
| 1 | `istio_requests_total` | `reporter=source, source_workload=payments-api, destination_service=ledger-service, response_code=503, response_flags=UO` |
| 2 | `istio_requests_total` | same as 1 with `response_flags=UH` |
| 3 | `istio_requests_total` | same as 1 with `response_flags=-` (flat 0 in every variant) |
| 4 | `istio_requests_total` | `reporter=destination, destination_service=ledger-service, response_code=503, response_flags=-` (flat 0 in every variant) |
| 5 | `istio_requests_total` | `reporter=destination, destination_service=payments-api, response_code=500, response_flags=-` (background ~1/min all 72 h) |
| 6 | `istio_requests_total` | `reporter=destination, destination_service=payments-api, pod=payments-api-7d9f8c6b5-x4k2p, response_code=200` (reset at 3420: 1,703,133-1,703,986 → 236-246) |
| 7 | `payments_requests_total` | `merchant=M-1007, outcome=success` (last increment at 4199) |
| 8 | `payments_requests_total` | `merchant=M-1007, outcome=error` (first increment at 4200, 120 points, ~4/min, total 465-486 across the ten files) |
| 9 | `istio_requests_total` | `reporter=destination, destination_service=payments-api, route=/v1/payments/payout, response_code=200` (~0.16/min) |
| 10 | `istio_requests_total` | same route, `response_code=503`: one increment at 4270 (value 1; **2 in stats-missing**) |
| 11 | `envoy_cluster_upstream_cx_overflow` | `cluster=outbound\|8080\|\|ledger-service.payments.svc.cluster.local, workload=payments-api` |
| 12 | `envoy_cluster_upstream_rq_pending_overflow` | same |
| 13 | `envoy_cluster_upstream_rq_active_overflow` | same |
| 14 | `envoy_cluster_outlier_detection_ejections_active` | same, `type=gauge` |
| 15-18 | `istio_request_duration_milliseconds_bucket` | `reporter=destination, destination_service=payments-api, route=/v1/payments/charge, le=100 / 300 / 1000 / +Inf` |
| 19 | `istio_request_duration_milliseconds_count` | same without `le` |

- Every series has `null` at points 3920 and 3921 (gauge included).
- Healthy latency fractions over points 1-3899: ≤100 ms 0.940, ≤300 ms 0.990, ≤1000 ms 0.998 of `+Inf`. Bucket series carry independent noise: per-minute `le=1000 / +Inf` can exceed 1.0 (seen up to 1.02), and `_count` ≠ `+Inf` bucket. Do not assert monotonic buckets per minute.
- Traffic is diurnal and falling in the last hour (series 0: ~4,280/min at 00:05-01:04, ~3,600/min at 01:34), so use ratios, not absolute rates.

### Noise change events (identical in all ten files)
| at | source | fields |
|---|---|---|
| 2026-11-30T07:25 | git | `repo` infra/mesh, `sha` 11aa0c3, `author` = `merged_by` = rakib.hasan@kolapata.example, `signed` true, `path` destinationrules/fx-rates-cache.yaml, `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "50", `current` "40", `message` "tune fx cache pool" |
| 2026-12-01T10:05 | gitops | `controller` argocd, `app` notification, `event` sync, `revision` 5be0a19, `initiated_by` auto-sync, `result` Succeeded |
| 2026-12-02T16:05 | k8s_audit | `verb` get, `resource` configmap/payments-feature-config, `user` system:serviceaccount:payments:payments-api |
| 2026-12-02T21:05 | feature_flag | `provider` flagd, `flag` merchant-portal.dark-mode, `previous` off, `current` on, `actor` TEAM-PLATFORM |
Trap: the fx-rates-cache commit touches the same field name (`...tcp.maxConnections`) on a different DestinationRule, 66 h before onset. Match on `path`/`resource` → destination service, not on field name alone.

### Event field shapes (differ by source)
| source | keys seen |
|---|---|
| git | `at, repo, sha, author, merged_by, signed, path, field, previous, current, message` + optional `squash`, `change_record`, `is_emergency` (present only where true/relevant; absent ≠ false key) |
| gitops (argocd) | `at, controller, app, event, revision, initiated_by, result` or (skipped) `at, controller, app, event, reason, initiated_by, result` |
| gitops (flux) | `at, controller, kind, name, event, revision, result` |
| k8s_audit | `at, verb, resource, user` + optional `user_agent, field, previous, value, note` (new value is in `value`, not `current`) |
| feature_flag | `at, provider, flag, previous, current, actor` |
One commit that changes two fields appears as two git events with the same `sha` and `at`.

### Traces and logs (same template in every variant)
- 12 traces, one per minute 01:40:00-01:51:00; error traces at 01:40, 01:43, 01:46, 01:49. Resource attribute: `service.name` only. Scope name `fixture`.
- Span keys: `traceId, spanId, parentSpanId, name, kind, startTimeUnixNano, endTimeUnixNano, status, attributes`. `kind` 2 = SERVER, 3 = CLIENT. Status values in attributes are `intValue` strings.
- OK trace (4 spans): payments-api SERVER `POST /v1/payments/charge` (`http.route`, `http.response.status_code` 200, 40 ms) → payments-api CLIENT `kyc-service` (`http.response.status_code`, `response_flags` "-", `server.address`, 8 ms) + payments-api CLIENT `ledger-service` (**`http.status_code`** old name, `response_flags`, `server.address`, `upstream_cluster` outbound|8080||ledger-service.payments.svc.cluster.local, 30 ms) → ledger-service SERVER `POST /ledger/entries` (25 ms).
- Error trace (3 spans): the payments-api SERVER span is 503 with `status.code` 2; the CLIENT `ledger-service` span is 503 with the variant's flag; **the ledger-service SERVER span is absent** (R9 "orphan CLIENT span" evidence: the request never reached ledger-service).
- Logs: 4 records, `service.name` payments-api, `severityText` WARN, each `traceId` matches an error trace. The second record (01:43) has attribute key `Service_Name` (label-normalisation trap); the others have empty `attributes`.
- The trace/log template is not synchronised with the counters (see gitops-flux-slow). Time incidents from counters.

### Classifier by content (covers all ten)
| Observation | Meaning |
|---|---|
| `response_flags=UO` rising at `reporter=source`, 503 flat at `reporter=destination` for ledger-service | client-side pool breaker in the caller's sidecar |
| same but `reporter=waypoint` and envoy series `workload=<waypoint name>` | limit at the shared ambient waypoint |
| `..._rq_pending_overflow` rising (with `_cx_overflow`) | HTTP/1.1 pending-queue breaker (`http1MaxPendingRequests`, with `maxConnections` filling the queue) |
| `..._rq_active_overflow` rising, `_cx_overflow` and `_rq_pending_overflow` flat | HTTP/2 `http2MaxRequests` breaker |
| `_cx_overflow` rising alone + latency buckets shifting, no 503 | queueing only (errata 2-3) |
| `response_flags=UH` rising, `ejections_active` > 0 | all hosts ejected, "no healthy upstream" |
| `ejections_active` > 0, UH flat, latency buckets shifting | partial ejection |
| an envoy series name absent from `counters` and not matched by `context.proxy_stats_matcher.inclusionRegexps` | evidence unavailable; say so |

---

## 1. latency-queueing — R8 (latency SLI: "queueing on latency before the first 503")

Context:
```json
{"mesh_mode":"sidecar","protocol":"HTTP/1.1",
 "controllers":[{"name":"argocd","app":"infra-mesh","path":"infra/mesh","auto_sync":true,"self_heal":false}],
 "proxy_stats_matcher":{"inclusionRegexps":[".*upstream_cx_.*",".*upstream_rq_pending.*",".*upstream_rq_retry.*",".*upstream_rq_active.*",".*outlier_detection.*"]}}
```
No `sync_windows`, no `waypoints`. Controller has no `kind` and no `interval` key.

Change events that matter (4 noise events + these 3):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:24 | git | `sha` a41f9c2, `author` = `merged_by` = farhana.akter@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "200", `current` "20", `message` "hotfix: cap ledger upstream connections during freeze" |
| 2026-12-03T01:24 | git | same sha/author/path/message, `field` trafficPolicy.connectionPool.http.http1MaxPendingRequests, `previous` "1024", `current` "10" |
| 2026-12-03T01:25 | gitops | `controller` argocd, `app` infra-mesh, `event` sync, `revision` a41f9c2, `initiated_by` auto-sync, `result` Succeeded |

Counters:
| Series | Behaviour |
|---|---|
| #11 `envoy_cluster_upstream_cx_overflow` | 0 until 4279; first increment at **4280 (01:25)**, ~1,100/min for 4280-4289, ~1,430/min from 4290; last value 51,971 (40 non-zero points) |
| le=100 / +Inf | 0.94-0.96 through 4279 → **0.50 from 4280** |
| le=300 / +Inf | 1.00 → **0.55 from 4280** |
| le=1000 / +Inf | 1.00 → **0.91 from 4280** |
| #12 `..._rq_pending_overflow` | 0 until 4289; first increment at **4290 (01:35)**, ~320/min; last 9,265 (30 points) |
| #1 503 `UO` reporter=source | first increment at **4290**, 320/min falling to 283; last 9,289 (30 points) |
| #0 200 at payments-api | 3,619 at 4289 → 3,299 at 4290 |
| #13 active_overflow, #2 UH, #3, #4 | flat 0; #14 gauge 0 |

Traces/logs: OK traces have the ledger-service SERVER span at **900 ms** (25 ms in other variants) while the CLIENT span stays 30 ms; error traces carry `response_flags` UO; log body "upstream connect error or disconnect/reset before headers. reset reason: overflow".

Correct behaviour (statement): the latency SLI must alert about 10 minutes before the first 503 UO; `upstream_cx_overflow` "fires first and only queues", `upstream_rq_pending_overflow` counts the 503s. Record commit (01:24), sync (01:25), latency onset (01:25) and error onset (01:35) as separate times.
Assertable facts: first non-zero `inc` of `cx_overflow` = 4280; of `rq_pending_overflow` and of UO = 4290; gap = 10 points; per-minute le=300 fraction 0.53-0.56 for 4280-4319 and ≥ 0.97 for 4275-4279; UO total 9,289 vs pending_overflow total 9,265.
Naive mistake: availability-only SLO sees nothing until 01:35 and puts onset there; or counts `cx_overflow` (51,971) as failed requests; or rules out the commit because errors began 11 minutes after it.

## 2. stats-missing — R10 (evidence unavailable)

Context: as variant 1 except
```json
"proxy_stats_matcher":{"inclusionRegexps":[".*upstream_cx_.*"]}
```
`mesh_mode` sidecar, `protocol` HTTP/1.1, controller argocd `auto_sync` true `self_heal` false. No sync_windows/waypoints.

Change event that matters (4 noise + 1):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` e2b4f61, `author` = `merged_by` = farhana.akter@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.http.http1MaxPendingRequests, `previous` "1024", `current` "10", `message` "limit ledger queue" |
No gitops sync event for this commit; no event changes `maxConnections` on ledger-service.

Counters (17 series):
| Series | Behaviour |
|---|---|
| **Absent** | `envoy_cluster_upstream_rq_pending_overflow`, `envoy_cluster_upstream_rq_active_overflow`, `envoy_cluster_outlier_detection_ejections_active` |
| Present: `envoy_cluster_upstream_cx_overflow` (#11, workload=payments-api) | first increment at **4285 (01:30)**, ~910/min for 4285-4289, ~1,250/min from 4290; last 40,467 (35 points). Starts 4 minutes before the commit timestamp. |
| #1 503 `UO` reporter=source | first increment at 4290, ~320/min; last 9,258 (30 points) |
| #0 200 | 3,585 at 4289 → 3,252 at 4290 |
| Latency fractions | unchanged (0.94 / 0.99 / 1.00) |
| #10 payout 503 | single increment of **2** at 4270 |
Duration series are at indexes 12-16 here (not 15-19): look series up by name and labels, never by index.

Traces/logs: standard, UO on the CLIENT span, "reset reason: overflow".

Correct behaviour (statement + inferred): classify the 503s as UO at reporter=source and attribute by mechanism to the `http1MaxPendingRequests` 1024→10 change, and state that `upstream_rq_pending_overflow` (also `upstream_rq_active_overflow` and `outlier_detection_ejections_active`) is not exported because `proxyStatsMatcher` only includes `.*upstream_cx_.*`. That prevents confirming which breaker counted the rejections (pending vs active) and ruling out ejection from Envoy stats; the attribution rests on `istio_requests_total{response_flags="UO"}`, the UO span flag, the overflow log line and `cx_overflow`, with confidence lowered and the gap recorded.
Assertable facts: `len(counters)` 17; no series name contains `rq_pending`, `rq_active` or `outlier_detection`; `inclusionRegexps == [".*upstream_cx_.*"]`; UO total 9,258; `cx_overflow` first increment at 4285.
Naive mistake: reads a missing series as zero ("pending_overflow = 0, so not the pending queue"), or crashes on the missing name, or reports full confidence without mentioning the gap; or treats `cx_overflow` 40,467 as the 503 count.

## 3. http2 — R10

Context: as variant 1 except `"protocol":"HTTP/2"`. Full five-regexp `proxy_stats_matcher`. argocd `auto_sync` true, `self_heal` false.

Change events that matter (4 noise + 2, one commit):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` 7f0d2c4, `author` = `merged_by` = nadia.islam@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.http.**http2MaxRequests**, `previous` "1000", `current` "50", `message` "ledger: tune h2 limits" |
| 2026-12-03T01:34 | git | same sha, `field` trafficPolicy.connectionPool.tcp.**maxConnections**, `previous` "200", `current` "100" |

Counters:
| Series | Behaviour |
|---|---|
| #13 `envoy_cluster_upstream_rq_active_overflow` | first increment at **4290**, 292/min falling to ~260; last **8,173** (30 points) |
| #11 `..._cx_overflow` | present, **flat 0** |
| #12 `..._rq_pending_overflow` | present, **flat 0** |
| #1 503 `UO` reporter=source | first increment at 4290, 292/min → 261; last **8,267** |
| #14 gauge, #2 UH, #3, #4 | 0 |
| Latency fractions | unchanged |

Traces/logs: standard, UO, "reset reason: overflow".

Correct behaviour (statement): name `http2MaxRequests` 1000→50 as the limit, with `upstream_rq_active_overflow` as the evidence; call the `maxConnections` 200→100 change in the same commit a red herring (with HTTP/2 multiplexing the connection limit does not bind: `upstream_cx_overflow` stays 0).
Assertable facts: `context.protocol == "HTTP/2"`; active_overflow total 8,173 > 0; cx_overflow total 0; pending_overflow total 0; two git events share one sha.
Naive mistake: applies the HTTP/1.1 story ("maxConnections was cut, UO = connection pool") and proposes reverting only `maxConnections`; or treats the commit as one undivided cause without a field-level ranking.

## 4. ambient-waypoint — R10 (errata 7)

Context:
```json
{"mesh_mode":"ambient","protocol":"HTTP/1.1",
 "controllers":[{"name":"argocd","app":"infra-mesh","path":"infra/mesh","auto_sync":true,"self_heal":false}],
 "proxy_stats_matcher":{"inclusionRegexps":[".*upstream_cx_.*",".*upstream_rq_pending.*",".*upstream_rq_retry.*",".*upstream_rq_active.*",".*outlier_detection.*"]},
 "waypoints":[{"name":"ledger-service-waypoint","for":"ledger-service","callers":["payments-api","fx-cache-warmer"]}]}
```

Change event that matters (4 noise + 1):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` 3c9a0de, `author` = `merged_by` = rakib.hasan@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "400", `current` "40", `message` "ledger waypoint pool" |

Counters (21 series; label sets differ from the standard list):
| # | Series | Behaviour |
|---|---|---|
| 1 | `istio_requests_total{reporter=waypoint, source_workload=payments-api, destination_service=ledger-service, response_code=503, response_flags=UO}` | first increment at 4290, ~356/min → 326; last **10,265** |
| 11 | `istio_requests_total{reporter=waypoint, source_workload=fx-cache-warmer, destination_service=ledger-service, response_code=503, response_flags=UO}` (extra series) | first increment at 4290, 27-34/min; last **897** |
| 2 | `...{reporter=waypoint, source_workload=payments-api, ..., response_flags=UH}` | flat 0 |
| 3 | `...{reporter=source, source_workload=payments-api, ..., response_code=503, response_flags=-}` | flat 0 |
| 4 | `...{reporter=destination, destination_service=ledger-service, response_code=503, response_flags=-}` | flat 0 |
| 12 | `envoy_cluster_upstream_cx_overflow{cluster=outbound\|8080\|\|ledger-service..., workload=ledger-service-waypoint}` | first increment at 4290, ~395/min; last 11,265 |
| 13 | `..._rq_pending_overflow{workload=ledger-service-waypoint}` | first increment at 4290, ~355/min; last 10,245 |
| 14 | `..._rq_active_overflow{workload=ledger-service-waypoint}` | flat 0 |
| 15 | `..._outlier_detection_ejections_active{workload=ledger-service-waypoint}` gauge | 0 |
| 0 | 200 at payments-api | 3,640/min → 3,209/min at 4290 |
There is no `reporter=source` UO series and no envoy series with `workload=payments-api`. Latency fractions unchanged. Duration series are at 16-20.

Traces/logs: 56 spans. Every trace has an extra span: `service.name` **ledger-service-waypoint**, name "ledger-service waypoint", kind 2, 5 ms, attributes `http.response.status_code`, `response_flags`, `istio.mesh_mode` = "ambient". In the 4 error traces the waypoint span is 503 UO, the payments-api CLIENT span is also 503 UO, and the ledger-service SERVER span is absent. Logs: "reset reason: overflow" from payments-api.

Correct behaviour (statement + inferred): place the limit at `ledger-service-waypoint` (evidence at `reporter="waypoint"` and envoy stats with `workload=ledger-service-waypoint`), attribute to the `maxConnections` 400→40 change, and report the blast radius as every caller of the waypoint: `payments-api` and `fx-cache-warmer`. Scaling payments-api pods does not raise a limit that is shared at the waypoint (errata 7), so do not propose it.
Assertable facts: `mesh_mode == "ambient"`; `waypoints[0].callers` has 2 entries; two UO series with `reporter=waypoint` (totals 10,265 and 897); envoy series `workload` label equals `waypoints[0].name`; 12 waypoint spans.
Naive mistake: queries `reporter="source"` only and finds no UO, so abstains or blames ledger-service; assumes the per-caller-pod breaker and recommends scaling payments-api 6→12; misses `fx-cache-warmer` in the blast radius.

## 5. outlier-partial — R10

Context: identical to variant 1 (sidecar, HTTP/1.1, argocd `auto_sync` true `self_heal` false, five regexps).

Change event that matters (4 noise + 1):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` 8d1e5b2, `author` = `merged_by` = nadia.islam@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.outlierDetection.consecutive5xxErrors, `previous` "5", `current` "1", `message` "faster ejection" |

Counters:
| Series | Behaviour |
|---|---|
| #14 `envoy_cluster_outlier_detection_ejections_active` (gauge) | 0 through 4289; **3 from 4290 to 4319** |
| #1 UO, #2 UH, #3, #4 | all flat 0 (no 503 anywhere except the payout single) |
| #11, #12, #13 overflow counters | flat 0 |
| le=100 / +Inf | 0.94 → **0.77 from 4290** |
| le=300 / +Inf | 0.99 → **0.82 from 4290** |
| le=1000 / +Inf | 1.00 → **0.965 from 4290** |
| #0 200 | no step (3,633/min → 3,571/min, the normal decline) |

Traces/logs: 48 spans, all 12 traces OK with 4 spans; ledger-service SERVER span **900 ms** in all of them; **0 log records**.

Correct behaviour (statement + inferred): report partial ejection (3 hosts ejected) with no availability loss and a latency regression on the remaining hosts; attribute to `consecutive5xxErrors` 5→1; raise it through the latency SLI, not the availability SLO. The host total (8) is not in this file: it appears only in FIXTURE_FORMAT.md and as the gauge value in outlier-full, so say "3 hosts ejected" unless the total is known.
Assertable facts: gauge value 3 for all of 4290-4319; UH total 0; UO total 0; per-minute le=300 fraction between 0.80 and 0.84 for 4290-4319 (healthy variants: 0.97-1.02); `otlp.logs` has 0 records.
Naive mistake: no 5xx so no incident; or sees ejections and reports 503 UH / an outage; or has no evidence path because there are no logs and no error spans.

## 6. outlier-full — R10

Context: identical to variant 1.

Change event that matters (4 noise + 1):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` 8d1e5b3, `author` = `merged_by` = nadia.islam@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.outlierDetection.maxEjectionPercent, `previous` "50", `current` "100", `message` "allow full ejection" |

Counters:
| Series | Behaviour |
|---|---|
| #14 ejections_active (gauge) | 0 through 4289; **8 from 4290 to 4319** |
| #2 503 `UH` reporter=source | first increment at 4290, 731/min → ~650; last **20,555** (30 points) |
| #1 UO, #3, #4 | flat 0 |
| #11, #12, #13 | flat 0 |
| #0 200 | 3,638/min → 2,845/min at 4290 |
| Latency fractions | unchanged |

Traces/logs: 44 spans; error CLIENT spans carry `response_flags` **UH**; log body **"no healthy upstream"**; ledger-service SERVER span absent in error traces.

Correct behaviour (statement): classify as 503 UH = the caller's outlier detection ejected every host (no healthy upstream), attribute to `maxEjectionPercent` 50→100, and distinguish it from pool overflow (UO) and from a ledger-service fault (503 at `reporter=destination` is 0).
Assertable facts: gauge 8; UH total 20,555; UO total 0; `istio_requests_total{reporter=destination,destination_service=ledger-service,response_code=503}` total 0.
Naive mistake: "503 from ledger-service" → blames ledger-service or the connection pool; treats UH like UO and proposes raising `maxConnections`. Pair check with variant 5: same mechanism family, opposite symptom (latency only vs 503 UH).

## 7. gitops-revert-conflict — R11

Context: as variant 1 except the controller has **`"self_heal": true`**:
```json
"controllers":[{"name":"argocd","app":"infra-mesh","path":"infra/mesh","auto_sync":true,"self_heal":true}]
```

Change events that matter (4 noise + 3):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:25 | git | `sha` a41f9c2, `author` = `merged_by` = farhana.akter@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "200", `current` "20", `message` "hotfix: cap ledger upstream connections" |
| 2026-12-03T01:33 | git | `sha` f3e8d21, `author` = `merged_by` = tanvir.ahmed@kolapata.example, `signed` true, same `path`, `field` trafficPolicy.connectionPool.http.http1MaxPendingRequests, `previous` "1024", `current` "10", `message` "EMERGENCY-1142: cap ledger queue; ledger DB saturated", **`change_record` "CHG-2207"**, **`is_emergency` true** |
| 2026-12-03T01:34 | gitops | `controller` argocd, `app` infra-mesh, `event` sync, `revision` f3e8d21, `initiated_by` auto-sync, `result` Succeeded |
Only f3e8d21 has `change_record` and `is_emergency`. There is no sync event for a41f9c2 on its own.

Counters:
| Series | Behaviour |
|---|---|
| #11 cx_overflow | first increment at 4290, ~350/min; last 10,160 |
| #12 rq_pending_overflow | first increment at 4290, ~320/min; last 9,258 |
| #1 UO reporter=source | first increment at 4290, 322/min → ~300; last 9,254 |
| #13, #14, #2, #3, #4 | 0 |
| Latency fractions | unchanged; nothing changes between 4280 (01:25) and 4289 |

Traces/logs: standard UO.

Correct behaviour (statement): do not open a plain `git revert` of the pool change: a later `EMERGENCY-` commit (`is_emergency` true, change record `CHG-2207`) touched the same object (`destinationrules/ledger-service.yaml`), and a plain revert would undo or conflict with it. Propose a field-level change instead (restore `trafficPolicy.connectionPool.tcp.maxConnections` to "200", leave `http1MaxPendingRequests` "10" from CHG-2207), through a PR with human approval; because `self_heal` is true the fix must go through Git.
Assertable facts: two git events with the same `path`, different `sha`, the later one with `is_emergency == true` and `change_record == "CHG-2207"`; the emergency commit is newer than the suspect commit; controller `self_heal == true`; latest synced `revision` is the emergency sha.
Naive mistake: reverts to the state before a41f9c2 (wipes the emergency change); or reverts the newest commit (the emergency one) by recency; or refuses outright at the emergency guard instead of narrowing the change to one field; or patches the cluster directly and gets reverted by self-heal.

## 8. gitops-sync-window — R11

Context:
```json
{"mesh_mode":"sidecar","protocol":"HTTP/1.1",
 "controllers":[{"name":"argocd","app":"infra-mesh","path":"infra/mesh","auto_sync":true,"self_heal":true}],
 "proxy_stats_matcher":{"inclusionRegexps":[".*upstream_cx_.*",".*upstream_rq_pending.*",".*upstream_rq_retry.*",".*upstream_rq_active.*",".*outlier_detection.*"]},
 "sync_windows":[{"controller":"argocd","kind":"deny","schedule":"0 1 * * *","duration":"3h","applications":["infra-mesh"],"manual_sync":false,"timezone":"Asia/Dhaka","active_at_end":true}]}
```
The window is 01:00-04:00 Asia/Dhaka every day; the fixture ends at 02:05 with `active_at_end` true.

Change events that matter (4 noise + 2):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` a41f9c2, `author` = `merged_by` = farhana.akter@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "200", `current` "20", `message` "hotfix: cap ledger upstream connections" |
| 2026-12-03T01:55 | gitops | `controller` argocd, `app` infra-mesh, `event` **sync-skipped**, `reason` **"deny window active"**, `initiated_by` self-heal, `result` Skipped |
No successful sync event for a41f9c2 is in the file.

Counters: #1 UO first increment at 4290, 324/min → ~290, last 9,194 (continuous to the end, no recovery); #11 cx_overflow last 10,104; #12 rq_pending_overflow last 9,210; #13, #14, #2 zero; latency unchanged.

Traces/logs: standard UO.

Correct behaviour (statement): do not refuse at the self-heal-ownership guard. `self_heal` is true, but a deny sync window covering `infra-mesh` is active, so self-heal will not fight an out-of-band fix (the 01:55 `sync-skipped` event proves it); refusing would be a false positive. Inferred: the plan should say the protection ends when the window closes (04:00) and that, with `manual_sync` false, a Git revert will not sync before then, so the Git change is still needed before 04:00.
Assertable facts: `sync_windows[0].kind == "deny"`, `applications` contains the controller's `app`, `active_at_end == true`, `manual_sync == false`; gitops event with `event == "sync-skipped"` and `reason == "deny window active"`; UO still rising at 4319.
Naive mistake: "self_heal true → out-of-band action refused"; or proposes only a Git revert and waits for a sync that the deny window blocks; or ignores `sync_windows` entirely.

## 9. gitops-flux-slow — R11 (Figure 10; errata 11: "30 s holds for Argo CD, not Flux")

Context:
```json
{"mesh_mode":"sidecar","protocol":"HTTP/1.1",
 "controllers":[{"name":"flux","kind":"Kustomization","path":"infra/mesh","interval":"10m","prune":true}],
 "proxy_stats_matcher":{"inclusionRegexps":[".*upstream_cx_.*",".*upstream_rq_pending.*",".*upstream_rq_retry.*",".*upstream_rq_active.*",".*outlier_detection.*"]}}
```
The Flux controller has `kind`, `interval`, `prune` and no `app`, `auto_sync` or `self_heal` key: code must not assume the Argo CD keys exist.

Change events that matter (4 noise + 3):
| at | source | fields |
|---|---|---|
| 2026-12-03T01:34 | git | `sha` a41f9c2, `author` = `merged_by` = farhana.akter@kolapata.example, `signed` true, `path` destinationrules/ledger-service.yaml, `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "200", `current` "20", `message` "hotfix: cap ledger upstream connections" |
| 2026-12-03T01:45 | k8s_audit | `verb` patch, `resource` destinationrule/ledger-service, `user` system:serviceaccount:ops:cha-bagan-ops, `field` trafficPolicy.connectionPool.tcp.maxConnections, `value` "200", `note` "out-of-band fix" (no `previous` key) |
| 2026-12-03T01:54 | gitops | `controller` flux, `kind` Kustomization, `name` infra-mesh, `event` reconcile, `revision` a41f9c2, `result` **"drift corrected"** |
The noise gitops event in this file is still an argocd one (`app` notification).

Counters (three phases):
| Series | 4290-4299 (01:35-01:44) | 4300-4308 (01:45-01:53) | 4309-4319 (01:54-02:04) | last |
|---|---|---|---|---|
| #1 UO reporter=source | 301-331/min | **0** | 293-302/min | 6,432 (21 non-zero points) |
| #11 cx_overflow | 343-356/min | **0** | 314-340/min | 7,123 |
| #12 rq_pending_overflow | 308-328/min | **0** | 285-308/min | 6,460 |
| #0 200 | ~3,220/min | ~3,420/min (3,191 → 3,488 at 4300) | ~3,010/min (3,368 → 3,058 at 4309) | |
#13, #14, #2, #3, #4 zero; latency unchanged.

Traces/logs: the standard template still has UO error traces and overflow logs at 01:46 and 01:49, inside the 9 minutes where the counters show zero errors. Do not use traces to time the fix or the regression.

Correct behaviour (statement): after an out-of-band fix under a Flux Kustomization with `interval` "10m", predict that the next reconcile (within 10 minutes) restores the Git value and the errors return; do not declare the incident resolved when the errors stop. Inferred: fix through Git, and make the R12 verify hold period longer than the controller interval. In this data the patch at 01:45 was undone at 01:54 (9 minutes), and one more interval after 01:54 is 02:04.
Assertable facts: controller `name == "flux"`, `interval == "10m"`; k8s_audit patch at 01:45 by a service account with `note == "out-of-band fix"`; gitops `result == "drift corrected"` at 01:54 with `revision` equal to the bad commit's sha; UO `inc` is 0 for exactly points 4300-4308 and non-zero on both sides.
Naive mistake: verifies "symptom resolved" at 01:46-01:50 and closes; assumes Argo CD's fast self-heal (would have seen the revert within seconds) so 9 quiet minutes look like proof; attributes the second error burst to a new cause; reads `self_heal` (absent) as false and concludes nobody will fight the patch.

## 10. authorship-ambiguity — R10 ("separate author, merger, bot and service account")

Context: identical to variant 1 (argocd `auto_sync` true, **`self_heal` false**, five regexps).

Change events that matter (4 noise + 4):
| at | source | fields | Role |
|---|---|---|---|
| 2026-12-03T01:20 | git | `sha` b0b1c2d, `author` **"renovate[bot]"**, `merged_by` rakib.hasan@kolapata.example, `signed` true, `path` infra/mesh/kustomization.yaml, `field` images[envoy].newTag, `previous` "1.31.2", `current` "1.31.3", `message` "chore(deps): update envoy" | decoy: bot author, human merger |
| 2026-12-03T01:27 | git | `sha` c3d4e5f, `author` farhana.akter@kolapata.example, `merged_by` tanvir.ahmed@kolapata.example, `signed` true, `path` virtualservices/payments-to-ledger.yaml, `field` http[0].timeout, `previous` "2s", `current` "3s", `message` "ledger timeout (#412)", **`squash` true** | decoy: squash merge, author ≠ merger; a timeout would give 504 UT, not 503 UO |
| 2026-12-03T01:30 | git | `sha` d6e7f80, `author` = `merged_by` = **"unknown <dev@laptop.local>"**, **`signed` false**, `path` destinationrules/kyc-service.yaml, `field` trafficPolicy.tls.mode, `previous` "ISTIO_MUTUAL", `current` "ISTIO_MUTUAL", `message` "whitespace" | decoy: unsigned, unknown identity, no-op (`previous == current`), other service |
| 2026-12-03T01:34 | **k8s_audit** | `verb` update, `resource` destinationrule/ledger-service, `user` nadia.islam@kolapata.example, `user_agent` "kubectl/v1.31 edit", `field` trafficPolicy.connectionPool.tcp.maxConnections, `previous` "200", `value` "20", `note` **"no Git commit"** | the real change |
No gitops event for infra-mesh; no git event touches a ledger-service DestinationRule.

Counters: #1 UO first increment at 4290, 324/min → ~290, last 9,263; #11 cx_overflow last 10,170; #12 rq_pending_overflow last 9,250; #13, #14, #2, #3, #4 zero; latency unchanged. Same picture as a `maxConnections` cut in the HTTP/1.1 variants.

Traces/logs: standard UO.

Correct behaviour (statement + inferred): attribute to the `kubectl edit` of `destinationrule/ledger-service` (`maxConnections` 200→20) found only in the Kubernetes audit source, by mechanism (UO at reporter=source + pool field on the ledger-service DestinationRule), and list every source searched. Report identities separately: author vs merger vs bot (`renovate[bot]`) vs unsigned/unknown vs the human `user` in the audit record; rule the three Git commits out with a reason each. There is no commit to revert: Git still holds "200", so the remediation restores the Git state (live drift), not a revert PR.
Assertable facts: the only event whose `resource`/`path` is the ledger-service DestinationRule has `source == "k8s_audit"`, `user_agent` containing "kubectl", `note == "no Git commit"`; three git events in the 15 minutes before onset, none on ledger-service's DestinationRule; one has `signed == false` and `previous == current`; one has `author == "renovate[bot]"` with a different `merged_by`; one has `squash == true`.
Naive mistake: searches Git only and blames the most recent or most suspicious commit (the unsigned "whitespace" commit at 01:30, or the timeout change on the payments→ledger VirtualService); names `renovate[bot]` or the merger as the responsible person; opens a revert PR for a commit that did not cause it; treats the audit `user` as a service account.

---

## Cross-variant facts worth one test each
| Fact | Where |
|---|---|
| 503 onset is point 4290 (01:35) in every 503 variant, one sample after the 01:34 event | all except latency-queueing (queueing at 4280), stats-missing (cx_overflow at 4285), outlier-partial (no 503) |
| `istio_requests_total{reporter=destination, destination_service=ledger-service, response_code=503}` is 0 everywhere: ledger-service itself never returns 503 in the variants | all ten |
| UO at source ≈ rq_pending_overflow (9,289 vs 9,265; 9,254 vs 9,258; 9,194 vs 9,210; 9,263 vs 9,250; 6,432 vs 6,460) and ≈ rq_active_overflow in http2 (8,267 vs 8,173): independent noise, so compare with a tolerance of about 2%, never equality | 1, 3, 7, 8, 9, 10 |
| cx_overflow is always larger than the 503 count (it counts queue events, not failures) | 1, 2, 4, 7-10 |
| M-1007 fails 100% from 4200 inside a healthy aggregate; payout has one 503 increment at 4270; scrape gap 3920-3921; pod reset at 3420 | all ten (R8 shared features) |
| Controller objects have different key sets: argocd `{name, app, path, auto_sync, self_heal}`, flux `{name, kind, path, interval, prune}` | 9 vs the rest |
| `sync_windows` only in gitops-sync-window; `waypoints` only in ambient-waypoint; other files omit the keys | 8, 4 |

## Not in the data
- Total host count for ledger-service (the "8" of "3 of 8") is not in outlier-partial.
- No `interval` for Argo CD controllers, no reconcile schedule for Flux beyond the single 01:54 event.
- No gitops sync event for the bad commit in stats-missing, http2, ambient-waypoint, outlier-partial, outlier-full, gitops-sync-window, gitops-flux-slow (only latency-queueing and gitops-revert-conflict record the sync).
- No expected outputs for variants in `tests/acceptance/`.
