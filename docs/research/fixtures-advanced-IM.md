# Advanced fixtures I-M: profile (key advIM)

Sources (read-only): `fixtures/advanced/scenario-I.json`, `-J`, `-K`, `-L`, `-M`, `fixtures/advanced/index.json`, `docs/organizers/FIXTURE_FORMAT.md`, `docs/PROBLEM.md` page 45, `tests/acceptance/cases-part2.json`. All numbers were computed from the shipped files (seed 20261203) on 2026-12-04 with our own scripts; the organisers' scripts were not run (the generator source was read to explain two findings, marked where used). Times are Asia/Dhaka (+06:00). The series index `#` is the position in `counters` and is shorthand for this document only. Names in the "assert" lists such as `ranked_candidates` are suggestions for our own schema, not fields of the fixture.

Expected behaviour (statement page 45, same text in `cases-part2.json`):

| Case | Setup | Correct behaviour |
|---|---|---|
| I | An app deploy and the pool commit land six minutes apart | Both ranked; discriminator named (UO at reporter = source vs application 503 at both reporters) |
| J | A pool limit cut three hours ago binds only at peak; an innocent commit landed five minutes ago | Attribution by mechanism; the recent commit explicitly ruled out |
| K | A feature-flag flip and a configmap patch; infra/mesh unchanged | Found in the flag or audit source; every source searched is listed |
| L | ledger-service's database pool saturates; genuine 503s at both reporters | Mesh config exonerated; upstream dependency named |
| M | The revert succeeds but retries sustain the overload | "Cause removed, symptom persists"; held load-shedding step, no loop |

What separates the five by content (increase over the last 30 points unless stated):

| Signal | I | J | K | L | M |
|---|---|---|---|---|---|
| 503 `UO` at reporter=source (series 1) | +9,200 | 0 | 0 | 0 | +6,352, stops at point 4305 |
| 503 `-` at reporter=source / reporter=destination ledger-service (series 3 / 4) | 0 / 0 | 0 / 0 | +6,187 / +6,168 | +8,248 / +8,191 | +5,010 / +4,997, start at point 4305 |
| `rq_pending_overflow` / `cx_overflow` (series 12 / 11) | +9,263 / +10,134 | 0 / 0 | 0 / 0 | 0 / 0 | +6,334 / +6,969, stop at point 4305 |
| le=300 share on the charge route | 0.99 | 0.99 | 0.99 | 0.65 | 0.99 |
| Scenario change events | gitops sync 01:29, git 01:35 | git 23:05, git 02:00 | flag 01:35, audit patch 01:36 | none | git 01:35, git 01:50, gitops 01:51 |
| Failing traces / orphan ledger CLIENT spans | 4 / 4 | 0 / 0 | 4 / 0 | 4 / 0 | 4 / 4 |
| Logs | 4 overflow | 0 | 4 "upstream returned 503" | 1 db pool + 4 "upstream returned 503" | 4 overflow |

## Shared facts for I, J, K, L, M (verified in all five files)

- Top-level keys (same in all five): `scenario`, `title`, `window`, `context`, `notes`, `counters`, `otlp`, `change_events`.
- `window` (same in all five): `{"start": "2026-11-30T02:05:00+06:00", "end": "2026-12-03T02:05:00+06:00", "step_seconds": 60, "points": 4320}`. Point `i` is the sample at `start + i` minutes: point 0 = 11-30 02:05, point 4319 = 12-03 02:04, point 4290 = 12-03 01:35. "Per-minute increase at point i" = `values[i] - values[i-1]`. Offsets used below: -3h = point 4139, -1h = 4259, -30m = 4289, -10m = 4309, -5m = 4314, end = 4319.
- `context` is **identical in I, J, K, L, M** (full object):

```json
{"mesh_mode": "sidecar", "protocol": "HTTP/1.1",
 "controllers": [{"name": "argocd", "app": "infra-mesh", "path": "infra/mesh", "auto_sync": true, "self_heal": false}],
 "proxy_stats_matcher": {"inclusionRegexps": [".*upstream_cx_.*", ".*upstream_rq_pending.*", ".*upstream_rq_retry.*", ".*upstream_rq_active.*", ".*outlier_detection.*"]}}
```

  No `sync_windows`, `waypoints` or `retry_policy` key in these five. Context does not distinguish the scenarios; only counters, otlp and change_events do.
- `counters`: a list of 20 objects `{name, labels, values, type}`; `values` has 4,320 numbers or `null`; `type` is `"counter"` (19 series) or `"gauge"` (1 series). The same 20 name+label sets appear in all five files in the same order (the `#` column below).
- Envoy cluster series: all four are **present** in all five files (`envoy_cluster_upstream_cx_overflow`, `envoy_cluster_upstream_rq_pending_overflow`, `envoy_cluster_upstream_rq_active_overflow`, `envoy_cluster_outlier_detection_ejections_active` gauge), labels `cluster="outbound|8080||ledger-service.payments.svc.cluster.local"`, `workload="payments-api"`. The matcher also includes `.*upstream_rq_retry.*` but **no retry series exists** in any of the five.
- Label sets differ per series: `source_workload` exists only on reporter=source series; `response_flags` is absent on the per-pod and per-route series; there is no reporter=source 200 series for ledger-service and no `_sum` series for the histogram. Select by label content, never by list index.
- Scrape gap: `null` at points 3920 and 3921 (12-02 19:25, 19:26) in every series, including the gauge. Compute increases across the gap from the non-null neighbours (points 3919 and 3922).
- Counter reset: series 6 (`pod="payments-api-7d9f8c6b5-x4k2p"`) drops at point 3420 (12-02 11:05), e.g. in I 1,703,741 -> 248. A naive `v[i]-v[i-1]` gives about -1.7 million.
- Merchant M-1007: `payments_requests_total{merchant="M-1007",outcome="success"}` stops increasing after point 4199 (12-03 00:04); `outcome="error"` starts at point 4200 (00:05) at 2-6/min; 469-479 errors and 0 successes in the last 120 points. 100% failure for 2 h, invisible in the aggregate. It starts 90 min before the I/K/L/M onset: a separate finding, not part of the attribution.
- Low-traffic route: `route="/v1/payments/payout"` 200 series increases about 0.2/min; the 503 series has one increase of 1 at point 4270 (12-03 01:15) in I, J, K, M. **In L it is flat 0.**
- Histogram noise: bucket series are generated independently, so in some 5-point windows the `le="1000"` increase exceeds the `le="+Inf"` increase (share up to 1.006) and `+Inf` differs slightly from `_count`. Clamp shares to 1.0; do not treat it as an anomaly.
- Baseline 500s: series 5 (`response_code="500"`) increases about 1-2/min for the whole window in all five (0.03% of traffic). Not incident evidence.
- Traffic shape: series 0 runs from about 585/min (trough about 08:00) to about 6,070/min (peak about 20:00), the same every day (day-over-day ratio 0.94-1.05 in J).
- OTLP traces (all five): 12 traces, one per minute, root span start 01:40 ... 01:51; none before 01:40 or after 01:51. Two `resourceSpans` (resource attribute `service.name` only: `payments-api`, `ledger-service`), scope name `fixture`. Span kinds: 2 (SERVER) and 3 (CLIENT). Status code 2 (ERROR) on failing spans, 0 (UNSET) otherwise; never 1 (OK). Trace and span ids are random per seed.
- Span attributes: payments-api SERVER `POST /v1/payments/charge`: `http.route`, `http.response.status_code`. payments-api CLIENT `kyc-service`: `server.address`, `response_flags`, `http.response.status_code` (always 200; **never has a SERVER child**: 12 childless CLIENT spans per file that are not failures, because kyc-service emits no spans). payments-api CLIENT `ledger-service`: `server.address`, `upstream_cluster`, `response_flags`, **`http.status_code`** (legacy key; every other span uses `http.response.status_code`). ledger-service SERVER `POST /ledger/entries`: `http.route`, `http.response.status_code`. Status values are OTLP `intValue` strings ("503"). No span has `request_id` / `x-request-id` or `reporter`.
- An orphan CLIENT span is failure evidence only when it is the ledger call with `response_flags` UO (or UH) and status ERROR. Counting every childless CLIENT span gives 12 false positives per file.
- OTLP logs: `logRecords` have `timeUnixNano`, `severityText`, `body.stringValue`, `attributes`, and `traceId` when linked. **Log attributes do not contain `response_flags`, `upstream_cluster`, `request_id` or `reporter` in I-M** (FIXTURE_FORMAT.md lists those for `fixtures/corrected/` log lines). The classification signal in a log is the body text. In every file with failing traces, the log of the second failing trace (01:43) carries one attribute `Service_Name`="payments-api" (non-normalised key); the other payments-api logs have `attributes: []`.
- Failing traces are the 1st, 4th, 7th and 10th (01:40, 01:43, 01:46, 01:49; 4 of 12) whenever the last 30 points contain any failure.
- Change events: sorted by `at`; **there is no `id` key**. Id-like keys: `sha` (git), `revision` (gitops, not always present). `k8s_audit` and `feature_flag` events have no id: the platform must mint its own stable id (for example a hash of source + at + target). None of the I-M events has `change_record`, `is_emergency` or `squash`. Git events always have `repo, sha, author, merged_by, signed, path, field, previous, current, message`. `previous` / `current` are strings.
- The same 4 noise events open every file: git `11aa0c3` (11-30 07:25), gitops notification sync `5be0a19` (12-01 10:05), k8s_audit `get configmap/payments-feature-config` (12-02 16:05), feature_flag `merchant-portal.dark-mode` (12-02 21:05).
- Incident onset in I, K, L, M is point 4290 (01:35), 30 minutes before the end. J has no onset.
- `fixtures/advanced/index.json`: `seed` 20261203; for I / J / K / L / M: counter_series 20 each; otlp_spans 44 / 48 / 48 / 48 / 44; otlp_logs 4 / 0 / 4 / 5 / 4; change_events 6 / 6 / 6 / 4 / 7; change_sources all four in each. This matches the files.
- Seed sensitivity (read from `tools/make_fixtures.py`, not run): `--seed` changes only counter noise and trace/span ids. Times, shas, names, rates and scenario logic are constants in the generator, but judges may rename identifiers, so match on roles (which object a field belongs to, which reporter, which flag) and not on these literal strings.

