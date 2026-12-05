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
    # Envoy response flags verified in docs/research/stress-mesh-semantics.md (section 2); unlisted flags: request review.
    "FI": ("fault_injected_abort", "VirtualService owner (fault block)", "remove the VirtualService fault block; it is deliberate config, not an app failure"),
    "DI": ("fault_injected_delay", "VirtualService owner (fault block)", "remove the VirtualService fault delay; do not page the destination"),
    "UAEX": ("ext_authz_denied", "authz service / AuthorizationPolicy owner", "check the authz service and the AuthorizationPolicy change"),
    "DF": ("dns_resolution_failure", "routing owner (ServiceEntry / host)", "revert the ServiceEntry or host rename; check DNS"),
    "NC": ("no_cluster", "routing owner", "revert the routing or ServiceEntry change that removed the cluster"),
    "OM": ("overload_manager", "platform (proxy resources)", "scale proxy resources; not an app bug"),
    "DO": ("drop_overload", "platform (proxy resources)", "scale proxy resources; not an app bug"),
    "UDO": ("upstream_drop_overload", "platform (proxy resources)", "scale proxy resources; not an app bug"),
    "LR": ("local_reset", "proxy side (often after a timeout or cancel)", "read response_code_details before acting"),
    "UPE": ("upstream_protocol_error", "destination app", "check the destination's protocol handling and recent deploys"),
    "DPE": ("downstream_protocol_error", "caller", "do not page the destination; check the caller"),
    "SI": ("stream_idle_timeout", "route config owner", "compare the idle timeout diff with the traffic pattern"),
    "DT": ("duration_timeout", "route config owner", "compare the max duration diff with latency"),
    "UMSDR": ("max_stream_duration_reached", "route config owner", "compare the max stream duration diff with latency"),
    "RLSE": ("rate_limit_service_error", "platform (rate limit service)", "check the rate limit service; no policy limited these requests"),
    "IH": ("invalid_header", "caller", "do not page the destination; check the caller's headers"),
    "NFCF": ("no_filter_config_found", "platform / mesh config owner", "check the filter config delivery and its last change"),
    "LH": ("local_health_check_failed", "destination app", "check the destination's health check"),
    "DR": ("delay_retry_overflow", "route owner (retry policy)", "review the retry policy change"),
    "-": ("upstream_application_error", "destination app", "correlate with a deploy or flag; mesh config is exonerated"),
}

# When a log line has no response_flags (Part I fixtures), these phrases name the mode. A log line never decides
# alone: pool overflow still needs an overflow counter before an attribution is accepted.
TEXT_RULES = [
    (re.compile(r"reset reason: overflow|pending.*overflow|circuit.?breaker", re.IGNORECASE), "UO"),
    (re.compile(r"no healthy upstream", re.IGNORECASE), "UH"),
    (re.compile(r"local_rate_limited|rate.?limited", re.IGNORECASE), "RL"),
    (re.compile(r"retry exhausted|retries exhausted", re.IGNORECASE), "URX"),
    (re.compile(r"connection termination|CrashLoopBackOff|Back-off restarting", re.IGNORECASE), "UC"),
    (re.compile(r"upstream request timeout|deadline exceeded", re.IGNORECASE), "UT"),
    (re.compile(r"fault filter abort|fault.?injected", re.IGNORECASE), "FI"),
    (re.compile(r"ext.?authz.{0,20}(deny|denied)", re.IGNORECASE), "UAEX"),
    (re.compile(r"dns resolution fail", re.IGNORECASE), "DF"),
    (re.compile(r"no cluster match|cluster not found", re.IGNORECASE), "NC"),
    (re.compile(r"overload manager|envoy overloaded", re.IGNORECASE), "OM"),
    (re.compile(r"upstream returned 5\d\d", re.IGNORECASE), "-"),
]


def pick_flag(flag: str | None) -> str | None:
    """Return one flag from a compound value such as 'UF,URX': the first one the table knows, else the first."""
    if not isinstance(flag, str) or "," not in flag:
        return flag
    parts = [p.strip() for p in flag.split(",") if p.strip()]
    for part in parts:
        if part in MODES and part != "-":
            return part
    return parts[0] if parts else None


def mode_of(flag: str | None) -> dict:
    """Return the failure mode, owner and first response of an Envoy response flag (unknown flags: request review)."""
    flag = pick_flag(flag) or "-"
    mode, owner, response = MODES.get(flag, ("unknown", "unknown", "request review"))
    return {"flag": flag, "mode": mode, "owner": owner, "first_response": response}


def flag_from_text(message: str) -> str | None:
    for pattern, flag in TEXT_RULES:
        if pattern.search(message or ""):
            return flag
    return None


def parse_log_message(message: str | None) -> dict:
    """Proxy library lines are JSON strings; anything else is kept as text (None becomes empty text)."""
    if message is None:
        return {"msg": ""}
    if not isinstance(message, str):
        return {"msg": str(message)}
    try:
        value = json.loads(message)
        return value if isinstance(value, dict) else {"msg": str(value)}
    except (ValueError, TypeError):
        return {"msg": message}


def status_of(attributes: dict | None) -> int | None:
    """Anti-corruption: spans mix the legacy http.status_code and the stable http.response.status_code.
    Missing attributes or an unreadable code give None (no status), never an exception."""
    if not isinstance(attributes, dict):
        return None
    for key in ("http.response.status_code", "http.status_code"):
        if key in attributes and attributes[key] is not None:
            try:
                return int(attributes[key])
            except (TypeError, ValueError):
                return None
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
    for s in bundle.get("trace_spans") or []:
        a = s.get("attributes") if isinstance(s.get("attributes"), dict) else {}
        code = status_of(a)
        if s.get("status_code") != "ERROR" and (code or 0) < 500 and code != 429:
            continue
        flag = pick_flag(a.get("response_flags"))
        reporter = "source" if s.get("span_kind") == "CLIENT" else "destination"
        out.append({
            "evidence_id": s["id"], "kind": "trace_span", "service": s.get("service"), "reporter": reporter,
            "status": code, "flag": flag, "flag_from": "span attribute" if flag else None,
            "upstream": normalise_service(a.get("upstream_cluster") or a.get("server.address")),
            "subset": a.get("subset") or a.get("rollout"), "pod": a.get("k8s.pod.name"),
            "retry_count": a.get("retry_count"), "rate_limited_header": a.get("http.response.header.x-envoy-ratelimited"),
        })
    for line in bundle.get("log_lines") or []:
        if line.get("level") not in ("warn", "error", "fatal"):
            continue
        body = parse_log_message(line.get("message"))
        flag = pick_flag(line.get("response_flags"))
        flag_from = "log field" if flag and flag != "-" else None
        if not flag_from:
            text_flag = flag_from_text(f'{body.get("msg") or ""} {body.get("reason") or ""}')
            if text_flag:
                flag, flag_from = text_flag, "log text (rule)"
        out.append({
            "evidence_id": line["id"], "kind": "log_line", "service": line.get("service"), "reporter": line.get("reporter"),
            "status": body.get("code"), "flag": flag, "flag_from": flag_from,
            "upstream": normalise_service(line.get("upstream_cluster") or body.get("upstream")),
            "subset": body.get("subset"), "pod": body.get("pod"), "message": body.get("msg"),
        })
    return out
