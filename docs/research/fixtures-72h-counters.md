# 72-hour counters: what the R8 SLO evaluator must compute

Source files (read-only, organisers' copies): `fixtures/advanced/scenario-I.json` (main), `scenario-J.json`, `scenario-N.json`, `variants/latency-queueing.json` ("LQ"); `docs/organizers/FIXTURE_FORMAT.md`; `starter/config/slo.example.yaml`; `docs/PROBLEM.md` pages 41-42.
Every number below was produced on 2026-12-04 by my own scripts (not the organisers' tools): `counters_ref.py`, `counters_lat.py`, `counters_latgrid.py`, `counters_extra.py` in `C:/Users/Rafi/AppData/Local/Temp/claude/s/645777677488/scratchpad/scripts/`. They take the fixture path as an argument and select series by label content, not by position or ID.
Numbers are for the shipped seed. Judges may regenerate with another seed: assert on the method and on structure, treat the exact counts as this seed's values.

Minute index `i` (0..4319) means timestamp `window.start + i * 60 s`. `window.start` = `2026-11-30T02:05:00+06:00` (= 2026-11-29T20:05:00Z), `window.end` = `2026-12-03T02:05:00+06:00`, `step_seconds` 60, `points` 4320. Last sample `i=4319` is 03 Dec 02:04 (+06:00).

## 1. Structure of `counters`

- `doc["counters"]` is a **list** of 20 series objects (same 20 in I, J, N, LQ). Keys of each object: `name`, `labels`, `values`, `type`.
- A series is keyed by `name` + the full `labels` dict (all label values are strings). There is no series id.
- `values`: list of 4320 numbers, one per minute, **cumulative** for counters. `null` = missed scrape.
- `type`: `"counter"` on 19 series, `"gauge"` on 1 (`envoy_cluster_outlier_detection_ejections_active`). Do not compute increases on a gauge.
- The first sample is not 0 (it already holds about one minute of traffic), so there are 4319 intervals. "72 h increase" below = reset-safe increase from sample 0 to sample 4319.
- Envoy cluster series exist only if `context.proxy_stats_matcher.inclusionRegexps` covers them (all four present in I, J, N, LQ; all zero in J and N).

Real example (scenario I, the series with the reset; excerpt of `values[3416:3424]`):

```json
{"name": "istio_requests_total",
 "labels": {"reporter": "destination", "destination_service": "payments-api", "pod": "payments-api-7d9f8c6b5-x4k2p", "response_code": "200"},
 "values": [..., 1703028, 1703266, 1703507, 1703741, 248, 486, 738, 978, ...],
 "type": "counter"}
```

All 20 series in scenario I (index = list position in this seed; never select by index):

| # | name | labels | 72 h increase | first non-zero minute |
|---|---|---|---|---|
| 0 | `istio_requests_total` | reporter=destination, destination_service=payments-api, response_code=200, response_flags=- | 14,238,982 | 1 |
| 1 | `istio_requests_total` | reporter=source, source_workload=payments-api, destination_service=ledger-service, response_code=503, response_flags=UO | 9,200 | 4290 |
| 2 | `istio_requests_total` | same as #1 with response_flags=UH | 0 | - |
| 3 | `istio_requests_total` | same as #1 with response_flags=- | 0 | - |
| 4 | `istio_requests_total` | reporter=destination, destination_service=ledger-service, response_code=503, response_flags=- | 0 | - |
| 5 | `istio_requests_total` | reporter=destination, destination_service=payments-api, response_code=500, response_flags=- | 4,304 | 1 |
| 6 | `istio_requests_total` | reporter=destination, destination_service=payments-api, pod=payments-api-7d9f8c6b5-x4k2p, response_code=200 | 2,375,276 (reset-safe) | 1 |
| 7 | `payments_requests_total` | merchant=M-1007, outcome=success | 13,816 | 1 (last 4199) |
| 8 | `payments_requests_total` | merchant=M-1007, outcome=error | 469 | 4200 |
| 9 | `istio_requests_total` | reporter=destination, destination_service=payments-api, route=/v1/payments/payout, response_code=200 | 669 | 3 |
| 10 | `istio_requests_total` | same as #9 with response_code=503 | 1 | 4270 (only) |
| 11 | `envoy_cluster_upstream_cx_overflow` | cluster=outbound\|8080\|\|ledger-service.payments.svc.cluster.local, workload=payments-api | 10,134 | 4290 |
| 12 | `envoy_cluster_upstream_rq_pending_overflow` | same cluster/workload | 9,263 | 4290 |
| 13 | `envoy_cluster_upstream_rq_active_overflow` | same cluster/workload | 0 | - |
| 14 | `envoy_cluster_outlier_detection_ejections_active` (**gauge**) | same cluster/workload | always 0 | - |
| 15-18 | `istio_request_duration_milliseconds_bucket` | reporter=destination, destination_service=payments-api, route=/v1/payments/charge, le=100 / 300 / 1000 / +Inf | 9,377,774 / 9,877,886 / 9,957,054 / 9,976,705 | 1 |
| 19 | `istio_request_duration_milliseconds_count` | reporter=destination, destination_service=payments-api, route=/v1/payments/charge | 9,976,219 | 1 |

Not in the data: no `gateway-edge` series, no payments-api 503 aggregate, no `_sum` for the histogram, only one merchant (`M-1007`), only one histogram route (`/v1/payments/charge`), no `pod`-level error series.

## 2. Shared features, exact positions (identical positions in I, J, N, LQ)

| Feature | Where | Exact values (scenario I) |
|---|---|---|
| Scrape gap | **every** one of the 20 series, `values[3920]` and `values[3921]` are `null` (02 Dec 19:25 and 19:26 +06:00) | series #0: `v[3919]=12,217,718`, `v[3922]=12,235,522`; the increase 17,804 at 3922 covers 3 minutes (normal minute ≈ 5,960-5,990) |
| Counter reset | only series #6 (the `pod` series), at minute 3420 (02 Dec 11:05) | before `v[3419]=1,703,741`, after `v[3420]=248`. Naive `last - first` = 671,535; reset-safe 72 h increase = 2,375,276. Naive 1 h increase at t=3450 = -1,689,299; reset-safe = 14,442 |
| Merchant M-1007 | `payments_requests_total{merchant="M-1007", outcome="success"\|"error"}` | success increments stop after minute 4199; error increments start at minute 4200 (03 Dec 00:05) and run to 4319 = 120 minutes, 469 errors, 0 successes: 100% failure. 72 h: 13,816 success + 469 error |
| Low-traffic route | `istio_requests_total{route="/v1/payments/payout", response_code="200"\|"503"}` | 669 × 200 and 1 × 503 in 72 h (≈ 9.3 requests/hour, at most 1 per minute). The single 503 is at minute 4270 (03 Dec 01:15) |
| Diurnal shape | total per minute (#0 + #5 + source 503s) | 60-minute mean: trough ≈ 608 req/min at ≈ 08:30 (+06:00) each day, peak ≈ 5,990 (days 1-2) and 6,187 (day 3) req/min at ≈ 20:26. Raw single-minute min 583 (minute 365), max 6,065 (minute 2518). At the end of the window ≈ 3,270 req/min |

Diurnal detail, day 1, mean requests/min over the 60 minutes ending at the given local time: 03:05 2,887 · 05:05 1,611 · 07:05 790 · 08:05 624 · 09:05 640 · 11:05 1,204 · 14:05 3,014 · 17:05 4,990 · 20:05 5,976 · 21:05 5,958 · 23:05 5,394 · 02:05 3,586.

Trough/peak per day (60-minute mean, minute index of the window end):

| Day | Trough req/min (minute) | Peak req/min (minute) |
|---|---|---|
| 1 | 608 (385) | 5,990 (1101) |
| 2 | 609 (1826) | 5,998 (2540) |
| 3 | 608 (3262) | 6,187 (3981) |

Pitfalls the evaluator must avoid:
- Treating `null` as 0: the next sample then looks like a reset and adds the whole counter value (12,235,522 for #0) as one minute's increase.
- Plotting per-minute rate without dividing the post-gap increase by 3 minutes (a fake 3× spike at minute 3922).
- Subtracting across the reset without reset handling (negative increase).
- Summing the `pod` series (#6) or the `route` series (#9, #10) into the aggregate (#0): they are subsets/other breakdowns, selected out by the presence of the `pod` / `route` label.

## 3. Reference computation (scenario I)

### 3.1 Method

- Reset-safe increase per series: walk the non-null samples; `delta = v - prev` if `v >= prev`, else `delta = v` (reset). Accumulate into `adj[i]`, forward-filled across nulls. `increase(t, w) = adj[t] - adj[max(t - w, 0)]`.
- Windows longer than the data available at `t` use what exists since sample 0 (the 3d window at t=4319 has 4319 intervals).
- Evaluation is skipped at t=3920 and t=3921 (no data, see section 6).
- `burn(t, w) = (bad / (good + bad)) / (1 - objective)`.
- 30-day budget share = `bad_since_sample_0(t) / ((1 - objective) * 10 * total_72h)`. Assumption (state it in the UI): the 30-day request volume is 10 × the 72 h volume. At t=4319 it equals `burn_3d × 0.1`.

### 3.2 Which series form the user-visible availability SLI

| Role | Selector (by label content) | Scenario I, 72 h |
|---|---|---|
| good | `istio_requests_total`, reporter=destination, destination_service=<SLO service>, response_code not 5xx, **no** `pod` and **no** `route` label | 14,238,982 |
| bad (application) | same selector, response_code 5xx | 4,304 (all 500) |
| bad (failed dependency call) | `istio_requests_total`, reporter=source, source_workload=<SLO service>, response_code 5xx, all `response_flags` (UO, UH, -) | 9,200 (all UO) |
| **never added** | reporter=destination, destination_service=ledger-service, 5xx | 0 in I; 8,191 in scenario L |

Why:
- The file has no gateway-edge series. The service's own destination-reported series is the closest to the edge.
- The requests that fail with 503 UO are **missing** from the payments-api destination series, they are not converted to 500s: at minute 4289 → 4290 the 200 increase drops 3,628 → 3,271 while UO appears at 317 and the 500 increase stays 1 per minute. So an SLI built on #0 and #5 alone shows no incident at all (burn stays 0.3×, table 3.6).
- Do not sum both reporters of the ledger hop: a genuine upstream 503 is counted once at reporter=source and again at reporter=destination (scenario L: source `-` 8,248 and destination `-` 8,191 over the same 30 minutes). The source-reported series is the superset (it also holds UO/UH, which never reach the destination), so use reporter=source only.
- Assumption to state: one failed ledger call = one failed user request (no retries are visible in the counters).

Scenario I, 72 h: bad = 13,504, total = 14,252,486, error ratio 0.094748%, availability 99.905252%.

### 3.3 Burn factor per window, objective 99.9% (reference SLI)

Rows = evaluation minute (end of window and each hour of the last six hours).

| t | local (+06:00) | 5m | 30m | 1h | 2h | 6h | 1d | 3d | 30d budget share |
|---|---|---|---|---|---|---|---|---|---|
| 3959 | 02 Dec 20:04 | 0.333 | 0.306 | 0.310 | 0.311 | 0.296 | 0.301 | 0.302 | 2.6416% |
| 4019 | 02 Dec 21:04 | 0.305 | 0.292 | 0.305 | 0.307 | 0.298 | 0.302 | 0.302 | 2.7181% |
| 4079 | 02 Dec 22:04 | 0.285 | 0.304 | 0.312 | 0.308 | 0.307 | 0.304 | 0.303 | 2.7939% |
| 4139 | 02 Dec 23:04 | 0.346 | 0.315 | 0.305 | 0.309 | 0.307 | 0.305 | 0.303 | 2.8634% |
| 4199 | 03 Dec 00:04 | 0.346 | 0.309 | 0.310 | 0.307 | 0.309 | 0.304 | 0.303 | 2.9272% |
| 4259 | 03 Dec 01:04 | 0.351 | 0.291 | 0.284 | 0.298 | 0.305 | 0.305 | 0.302 | 2.9784% |
| 4319 | 03 Dec 02:04 | 90.053 | 89.845 | 42.855 | 19.724 | 5.426 | 2.239 | 0.947 | 9.4748% |

Raw counts at t=4319 (bad / total): 5m 1,473 / 16,357 · 30m 9,228 / 102,710 · 1h 9,259 / 216,053 · 2h 9,332 / 473,140 · 6h 9,739 / 1,795,007 · 1d 10,640 / 4,752,542 · 3d 13,504 / 14,252,486.

Burn around the onset (objective 99.9%):

| t | 5m | 30m | 1h | 2h | 6h | 1d | 3d |
|---|---|---|---|---|---|---|---|
| 4289 | 0.329 | 0.274 | 0.283 | 0.288 | 0.302 | 0.304 | 0.302 |
| 4290 | 17.748 | 3.080 | 1.625 | 0.907 | 0.472 | 0.371 | 0.325 |
| 4292 | 52.713 | 8.682 | 4.307 | 2.141 | 0.808 | 0.503 | 0.369 |
| 4294 | 88.464 | 14.378 | 7.024 | 3.394 | 1.147 | 0.635 | 0.413 |
| 4299 | 91.236 | 29.082 | 14.049 | 6.620 | 2.015 | 0.970 | 0.525 |
| 4300 | 90.680 | 31.968 | 15.420 | 7.246 | 2.183 | 1.034 | 0.547 |
| 4310 | 90.476 | 61.993 | 29.689 | 13.767 | 3.898 | 1.680 | 0.762 |

### 3.4 Tier firing, objective 99.9% (reference SLI)

| Tier | Rule | Short window first ≥ factor | Long window first ≥ factor | **Fires (both)** | Values at t=4319 (long / short) |
|---|---|---|---|---|---|
| 1 | 14.4× 1h AND 5m | 4290 | 4300 | **4300** (03 Dec 01:45), stays firing to 4319 | 42.855 / 90.053 |
| 2 | 6× 6h AND 30m | 4292 | never in data | **never in data** | 5.426 / 89.845 |
| 3 | 3× 1d AND 2h | 4294 | never in data | **never in data** | 2.239 / 19.724 |
| 4 | 1× 3d AND 6h | 4294 | never in data | **never in data** | 0.947 / 5.426 |

The incident is only 30 minutes old when the data ends, so only tier 1 fires. This is erratum 6 in numbers: the short window reacts at once (5m ≥ 14.4 at the onset minute), the long window supplies significance 10 minutes later. Tiers 2-4 are close (5.43 of 6, 2.24 of 3, 0.947 of 1) and would fire shortly after the window if the fault continued; do not report them as firing.

### 3.5 The same with objective 99%

| t | local | 5m | 30m | 1h | 2h | 6h | 1d | 3d | 30d budget share |
|---|---|---|---|---|---|---|---|---|---|
| 3959 | 02 Dec 20:04 | 0.033 | 0.031 | 0.031 | 0.031 | 0.030 | 0.030 | 0.030 | 0.2642% |
| 4019 | 02 Dec 21:04 | 0.030 | 0.029 | 0.030 | 0.031 | 0.030 | 0.030 | 0.030 | 0.2718% |
| 4079 | 02 Dec 22:04 | 0.028 | 0.030 | 0.031 | 0.031 | 0.031 | 0.030 | 0.030 | 0.2794% |
| 4139 | 02 Dec 23:04 | 0.035 | 0.032 | 0.031 | 0.031 | 0.031 | 0.030 | 0.030 | 0.2863% |
| 4199 | 03 Dec 00:04 | 0.035 | 0.031 | 0.031 | 0.031 | 0.031 | 0.030 | 0.030 | 0.2927% |
| 4259 | 03 Dec 01:04 | 0.035 | 0.029 | 0.028 | 0.030 | 0.031 | 0.030 | 0.030 | 0.2978% |
| 4319 | 03 Dec 02:04 | 9.005 | 8.985 | 4.286 | 1.972 | 0.543 | 0.224 | 0.095 | 0.9475% |

| Tier | Fires (both) at 99% | Short window first ≥ factor | Values at t=4319 (long / short) |
|---|---|---|---|
| 1 | never | never (5m peaks ≈ 9.1 < 14.4) | 4.286 / 9.005 |
| 2 | never | 4310 (30m ≥ 6) | 0.543 / 8.985 |
| 3 | never | never | 0.224 / 1.972 |
| 4 | never | never | 0.095 / 0.543 |

Changing the objective 99.9% → 99% must turn "tier 1 firing since 4300" into "no tier firing" from the same stored data. That is the recompute the judges will ask for (`slo.example.yaml`: "Judges will change the objective").

### 3.6 Comparison: SLI from the payments-api destination series only (#0 and #5)

72 h: bad 4,304, total 14,243,286, ratio 0.030218%. Burn at t=4319 (99.9%): 5m 0.336 · 30m 0.299 · 1h 0.285 · 2h 0.285 · 6h 0.302 · 1d 0.304 · 3d 0.302; 30d share 3.0218%. No tier ever fires at 99.9% or 99%. This is the wrong SLI for scenario I: it hides the incident.

## 4. Latency SLI

- Histogram: `istio_request_duration_milliseconds_bucket{reporter="destination", destination_service="payments-api", route="/v1/payments/charge"}` with `le` = `100`, `300`, `1000`, `+Inf`, plus `istio_request_duration_milliseconds_count`. Usable thresholds are exactly 100 ms, 300 ms and 1000 ms; nothing in between can be computed.
- SLI = `increase(bucket{le=THR}) / increase(bucket{le="+Inf"})` over the window.
- The buckets are noisy and not consistent with each other. Scenario I, per-minute increases: `le=300` > `+Inf` in 675 minutes, `le=1000` > `+Inf` in 1,767 minutes, `le=300` > `le=1000` in 862 minutes, `_count` ≠ `+Inf` in 4,213 of 4,317 minutes (72 h: `+Inf` 9,976,705, `_count` 9,976,219). Clamp the fraction to ≤ 1 and use windows of at least 5 minutes; a 1-minute fraction ranges 93.2%-104.7% for `le=300` in a healthy period.

Fraction of requests under each threshold (denominator `+Inf`):

| Window | I ≤100 | I ≤300 | I ≤1000 | LQ ≤100 | LQ ≤300 | LQ ≤1000 | N ≤100 | N ≤300 | N ≤1000 |
|---|---|---|---|---|---|---|---|---|---|
| 72 h | 93.9967% | 99.0095% | 99.8030% | 93.5827% | 98.5812% | 99.7231% | 93.8529% | 98.8419% | 99.7564% |
| minutes 0..4199 (baseline) | 93.9957% | 99.0116% | 99.8030% | 94.0150% | 99.0111% | 99.8098% | 94.0053% | 98.9945% | 99.7896% |
| 1 h ending 4259 | 94.0064% | 98.9296% | 99.8265% | 93.8250% | 98.9363% | 99.6893% | 93.8377% | 98.9304% | 99.6759% |
| 1 h ending 4319 | 94.0513% | 98.9727% | 99.7743% | 65.6772% | 70.6973% | 94.2262% | 84.1472% | 88.9985% | 97.7358% |
| 30 min ending 4319 | 94.0838% | 99.0687% | 99.7675% | 49.9882% | 54.9852% | 91.0812% | 73.0328% | 77.9081% | 95.4846% |
| 10 min ending 4279 | 94.0302% | 98.7297% | 99.7807% | 94.2690% | 99.6765% | 100.54% (clamp to 100%) | 93.9237% | 99.2163% | 99.9016% |
| 10 min ending 4289 | 94.0877% | 99.0303% | 99.6403% | 50.1013% | 54.8835% | 90.8411% | 94.4371% | 99.0696% | 99.7615% |

Healthy baseline in every file: ≈ 94.0% under 100 ms, ≈ 99.0% under 300 ms, ≈ 99.8% under 1000 ms. Scenario I latency does not move during its incident.

### latency-queueing.json: latency before the first 503

| Event | First minute | Local time |
|---|---|---|
| `envoy_cluster_upstream_cx_overflow` starts increasing (51,971 by the end) | 4280 | 03 Dec 01:40 |
| Fraction ≤ 300 ms drops (per minute: 0.9996 at 4279 → 0.5546 at 4280; ≤ 100 ms 0.9458 → 0.5002; ≤ 1000 ms ≈ 1.00 → 0.9163) | 4280 | 03 Dec 01:40 |
| First 503 with `response_flags="UO"` (reporter=source) and first `envoy_cluster_upstream_rq_pending_overflow` increase | 4290 | 03 Dec 01:50 |

Latency degrades for **10 minutes (4280-4289) before the first 503 UO at 4290**, and stays degraded to 4319 (40 minutes in all; 9,289 UO, 9,265 pending overflows). This matches errata 2 and 3: `upstream_cx_overflow` fires first and only queues. In scenario I `cx_overflow`, `rq_pending_overflow` and UO all start together at 4290, with no latency change.
Scenario N: no 5xx change at all; fraction ≤ 300 ms drops from minute 4290 (30 minutes, ≈ 78%), ≤ 1000 ms only to ≈ 95.5%.

### Which latency objective works with the four tiers (measured, `+Inf` denominator, fraction clamped)

"pre" = minutes the tier fires before the onset, evaluated from minute 360 on (false alarms). "fast" is an extra 14.4× pair 30m AND 5m, not in the fixed ladder.

| Threshold / target | Baseline burn | LQ tier 1 first (pre) | LQ fast first | N tier 1 first (pre) | N fast first | Tier 4 false alarms (I / LQ / N minutes) |
|---|---|---|---|---|---|---|
| 300 ms / 98% | 0.50 | 4319 (0) | 4299 | never | never | 0 / 0 / 0 |
| 300 ms / 98.5% | 0.66 | 4309 (0) | 4294 | never | 4319 | 0 / 0 / 0 |
| 300 ms / 99% | 0.99-1.0 | 4299 (0) | 4289 | never (1h burn 11.0 at 4319) | 4309 | 426 / 102 / 2,073 |
| 300 ms / 99.5% | 2.0 | 4289 (0) | 4284 | 4308 (0) | 4299 | 3,958 / 3,918 / 3,928 (always) |
| 1000 ms / 99.9% | 2.0 | 4288 (0) | 4284 | 4307 (0) | 4298 | 3,602 / 3,621 / 3,730 |
| 1000 ms / 99% | 0.2 | never | never | never | never | 0 / 0 / 0 |

Reading: the natural objective "99% under 300 ms" sits exactly on the baseline (burn ≈ 1.0), so tier 4 flaps on noise. "98.5% under 300 ms" has no false alarm on any tier and fires tier 1 in LQ at 4309, but in N the fixed ladder does not fire inside the data (only 30 minutes of fault; 5m burn 14.6, 1h burn 7.3 at 4319). To show "queueing on latency before the first 503" and "latency SLI fires, availability does not" (N), display the latency SLI and its short-window burn directly; do not rely on tier 1 alone. Decision for the leader: which threshold/target pair goes in config.

## 5. Occurrences versus Timeslices (scenario I, reference SLI)

- Slice = one minute `t` (increase from sample `t-1` to `t`). Minutes 3920 and 3921 have no data and are excluded from the denominator; minute 3922 is one slice holding the 3-minute increase. Valid slices: 4,317.
- Good-minute definition used: **per-minute error ratio ≤ 1%** (a fixed per-slice threshold, independent of the objective).

| Method | Good / valid | SLI | Burn vs 99.9% (72 h) | Burn vs 99% |
|---|---|---|---|---|
| Occurrences | 14,238,982 good of 14,252,486 requests | 99.90525% | 0.947 (inside the objective) | 0.095 |
| Timeslices, good minute = ratio ≤ 1% | 4,287 / 4,317 (bad minutes = 4290..4319, 30 of them) | 99.30507% | 6.949 (objective missed) | 0.695 |
| Timeslices, gap minutes counted as bad | 4,287 / 4,319 | 99.25909% | 7.409 | 0.741 |
| Timeslices, good minute = ratio ≤ 0.1% (= 1 - objective) | 4,139 / 4,317 (178 bad: 148 before the incident, first at minute 236, + 30) | 95.87677% | 41.232 | n/a |

- Same data, opposite verdicts at 99.9%: Occurrences weights the 30 bad minutes by their (moderate, night-time) traffic and stays just inside budget; Timeslices counts 30 bad minutes against a budget of 4.3 minutes.
- Do not set the per-slice threshold equal to `1 - objective` at 99.9%: at the traffic trough (< 1,000 req/min) a single 500 makes the minute "bad", giving 148 bad minutes with no incident (J: 134, N: 148, LQ: 143).
- J and N (no availability incident): Timeslices with ≤ 1% = 4,317 / 4,317 = 100%; Occurrences 99.97015% (J) and 99.96980% (N).

## 6. No-data alert, low-traffic guard, per-merchant SLI

### No-data alert during the gap

| Minute | What the evaluator must do |
|---|---|
| 3919 | normal evaluation |
| 3920, 3921 | all 20 series are `null`. Raise **no-data** (one alert for the scrape, not 20). Do not treat null as 0, do not evaluate burn tiers on stale values, do not resolve or fire any burn alert, mark the SLI "unknown/stale" |
| 3922 | data back: clear no-data; the increase 3919 → 3922 belongs to 3 minutes. Burn windows that span the gap are computed on the real cumulative difference (no interpolation needed) |

- Detection rule that works on this data: sample at `t` is null, or the newest non-null sample is older than 1 step. With Prometheus backfill (null points are omitted by `counters_to_openmetrics.py`) the equivalent is `absent_over_time(metric[1m])` or the staleness of the series.
- Fires for exactly 2 evaluation minutes. No burn-tier condition (short or long) is met anywhere before minute 4290 in I, J, N or LQ, so nothing else should fire around the gap.
- The gap must also be reported as "evidence unavailable 19:25-19:26" to the Correlate stage.

### Low-traffic guard for `/v1/payments/payout` (scenario I, objective 99.9%)

| t | Window | bad | total | ratio | burn |
|---|---|---|---|---|---|
| 4270 | 5m | 1 | 1 | 100% | 1000 |
| 4270 | 30m | 1 | 8 | 12.5% | 125 |
| 4270 | 1h | 1 | 12 | 8.3333% | 83.3 |
| 4270 | 2h | 1 | 22 | 4.5455% | 45.5 |
| 4270 | 6h | 1 | 66 | 1.5152% | 15.2 |
| 4270 | 1d | 1 | 226 | 0.4425% | 4.4 |
| 4270 | 3d | 1 | 660 | 0.1515% | 1.5 |
| 4319 | 3d | 1 | 670 | 0.1493% | 1.5 |

- Without a guard one failed request fires all four tiers at minute 4270: tier 1 for 4270-4274, tier 2 for 4270-4299, tiers 3 and 4 from 4270 to the end (4319). At objective 99% none fires.
- The guard must suppress the page and say why ("12 requests in 1 h, 1 failure: below the minimum sample"). A rule derived from the ladder: a tier may fire only if the long window holds at least `1 / (factor × (1 - objective))` requests, so that one failure alone cannot reach the factor: tier 1 ≥ 70 in 1h, tier 2 ≥ 167 in 6h, tier 3 ≥ 334 in 1d, tier 4 ≥ 1,000 in 3d (at 99.9%). Payout has 12 / 66 / 226 / 660, so all four are suppressed. An equivalent simpler guard: at least 2 bad events in the long window.
- The same guard does not hide M-1007 (it has 215-294 requests per hour, 1,797 per 6h, 4,791 per day, 14,285 per 3d).
- The route's 503 is not part of the aggregate series, so it does not move the service SLI.

### Per-merchant SLI for M-1007 (scenario I, objective 99.9%)

Aggregate = reference SLI of section 3.

| t | Window | Merchant bad / total | Merchant error ratio | Merchant burn | Aggregate error ratio | Aggregate burn | Merchant share of requests |
|---|---|---|---|---|---|---|---|
| 4199 | 3d | 0 / 13,816 | 0% | 0 | 0.0303% | 0.303 | 0.1003% |
| 4204 | 5m | 22 / 22 | 100% | 1000 | 0.0263% | 0.263 | 0.0964% |
| 4204 | 1h | 22 / 291 | 7.5601% | 75.6 | 0.0309% | 0.309 | 0.1000% |
| 4259 | 1h | 254 / 254 | 100% | 1000 | 0.0284% | 0.284 | 0.0988% |
| 4289 | 1h | 239 / 239 | 100% | 1000 | 0.0283% | 0.283 | 0.1008% |
| 4289 | 2h | 368 / 509 | 72.2986% | 723.0 | 0.0288% | 0.288 | 0.0992% |
| 4319 | 2h | 469 / 469 | 100% | 1000 | 1.9724% | 19.724 | 0.0991% |
| 4319 | 6h | 469 / 1,797 | 26.0991% | 261.0 | 0.5426% | 5.426 | 0.1001% |
| 4319 | 1d | 469 / 4,791 | 9.7892% | 97.9 | 0.2239% | 2.239 | 0.1008% |
| 4319 | 3d | 469 / 14,285 | 3.2832% | 32.8 | 0.0947% | 0.947 | 0.1002% |

- The merchant is ≈ 0.10% of traffic and fails 100% from minute 4200. For the 90 minutes 4200-4289 the aggregate burn stays 0.26-0.31× (healthy); the merchant's errors are not visible in the aggregate 500 series (59 aggregate 500s in the last hour against 215 merchant errors).
- Per-merchant tiers at 99.9%: tier 1 fires at 4200, tier 2 at 4202, tier 3 at 4203, tier 4 at 4203, all still firing at 4319. At 99%: 4209, 4227, 4233, 4232.
- Only one merchant exists in the counters. Build the per-merchant SLI for every distinct value of the `merchant` label (`outcome="success"` good, any other outcome bad), never for the literal `M-1007`.
- The merchant outage starts 90 minutes before the scenario-I incident (4290): it is a separate finding, not a symptom of the pool change.

## 7. Differences between I, J, N and latency-queueing

Same 20 series, same gap (3920-3921), same reset (minute 3420, same pod label), same merchant onset (4200), same payout failure minute (4270).

| | I | J | N | latency-queueing |
|---|---|---|---|---|
| 503 UO at reporter=source (72 h, first minute) | 9,200 (4290) | 0 | 0 | 9,289 (4290) |
| `upstream_cx_overflow` (first minute) | 10,134 (4290) | 0 | 0 | 51,971 (**4280**) |
| `upstream_rq_pending_overflow` (first minute) | 9,263 (4290) | 0 | 0 | 9,265 (4290) |
| payments-api 500 (72 h) | 4,304 | 4,253 | 4,304 | 4,260 |
| Availability burn at 4319, 99.9%: 5m / 1h / 6h / 3d | 90.053 / 42.855 / 5.426 / 0.947 | 0.306 / 0.292 / 0.299 / 0.298 | 0.306 / 0.287 / 0.292 / 0.302 | 90.754 / 43.318 / 5.477 / 0.951 |
| Availability tier 1 fires (99.9%) | 4300 | never | never | 4300 |
| Availability tiers 2-4 | never in data | never | never | never in data |
| Fraction ≤ 300 ms, last 30 min | 99.07% | not computed | 77.91% (from 4290) | 54.99% (from 4280) |
| M-1007 success / error (72 h) | 13,816 / 469 | 13,863 / 471 | 13,740 / 472 | 13,807 / 481 |
| Payout 200 / 503 (72 h) | 669 / 1 | 704 / 1 | 652 / 1 | 682 / 1 |
| Pod counter before → after reset | 1,703,741 → 248 | 1,703,371 → 242 | 1,703,488 → 238 | 1,703,710 → 238 |

- J: the 72 h counters contain **no** error or overflow signal at all (availability burn 0.3× throughout). Its "limit binds only at peak" story is not visible in these counter series; the R8 evaluator must report "no burn" for J and the evidence has to come from the other signals.
- N: availability never fires; only the latency SLI moves. This is the expected "latency SLI fires, availability does not".

## 8. The two organiser tools (read, not run)

1. `python tools/counters_to_openmetrics.py <I..Q | variant-name> > file.om`: one positional argument (default `I`); looks for `fixtures/advanced/scenario-<arg>.json`, else `fixtures/advanced/variants/<arg>.json`.
2. It prints OpenMetrics text to stdout: `# TYPE` lines (counter for `*_total`, gauge where `type` is `gauge`), then one line per non-null point `name{labels sorted by key} value unix_seconds` with `unix_seconds = window.start + i * step_seconds`, then `# EOF`. Null points are omitted, so the gap stays a gap. No time shift: timestamps are the fixture's own (30 Nov - 3 Dec 2026). Load with `promtool tsdb create-blocks-from openmetrics file.om ./data` and mount `./data` into Prometheus.
3. `python tools/replay_otlp.py <I..Q>` or `--variant NAME`; options `--endpoint` (default `http://localhost:4318`), `--shift-to-now`, `--split`, `--endpoint-b` (default `http://localhost:14318`). Standard library only.
4. It POSTs `otlp.traces` to `<endpoint>/v1/traces` and `otlp.logs` to `<endpoint>/v1/logs` as OTLP/HTTP JSON and prints the HTTP status of each (`traces: 200`, `logs: 200`). It sends **traces and logs only, never the counters**. `--split` sends alternate spans of the same payload to `--endpoint` and `--endpoint-b` (the R7 split-tail-sampler fault).
5. `--shift-to-now` adds `now - window.end` (nanoseconds) to every `*UnixNano` string field, so the last telemetry lands at the current time. The counters have no such shift: metrics stay at fixture time unless we shift them ourselves, so the platform needs one clock offset applied to all three signals (or it evaluates at fixture time through the `Clock` port).

## Open points for the leader

- Edge SLI definition (section 3.2) is our reading of data that has no gateway-edge series; state it in the UI next to the number.
- Latency threshold/target pair (section 4 grid).
- Timeslice good-minute threshold (section 5): 1% per minute recommended; 0.1% gives 148 false bad minutes.
- 30-day budget share needs a stated traffic assumption (72 h × 10).