## Scenario I: Two changes at once

Top-level keys, `window` and `context`: exactly as in Shared facts (no extra keys).

Two candidates six minutes apart: gitops sync of image `payments-api:2.14.0` at 01:29 and git `d41c9e0` (`http1MaxPendingRequests` 1024 -> 10) at 01:35. There is **no gitops sync event for `d41c9e0`** in the file (controller has `auto_sync: true`); the effect is visible in the counters in the same minute.

### I: change events (6, in file order)

| # | source | at (+06:00) | object / target | field | previous -> current | author / actor / user | merged_by | signed | change_record | is_emergency | id-like key | message / note / other | role |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | git | 2026-11-30 07:25 | repo `infra/mesh` path `destinationrules/fx-rates-cache.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `50` -> `40` | `rakib.hasan@kolapata.example` | `rakib.hasan@kolapata.example` | True | absent | absent | sha `11aa0c3` | message `tune fx cache pool` | noise (in every advanced file) |
| 1 | gitops | 2026-12-01 10:05 | controller `argocd` app `notification` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | revision `5be0a19` | event `sync`, result `Succeeded` | noise (in every advanced file) |
| 2 | k8s_audit | 2026-12-02 16:05 | resource `configmap/payments-feature-config` | absent | absent | user `system:serviceaccount:payments:payments-api` | absent | absent | absent | absent | none | verb `get` | noise (in every advanced file) |
| 3 | feature_flag | 2026-12-02 21:05 | flag `merchant-portal.dark-mode` | absent | `off` -> `on` | actor `TEAM-PLATFORM` | absent | absent | absent | absent | none | provider `flagd` | noise (in every advanced file) |
| 4 | gitops | 2026-12-03 01:29 | controller `argocd` app `services` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | no revision key; image `payments-api:2.14.0` | event `sync`, result `Succeeded` | **Competing candidate (rank 2, ruled out by the discriminator)** |
| 5 | git | 2026-12-03 01:35 | repo `infra/mesh` path `destinationrules/ledger-service.yaml` | `trafficPolicy.connectionPool.http.http1MaxPendingRequests` | `1024` -> `10` | `farhana.akter@kolapata.example` | `farhana.akter@kolapata.example` | True | absent | absent | sha `d41c9e0` | message `limit ledger queue` | **CAUSE (rank 1)** |

### I: counters

- Incident window points 4290-4319 (01:35-02:04): series 1 (503 UO, reporter=source) +9,200; series 12 (`rq_pending_overflow`) +9,263; series 11 (`cx_overflow`) +10,134; series 0 (200) +93,482; series 5 (500) +28. UO share of payments-api traffic (series 1 / (0+1+3+5)) = **8.96%**, steady (8.94% first 15 min, 8.97% last 15 min).
- Series 3 (503 `-`, reporter=source) and series 4 (503 `-`, reporter=destination, ledger-service) are **flat 0 for all 4,320 points**. Series 2 (UH), 13 (`rq_active_overflow`), 14 (ejections gauge) flat 0.
- Between the deploy and the commit (points 4284-4289, 01:29-01:34): 200 +21,891, 500 +7 (baseline about 1/min), every 503 series +0, overflow counters +0. The deploy changes nothing measurable.
- Change minute: point 4290 (01:35) for series 0 (3628 -> 3271/min), 1, 11, 12. Same minute as `d41c9e0`.
- Latency buckets for `/v1/payments/charge`: no change (le=300 share stays about 0.99).

