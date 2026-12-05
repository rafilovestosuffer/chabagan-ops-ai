"""R3: blast radius along the call direction, internal versus user-visible error rate with the retry counters,
and severity from measured impact and the burn ladder (never from how many errors were logged)."""

from __future__ import annotations


def retry_numbers(groups: list[dict], metrics: list[dict], indicator: dict | None = None) -> dict:
    """Attempts versus requests, from the request rows and, when present, from the Envoy counters.

    The user-visible numbers are the indicator's own (after the canary, rate-limit and retry exclusions) when it is
    passed, so the figure the budget is charged on is the same everywhere. The amplification factors stay on the
    raw first attempts: they describe load inside the mesh, whatever the indicator excludes."""
    attempts = sum(g["count"] for g in groups)
    failed_attempts = sum(g["count"] for g in groups if g["error"])
    first = [g for g in groups if not g["retried"]]
    first_requests = sum(g["count"] for g in first)
    first_failed = sum(g["count"] for g in first if g["error"])
    requests, failed_requests = first_requests, first_failed
    retries = attempts - first_requests
    internal = failed_attempts / attempts if attempts else 0.0
    counted = indicator is not None and indicator.get("total") is not None and indicator.get("errors") is not None
    if counted:
        requests, failed_requests = indicator["total"], indicator["errors"]
    visible = failed_requests / requests if requests else 0.0
    counters = {m["name"]: {"id": m["id"], "value": m["value"]} for m in metrics
                if m["name"] in ("envoy_cluster_upstream_rq_total", "envoy_cluster_upstream_rq_retry", "envoy_cluster_upstream_rq_retry_success")}
    rq_total = counters.get("envoy_cluster_upstream_rq_total", {}).get("value")
    rq_retry = counters.get("envoy_cluster_upstream_rq_retry", {}).get("value")
    per_failed = (failed_attempts / first_failed) if first_failed and retries else (1.0 if first_failed else None)
    shown = f"{visible:.1%}" if visible >= 0.001 or not visible else f"{visible:.2%}"
    summary = (f"failed attempts / all attempts = {internal:.1%} ({failed_attempts:,} of {attempts:,}); user-visible error rate "
               f"{shown} ({failed_requests:,} of {requests:,} requests)")
    if counted and (requests, failed_requests) != (first_requests, first_failed):
        summary += (f", after the indicator's exclusions ({first_failed:,} of {first_requests:,} first attempts failed "
                    "before them)")
    if per_failed is not None and first_requests:
        summary += (f"; attempts per failed request = {per_failed:g} (the amplification factor); "
                    f"load amplification {attempts / first_requests:.2f}x (all attempts / requests)")
    per_request = failed_attempts / first_requests if first_requests else None
    first_rate = first_failed / first_requests if first_requests else 0.0
    if retries and per_request and first_rate:
        # The same factor as a ratio of two rates over the same requests: failed attempts per request against
        # failed requests per request (the statement's "12 / 4 = 3").
        summary += (f"; as rates per request: {per_request:.1%} failed attempts / {first_rate:.1%} failed requests "
                    f"= {round(per_request / first_rate, 2):g}")
    return {
        "summary": summary,
        "attempts": attempts, "requests": requests, "retries": retries,
        "failed_attempts": failed_attempts, "failed_requests": failed_requests,
        "first_attempt_requests": first_requests, "first_attempt_failures": first_failed,
        "failed_attempts_per_request": per_request,
        "internal_error_rate": internal, "user_visible_error_rate": visible,
        "rate_ratio": internal / visible if visible else None,
        "attempts_per_failed_request": per_failed,
        "load_amplification": attempts / first_requests if first_requests else None,
        "counters": counters,
        "counter_load_amplification": (rq_total / (rq_total - rq_retry)) if rq_total and rq_retry is not None and rq_total > rq_retry else None,
    }


def _not_affected(services: list[dict]) -> str:
    """Name the services off the edge path from the fixture's own service catalogue (no names in code)."""
    off_path = sorted(s["id"] for s in services if not s.get("edge_path"))
    if not off_path:
        return "only services on the call path are counted"
    return f"services off the edge path ({', '.join(off_path)}) are not counted"


