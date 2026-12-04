"""R3: blast radius along the call direction, internal versus user-visible error rate with the retry counters,
and severity from measured impact and the burn ladder (never from how many errors were logged)."""

from __future__ import annotations


def retry_numbers(groups: list[dict], metrics: list[dict]) -> dict:
    """Attempts versus requests, from the request rows and, when present, from the Envoy counters."""
    attempts = sum(g["count"] for g in groups)
    failed_attempts = sum(g["count"] for g in groups if g["error"])
    first = [g for g in groups if not g["retried"]]
    requests = sum(g["count"] for g in first)
    failed_requests = sum(g["count"] for g in first if g["error"])
    retries = attempts - requests
    internal = failed_attempts / attempts if attempts else 0.0
    visible = failed_requests / requests if requests else 0.0
    counters = {m["name"]: {"id": m["id"], "value": m["value"]} for m in metrics
                if m["name"] in ("envoy_cluster_upstream_rq_total", "envoy_cluster_upstream_rq_retry", "envoy_cluster_upstream_rq_retry_success")}
    rq_total = counters.get("envoy_cluster_upstream_rq_total", {}).get("value")
    rq_retry = counters.get("envoy_cluster_upstream_rq_retry", {}).get("value")
    return {
        "attempts": attempts, "requests": requests, "retries": retries,
        "failed_attempts": failed_attempts, "failed_requests": failed_requests,
        "internal_error_rate": internal, "user_visible_error_rate": visible,
        "rate_ratio": internal / visible if visible else None,
        "attempts_per_failed_request": (failed_attempts / failed_requests) if failed_requests and retries else (1.0 if failed_requests else None),
        "load_amplification": attempts / requests if requests else None,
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
    return {
        "scope": scope,
        "call_path": path,
        "routes": affected_routes,
        "user_visible_requests": sum(r["total"] for r in routes),
        "user_visible_errors": sum(r["errors"] for r in routes),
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
    if short_burn >= tier1_factor and finding.get("kind") not in ("workload_health", "routing_subset"):
        when = f"tier 1 fires in about {minutes_to_page} min if the rate holds" if minutes_to_page is not None else "the long window has not crossed yet"
        return "SEV-1", f"user-visible short-window burn {short_burn:.1f}x >= {tier1_factor}x on every edge route; {when}"
    if finding.get("kind") in ("workload_health", "routing_subset") or attribution.get("failure_mode") == "RL":
        what = {"workload_health": f'pod {finding.get("pod")}', "routing_subset": "the canary subset"}.get(finding.get("kind") or "","rate-limited (shed) traffic")
        return "SEV-2", f"degradation confined to {what}; user-visible burn {short_burn:.1f}x is below the page threshold"
    if finding.get("kind") == "latent_limit":
        # Scenario J: the limit is too low but nothing hit it yet. Worth a ticket before the next peak, not a page.
        return "SEV-3", f"latent limit, no user impact yet (burn {short_burn:.1f}x); fix before the next traffic peak"
    if attribution.get("status") == "declined":
        return "UNATTRIBUTED", "an anomaly was detected but the evidence does not support a specific cause"
    return "SEV-3", f"anomaly with user-visible burn {short_burn:.1f}x, below every tier"