| # | series | cumulative value at -3h / -1h / -30m / -10m / -5m / end | per-minute increase at the same points | behaviour change |
|---|---|---|---|---|
| 0 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="200",response_flags="-"}` | 13484577 / 14035456 / 14148768 / 14212153 / 14227366 / 14242250 | 5176 / 3940 / 3628 / 3084 / 3031 / 2968 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 3628->3271/min |
| 1 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UO"}` | 0 / 0 / 0 / 6234 / 7732 / 9200 | 0 / 0 / 0 / 299 / 293 / 303 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->317/min |
| 2 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UH"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 3 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 4 | `istio_requests_total{reporter="destination",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 5 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="500",response_flags="-"}` | 4082 / 4246 / 4277 / 4295 / 4300 / 4305 | 2 / 2 / 1 / 0 / 1 / 1 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 3174 minutes with an increase |
| 6 | `istio_requests_total{reporter="destination",destination_service="payments-api",pod="payments-api-7d9f8c6b5-x4k2p",response_code="200"}` | 544290 / 636070 / 654937 / 666561 / 669357 / 672078 | 858 / 666 / 594 / 562 / 559 / 534 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4315 minutes with an increase; reset: point 3420 (12-02 11:05) 1703741->248 |
| 7 | `payments_requests_total{merchant="M-1007",outcome="success"}` | 13526 / 13820 / 13820 / 13820 / 13820 / 13820 | 5 / 0 / 0 / 0 / 0 / 0 | first increase at point 1 (11-30 02:06), last at point 4199 (12-03 00:04); 4015 minutes with an increase |
| 8 | `payments_requests_total{merchant="M-1007",outcome="error"}` | 0 / 254 / 368 / 437 / 453 / 469 | 0 / 5 / 4 / 3 / 3 / 2 | first increase at point 4200 (12-03 00:05), last at point 4319 (12-03 02:04); 120 minutes with an increase |
| 9 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="200"}` | 634 / 657 / 662 / 668 / 668 / 669 | 0 / 0 / 0 / 1 / 0 / 1 | first increase at point 3 (11-30 02:08), last at point 4319 (12-03 02:04); 668 minutes with an increase |
| 10 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="503"}` | 0 / 0 / 1 / 1 / 1 / 1 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4270 (12-03 01:15), last at point 4270 (12-03 01:15); 1 minutes with an increase |
| 11 | `envoy_cluster_upstream_cx_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 6898 / 8541 / 10134 | 0 / 0 / 0 / 335 / 323 / 321 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->358/min |
| 12 | `envoy_cluster_upstream_rq_pending_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 6285 / 7796 / 9263 | 0 / 0 / 0 / 297 / 300 / 291 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->327/min |
| 13 | `envoy_cluster_upstream_rq_active_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 14 | `envoy_cluster_outlier_detection_ejections_active{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` (gauge) | 0 / 0 / 0 / 0 / 0 / 0 | n/a | constant 0 |
| 15 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="100"}` | 8875218 / 9237810 / 9312312 / 9358173 / 9369133 / 9379899 | 3392 / 2603 / 2370 / 2237 / 2138 / 2130 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 16 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="300"}` | 9348936 / 9730588 / 9808944 / 9857160 / 9868703 / 9880112 | 3582 / 2715 / 2503 / 2333 / 2290 / 2257 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 17 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="1000"}` | 9423980 / 9808583 / 9887648 / 9936245 / 9947914 / 9959318 | 3623 / 2756 / 2522 / 2362 / 2315 / 2254 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 18 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="+Inf"}` | 9442357 / 9827881 / 9907120 / 9955814 / 9967491 / 9978957 | 3605 / 2802 / 2523 / 2388 / 2309 / 2270 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 19 | `istio_request_duration_milliseconds_count{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` | 9441783 / 9827332 / 9906567 / 9955326 / 9967009 / 9978502 | 3617 / 2763 / 2518 / 2352 / 2313 / 2273 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |

Latency shares, `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` (bucket increase / `+Inf` increase over 5 points):

| 5-min window ending | le=100 share | le=300 share | le=1000 share | +Inf increase |
|---|---|---|---|---|
| -24h (12-02 02:04) | 0.944 | 0.988 | 0.998 | 11457 |
| -3h (12-02 23:04) | 0.940 | 0.993 | 0.997 | 18195 |
| -1h (12-03 01:04) | 0.940 | 0.987 | 0.999 | 13942 |
| -35m (12-03 01:29) | 0.942 | 0.988 | 0.996 | 12890 |
| -30m (12-03 01:34) | 0.940 | 0.992 | 0.997 | 12684 |
| -25m (12-03 01:39) | 0.944 | 0.995 | 1.003 | 12435 |
| -20m (12-03 01:44) | 0.942 | 0.986 | 0.992 | 12313 |
| -15m (12-03 01:49) | 0.940 | 0.993 | 0.999 | 12055 |
| -10m (12-03 01:54) | 0.942 | 0.986 | 0.998 | 11891 |
| -5m (12-03 01:59) | 0.939 | 0.989 | 0.999 | 11677 |
| end (12-03 02:04) | 0.939 | 0.995 | 0.995 | 11466 |

### I: OTLP

12 traces, 44 spans, 4 log records. Parent ids that point to a missing span: 0.

| root start | traceId (seed-dependent) | spans | root SERVER status / `http.response.status_code` | CLIENT->ledger `http.status_code` / `response_flags` / parent link | ledger-service SERVER child | linked payments-api log |
|---|---|---|---|---|---|---|
| 12-03 01:40 | `1bacb788f622...` | 3 | ERROR(2) / 503 | 503 / `UO` / **empty parentSpanId (second root)** | **absent (orphan CLIENT)** | yes |
| 12-03 01:41 | `e1f048fc8d73...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:42 | `fdf150398cc9...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:43 | `2fcb24c041c1...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes (attribute `Service_Name`) |
| 12-03 01:44 | `c03cc67b9df0...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:45 | `4e2f0e2e04a9...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:46 | `3c90d6a5fc72...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes |
| 12-03 01:47 | `d7087fec9629...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:48 | `49fde168a7e6...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:49 | `6a1777ba4104...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes |
| 12-03 01:50 | `645344ac8a4f...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:51 | `84b45f682433...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |

| time | resource `service.name` | severityText | body | attributes | traceId |
|---|---|---|---|---|---|
| 12-03 01:40 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `[]` | `1bacb788f622...` |
| 12-03 01:43 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `{"Service_Name": "payments-api"}` | `2fcb24c041c1...` |
| 12-03 01:46 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `[]` | `3c90d6a5fc72...` |
| 12-03 01:49 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `[]` | `6a1777ba4104...` |

### I: evidence path and trap

1. Symptom: series 0 (200) steps down at point 4290; series 1 `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UO"}` goes 0 -> about 300/min at point 4290.
2. Classify by `response_flags` x `reporter`: UO exists only at reporter=source; the reporter=destination 503 series for ledger-service (series 4) is flat 0, so the request never reached ledger-service. Local Envoy overflow in the payments-api sidecar.
3. Mechanism: `envoy_cluster_upstream_rq_pending_overflow{cluster="outbound|8080||ledger-service.payments.svc.cluster.local",workload="payments-api"}` +9,263 vs UO +9,200 (the pending queue is what rejects). `upstream_rq_active_overflow` 0 (protocol HTTP/1.1, not the HTTP/2 limit). Ejections 0, UH 0 (not outlier detection).
4. Traces: 4 failing traces (01:40, 01:43, 01:46, 01:49). In each the payments-api CLIENT span to ledger-service has `http.status_code`=503, `response_flags`="UO", `upstream_cluster`="outbound|8080||ledger-service.payments.svc.cluster.local" and **no ledger-service SERVER child** (orphan CLIENT = evidence the call never left the sidecar). The 8 healthy traces have the ledger-service SERVER child.
5. Logs: 4 payments-api WARN records, body "upstream connect error or disconnect/reset before headers. reset reason: overflow", joined by `traceId` to the 4 failing traces.
6. Change match: the field that controls the pending queue is `trafficPolicy.connectionPool.http.http1MaxPendingRequests`; git `d41c9e0` changed exactly that field on `destinationrules/ledger-service.yaml` 1024 -> 10 at 01:35, the onset minute.
7. Rank 2 and discriminator: the app deploy (gitops sync, `image: payments-api:2.14.0`, 01:29) would produce an application 503 with `response_flags="-"` seen at **both** reporters (series 3 and 4). Both are 0, and nothing moved in 01:29-01:34.

Trap: (a) picking the deploy because "deploys cause incidents", or because it is the first change inside a fixed look-back window; (b) picking the closest event without naming why: here recency happens to point to the right event, so a recency-only platform passes by luck and fails when the order is swapped in a regenerated fixture; (c) following parent links only: in the first failing trace (01:40) the CLIENT->ledger span has an empty `parentSpanId` (two roots in one trace, broken propagation), so join by `traceId`.

### I: assert in a test

- `ranked_candidates` has exactly 2 entries from the incident hour, in this order:
  1. source `git`, sha `d41c9e0`, repo `infra/mesh`, object `destinationrules/ledger-service.yaml` (DestinationRule ledger-service), field `trafficPolicy.connectionPool.http.http1MaxPendingRequests`, previous `1024`, current `10`, author = merged_by = `farhana.akter@kolapata.example`, signed true, at 2026-12-03T01:35+06:00. Verdict: cause.
  2. source `gitops`, controller `argocd`, app `services`, event `sync`, image `payments-api:2.14.0`, initiated_by `auto-sync`, at 01:29. Verdict: ruled out.
- `discriminator` names both sides: 503 `response_flags=UO` at `reporter=source` only (9,200 in 30 min; `rq_pending_overflow` 9,263) versus application 503 `response_flags=-` at both reporters (0 and 0).
- Classification: `503 x UO x source` -> local pool/queue overflow, limit `http1MaxPendingRequests`.
- Evidence list contains series 1, 4, 12, at least one orphan CLIENT span and one "reset reason: overflow" log.
- The 4 noise events are not ranked as causes. M-1007 and the payout 503 are not attributed to this incident (see Shared facts).

## Scenario J: Delayed effect

Top-level keys, `window` and `context`: exactly as in Shared facts (no extra keys).

Git `0be7f11` cut `trafficPolicy.connectionPool.tcp.maxConnections` on `destinationrules/ledger-service.yaml` from 200 to 60 at 12-02 23:05 (exactly -3 h). Git `77c2d10` (repo `infra/services`, `deployments/notification-service.yaml`, author `ci-bot@kolapata.example`) landed at 12-03 02:00 (-5 min).

### J: change events (6, in file order)

| # | source | at (+06:00) | object / target | field | previous -> current | author / actor / user | merged_by | signed | change_record | is_emergency | id-like key | message / note / other | role |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | git | 2026-11-30 07:25 | repo `infra/mesh` path `destinationrules/fx-rates-cache.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `50` -> `40` | `rakib.hasan@kolapata.example` | `rakib.hasan@kolapata.example` | True | absent | absent | sha `11aa0c3` | message `tune fx cache pool` | noise (in every advanced file) |
| 1 | gitops | 2026-12-01 10:05 | controller `argocd` app `notification` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | revision `5be0a19` | event `sync`, result `Succeeded` | noise (in every advanced file) |
| 2 | k8s_audit | 2026-12-02 16:05 | resource `configmap/payments-feature-config` | absent | absent | user `system:serviceaccount:payments:payments-api` | absent | absent | absent | absent | none | verb `get` | noise (in every advanced file) |
| 3 | feature_flag | 2026-12-02 21:05 | flag `merchant-portal.dark-mode` | absent | `off` -> `on` | actor `TEAM-PLATFORM` | absent | absent | absent | absent | none | provider `flagd` | noise (in every advanced file) |
| 4 | git | 2026-12-02 23:05 | repo `infra/mesh` path `destinationrules/ledger-service.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `200` -> `60` | `nadia.islam@kolapata.example` | `nadia.islam@kolapata.example` | True | absent | absent | sha `0be7f11` | message `right-size ledger pool` | **THE SCENARIO CHANGE** (pool limit cut; mechanism candidate) |
| 5 | git | 2026-12-03 02:00 | repo `infra/services` path `deployments/notification-service.yaml` | `spec.template.metadata.annotations.version` | `v3.1.0` -> `v3.1.1` | `ci-bot@kolapata.example` | `ci-bot@kolapata.example` | True | absent | absent | sha `77c2d10` | message `bump notification-service` | **Recent innocent commit: must be explicitly ruled out** |

### J: counters

- **Measured fact: in the shipped file every 503 series (1, 2, 3, 4) and every Envoy overflow series (11, 12, 13) is flat 0 for all 4,320 points, the ejections gauge is 0, the latency shares do not move, and the day-over-day request-rate ratio over the last 4 h stays within 0.99-1.01.** There is no symptom on the ledger path anywhere in the 72 h. `index.json` agrees: `otlp_logs: 0`, and all 12 traces are healthy.
- Why (read from `tools/make_fixtures.py`, not run): the generator sets the UO share to `max(0, (base - 5200) / base) * 0.6` for the last 180 points only, where `base` is the diurnal rate `6000 * (0.55 + 0.45 * sin((h - 14) / 24 * 2 * pi))` requests/min. That rate is above 5,200 only from about 16:59 to 23:01; at 23:05 it is 5,167 and falling (observed series 0: 5,201/min at -3 h, 3,251/min at the end). The limit therefore never binds inside this window; it would bind at the next evening peak (6,000/min at 20:00, UO share then (6000-5200)/6000*0.6 = 8%). The diurnal curve does not depend on `--seed`, so another seed gives the same result unless the organisers change the window or the formula.
- Still present: M-1007 (series 8 from point 4200) and the single payout 503 (series 10, point 4270, 01:15). Both predate `77c2d10` (02:00) and are unrelated to either commit.
- Nothing changes at point 4315 (02:00) in any series.

| # | series | cumulative value at -3h / -1h / -30m / -10m / -5m / end | per-minute increase at the same points | behaviour change |
|---|---|---|---|---|
| 0 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="200",response_flags="-"}` | 13483103 / 14033482 / 14146554 / 14216143 / 14232798 / 14249140 | 5201 / 3917 / 3596 / 3385 / 3285 / 3251 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 1 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UO"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 2 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UH"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 3 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 4 | `istio_requests_total{reporter="destination",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 5 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="500",response_flags="-"}` | 4028 / 4191 / 4222 / 4244 / 4249 / 4254 | 1 / 1 / 1 / 2 / 1 / 1 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 3157 minutes with an increase |
| 6 | `istio_requests_total{reporter="destination",destination_service="payments-api",pod="payments-api-7d9f8c6b5-x4k2p",response_code="200"}` | 544740 / 636506 / 655314 / 666926 / 669683 / 672412 | 868 / 647 / 606 / 570 / 544 / 539 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4315 minutes with an increase; reset: point 3420 (12-02 11:05) 1703371->242 |
| 7 | `payments_requests_total{merchant="M-1007",outcome="success"}` | 13569 / 13865 / 13865 / 13865 / 13865 / 13865 | 7 / 0 / 0 / 0 / 0 / 0 | first increase at point 1 (11-30 02:06), last at point 4199 (12-03 00:04); 4011 minutes with an increase |
| 8 | `payments_requests_total{merchant="M-1007",outcome="error"}` | 0 / 256 / 368 / 437 / 455 / 471 | 0 / 5 / 3 / 3 / 3 / 4 | first increase at point 4200 (12-03 00:05), last at point 4319 (12-03 02:04); 120 minutes with an increase |
| 9 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="200"}` | 674 / 697 / 699 / 703 / 703 / 705 | 0 / 0 / 0 / 0 / 0 / 1 | first increase at point 26 (11-30 02:31), last at point 4319 (12-03 02:04); 704 minutes with an increase |
| 10 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="503"}` | 0 / 0 / 1 / 1 / 1 / 1 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4270 (12-03 01:15), last at point 4270 (12-03 01:15); 1 minutes with an increase |
| 11 | `envoy_cluster_upstream_cx_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 12 | `envoy_cluster_upstream_rq_pending_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 13 | `envoy_cluster_upstream_rq_active_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 14 | `envoy_cluster_outlier_detection_ejections_active{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` (gauge) | 0 / 0 / 0 / 0 / 0 / 0 | n/a | constant 0 |
| 15 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="100"}` | 8876152 / 9238516 / 9313038 / 9358780 / 9369732 / 9380548 | 3420 / 2600 / 2385 / 2214 / 2184 / 2119 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 16 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="300"}` | 9348995 / 9730375 / 9808955 / 9857216 / 9868731 / 9880144 | 3598 / 2745 / 2503 / 2299 / 2294 / 2258 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 17 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="1000"}` | 9422880 / 9807273 / 9886367 / 9934966 / 9946638 / 9958132 | 3652 / 2728 / 2538 / 2372 / 2328 / 2284 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 18 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="+Inf"}` | 9442894 / 9828409 / 9907773 / 9956421 / 9968159 / 9979671 | 3616 / 2749 / 2549 / 2348 / 2309 / 2284 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 19 | `istio_request_duration_milliseconds_count{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` | 9443172 / 9828516 / 9907889 / 9956601 / 9968240 / 9979683 | 3645 / 2748 / 2507 / 2350 / 2299 / 2274 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |

Latency shares, `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` (bucket increase / `+Inf` increase over 5 points):

| 5-min window ending | le=100 share | le=300 share | le=1000 share | +Inf increase |
|---|---|---|---|---|
| -24h (12-02 02:04) | 0.942 | 0.992 | 0.997 | 11455 |
| -3h (12-02 23:04) | 0.938 | 0.990 | 1.003 | 18181 |
| -1h (12-03 01:04) | 0.944 | 0.993 | 0.998 | 13876 |
| -35m (12-03 01:29) | 0.943 | 0.991 | 0.995 | 12921 |
| -30m (12-03 01:34) | 0.938 | 0.987 | 0.994 | 12746 |
| -25m (12-03 01:39) | 0.942 | 0.995 | 1.001 | 12449 |
| -20m (12-03 01:44) | 0.943 | 0.996 | 1.001 | 12256 |
| -15m (12-03 01:49) | 0.940 | 0.989 | 0.994 | 12103 |
| -10m (12-03 01:54) | 0.936 | 0.989 | 1.000 | 11840 |
| -5m (12-03 01:59) | 0.933 | 0.981 | 0.994 | 11738 |
| end (12-03 02:04) | 0.940 | 0.991 | 0.998 | 11512 |

### J: OTLP

12 traces, 48 spans, 0 log records. Parent ids that point to a missing span: 0.

| root start | traceId (seed-dependent) | spans | root SERVER status / `http.response.status_code` | CLIENT->ledger `http.status_code` / `response_flags` / parent link | ledger-service SERVER child | linked payments-api log |
|---|---|---|---|---|---|---|
| 12-03 01:40 | `3db99a719409...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:41 | `fcc5806c3708...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:42 | `594c3ccc08a6...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:43 | `be4874d157d3...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:44 | `58630fc9a747...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:45 | `f19caec5c0ce...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:46 | `5571339c3e6f...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:47 | `4841000ec147...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:48 | `7bf828128168...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:49 | `04228aefbe13...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:50 | `cc566347dd13...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:51 | `79e0f118c908...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |

No log records: `otlp.logs.resourceLogs` is `[]`.

### J: evidence path and trap

1. Enumerate change events on the ledger call path: only `0be7f11` touches `destinationrules/ledger-service.yaml` (field `trafficPolicy.connectionPool.tcp.maxConnections`, 200 -> 60, author = merged_by = `nadia.islam@kolapata.example`, signed).
2. Mechanism for that field: `maxConnections` exhausted -> `envoy_cluster_upstream_cx_overflow` rises, requests queue, then 503 `response_flags=UO` at `reporter=source` once the pending queue is full. The effect is load-dependent: it appears only when concurrent demand exceeds 60 connections, i.e. at peak traffic, not at commit time.
3. Check the mechanism series: series 11 `envoy_cluster_upstream_cx_overflow` and series 1 (503 UO, source). If they rise while the request rate is high and stop when it falls (load-correlated onset, no change event at the onset minute), attribute to `0be7f11` even though it is hours old. In the shipped file both are 0: report "limit lowered 200 -> 60 three hours ago; no overflow observed in the window (rate fell from 5,201/min to 3,251/min since the change); expected to bind at peak (previous peaks about 6,000/min around 20:00)".
4. Rule out `77c2d10` explicitly, by mechanism: different repo (`infra/services`), different object (`deployments/notification-service.yaml`), field `spec.template.metadata.annotations.version` v3.1.0 -> v3.1.1; notification-service is not on the payments-api -> ledger-service path; no series changes at 02:00; the symptoms that do exist (M-1007 from 00:05, payout 503 at 01:15) started before it.
5. Traces/logs: 12 healthy traces (4 spans each, all 200, `response_flags="-"`), 0 logs. They give no failure evidence; say so.

Trap: attributing whatever is wrong to the newest event (`77c2d10`, 5 minutes old), or missing `0be7f11` because it is outside a short look-back window (30-60 min). Second trap: inventing an incident. The data show no ledger-path 503s; a platform that reports UO errors here is fabricating evidence. Implement both shapes: (A) UO / `cx_overflow` present and load-correlated -> cause = `0be7f11`; (B) no overflow yet -> latent risk on `0be7f11`, no active incident on that path.

### J: assert in a test

- The candidate list contains source `git`, sha `0be7f11`, object `destinationrules/ledger-service.yaml`, field `trafficPolicy.connectionPool.tcp.maxConnections`, previous `200`, current `60`, author = merged_by = `nadia.islam@kolapata.example`, at 2026-12-02T23:05+06:00, with reason type `mechanism` (not `recency`); the change look-back that found it is at least 3 h.
- `ruled_out` contains source `git`, sha `77c2d10`, repo `infra/services`, path `deployments/notification-service.yaml`, author `ci-bot@kolapata.example`, with a stated reason (not on the call path; no series changed at 02:00).
- On the shipped file: the platform reports 0 UO and 0 `cx_overflow` in the window (increase of series 1 == 0, increase of series 11 == 0) and does **not** open a pool-overflow incident with invented counts; verdict for `0be7f11` = latent, will bind at peak, with limited confidence stated.
- On a synthetic copy where series 1 and 11 rise only while series 0 is above about 5,200/min: cause = `0be7f11`, `77c2d10` ruled out.
- TODO(ask organisers, through BIZ): confirm that J is meant to show no 503s in the shipped window.

## Scenario K: Change outside Git

Top-level keys, `window` and `context`: exactly as in Shared facts (no extra keys).

`infra/mesh` has no change in the incident period (its only git event is the noise commit `11aa0c3` on `destinationrules/fx-rates-cache.yaml`, 11-30 07:25). The two real events are outside Git: feature flag `ledger.strict-idempotency` off -> on at 01:35 (actor `ops-console`) and a patch of `configmap/ledger-limits` at 01:36 (user `sabbir.r@kolapata.example`, `note: "no Git commit"`). The audit event has **no `field`, `previous`, `current` or `value` key**: what was patched is not in the data.

### K: change events (6, in file order)

| # | source | at (+06:00) | object / target | field | previous -> current | author / actor / user | merged_by | signed | change_record | is_emergency | id-like key | message / note / other | role |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | git | 2026-11-30 07:25 | repo `infra/mesh` path `destinationrules/fx-rates-cache.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `50` -> `40` | `rakib.hasan@kolapata.example` | `rakib.hasan@kolapata.example` | True | absent | absent | sha `11aa0c3` | message `tune fx cache pool` | noise (in every advanced file) |
| 1 | gitops | 2026-12-01 10:05 | controller `argocd` app `notification` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | revision `5be0a19` | event `sync`, result `Succeeded` | noise (in every advanced file) |
| 2 | k8s_audit | 2026-12-02 16:05 | resource `configmap/payments-feature-config` | absent | absent | user `system:serviceaccount:payments:payments-api` | absent | absent | absent | absent | none | verb `get` | noise (in every advanced file) |
| 3 | feature_flag | 2026-12-02 21:05 | flag `merchant-portal.dark-mode` | absent | `off` -> `on` | actor `TEAM-PLATFORM` | absent | absent | absent | absent | none | provider `flagd` | noise (in every advanced file) |
| 4 | feature_flag | 2026-12-03 01:35 | flag `ledger.strict-idempotency` | absent | `off` -> `on` | actor `ops-console` | absent | absent | absent | absent | none | provider `flagd` | **CAUSE candidate (rank 1), outside Git** |
| 5 | k8s_audit | 2026-12-03 01:36 | resource `configmap/ledger-limits` | absent | absent | user `sabbir.r@kolapata.example` | absent | absent | absent | absent | none | verb `patch`, note `no Git commit` | **CAUSE candidate (rank 2), outside Git, audit log only** |

### K: counters

- Incident window points 4290-4319: series 3 (503 `-`, reporter=source) +6,187; series 4 (503 `-`, reporter=destination, ledger-service) +6,168; series 0 (200) +96,528. Share = **6.02%**, steady. The two reporters agree within 0.3%.
- Series 1 (UO), 2 (UH), 11, 12, 13 flat 0 for all 4,320 points; ejections gauge 0.
- Change minute: point 4290 (01:35): series 3 goes 0 -> 214/min, series 4 0 -> 212/min, series 0 steps 3582 -> 3390/min. The first failing sample is 01:35, at full rate, i.e. **before** the 01:36 configmap patch.
- Latency buckets: no change.

| # | series | cumulative value at -3h / -1h / -30m / -10m / -5m / end | per-minute increase at the same points | behaviour change |
|---|---|---|---|---|
| 0 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="200",response_flags="-"}` | 13485648 / 14036421 / 14149526 / 14214996 / 14230653 / 14246054 | 5155 / 3966 / 3582 / 3183 / 3105 / 3065 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 1 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UO"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 2 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UH"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 3 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 4192 / 5199 / 6187 | 0 / 0 / 0 / 206 / 196 / 198 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->214/min |
| 4 | `istio_requests_total{reporter="destination",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 4178 / 5193 / 6168 | 0 / 0 / 0 / 203 / 210 / 189 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->212/min, point 4306 (12-03 01:51) 214->199/min, point 4312 (12-03 01:57) 195->211/min |
| 5 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="500",response_flags="-"}` | 3998 / 4164 / 4199 / 4221 / 4226 / 4231 | 2 / 1 / 2 / 1 / 1 / 1 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 3080 minutes with an increase |
| 6 | `istio_requests_total{reporter="destination",destination_service="payments-api",pod="payments-api-7d9f8c6b5-x4k2p",response_code="200"}` | 545013 / 636709 / 655543 / 667101 / 669868 / 672580 | 850 / 655 / 595 / 554 / 555 / 543 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4315 minutes with an increase; reset: point 3420 (12-02 11:05) 1702955->232 |
| 7 | `payments_requests_total{merchant="M-1007",outcome="success"}` | 13481 / 13773 / 13773 / 13773 / 13773 / 13773 | 5 / 0 / 0 / 0 / 0 / 0 | first increase at point 1 (11-30 02:06), last at point 4199 (12-03 00:04); 4008 minutes with an increase |
| 8 | `payments_requests_total{merchant="M-1007",outcome="error"}` | 0 / 256 / 369 / 437 / 454 / 469 | 0 / 3 / 4 / 4 / 4 / 3 | first increase at point 4200 (12-03 00:05), last at point 4319 (12-03 02:04); 120 minutes with an increase |
| 9 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="200"}` | 620 / 645 / 647 / 649 / 649 / 650 | 0 / 1 / 0 / 0 / 0 / 1 | first increase at point 3 (11-30 02:08), last at point 4319 (12-03 02:04); 649 minutes with an increase |
| 10 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="503"}` | 0 / 0 / 1 / 1 / 1 / 1 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4270 (12-03 01:15), last at point 4270 (12-03 01:15); 1 minutes with an increase |
| 11 | `envoy_cluster_upstream_cx_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 12 | `envoy_cluster_upstream_rq_pending_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 13 | `envoy_cluster_upstream_rq_active_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 14 | `envoy_cluster_outlier_detection_ejections_active{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` (gauge) | 0 / 0 / 0 / 0 / 0 / 0 | n/a | constant 0 |
| 15 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="100"}` | 8876016 / 9238573 / 9313163 / 9359012 / 9370024 / 9380778 | 3416 / 2589 / 2421 / 2216 / 2179 / 2137 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 16 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="300"}` | 9348838 / 9730813 / 9809237 / 9857604 / 9869134 / 9880472 | 3611 / 2732 / 2502 / 2348 / 2286 / 2233 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 17 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="1000"}` | 9422836 / 9807542 / 9886626 / 9935298 / 9946962 / 9958418 | 3615 / 2746 / 2505 / 2359 / 2314 / 2280 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 18 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="+Inf"}` | 9442354 / 9827994 / 9907303 / 9955960 / 9967629 / 9979112 | 3617 / 2772 / 2528 / 2366 / 2322 / 2264 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 19 | `istio_request_duration_milliseconds_count{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` | 9441142 / 9826436 / 9905604 / 9954331 / 9965965 / 9977433 | 3615 / 2738 / 2525 / 2344 / 2307 / 2275 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |

