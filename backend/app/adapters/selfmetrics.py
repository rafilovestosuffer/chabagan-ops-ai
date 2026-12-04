"""The platform's own request telemetry (14B): every /api request's server-side wall time, kept in memory per instance.
Measured in an ASGI middleware from request received to response returned; nothing here is estimated."""

from __future__ import annotations

import threading
import time
from collections import deque

_lock = threading.Lock()
_samples: deque = deque(maxlen=20000)  # (monotonic_end, route, method, status, ms, in_flight_at_start)
_in_flight = 0
_totals: dict = {}  # (route, method, status) -> [count, sum_ms]: cumulative since start, for Prometheus counters (R13)
STARTED = time.monotonic()


def enter() -> int:
    """Count a request in; returns how many requests were in flight when it started (itself included)."""
    global _in_flight
    with _lock:
        _in_flight += 1
        return _in_flight


def leave(route: str, method: str, status: int, ms: float, concurrency: int) -> None:
    global _in_flight
    with _lock:
        _in_flight -= 1
        _samples.append((time.monotonic(), route, method, status, ms, concurrency))
        entry = _totals.setdefault((route, method, status), [0, 0.0])
        entry[0] += 1
        entry[1] += ms


def totals() -> list[tuple]:
    """Return cumulative (route, method, status, count, sum_ms) per route since this instance started."""
    with _lock:
        items = list(_totals.items())
    out: list[tuple] = []
    for (route, method, status), (count, sum_ms) in sorted(items):
        out.append((route, method, status, count, sum_ms))
    return out


def window_counts(window_s: int) -> tuple[int, int, int]:
    """Return (requests, 5xx responses, seconds covered) over the last window_s seconds (own SLO, R13)."""
    now = time.monotonic()
    with _lock:
        samples = list(_samples)
    total = 0
    errors = 0
    for sample in samples:
        if now - sample[0] <= window_s:
            total += 1
            errors += 1 if sample[3] >= 500 else 0
    return total, errors, round(min(window_s, now - STARTED))


def _percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile."""
    ordered = sorted(values)
    rank = max(1, int(-(-p * len(ordered) // 100)))
    return ordered[rank - 1]


def summary(rate_window_s: int = 60, latency_window_s: int = 300, top: int = 6) -> dict:
    now = time.monotonic()
    uptime = now - STARTED
    with _lock:
        samples = list(_samples)
    rate_span = min(rate_window_s, uptime) or 1
    recent = [s for s in samples if now - s[0] <= rate_window_s]
    lat = [s for s in samples if now - s[0] <= latency_window_s]
    by_route: dict[tuple, list] = {}
    for s in lat:
        by_route.setdefault((s[2], s[1]), []).append(s)
    routes = []
    for (method, route), rows in sorted(by_route.items(), key=lambda kv: -len(kv[1]))[:top]:
        ms = [r[4] for r in rows]
        routes.append({
            "method": method, "route": route, "samples": len(rows),
            "p50_ms": round(_percentile(ms, 50), 1), "p95_ms": round(_percentile(ms, 95), 1),
            "max_concurrency": max(r[5] for r in rows), "errors": sum(1 for r in rows if r[3] >= 500),
        })
    return {
        "uptime_seconds": round(uptime),
        "rate_window_seconds": round(min(rate_window_s, uptime)),
        "requests_in_rate_window": len(recent),
        "request_rate_rps": round(len(recent) / rate_span, 2),
        "server_errors_in_rate_window": sum(1 for s in recent if s[3] >= 500),
        "latency_window_seconds": round(min(latency_window_s, uptime)),
        "routes": routes,
        "method": "server-side wall time per request, measured by an ASGI middleware in this API process from request received "
                  "to response returned; percentiles are nearest-rank over the requests completed in the window; concurrency is "
                  "the number of requests in flight when each request started (real traffic, not a load test)",
    }
