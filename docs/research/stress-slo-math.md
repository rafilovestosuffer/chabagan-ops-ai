# Stress check: SLO and error-budget arithmetic

Date: 2026-12-05 (Asia/Dhaka). Read-only review of `backend/app/domain/slo.py`, `slo72.py`, `counters.py`, `config/platform.toml`.
Recompute script (throw-away): `C:\Users\Rafi\AppData\Local\Temp\claude\s\388774970560\scratchpad\slocheck.py`, run with
`cd backend && PYTHONUTF8=1 PYTHONPATH=. uv run python <script>`. Code was read at the working-tree state of 5 Dec ~03:00; other agents are editing it.

## 1. Rules vs primary sources

| Our rule (file:function) | Source says | Verdict | Proposed change |
|---|---|---|---|
| burn = error_ratio / (1 - objective) (`slo.py:burn_factor`) | "Burn rate is how fast, relative to the SLO" ... budget is consumed; "the error budget is 100% minus the SLO" (https://sre.google/workbook/alerting-on-slos/, https://sre.google/workbook/implementing-slos/) | Correct | Guard objective >= 1 (see 3) |
| Tiers 14.4 (1h/5m), 6 (6h/30m), 3 (1d/2h), 1 (3d/6h); fire when long AND short reach the factor (`platform.toml`, `slo.ladder`, `slo72.check_tier_at`) | Workbook table: 14.4 with 1h + 5m, 6 with 6h + 30m (5 % budget), 1 with 3d + 6h (10 %, ticket); "make the short window 1/12 the duration of the long window" (alerting-on-slos) | Correct; tier 3 (3x, 1d/2h) is the problem statement's addition, also 1/12 | None |
| Budget consumed when a tier fires: not shown | Workbook: budget consumed = burn x long window / SLO period (14.4 x 1h / 30d = 2 %, 6 x 6h = 5 %, 1 x 3d = 10 %) | Missing explanation, not an error | Show "a tier-1 page means 2 % of the 30-day budget gone" beside the ladder |
| Low-traffic guard: long window needs >= 1/(factor x (1-objective)) requests (`slo72.minimum_requests`) | Workbook low-traffic advice e.g. "Generate artificial traffic to compensate for the lack of signal" | Our own reasonable rule (sound, but not in source); only in slo72, NOT in `slo.ladder` | Apply the same guard in `slo.ladder` / `minutes_to_tier` |
| Error budget = (1 - objective) x requests in 30 d at observed rate (`slo.budget`) | Same definition (implementing-slos) | Correct arithmetic; extrapolation assumption must stay on screen | See 3 for objective=1 |
| Counter reset: a lower sample means restart, the new sample is the increase (`counters.running_total`) | rate/increase: counter resets "are automatically adjusted for" (https://prometheus.io/docs/prometheus/latest/querying/functions/) | Matches Prometheus | None |
| Window increase = total[m] - total[m-W], no extrapolation (`counters.increase`) | rate "extrapolates to the ends of the time range"; increase can be non-integer (same page) | Differs by design: Prometheus scales each series by ~W/(W-1) for 1-min scrapes; ratios of good/total are nearly unchanged | Say so if asked: "exact counts, no extrapolation" |
| Gap minute (None) = no data, flat total, next sample carries the gap's increase; tier = "no_data" at the gap (`running_total`, `slo72.burn_at`) | Prometheus staleness/lookback: UNVERIFIED (functions page does not describe it; Prometheus would simply have fewer samples in the range) | Conservative and correct for counts | None |
| Latency SLI = bucket le=threshold / le=+Inf (`slo72.build_latency_sli`) | histogram_quantile "assumes a uniform distribution of observations within the bucket" (functions page) | Correct for thresholds that equal a bucket bound; a threshold between bounds returns None (no SLI) | Snap down to the nearest lower `le` and say so, or refuse with the list from `list_latency_thresholds` |
| Occurrences vs Timeslices (`slo72.Occurrences/Timeslices`) | Workbook mostly request-based; time-based example "good user minutes" (implementing-slos). OpenSLO naming: UNVERIFIED (not fetched) | Correct | None |

## 2. Numerical disagreements found by recomputation

- `slo.ladder` grid: 5 objectives x 4 tiers x error ratios at 0.5 / 0.999 / 1.0 / 1.001 / 2 x factor x observed 1/5/30/60/120 min x both prior readings = 3,800 tier checks against my own window_ratio formula: **0 disagreements**.
- `slo.budget(30, 1000, 5 min, 0.999, 30 d)`: allowed 8,640, consumed 0.347 %: matches by hand.
- `slo72.evaluate` on Part II I, J, L, M, N (payments-api, 0.999): my own reset-safe sums of the same series give **identical burns** for 5m/30m/1h/2h/6h/1d/3d at minute 4319 (no mismatch). Reset handling and the gap at minutes 3920-3921 match the independent code (`[10,20,None,None,5,8]` -> totals 0,10,10,10,15,18 in both).
  Burns at 4319: I 90.1/89.8/42.9/19.7/5.43/2.24/0.947 (tier 1 fires from minute 4300); J ~0.3 everywhere (no tier); L 80.5/.../0.878 (tier 1 from 4301); M 101/111/52.9/24.3/6.64/2.70/1.095 (tiers 1, 2, 4 fire; tier 3 not, 1d = 2.70 < 3); N ~0.3 (no tier).
- **One real disagreement (boundary):** `slo72.check_tier_at` compares `long_burn < tier.factor` without the tolerance that `slo.reaches` uses. `burn_factor(0.0144, 0.999)` = 14.399999999999986 < 14.4, so in the 72 h view a burn exactly at the factor is "quiet", while `slo.ladder` says "fires". The statement's "fires at 14.4x" makes `slo.reaches` right. Fix: in `slo72.check_tier_at` use `if not (slo.reaches(long_burn, tier.factor) and slo.reaches(short_burn, tier.factor)): return "quiet"`.

## 3. Fragile spots (ran each)

| Input | Ours now | Should do |
|---|---|---|
| objective = 1.0 | `slo.ladder` -> ZeroDivisionError (500); `slo.budget` -> allowed 0, consumed 0.0, remaining 100 % even with errors | Reject objective >= 1 and <= 0 at the settings API (422), or define burn = inf when errors > 0 and budget exhausted |
| objective 0.4 | Works (burn 0.83); allows nonsense SLOs | Reject below 0.5 (or 0.9) with a message |
| zero traffic | All burns 0, nothing fires | OK, but label "no traffic" instead of 0x (a 0 looks healthy) |
| observed_minutes = 0 | ZeroDivisionError in `window_ratio` | Treat as no data |
| errors > total or negative errors | burn 166 / -4.2, no validation | Validate counts at intake |
| window shorter than observed window | `window_ratio` uses the whole observed ratio (5m short window on a 60-min file = 60-min ratio) | Acceptable under the errata (fixtures hold aggregated counts); state it |
| low traffic in `slo.ladder` | 1 error in 10 requests at 0.999 reaches tier 1 within 3 minutes (`minutes_to_tier`) | Reuse `slo72.minimum_requests` guard |
| budget already exhausted | 100 % errors for 5 min -> 11.6 % of the 30-day budget (extrapolated volume); no "exhausted" state; `remaining_fraction` clamps at 0 silently | Show exhausted when consumed >= 1 and the overspend |
| burn exactly at factor | `slo.ladder` fires; `slo72` quiet (see 2) | Use `slo.reaches` in slo72 |
| reset inside a gap | Handled (lower sample after gap counted as full increase) | OK; note a reset+gap undercounts what happened before restart, as in Prometheus |
| non-numeric / NaN sample | Treated as a gap | OK |
| clock skew / out-of-order samples | Not handled: samples are by index; a non-60 s step is refused (`check_one_minute_steps`) | OK for fixtures; say so |
| latency threshold between buckets | `build_latency_sli` returns None | Snap down to a real `le` and state it |
| latency le bucket > +Inf | Clamped to bad >= 0 (`window_counts`) and 5-min minimum window | OK |
| minutes-to-page when rate falls | `minutes_to_tier` assumes the observed rate continues; with a constant ratio and "sustained" it is 0 or None, only "clean" gives a countdown | Label it "if the current rate continues"; do not show it when the short window is below the long one (falling) |
| budget denominator vs numerator | `compute_budget_consumed` uses total to the last sample but bad to `now` (last valid minute) | Use `now` for both (differs only when the file ends in a gap) |

## 4. Likely judge questions

1. Why 14.4? It is 2 % of a 30-day budget spent in one hour (0.02 x 720 h / 1 h). UI: ladder card / Observe tab tier rows. Add the 2/5/10 % line.
2. Why a short window? So the alert resets soon after the fix; it is 1/12 of the long window (Workbook). UI: ladder long/short burns.
3. How do you handle counter resets and the scrape gap? Lower sample = restart, add it; missing sample = no data, flat total, next sample carries the gap, tiers show no_data. API: `slo72.evaluate` -> `no_data_alerts`, `burns[].spans_gap`.
4. What if traffic is tiny? A tier is suppressed until the long window has 1/(factor x (1-objective)) requests (1,000 for tier 4 at 99.9 %). API: `tiers[].suppressed_reason`. Not applied in the Part I console (fix above).
5. Occurrences vs timeslices give different answers? Yes: scenario I occurrences 99.905 % vs timeslices 99.305 % (1 % slice threshold), because a few bad minutes cost a whole slice each. API: `budgeting.occurrences` / `budgeting.timeslices`.