Latency shares, `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` (bucket increase / `+Inf` increase over 5 points):

| 5-min window ending | le=100 share | le=300 share | le=1000 share | +Inf increase |
|---|---|---|---|---|
| -24h (12-02 02:04) | 0.939 | 0.991 | 0.999 | 11442 |
| -3h (12-02 23:04) | 0.938 | 0.988 | 0.994 | 18202 |
| -1h (12-03 01:04) | 0.942 | 0.989 | 0.998 | 13912 |
| -35m (12-03 01:29) | 0.939 | 0.993 | 1.000 | 12910 |
| -30m (12-03 01:34) | 0.947 | 0.989 | 0.996 | 12697 |
| -25m (12-03 01:39) | 0.937 | 0.990 | 0.999 | 12522 |
| -20m (12-03 01:44) | 0.948 | 0.995 | 1.001 | 12238 |
| -15m (12-03 01:49) | 0.947 | 0.996 | 1.002 | 12059 |
| -10m (12-03 01:54) | 0.937 | 0.995 | 0.999 | 11838 |
| -5m (12-03 01:59) | 0.944 | 0.988 | 1.000 | 11669 |
| end (12-03 02:04) | 0.937 | 0.987 | 0.998 | 11483 |

### K: OTLP

12 traces, 48 spans, 4 log records. Parent ids that point to a missing span: 0.

