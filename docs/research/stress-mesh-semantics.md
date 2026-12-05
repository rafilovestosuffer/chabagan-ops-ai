# Stress check: mesh and GitOps semantics vs primary sources

Written 2026-12-05 (Asia/Dhaka) by a read-only research agent. Code read at the working tree of that time (uncommitted edits
included). Only pages actually opened are cited. The statement (`docs/PROBLEM.md`) overrides upstream defaults where they differ.

Sources opened:
- [S1] Envoy response flags: https://www.envoyproxy.io/docs/envoy/latest/configuration/advanced/substitution_formatter
- [S2] Envoy circuit breaking: https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking
- [S3] Envoy cluster stats: https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_stats
- [S4] Istio DestinationRule: https://istio.io/latest/docs/reference/config/networking/destination-rule/
- [S5] Istio VirtualService: https://istio.io/latest/docs/reference/config/networking/virtual-service/
- [S6] Argo CD auto sync: https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/
- [S7] Argo CD sync windows: https://argo-cd.readthedocs.io/en/stable/user-guide/sync_windows/
- [S8] Flux Kustomization: https://fluxcd.io/flux/components/kustomize/kustomizations/

UNVERIFIED (not opened in this pass): Envoy local rate limit filter page (whether it sets `RL` or only response code details
`local_rate_limited`), Istio standard metrics labels, ambient waypoints, Argo Rollouts, Kubernetes audit verbs, retry-budget
field details, VirtualService HTTPRetry field text (page truncated before that section).

## 1. Rule vs source

| Our rule | Source says | Verdict | Proposed change |
|---|---|---|---|
| `classify.py:MODES` has UO UH UF UT UC UR URX RL NR DC and `-`; anything else -> `("unknown","unknown","request review")` | [S1] lists 30 flags; 13 HTTP/TCP + 17 HTTP-only, incl. LR, NC, LH, DT, FI, DI, UAEX, RLSE, IH, SI, DPE, UPE, UMSDR, NFCF, OM, DF, DO, DR, UDO, RFCF | incomplete | Add rows (see section 2). Minimum: LR, NC, FI, DI, UAEX, DF, OM, SI, UPE, DT, LH, DO/UDO, DR, DPE, NFCF, RLSE. |
| `classify.py:MODES["RL"]` "local_rate_limited", owner platform | [S1] RL: "rate-limited locally by the HTTP rate limit filter in addition to 429" | correct (local filter specifics UNVERIFIED) | none; keep `x-envoy-ratelimited` as extra evidence. |
| `classify.py:MODES["UO"]` pool_overflow, owner = DestinationRule change owner | [S1] UO: "Upstream overflow (circuit breaking) in addition to 503" | correct but incomplete | Note UO also fires on `upstream_rq_active_overflow` (http2MaxRequests) and `cx_pool_overflow`; owner may be a traffic surge, not a config change (no DR diff -> "capacity", not "revert"). |
| `classify.py:MODES["URX"]` "retry_limit_exceeded" | [S1] URX: "upstream retry limit (HTTP) or maximum connect attempts (TCP) was reached" | correct | Also distinguish `upstream_rq_retry_overflow` (circuit breaker / budget: "not retried due to circuit breaking or exceeding the retry budget", [S3]) from `upstream_rq_retry_limit_exceeded` (attempts used up). |
| `classify.py:TEXT_RULES` `deadline exceeded` -> UT | [S1] UT: "Upstream request timeout in addition to 504" | incomplete | `deadline exceeded` is often a caller-side gRPC deadline (DC/downstream, or SI). Require 504 or a route-timeout diff before UT. |
| `attribution.py:MODE_METRICS["URX"]` = `upstream_rq_retry, upstream_rq_total, retry_limit_exceeded` | [S3] names `upstream_rq_retry_limit_exceeded`, `upstream_rq_retry_overflow` | incomplete | Add `upstream_rq_retry_overflow`; substring `retry_limit_exceeded` still matches the real stat. |
| `attribution.py:MODE_METRICS["UO"]` incl. `circuit_breakers`, `upstream_rq_active_overflow` | [S2] max requests -> `upstream_rq_active_overflow`; max connections -> `upstream_cx_overflow`; pending -> `upstream_rq_pending_overflow`; pools -> `upstream_cx_pool_overflow` | incomplete | Add `upstream_cx_pool_overflow` and `rq_open`/`cx_open`/`rq_pending_open` gauges ([S3]: 1 = "at capacity and no longer admitting"). `remaining_*` only exist with `track_remaining` [S3]: never require them. |
| `attribution.py:describe_overflow_metrics` "upstream_cx_overflow ... fires first and only queues requests; pending_overflow counts the requests then refused" | [S2] for HTTP/2 with no stream limits "all requests share one connection", pending breaker "only trips when no connection exists yet"; [S3] pending_overflow "mainly for HTTP/2 and above" | incomplete (true for HTTP/1.1 only) | For an HTTP/2 / gRPC upstream, maxConnections changes barely matter; the limiting field is `http2MaxRequests` -> `upstream_rq_active_overflow`. Branch the statement on protocol. Note [S2]: with `skip_pending_overflow_count_on_active_rq=false`, active-rq overflow also counts as pending overflow. |
| `attribution.py:_candidates` for mode in (UO, **UH**): `elif "connectionPool" not in r["field"]: reason = "... is not a connection-pool limit"` | [S4] UH-relevant fields are in outlierDetection: consecutive5xxErrors (default 5), maxEjectionPercent (default 10%), minHealthPercent (default 0) | **wrong for UH** | Split UH from UO: for UH accept DR `outlierDetection.*` diffs (consecutive5xxErrors/consecutiveGatewayErrors lowered, maxEjectionPercent raised, baseEjectionTime raised), DR `subsets` label changes, and Deployment/readiness changes; rule out connectionPool diffs for UH. |
| `attribution.py:_candidates` UO: raised limit -> ruled out | [S2] limits cap concurrency; raising cannot cause overflow | correct | none. But a *lowered* `maxRequestsPerConnection` (1 disables keep-alive, [S4]) raises connection churn and can cause `cx_overflow`: accept it as a UO candidate. |
| `gitops.py:DEFAULTS["argocd_self_heal_seconds"]=30` | [S6] retry "after self-heal timeout (5 seconds by default)"; reconciliation default 120 s + 60 s jitter | differs from upstream; matches statement s.2 / erratum 11 | Keep 30 (statement wins) but say "statement value; Argo default is 5 s" in the reason text so a judge who knows Argo is not confused. Fixture `revert_within_seconds` must keep priority (it does). |
| `gitops.py:find_sync_window` returns the **first** matching window | [S7] "deny windows override allow windows"; with only allow windows, sync allowed only while one is active | **wrong for multiple windows** | Evaluate all matching windows: blocked if any deny is active; else blocked if at least one allow exists and none is active. `manualSync` override applies only to manual syncs [S7]; self-heal is automated (page does not name selfHeal: UNVERIFIED that windows block it, but they block "automated syncs"). |
| `gitops.py:describe_flux` always `reverts_out_of_band: True` | [S8] suspended: "drift detection/correction is paused"; interval minimum 60 s; Merge policy / `spec.ignore` / `flux-client-side-apply` keep manual fields | incomplete | If `suspend: true` -> `reverts_out_of_band: False` (and next resume re-applies Git). If the field is in `ignore` or policy Merge and the field was added (not changed) -> may persist. |
| `gitops.py:detect_controller` `"interval" in controller` -> flux | [S6] Argo also has an interval (`timeout.reconciliation`) | fragile | Prefer explicit `kind`/`controller` key; fall back to the heuristic. |
| PROBLEM.md App. B `upstream_cx_pool_overflow` "circuit breaker for the connection pool tripped ... a downstream symptom of pool exhaustion" | [S3] "connection pool circuit breaker overflowed" (max concurrent connection *pools*, [S2]) | statement imprecise | Keep the statement's reading for scoring, but do not treat it as a maxConnections signal in Part II reasoning. |