def blast_radius(attribution: dict, routes: list[dict], edge_path: list, services: list[dict] | None = None) -> dict:
    """Services on the call path from the edge to the constrained upstream, the affected routes, and what is
    explicitly not affected. Never widened to services that only share a team, a namespace or a reverse dependency."""
    finding = attribution.get("finding") or {}
    upstream = attribution.get("upstream")
    path = [edge_path[0], edge_path[1]] if len(edge_path) >= 2 else []
    if upstream:
        path.append(upstream)
    affected_routes = [r for r in routes if r["errors"] > 0]
    scope = "service"
    if finding.get("kind") == "workload_health":
        scope = "replica"
    elif finding.get("kind") == "routing_subset":
        scope = "canary subset"
    elif attribution.get("failure_mode") == "RL":
        scope = "shed traffic"
    requests, errors = sum(r["total"] for r in routes), sum(r["errors"] for r in routes)
    confined = {"replica": f'pod {finding.get("pod")}', "canary subset": "the canary subset", "shed traffic": "rate-limited (shed) traffic"}.get(scope)
    summary = f"{errors:,} of {requests:,} user-visible requests failed" + (f"; the failure is confined to {confined}" if confined else "")
    return {
        "scope": scope,
        "call_path": path,
        "routes": affected_routes,
        "affected_user_requests": errors,
        "summary": summary,
        "user_visible_requests": requests,
        "user_visible_errors": errors,
        "pod": finding.get("pod"),
        "not_affected": _not_affected(services or []),
    }


def severity(ladder: dict, short_burn: float, tier1_factor: float, attribution: dict, minutes_to_page: int | None) -> tuple[str, str]:
    """Severity and the reason, from the burn ladder and the measured blast radius."""
    finding = attribution.get("finding") or {}
    if ladder["page"]:
        t = ladder["highest_tier_firing"]
        row = next(r for r in ladder["tiers"] if r["tier"] == t)
        return "SEV-1", f'tier {t} fires: {row["long_window"]} burn {row["long_burn"]:.1f}x and {row["short_window"]} burn {row["short_burn"]:.1f}x both >= {row["factor"]}x'
    if short_burn >= tier1_factor - 1e-9:
        # The burn is computed after the exclusions, so canary, shed and retried traffic is already out of it. A
        # canary or one bad pod therefore never hides failures that reach users outside that subset.
        when = f"tier 1 fires in about {minutes_to_page} min if the rate holds" if minutes_to_page is not None else "the long window has not crossed yet"
        subset = {"workload_health": f'pod {finding.get("pod")}', "routing_subset": "the canary subset"}.get(finding.get("kind") or "")
        where = f"outside {subset} too: the failure is not confined to it" if subset else "on every edge route"
        return "SEV-1", f"user-visible short-window burn {short_burn:.1f}x >= {tier1_factor}x {where}; {when}"
    if finding.get("kind") in ("workload_health", "routing_subset") or attribution.get("failure_mode") == "RL":
        what = {"workload_health": f'pod {finding.get("pod")}', "routing_subset": "the canary subset"}.get(finding.get("kind") or "","rate-limited (shed) traffic")
        return "SEV-2", f"degradation confined to {what}; user-visible burn {short_burn:.1f}x is below the page threshold"
    if finding.get("kind") == "latency_degradation" and finding.get("routes"):
        # Slow, not failing: the availability burn stays low while users on these routes wait. Confined to a
        # subset of routes, so it is a SEV-2, not "no measured user-visible impact".
        routes = ", ".join(str(r) for r in finding["routes"])
        return "SEV-2", (f"degradation confined to routes {routes} (latency); availability burn {short_burn:.1f}x "
                         "is below the page threshold")
    if finding.get("kind") == "latent_limit":
        # Scenario J: the limit is too low but nothing hit it yet. Worth a ticket before the next peak, not a page.
        return "SEV-3", f"latent limit, no user impact yet (burn {short_burn:.1f}x); fix before the next traffic peak"
    if attribution.get("status") == "declined":
        return "UNATTRIBUTED", "an anomaly was detected but the evidence does not support a specific cause"
    if short_burn >= 1.0:
        # Users are affected, but below every tier of the ladder: a ticket, not a page. The wording says so plainly
        # rather than calling measured impact "no impact".
        return "SEV-3", (f"below every tier of the burn ladder: user-visible burn {short_burn:.1f}x against a page "
                         f"threshold of {tier1_factor}x; no page")
    return "SEV-3", f"anomaly with no measured user-visible impact above the budget rate (burn {short_burn:.1f}x)"