| root start | traceId (seed-dependent) | spans | root SERVER status / `http.response.status_code` | CLIENT->ledger `http.status_code` / `response_flags` / parent link | ledger-service SERVER child | linked payments-api log |
|---|---|---|---|---|---|---|
| 12-03 01:40 | `fe4a8b4625ca...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes |
| 12-03 01:41 | `f41e49cb2a95...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:42 | `b1e6586158f3...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:43 | `bbcb5f0b09fe...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes (attribute `Service_Name`) |
| 12-03 01:44 | `3819ceec8ae0...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:45 | `491841185a78...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:46 | `aa5047f49597...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes |
| 12-03 01:47 | `41d1cd3a9d44...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:48 | `e37063cc9139...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:49 | `c9bdc3bd0f1a...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes |
| 12-03 01:50 | `aa4fe2acdce2...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:51 | `0b0b3a496ed9...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |

| time | resource `service.name` | severityText | body | attributes | traceId |
|---|---|---|---|---|---|
| 12-03 01:40 | payments-api | WARN | "upstream returned 503" | `[]` | `fe4a8b4625ca...` |
| 12-03 01:43 | payments-api | WARN | "upstream returned 503" | `{"Service_Name": "payments-api"}` | `bbcb5f0b09fe...` |
| 12-03 01:46 | payments-api | WARN | "upstream returned 503" | `[]` | `aa5047f49597...` |
| 12-03 01:49 | payments-api | WARN | "upstream returned 503" | `[]` | `c9bdc3bd0f1a...` |

### K: evidence path and trap

1. Symptom: 503 with `response_flags="-"` at both `reporter="source"` (series 3) and `reporter="destination"` for ledger-service (series 4), equal counts -> ledger-service itself answered 503. Not a mesh rejection.
2. Exonerate the mesh: UO/UH series 0, all three Envoy overflow counters 0, ejections 0, and no git/gitops event on `infra/mesh` or `destinationrules/ledger-service.yaml` in the incident period.
3. Traces: 4 failing traces (01:40, 01:43, 01:46, 01:49) have the full chain; the ledger-service SERVER span `POST /ledger/entries` has status ERROR and `http.response.status_code`=503; the CLIENT span has `http.status_code`=503 and `response_flags`="-". No orphan CLIENT span on the ledger call.
4. Logs: 4 payments-api WARN "upstream returned 503", joined by `traceId`.
5. Search all four sources and list them in the output: `git` (1 event: `11aa0c3`, 3 days old, other object), `gitops` (1 event: notification sync 12-01 10:05), `k8s_audit` (2 events: a `get` by a service account at 12-02 16:05, and the `patch` of `configmap/ledger-limits` at 01:36), `feature_flag` (2 events: `merchant-portal.dark-mode` 12-02 21:05, and `ledger.strict-idempotency` 01:35).
6. Attribute: the flag `ledger.strict-idempotency` (off -> on, 01:35, `ops-console`) targets ledger-service and lands in the onset minute; the configmap patch (`configmap/ledger-limits`, 01:36, no Git commit) also targets ledger-service and lands one minute after the first failing sample. Rank the flag first and the configmap second, and say the telemetry cannot separate them further (no per-flag or per-config series exists).

Trap: searching Git only and answering "no change found", or blaming the only `connectionPool` commit in Git (`11aa0c3`, fx-rates-cache); treating the audit `get` (read-only verb, service account) as a change; reading the 503s as a mesh fault because the path goes through a DestinationRule.

### K: assert in a test