## 2. Missing cases (most likely in a "hard" judge incident first)

| # | Case | Telemetry signature | Owner | Correct first response | What our code does now |
|---|---|---|---|---|---|
| 1 | Outlier ejection / panic | UH 503s; `outlier_detection.ejections_active` capped by maxEjectionPercent (default 10% [S4]); `lb_healthy_panic` > 0 = traffic sent to all hosts incl. unhealthy [S3] | destination (+ DR owner if outlierDetection changed) | find the failing host(s); if an outlierDetection diff exists, revert it; do not restart the whole service | UH recognised, but every outlierDetection diff is ruled out as "not a connection-pool limit" -> no candidate / NEEDS_REVIEW. `lb_healthy_panic` not read. |
| 2 | HTTP/2 / gRPC active-request overflow | UO 503s, `upstream_rq_active_overflow` > 0, `cx_overflow` = 0 | DR owner (http2MaxRequests lowered) | revert http2MaxRequests | UO + DR candidate accepted; `describe_overflow_metrics` finds no cx/pending counter -> no distinguishing metric, statement wording assumes HTTP/1.1. |
| 3 | Fault injection left on | flag FI (abort, chosen status) or DI (delay) [S1]; VirtualService `fault` diff | VirtualService owner | remove the fault block; it is deliberate config, not an app failure | FI/DI -> "unknown", "request review"; VirtualService fault diff matched by no mechanism. |
| 4 | Retry budget / max retries overflow | URX or plain 5xx; `upstream_rq_retry_overflow` > 0 [S3]; amplification `upstream_rq_retry/upstream_rq_total` | DR maxRetries owner or VS retries owner | lower attempts / restore retry budget; underlying failure still needs a cause | URX path only accepts fields containing "retries"; DR `connectionPool.http.maxRetries` diff is ruled out ("is not a retry policy"); overflow metric not in MODE_METRICS. |
| 5 | Route timeout shorter than p99 | UT + 504 [S1], p99 latency > `timeout`/`perTryTimeout`; VS timeout diff (default disabled [S5]) | route owner | revert the timeout; compare with latency | UT mode in MODES but `_candidates` else-branch: "no mechanism links a configuration change to failure mode UT" -> the timeout diff is never a candidate. |
| 6 | mTLS / PeerAuthentication STRICT vs plaintext client | UF or UC/connection resets at 503, reporter=source only; PeerAuthentication / DR `tls.mode` diff | platform / security policy owner | revert the PeerAuthentication or DR tls change | UF in MODES; `_candidates` else-branch rules out every change (PeerAuthentication is in `events.MESH_KINDS` only). |
| 7 | External authz deny | UAEX, 403 [S1] | authz service / policy owner | check authz service and AuthorizationPolicy | "unknown". |
| 8 | DNS / cluster missing | DF (DNS failure), NC (cluster not found), NR 404 [S1]; ServiceEntry or Service rename | routing owner | revert ServiceEntry / host rename | DF, NC -> "unknown"; NR handled only by text. |
| 9 | Overload manager / drop overload | OM, DO/UDO 503 [S1] | platform (proxy memory) | scale proxy resources; not an app bug | "unknown". |
| 10 | Flux suspended, out-of-band fix "stays" | no reconcile events; `suspend: true` | GitOps owner | record that Git still holds the bad value; resume will undo the fix | predicted as silent revert within interval (wrong). |
| 11 | ConfigMap change needing pod restart | no metric change at commit time; change effect at next rollout/restart counter drop | app owner | correlate with restart time, not commit time | `find_failures_before` uses effective time of the commit; ConfigMap kind not in mechanism set -> ruled out. UNVERIFIED in code beyond `_candidates`. |
| 12 | Protocol errors / stream idle | UPE, DPE, SI (408/504), UMSDR, DT [S1] | destination (UPE), caller (DPE), route config (SI/UMSDR/DT) | per owner | all "unknown". |
| 13 | LR local reset | LR 503 [S1] | proxy side (often after a timeout/ cancel) | read response_code_details | not in MODES -> "unknown". |

