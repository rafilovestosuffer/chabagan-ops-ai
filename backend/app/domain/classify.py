"""R2/R10: the mesh failure-mode table. Maps Envoy response flags (and, when flags are absent, proxy log text)
to a failure mode, the owner and the correct first response. Rules only; the LLM adapter may add a reading."""

from __future__ import annotations

import json
import re

# flag -> (failure mode, who owns it, correct first response)
MODES = {
    "UO": ("pool_overflow", "owner of the DestinationRule change", "find the connectionPool diff and revert it; do not restart the destination"),
    "UH": ("no_healthy_upstream", "platform + destination", "check outlier detection, endpoints and the destination's readiness"),
    "UF": ("connect_failure", "platform / network", "check TLS, PeerAuthentication and endpoints"),
    "UT": ("upstream_timeout", "destination, or route owner if the timeout changed", "compare latency with the timeout diff"),
    "UC": ("upstream_connection_terminated", "destination app", "check restarts and deploys of the destination pods"),
    "UR": ("upstream_reset", "destination app", "check restarts and deploys of the destination pods"),
    "URX": ("retry_limit_exceeded", "destination app (retries amplify it)", "find why attempts fail; check the retry policy's load amplification"),
    "RL": ("local_rate_limited", "platform", "exclude from the SLI, report the shed rate; act only if the limit changed"),
    "NR": ("no_route", "routing config owner", "revert the VirtualService / DestinationRule change"),
    "DC": ("downstream_disconnect", "caller", "do not page the destination"),
    "-": ("upstream_application_error", "destination app", "correlate with a deploy or flag; mesh config is exonerated"),
}

# When a log line has no response_flags (Part I fixtures), these phrases name the mode. A log line never decides
# alone: pool overflow still needs an overflow counter before an attribution is accepted.
TEXT_RULES = [
    (re.compile(r"reset reason: overflow|pending.*overflow|circuit.?breaker", re.I), "UO"),
    (re.compile(r"no healthy upstream", re.I), "UH"),
    (re.compile(r"local_rate_limited|rate.?limited", re.I), "RL"),
    (re.compile(r"retry exhausted|retries exhausted", re.I), "URX"),
    (re.compile(r"connection termination|CrashLoopBackOff|Back-off restarting", re.I), "UC"),
    (re.compile(r"upstream request timeout|deadline exceeded", re.I), "UT"),
    (re.compile(r"upstream returned 5\d\d", re.I), "-"),
]


def mode_of(flag: str | None) -> dict:
    flag = flag or "-"
    mode, owner, response = MODES.get(flag, ("unknown", "unknown", "request review"))
    return {"flag": flag, "mode": mode, "owner": owner, "first_response": response}


def flag_from_text(message: str) -> str | None:
    for pattern, flag in TEXT_RULES:
        if pattern.search(message or ""):
            return flag
    return None


def parse_log_message(message: str) -> dict:
    """Proxy library lines are JSON strings; anything else is kept as text."""
    try:
        value = json.loads(message)
        return value if isinstance(value, dict) else {"msg": str(value)}
    except (ValueError, TypeError):
        return {"msg": message}


def status_of(attributes: dict) -> int | None:
    """Anti-corruption: spans mix the legacy http.status_code and the stable http.response.status_code."""
    for key in ("http.response.status_code", "http.status_code"):
        if key in attributes and attributes[key] is not None:
            return int(attributes[key])
    return None


def normalise_service(name: str | None) -> str | None:
    """Envoy cluster 'outbound|8080||ledger-service.payments.svc.cluster.local' -> 'ledger-service'.
    Exact label normalisation, never name similarity (fx-rates-service and fx-rates-cache stay distinct)."""
    if not name:
        return None
    if "|" in name:
        name = name.split("|")[-1]
    return name.split(".")[0]


def signals(bundle: dict) -> list[dict]:
    """Every failing span and warn/error log line, classified. Each signal keeps the evidence id it came from."""
    out = []
    for s in bundle.get("trace_spans", []):
        a = s.get("attributes", {})
        code = status_of(a)
        if s.get("status_code") != "ERROR" and (code or 0) < 500 and code != 429:
            continue
        flag = a.get("response_flags")
        reporter = "source" if s.get("span_kind") == "CLIENT" else "destination"
        out.append({
            "evidence_id": s["id"], "kind": "trace_span", "service": s.get("service"), "reporter": reporter,
            "status": code, "flag": flag, "flag_from": "span attribute" if flag else None,
            "upstream": normalise_service(a.get("upstream_cluster") or a.get("server.address")),
            "subset": a.get("subset") or a.get("rollout"), "pod": a.get("k8s.pod.name"),
            "retry_count": a.get("retry_count"), "rate_limited_header": a.get("http.response.header.x-envoy-ratelimited"),
        })
    for line in bundle.get("log_lines", []):
        if line.get("level") not in ("warn", "error", "fatal"):
            continue
        body = parse_log_message(line.get("message", ""))
        flag = line.get("response_flags")
        flag_from = "log field" if flag and flag != "-" else None
        if not flag_from:
            text_flag = flag_from_text(body.get("msg", "") + " " + body.get("reason", ""))
            if text_flag:
                flag, flag_from = text_flag, "log text (rule)"
        out.append({
            "evidence_id": line["id"], "kind": "log_line", "service": line.get("service"), "reporter": line.get("reporter"),
            "status": body.get("code"), "flag": flag, "flag_from": flag_from,
            "upstream": normalise_service(line.get("upstream_cluster") or body.get("upstream")),
            "subset": body.get("subset"), "pod": body.get("pod"), "message": body.get("msg"),
        })
    return out