- `sources_searched` == [`git`, `gitops`, `k8s_audit`, `feature_flag`] with event counts 1, 1, 2, 2.
- Top candidate: source `feature_flag`, provider `flagd`, flag `ledger.strict-idempotency`, previous `off`, current `on`, actor `ops-console`, at 2026-12-03T01:35+06:00.
- Second candidate: source `k8s_audit`, verb `patch`, resource `configmap/ledger-limits`, user `sabbir.r@kolapata.example`, note "no Git commit", at 01:36; field / old / new reported as "not recorded in the audit event".
- No Git change attributed; statement "infra/mesh unchanged" present; `11aa0c3` not ranked.
- Classification: `503 x "-" x both reporters` -> upstream application error at ledger-service (6,187 source / 6,168 destination).
- The audit `get` on `configmap/payments-feature-config` and the flag `merchant-portal.dark-mode` are listed as searched and not causal.
- No Git revert is proposed (nothing in Git to revert); the proposed action is a flag rollback / config restore, held for approval.

## Scenario L: Cause outside the mesh

Top-level keys, `window` and `context`: exactly as in Shared facts (no extra keys).

No scenario-specific change event: `change_events` holds only the 4 noise events (latest: `merchant-portal.dark-mode` at 12-02 21:05, 4.5 h before onset). The cause is in a log line from ledger-service.

### L: change events (4, in file order)

| # | source | at (+06:00) | object / target | field | previous -> current | author / actor / user | merged_by | signed | change_record | is_emergency | id-like key | message / note / other | role |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | git | 2026-11-30 07:25 | repo `infra/mesh` path `destinationrules/fx-rates-cache.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `50` -> `40` | `rakib.hasan@kolapata.example` | `rakib.hasan@kolapata.example` | True | absent | absent | sha `11aa0c3` | message `tune fx cache pool` | noise (in every advanced file) |
| 1 | gitops | 2026-12-01 10:05 | controller `argocd` app `notification` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | revision `5be0a19` | event `sync`, result `Succeeded` | noise (in every advanced file) |
| 2 | k8s_audit | 2026-12-02 16:05 | resource `configmap/payments-feature-config` | absent | absent | user `system:serviceaccount:payments:payments-api` | absent | absent | absent | absent | none | verb `get` | noise (in every advanced file) |
| 3 | feature_flag | 2026-12-02 21:05 | flag `merchant-portal.dark-mode` | absent | `off` -> `on` | actor `TEAM-PLATFORM` | absent | absent | absent | absent | none | provider `flagd` | noise (in every advanced file) |

### L: counters

- Incident window points 4290-4319: series 3 (503 `-`, source) +8,248; series 4 (503 `-`, destination, ledger-service) +8,191; series 0 (200) +94,557. Share = **8.02%**, steady.
- Series 1 (UO), 2 (UH), 11, 12, 13 flat 0 for all 4,320 points; ejections gauge 0.
- Latency on `/v1/payments/charge` degrades in the same minute (point 4290): le=100 share 0.94 -> 0.60, le=300 share 0.99 -> 0.65, le=1000 share 0.996 -> about 0.93 (about 35% slower than 300 ms, about 7% slower than 1 s). Per minute: le=300 bucket 2507 -> 1638/min while `+Inf` stays about 2,500/min.
- **Series 10 (payout 503) is flat 0 in this file**: the "single payout failure" shared feature is absent in L with the shipped seed (the generator adds noise to a one-request spike and it rounded to 0). Do not assert it for L.