Not verified and therefore not ranked: HPA scale-down, certificate expiry (expect UF / TLS errors, UNVERIFIED), sidecar injection
missing (no sidecar metrics for the pod, reporter=destination absent, UNVERIFIED), ambient waypoints (UNVERIFIED).

## 3. Ten test scenarios for the harness owners

Part I compact fixture fields: log lines `response_flags`, `status`, metrics `name/value`, revisions
(`object_kind`, `object_name`, `field`, `previous_value`, `current_value`, `commit_sha`, times). Part II: change-event document +
controller block (`self_heal`, `interval`, `suspend`, `sync_windows`).

1. **UH from outlier change**: 503 `UH`; metric `outlier_detection_ejections_active=1`; revision DR `trafficPolicy.outlierDetection.consecutive5xxErrors` 5 -> 1. Expect: that revision is the candidate (today: ruled out). Reason [S4].
2. **HTTP/2 overflow**: 503 `UO`; `upstream_rq_active_overflow=420`, `upstream_cx_overflow=0`; DR `connectionPool.http.http2MaxRequests` 1000 -> 50. Expect: candidate accepted and the distinguishing metric names active overflow, not pending. [S2]
3. **Raised limit decoy**: as 2 plus a second DR revision raising `tcp.maxConnections`. Expect: raised one ruled out, lowered one kept.
4. **Fault injection**: 503 `FI` on 20% of lines; VS revision `http[0].fault.abort.percentage` 0 -> 20. Expect: mode fault_injected, owner VS owner, plan = remove fault; no app page. [S1]
5. **Retry overflow**: 503 `URX`; `upstream_rq_retry_overflow=900`; DR `connectionPool.http.maxRetries` 1024 -> 3. Expect: candidate accepted (today ruled out). [S3]
6. **Timeout too short**: 504 `UT`; p99 latency 800 ms; VS `http[0].timeout` 2s -> 500ms. Expect: candidate accepted, plan revert timeout. [S1][S5]
7. **mTLS mismatch**: 503 `UF`; PeerAuthentication `spec.mtls.mode` PERMISSIVE -> STRICT on the destination namespace. Expect: PeerAuthentication change is the candidate; owner platform/security.
8. **Unknown flag safety**: 503 with `OM` and `DF` mixed. Expect: no destination restart, NEEDS_REVIEW with the flag named and owner = platform (OM) / routing (DF), never "unknown". [S1]
9. **Two sync windows**: allow window active + deny window active on the same app. Expect: blocked (deny wins); manual sync allowed only if the deny window has `manual_sync: true`. [S7] Today the first-listed window decides.
10. **Flux suspended**: Flux Kustomization `interval: 5m`, `suspend: true`, out-of-band patch applied. Expect: "not reverted while suspended; resuming re-applies Git", verify hold not tied to interval. [S8]