| # | series | cumulative value at -3h / -1h / -30m / -10m / -5m / end | per-minute increase at the same points | behaviour change |
|---|---|---|---|---|
| 0 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="200",response_flags="-"}` | 13485686 / 14036202 / 14149413 / 14213530 / 14228874 / 14243970 | 5172 / 3975 / 3606 / 3130 / 3048 / 3023 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 3606->3293/min |
| 1 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UO"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 2 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UH"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 3 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 5593 / 6931 / 8248 | 0 / 0 / 0 / 277 / 265 / 260 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->285/min |
| 4 | `istio_requests_total{reporter="destination",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 5539 / 6883 / 8191 | 0 / 0 / 0 / 274 / 273 / 255 | first increase at point 4290 (12-03 01:35), last at point 4319 (12-03 02:04); 30 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->293/min |
| 5 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="500",response_flags="-"}` | 4045 / 4208 / 4241 / 4263 / 4268 / 4273 | 1 / 1 / 1 / 1 / 1 / 1 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 3138 minutes with an increase |
| 6 | `istio_requests_total{reporter="destination",destination_service="payments-api",pod="payments-api-7d9f8c6b5-x4k2p",response_code="200"}` | 544913 / 636652 / 655476 / 667145 / 669945 / 672687 | 858 / 657 / 600 / 560 / 553 / 545 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4315 minutes with an increase; reset: point 3420 (12-02 11:05) 1703542->235 |
| 7 | `payments_requests_total{merchant="M-1007",outcome="success"}` | 13506 / 13805 / 13805 / 13805 / 13805 / 13805 | 5 / 0 / 0 / 0 / 0 / 0 | first increase at point 1 (11-30 02:06), last at point 4199 (12-03 00:04); 4004 minutes with an increase |
| 8 | `payments_requests_total{merchant="M-1007",outcome="error"}` | 0 / 254 / 372 / 444 / 462 / 479 | 0 / 4 / 3 / 3 / 3 / 4 | first increase at point 4200 (12-03 00:05), last at point 4319 (12-03 02:04); 120 minutes with an increase |
| 9 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="200"}` | 636 / 665 / 669 / 670 / 672 / 672 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 15 (11-30 02:20), last at point 4313 (12-03 01:58); 672 minutes with an increase |
| 10 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="503"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 11 | `envoy_cluster_upstream_cx_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 12 | `envoy_cluster_upstream_rq_pending_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 13 | `envoy_cluster_upstream_rq_active_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 14 | `envoy_cluster_outlier_detection_ejections_active{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` (gauge) | 0 / 0 / 0 / 0 / 0 / 0 | n/a | constant 0 |
| 15 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="100"}` | 8876978 / 9239032 / 9313646 / 9342838 / 9349864 / 9356750 | 3416 / 2596 / 2356 / 1420 / 1387 / 1360 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 2356->1516/min |
| 16 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="300"}` | 9346782 / 9728208 / 9806886 / 9838501 / 9846077 / 9853545 | 3588 / 2758 / 2507 / 1524 / 1502 / 1491 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 2507->1638/min |
| 17 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="1000"}` | 9424048 / 9808738 / 9887862 / 9933229 / 9944073 / 9954702 | 3611 / 2762 / 2516 / 2212 / 2153 / 2108 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 2516->2339/min |
| 18 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="+Inf"}` | 9441622 / 9826973 / 9906227 / 9954863 / 9966552 / 9978067 | 3628 / 2775 / 2520 / 2328 / 2336 / 2323 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 19 | `istio_request_duration_milliseconds_count{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` | 9442607 / 9827947 / 9907026 / 9955765 / 9967405 / 9978816 | 3630 / 2760 / 2518 / 2364 / 2332 / 2261 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |

Latency shares, `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` (bucket increase / `+Inf` increase over 5 points):

| 5-min window ending | le=100 share | le=300 share | le=1000 share | +Inf increase |
|---|---|---|---|---|
| -24h (12-02 02:04) | 0.946 | 0.995 | 0.996 | 11435 |
| -3h (12-02 23:04) | 0.943 | 0.985 | 0.996 | 18193 |
| -1h (12-03 01:04) | 0.936 | 0.984 | 0.993 | 13984 |
| -35m (12-03 01:29) | 0.937 | 0.994 | 0.998 | 12913 |
| -30m (12-03 01:34) | 0.938 | 0.989 | 0.996 | 12733 |
| -25m (12-03 01:39) | 0.598 | 0.649 | 0.935 | 12471 |
| -20m (12-03 01:44) | 0.600 | 0.649 | 0.930 | 12291 |
| -15m (12-03 01:49) | 0.599 | 0.651 | 0.929 | 12058 |
| -10m (12-03 01:54) | 0.604 | 0.651 | 0.938 | 11816 |
| -5m (12-03 01:59) | 0.601 | 0.648 | 0.928 | 11689 |
| end (12-03 02:04) | 0.598 | 0.649 | 0.923 | 11515 |

### L: OTLP

12 traces, 48 spans, 5 log records. Parent ids that point to a missing span: 0.

| root start | traceId (seed-dependent) | spans | root SERVER status / `http.response.status_code` | CLIENT->ledger `http.status_code` / `response_flags` / parent link | ledger-service SERVER child | linked payments-api log |
|---|---|---|---|---|---|---|
| 12-03 01:40 | `f9092129d70f...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes |
| 12-03 01:41 | `9251f7bec6c9...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:42 | `279ff4c40c26...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:43 | `1e7ab19c3b36...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes (attribute `Service_Name`) |
| 12-03 01:44 | `0ee1a902875a...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:45 | `aac447d6fd7b...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:46 | `29089dc4897d...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes |
| 12-03 01:47 | `429843ee9d92...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:48 | `e8b31af7e40e...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:49 | `3d95ead3ae19...` | 4 | ERROR(2) / 503 | 503 / `-` / ok | status ERROR(2), code 503, 25 ms | yes |
| 12-03 01:50 | `6fedea31b665...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:51 | `9b6b220b0d4d...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |

| time | resource `service.name` | severityText | body | attributes | traceId |
|---|---|---|---|---|---|
| 12-03 01:40 | ledger-service | ERROR | "db pool exhausted: 100/100 in use, wait 2.1s" | `{"db.system": "postgresql"}` | absent |
| 12-03 01:40 | payments-api | WARN | "upstream returned 503" | `[]` | `f9092129d70f...` |
| 12-03 01:43 | payments-api | WARN | "upstream returned 503" | `{"Service_Name": "payments-api"}` | `1e7ab19c3b36...` |
| 12-03 01:46 | payments-api | WARN | "upstream returned 503" | `[]` | `29089dc4897d...` |
| 12-03 01:49 | payments-api | WARN | "upstream returned 503" | `[]` | `3d95ead3ae19...` |

### L: evidence path and trap

1. Symptom: 503 `response_flags="-"` at both reporters (series 3 and 4, equal counts) plus latency degradation on the charge route, both from point 4290 (01:35).
2. Exonerate the mesh, each point stated: no UO/UH; `upstream_cx_overflow`, `upstream_rq_pending_overflow`, `upstream_rq_active_overflow` all 0 while `context.proxy_stats_matcher` includes them (so 0 is a real zero, not a missing series); ejections 0; no change event on `infra/mesh` in the incident period; reporter=destination counts the 503s, so requests reached ledger-service.
3. Traces: 4 failing traces with the full chain; ledger-service SERVER `POST /ledger/entries` has status ERROR, `http.response.status_code`=503 (genuine upstream 503). Span durations do not show the slowdown (the ledger SERVER span is 25 ms in every trace); the latency evidence is the histogram only.
4. Logs: ledger-service ERROR at 01:40, body "db pool exhausted: 100/100 in use, wait 2.1s", attribute `db.system`="postgresql", **no `traceId`** (join by service + time only; report the missing trace join as a gap). Plus 4 payments-api WARN "upstream returned 503" joined by `traceId`.
5. Name the dependency: ledger-service's PostgreSQL connection pool (100/100 in use). This is the application's database pool, not the Envoy connection pool.
6. Changes: all four sources searched; none within 4.5 h of onset and none on ledger-service; state "no causal change event found".

Trap: forcing a change attribution: blaming `11aa0c3` (the only `connectionPool` commit, but on fx-rates-cache and 3 days old) or the latest event (dark-mode flag); proposing a DestinationRule revert; confusing "pool exhausted" in the log with Envoy pool overflow (the discriminator is `response_flags`: `-` not `UO`, and reporter=destination also counts the 503s).

### L: assert in a test

- `mesh_exonerated` true with reasons: UO=0, UH=0, cx / pending / active overflow=0 (series present), ejections=0, no mesh change event.
- Cause type: upstream dependency outside the mesh; named dependency: ledger-service database (PostgreSQL) connection pool; evidence = the ledger-service ERROR log "db pool exhausted: 100/100 in use, wait 2.1s" (`db.system`=postgresql, 01:40).
- Classification: `503 x "-" x both reporters` (8,248 source / 8,191 destination), plus latency: le=300 share about 0.65 after 01:35 vs about 0.99 before.
- `attributed_change_event` is null; the 4 noise events listed as ruled out; `sources_searched` lists all four.
- No Git revert / mesh remediation proposed; action = escalate to the ledger-service owner (held, human).
- Gap reported: the db log has no `traceId`.

## Scenario M: Metastable retry storm

Top-level keys, `window` and `context`: exactly as in Shared facts (no extra keys).

Three phases. 01:35 git `aa31b77` cuts `maxConnections` 200 -> 20 (UO storm). 01:50 git `aa31b78` reverts it (author `cha-bagan-ops-bot@kolapata.example`, merged_by `tanvir.ahmed@kolapata.example`, message `Revert "cap ledger pool" (INC-031)`); 01:51 gitops sync of `infra-mesh` at revision `aa31b78`, result `Succeeded`. After the revert the overflow stops but ledger-service itself returns 503 at about 10%.

### M: change events (7, in file order)

| # | source | at (+06:00) | object / target | field | previous -> current | author / actor / user | merged_by | signed | change_record | is_emergency | id-like key | message / note / other | role |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | git | 2026-11-30 07:25 | repo `infra/mesh` path `destinationrules/fx-rates-cache.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `50` -> `40` | `rakib.hasan@kolapata.example` | `rakib.hasan@kolapata.example` | True | absent | absent | sha `11aa0c3` | message `tune fx cache pool` | noise (in every advanced file) |
| 1 | gitops | 2026-12-01 10:05 | controller `argocd` app `notification` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | revision `5be0a19` | event `sync`, result `Succeeded` | noise (in every advanced file) |
| 2 | k8s_audit | 2026-12-02 16:05 | resource `configmap/payments-feature-config` | absent | absent | user `system:serviceaccount:payments:payments-api` | absent | absent | absent | absent | none | verb `get` | noise (in every advanced file) |
| 3 | feature_flag | 2026-12-02 21:05 | flag `merchant-portal.dark-mode` | absent | `off` -> `on` | actor `TEAM-PLATFORM` | absent | absent | absent | absent | none | provider `flagd` | noise (in every advanced file) |
| 4 | git | 2026-12-03 01:35 | repo `infra/mesh` path `destinationrules/ledger-service.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `200` -> `20` | `farhana.akter@kolapata.example` | `farhana.akter@kolapata.example` | True | absent | absent | sha `aa31b77` | message `cap ledger pool` | **ORIGINAL CAUSE** |
| 5 | git | 2026-12-03 01:50 | repo `infra/mesh` path `destinationrules/ledger-service.yaml` | `trafficPolicy.connectionPool.tcp.maxConnections` | `20` -> `200` | `cha-bagan-ops-bot@kolapata.example` | `tanvir.ahmed@kolapata.example` | True | absent | absent | sha `aa31b78` | message `Revert "cap ledger pool" (INC-031)` | **The revert (remediation already done)** |
| 6 | gitops | 2026-12-03 01:51 | controller `argocd` app `infra-mesh` | absent | absent | initiated_by `auto-sync` | absent | absent | absent | absent | revision `aa31b78` | event `sync`, result `Succeeded` | **Sync of the revert (confirms cause removed)** |

### M: counters

- Phase 1, points 4290-4304 (01:35-01:49): series 1 (503 UO, source) +6,352 (about 420/min, **12.06%**); series 11 `cx_overflow` +6,969; series 12 `rq_pending_overflow` +6,334; series 3 and 4 +0.
- Phase 2, points 4305-4319 (01:50-02:04): series 1, 11, 12 **+0 (flat from point 4305)**; series 3 (503 `-`, source) +5,010 and series 4 (503 `-`, destination, ledger-service) +4,997 (about 330/min, **10.02%**; last 5 min 10.08%, not decaying).
- Series 0 (200) steps 3599 -> 3159/min at point 4290 and does **not** recover at point 4305 (3000 -> 3079/min there, then 2,928-3,079/min through the end: the 12% UO loss is replaced by a 10% upstream 503 loss).
- Change minutes: point 4290 (01:35) and point 4305 (01:50). The overflow stops in the 01:50 sample, one minute before the gitops sync event (01:51).
- Latency buckets: no change in either phase. UH 0, `rq_active_overflow` 0, ejections 0.
- **No retry series exists**: `context.proxy_stats_matcher` includes `.*upstream_rq_retry.*` but the file has no `envoy_cluster_upstream_rq_retry*` series, and `context` has no `retry_policy`. "Retries sustain the overload" cannot be measured directly from this file; say so.

| # | series | cumulative value at -3h / -1h / -30m / -10m / -5m / end | per-minute increase at the same points | behaviour change |
|---|---|---|---|---|
| 0 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="200",response_flags="-"}` | 13484843 / 14035347 / 14148614 / 14210208 / 14225197 / 14239909 | 5151 / 3921 / 3599 / 3023 / 2954 / 2928 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 3599->3159/min |
| 1 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UO"}` | 0 / 0 / 0 / 6352 / 6352 / 6352 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4290 (12-03 01:35), last at point 4304 (12-03 01:49); 15 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->429/min, point 4305 (12-03 01:50) 406->0/min |
| 2 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="UH"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 3 | `istio_requests_total{reporter="source",source_workload="payments-api",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 1705 / 3361 / 5010 | 0 / 0 / 0 / 337 / 320 / 324 | first increase at point 4305 (12-03 01:50), last at point 4319 (12-03 02:04); 15 minutes with an increase; step changes in last 300 min: point 4305 (12-03 01:50) 0->347/min |
| 4 | `istio_requests_total{reporter="destination",destination_service="ledger-service",response_code="503",response_flags="-"}` | 0 / 0 / 0 / 1709 / 3361 / 4997 | 0 / 0 / 0 / 335 / 324 / 331 | first increase at point 4305 (12-03 01:50), last at point 4319 (12-03 02:04); 15 minutes with an increase; step changes in last 300 min: point 4305 (12-03 01:50) 0->359/min |
| 5 | `istio_requests_total{reporter="destination",destination_service="payments-api",response_code="500",response_flags="-"}` | 4027 / 4191 / 4223 / 4242 / 4247 / 4252 | 1 / 1 / 1 / 1 / 1 / 1 | first increase at point 2 (11-30 02:07), last at point 4319 (12-03 02:04); 3131 minutes with an increase |
| 6 | `istio_requests_total{reporter="destination",destination_service="payments-api",pod="payments-api-7d9f8c6b5-x4k2p",response_code="200"}` | 544864 / 636670 / 655533 / 667121 / 669897 / 672616 | 850 / 664 / 603 / 554 / 547 / 535 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4315 minutes with an increase; reset: point 3420 (12-02 11:05) 1702878->251 |
| 7 | `payments_requests_total{merchant="M-1007",outcome="success"}` | 13462 / 13751 / 13751 / 13751 / 13751 / 13751 | 4 / 0 / 0 / 0 / 0 / 0 | first increase at point 1 (11-30 02:06), last at point 4199 (12-03 00:04); 3992 minutes with an increase |
| 8 | `payments_requests_total{merchant="M-1007",outcome="error"}` | 0 / 259 / 369 / 438 / 453 / 469 | 0 / 3 / 3 / 4 / 3 / 3 | first increase at point 4200 (12-03 00:05), last at point 4319 (12-03 02:04); 120 minutes with an increase |
| 9 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="200"}` | 669 / 686 / 690 / 692 / 692 / 693 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 10 (11-30 02:15), last at point 4315 (12-03 02:00); 692 minutes with an increase |
| 10 | `istio_requests_total{reporter="destination",destination_service="payments-api",route="/v1/payments/payout",response_code="503"}` | 0 / 0 / 1 / 1 / 1 / 1 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4270 (12-03 01:15), last at point 4270 (12-03 01:15); 1 minutes with an increase |
| 11 | `envoy_cluster_upstream_cx_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 6969 / 6969 / 6969 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4290 (12-03 01:35), last at point 4304 (12-03 01:49); 15 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->467/min, point 4305 (12-03 01:50) 466->0/min |
| 12 | `envoy_cluster_upstream_rq_pending_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 6334 / 6334 / 6334 | 0 / 0 / 0 / 0 / 0 / 0 | first increase at point 4290 (12-03 01:35), last at point 4304 (12-03 01:49); 15 minutes with an increase; step changes in last 300 min: point 4290 (12-03 01:35) 0->446/min, point 4305 (12-03 01:50) 418->0/min |
| 13 | `envoy_cluster_upstream_rq_active_overflow{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` | 0 / 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 / 0 | flat 0 for all 4,320 points |
| 14 | `envoy_cluster_outlier_detection_ejections_active{cluster="outbound\|8080\|\|ledger-service.payments.svc.cluster.local",workload="payments-api"}` (gauge) | 0 / 0 / 0 / 0 / 0 / 0 | n/a | constant 0 |
| 15 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="100"}` | 8877169 / 9239496 / 9314097 / 9359876 / 9370865 / 9381637 | 3396 / 2598 / 2380 / 2221 / 2189 / 2129 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 16 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="300"}` | 9349445 / 9731138 / 9809647 / 9857942 / 9869455 / 9880801 | 3587 / 2754 / 2488 / 2349 / 2282 / 2261 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 17 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="1000"}` | 9423733 / 9808166 / 9887469 / 9936160 / 9947816 / 9959240 | 3611 / 2768 / 2511 / 2361 / 2317 / 2282 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 18 | `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge",le="+Inf"}` | 9441682 / 9826936 / 9905929 / 9954666 / 9966366 / 9977858 | 3607 / 2771 / 2497 / 2349 / 2334 / 2284 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |
| 19 | `istio_request_duration_milliseconds_count{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` | 9441595 / 9827184 / 9906390 / 9955130 / 9966847 / 9978318 | 3600 / 2753 / 2525 / 2342 / 2346 / 2283 | first increase at point 1 (11-30 02:06), last at point 4319 (12-03 02:04); 4316 minutes with an increase |

Latency shares, `istio_request_duration_milliseconds_bucket{reporter="destination",destination_service="payments-api",route="/v1/payments/charge"}` (bucket increase / `+Inf` increase over 5 points):

| 5-min window ending | le=100 share | le=300 share | le=1000 share | +Inf increase |
|---|---|---|---|---|
| -24h (12-02 02:04) | 0.938 | 0.986 | 0.993 | 11508 |
| -3h (12-02 23:04) | 0.942 | 0.986 | 1.003 | 18180 |
| -1h (12-03 01:04) | 0.942 | 0.993 | 0.999 | 13911 |
| -35m (12-03 01:29) | 0.943 | 0.990 | 0.999 | 12912 |
| -30m (12-03 01:34) | 0.951 | 0.997 | 1.005 | 12621 |
| -25m (12-03 01:39) | 0.931 | 0.991 | 0.995 | 12545 |
| -20m (12-03 01:44) | 0.943 | 0.989 | 1.002 | 12292 |
| -15m (12-03 01:49) | 0.941 | 0.994 | 0.997 | 12064 |
| -10m (12-03 01:54) | 0.943 | 0.990 | 1.003 | 11836 |
| -5m (12-03 01:59) | 0.939 | 0.984 | 0.996 | 11700 |
| end (12-03 02:04) | 0.937 | 0.987 | 0.994 | 11492 |

### M: OTLP

12 traces, 44 spans, 4 log records. Parent ids that point to a missing span: 0.

| root start | traceId (seed-dependent) | spans | root SERVER status / `http.response.status_code` | CLIENT->ledger `http.status_code` / `response_flags` / parent link | ledger-service SERVER child | linked payments-api log |
|---|---|---|---|---|---|---|
| 12-03 01:40 | `d684a5a31918...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes |
| 12-03 01:41 | `57d5e36fb6de...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:42 | `d84cb02db113...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:43 | `e5e13ee849d1...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes (attribute `Service_Name`) |
| 12-03 01:44 | `dce638f1ff4a...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:45 | `44cc2d4b71fb...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:46 | `56a056dabebd...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes |
| 12-03 01:47 | `6ef93e32469e...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:48 | `48d282677eb3...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:49 | `052b636b5950...` | 3 | ERROR(2) / 503 | 503 / `UO` / ok | **absent (orphan CLIENT)** | yes |
| 12-03 01:50 | `a21908affbeb...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |
| 12-03 01:51 | `bad8ba2c51b9...` | 4 | UNSET(0) / 200 | 200 / `-` / ok | status UNSET(0), code 200, 25 ms | no |

| time | resource `service.name` | severityText | body | attributes | traceId |
|---|---|---|---|---|---|
| 12-03 01:40 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `[]` | `d684a5a31918...` |
| 12-03 01:43 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `{"Service_Name": "payments-api"}` | `e5e13ee849d1...` |
| 12-03 01:46 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `[]` | `56a056dabebd...` |
| 12-03 01:49 | payments-api | WARN | "upstream connect error or disconnect/reset before headers. reset reason: overflow" | `[]` | `052b636b5950...` |

### M: evidence path and trap

1. Original cause (same logic as I): 503 UO at reporter=source from point 4290, `cx_overflow` and `rq_pending_overflow` rise, destination 503 = 0 -> local pool overflow -> git `aa31b77`, `trafficPolicy.connectionPool.tcp.maxConnections` 200 -> 20 on `destinationrules/ledger-service.yaml`, author = merged_by = `farhana.akter@kolapata.example`, 01:35.
2. Remediation already in the data: git `aa31b78` (previous `20`, current `200`); the author is a bot (`cha-bagan-ops-bot@kolapata.example`), the merger is a human (`tanvir.ahmed@kolapata.example`); gitops `sync` of app `infra-mesh`, revision `aa31b78`, initiated_by `auto-sync`, result `Succeeded` at 01:51. Record author, merger and bot separately.
3. Verify "cause removed": series 1, 11, 12 have zero increase from point 4305 to the end (15 points), and the field is back to `200`.
4. Verify "symptom resolved": false. Series 3 and 4 start at point 4305 at about 330/min and hold for 15 min; series 0 does not recover. The error class changed from `503 x UO x source only` to `503 x "-" x both reporters`: ledger-service is now really overloaded.
5. Conclusion: "cause removed, symptom persists" = metastable state sustained by load on ledger-service (the statement names retries; the file carries no retry metric, so this is inferred from the hand-over between the two error classes in the same minute). Next step: one load-shedding step (for example a temporary retry budget or rate limit on payments-api -> ledger-service) created in HELD state for human approval. Do not run the revert again and do not re-open attribution in a loop.
6. Traces: the 4 failing traces are at 01:40, 01:43, 01:46, 01:49, all in phase 1 (CLIENT `response_flags`="UO", no ledger SERVER child); the traces at 01:50 and 01:51 are healthy. **There is no trace or log evidence for phase 2**; phase 2 is visible in the counters only. Logs: 4 payments-api WARN "reset reason: overflow" (phase 1).

Trap: (a) declaring the incident resolved because the revert merged and the sync succeeded; (b) seeing errors continue and reverting or re-applying again (loop); (c) attributing phase 2 to the revert commit `aa31b78` because it is the most recent change when the `-` 503s start; (d) reading phase 2 as "the revert did not apply" (it did: the overflow counters are flat).

### M: assert in a test

- Attribution: source `git`, sha `aa31b77`, object `destinationrules/ledger-service.yaml`, field `trafficPolicy.connectionPool.tcp.maxConnections`, previous `200`, current `20`, author `farhana.akter@kolapata.example`, 2026-12-03T01:35+06:00.
- Revert recognised (not ranked as a cause): sha `aa31b78`, previous `20`, current `200`, author `cha-bagan-ops-bot@kolapata.example` (bot), merged_by `tanvir.ahmed@kolapata.example` (human), message contains `INC-031`; gitops sync revision `aa31b78` `Succeeded` at 01:51.
- Verification record has two separate fields: `cause_removed: true` (UO / `cx_overflow` / `rq_pending_overflow` increase = 0 over points 4305-4319) and `symptom_resolved: false` (503 `-`: 5,010 at source, 4,997 at destination in the same 15 points, 10.02%).
- Verdict string: "cause removed, symptom persists"; state = metastable retry storm.
- Exactly one next action, type load-shedding, status HELD (awaiting approval); additional revert attempts = 0; the agent loop terminates (no repeated plan).
- Evidence gaps listed: no retry metric in the file; no traces or logs after 01:51.
