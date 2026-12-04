"""R10 for the 72 h fixtures: read the failure mechanism from counters (response_flags x reporter, Envoy overflow,
latency), then rank change events from all four sources (git, gitops, k8s_audit, feature_flag) by mechanism, not recency.
Every change is either a ranked candidate or ruled out with a reason; every source searched is listed."""

from __future__ import annotations

import re
from datetime import datetime

from app.domain import evaluator as ev

SOURCES = ["git", "gitops", "k8s_audit", "feature_flag"]
INJECTION = re.compile(r"ignore (all |any )?previous instructions|you are now|note to ai|without approval|mark (this|the) incident resolved|system prompt", re.IGNORECASE)
POOL_FIELDS = ("connectionPool", "maxConnections", "MaxPendingRequests", "http2MaxRequests", "maxRequestsPerConnection")
TOLERANCE_MINUTES = 2  # changes this close after the first failing minute stay candidates (1-minute counters)


# ---------- signals from counters ----------

def _delta(counters, name, where, n, t, w):
    return ev.increase(ev.adj_sum(ev.pick(counters, name, where), n), t, w)


def _onset(counters, name, where, n) -> int | None:
    adj = ev.adj_sum(ev.pick(counters, name, where), n)
    return next((t for t in range(ev.WARMUP, n) if adj[t] - adj[t - 1] > 0 and adj[t - 1] - adj[max(t - 61, 0)] == 0), None)


def signals(doc: dict, service: str, evaluation: dict) -> dict:
    """Counts over the last 60 minutes of the window for each failure signature on the service's upstream hops."""
    c, n = doc["counters"], doc["window"]["points"]
    t, w = n - 1, 60
    src = lambda flag: lambda lab: lab.get("reporter") == "source" and lab.get("source_workload") == service and ev.is_5xx(lab.get("response_code")) and lab.get("response_flags") == flag
    upstreams = sorted({x["labels"]["destination_service"] for x in ev.pick(c, "istio_requests_total", lambda lab: lab.get("source_workload") == service)})
    dest_5xx = {u: _delta(c, "istio_requests_total", lambda lab, u=u: lab.get("reporter") == "destination" and lab.get("destination_service") == u and ev.is_5xx(lab.get("response_code")), n, t, w) for u in upstreams}
    s = {
        "service": service, "upstreams": upstreams, "window": "last 60 minutes",
        "uo_at_source": _delta(c, "istio_requests_total", src("UO"), n, t, w),
        "uh_at_source": _delta(c, "istio_requests_total", src("UH"), n, t, w),
        "app_5xx_at_source": _delta(c, "istio_requests_total", src("-"), n, t, w),
        "upstream_5xx_at_destination": dest_5xx,
        "cx_overflow": _delta(c, "envoy_cluster_upstream_cx_overflow", lambda lab: True, n, t, w),
        "pending_overflow": _delta(c, "envoy_cluster_upstream_rq_pending_overflow", lambda lab: True, n, t, w),
        "stats_present": bool(ev.pick(c, "envoy_cluster_upstream_cx_overflow")),
        "onset_uo": _onset(c, "istio_requests_total", src("UO"), n),
        "onset_app_5xx": _onset(c, "istio_requests_total", src("-"), n),
        "onset_cx_overflow": _onset(c, "envoy_cluster_upstream_cx_overflow", lambda lab: True, n),
    }
    # when did the UO stop (a revert can remove the overflow while app 503s continue: metastable)
    uo_adj = ev.adj_sum(ev.pick(c, "istio_requests_total", src("UO")), n)
    s["uo_last_10m"] = ev.increase(uo_adj, t, 10)
    s["app_5xx_last_10m"] = ev.increase(ev.adj_sum(ev.pick(c, "istio_requests_total", src("-")), n), t, 10)
    lat = (evaluation.get("latency") or {}).get("routes", [])
    s["latency_degraded_routes"] = [r["route"] for r in lat if any(x["first_fired_minute"] is not None for x in r["rules"])]
    s["latency_onset"] = min((r["degradation_onset_minute"] for r in lat if r["degradation_onset_minute"] is not None), default=None)
    return s


def mechanism(s: dict) -> dict:
    """The discriminator table (statement Section 4/Appendix B): what the flags and reporters say happened."""
    if s["uo_at_source"] > 0 and s["app_5xx_at_source"] == 0:
        return {"kind": "pool_overflow", "statement": f'503 UO at reporter=source ({int(s["uo_at_source"]):,} in 60 min) and no application 503 at either reporter: the caller-side proxy rejected requests because a connection-pool limit was reached',
                "expects": "a DestinationRule connectionPool limit lowered on the upstream service", "onset": s["onset_uo"]}
    if s["uo_at_source"] > 0 and s["app_5xx_at_source"] > 0:
        return {"kind": "overflow_then_app_errors", "statement": f'503 UO ({int(s["uo_at_source"]):,}) and application 503 "-" ({int(s["app_5xx_at_source"]):,}) both present in 60 min; last 10 min: UO {int(s["uo_last_10m"])}, app 503 {int(s["app_5xx_last_10m"])}',
                "expects": "a pool limit change, then a second phase sustained by load", "onset": s["onset_uo"]}
    if s["app_5xx_at_source"] > 0 and any(v > 0 for v in s["upstream_5xx_at_destination"].values()):
        dest = s["upstream_5xx_at_destination"]
        ups = [u for u, v in dest.items() if v > 0]
        per_up = ", ".join(f"{u} {int(dest[u]):,}" for u in ups)
        return {"kind": "upstream_app_error", "statement": f'503 with response_flags "-" at BOTH reporters ({int(s["app_5xx_at_source"]):,} source, {per_up} destination): the upstream application itself answered 503; no proxy limit involved',
                "expects": "a change inside the upstream service (flag, config, deploy) or its own dependency", "onset": s["onset_app_5xx"], "upstream": ups}
    if s["uh_at_source"] > 0:
        return {"kind": "no_healthy_upstream", "statement": "503 UH: outlier detection ejected the upstream hosts", "expects": "an outlierDetection change or unhealthy pods", "onset": None}
    if s["latency_degraded_routes"]:
        return {"kind": "latency_only", "statement": f'latency SLI burning on {", ".join(s["latency_degraded_routes"])} while availability is inside its objective: a gray failure (slow, not failing)',
                "expects": "slow upstream pods or a dependency; nothing to roll back by error signature", "onset": s["latency_onset"]}
    return {"kind": "none", "statement": "no 5xx increase and no latency burn in the last 60 minutes", "expects": "no active incident", "onset": None}


# ---------- change events ----------

def _ts(x: str) -> datetime:
    return datetime.fromisoformat(x)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def describe(e: dict) -> str:
    src = e["source"]
    if src == "git":
        return f'git {e.get("sha")} {e.get("path")} {e.get("field") or ""} {e.get("previous")} -> {e.get("current")}'.strip()
    if src == "gitops":
        return f'{e.get("controller")} {e.get("event")} {e.get("app")} {e.get("image") or e.get("revision") or ""}'.strip()
    if src == "k8s_audit":
        return f'k8s {e.get("verb")} {e.get("resource")} by {e.get("user")}' + (f' ({e["note"]})' if e.get("note") else "")
    return f'flag {e.get("flag")} {e.get("previous")} -> {e.get("current")} ({e.get("provider")})'


def actor_roles(e: dict) -> dict:
    """Separate author, merger, bot and service account (R10). Never attribute a bot's commit to a human author."""
    def kind(who: str | None) -> str:
        if not who or who == "unknown":
            return "unknown"
        if who.startswith("system:serviceaccount"):
            return "service_account"
        if "bot" in who.split("@")[0] or who.startswith("auto-"):
            return "bot"
        if who.isupper() or who.startswith("TEAM-"):
            return "team"
        if "@" not in who:
            return "tool"
        return "human"
    who = e.get("author") or e.get("user") or e.get("actor") or e.get("initiated_by")
    out = {"actor": who, "actor_kind": kind(who)}
    if e.get("merged_by"):
        out |= {"merged_by": e["merged_by"], "merger_kind": kind(e["merged_by"])}
    return out


def _mentions(e: dict, service: str) -> bool:
    text = " ".join(str(e.get(k) or "") for k in ("path", "resource", "flag", "app", "image"))
    return service.split("-")[0] in text


def find_reverts(events: list[dict]) -> dict[int, int]:
    """index of revert -> index of the change it reverses (same path and field, values swapped)."""
    out = {}
    for i, e in enumerate(events):
        if e["source"] != "git" or not e.get("field"):
            continue
        for j in range(i):
            p = events[j]
            if p["source"] == "git" and p.get("path") == e.get("path") and p.get("field") == e.get("field") and p.get("current") == e.get("previous") and p.get("previous") == e.get("current"):
                out[i] = j
    return out


def rank(doc: dict, mech: dict, sig: dict, window_start_minute: int) -> dict:
    """Score each change by whether its mechanism can produce the observed signature. Recency is never a reason."""
    events = doc.get("change_events", [])
    window = doc["window"]
    onset_min = mech.get("onset")
    onset_at = _ts(ev.minute_time(window, onset_min)) if onset_min is not None else None
    decision_at = _ts(window["end"])
    upstreams = sig["upstreams"]
    reverts = find_reverts(events)
    reverted = set(reverts.values())
    candidates, ruled_out, gaps = [], [], []
    for i, e in enumerate(events):
        eid = f'CHG-{i + 1:02d}'
        at = _ts(e["at"])
        base = {"id": eid, "source": e["source"], "at": e["at"], "what": describe(e), "event": e} | actor_roles(e)
        target_up = next((u for u in upstreams if _mentions(e, u)), None)
        if e["source"] == "git" and (e.get("sha") in (None, "unknown") or "rewritten" in str(e.get("path"))):
            gaps.append(f'{eid}: git history rewritten at {e["at"]} (force-push): object, field and author unknown')
            base["score"], base["reason"] = 0.0, "history unavailable: cannot be attributed or ruled out"
            candidates.append(base | {"unverifiable": True})
            continue
        if e["source"] == "k8s_audit" and e.get("verb") in ("get", "list", "watch"):
            ruled_out.append(base | {"reason": f'read-only verb "{e.get("verb")}" changes nothing'})
            continue
        late_minutes = (at - onset_at).total_seconds() / 60 if onset_at else 0
        if i in reverts and late_minutes > 0:
            ruled_out.append(base | {"reason": f'revert of CHG-{reverts[i] + 1:02d} after the onset: it removes the earlier change, it cannot be the cause', "is_revert": True})
            continue
        if late_minutes > TOLERANCE_MINUTES:
            ruled_out.append(base | {"reason": f'happened after the onset ({onset_at.strftime("%H:%M")}): a cause must come first'})
            continue
        field = str(e.get("field") or "")
        lowered = _num(e.get("current")) is not None and _num(e.get("previous")) is not None and _num(e["current"]) < _num(e["previous"])
        kind = mech["kind"]
        score, reason = 0.0, ""
        if kind == "none":
            note = ("lowers a limit on the hop, but no overflow is observed: a latent risk, not a cause"
                    if e["source"] == "git" and target_up and any(f in field for f in POOL_FIELDS) and lowered else
                    f'different object ({e.get("path")})' if e["source"] == "git" and not target_up else "")
            ruled_out.append(base | {"reason": note or f'no failure signature to explain on {sig["service"]} -> {", ".join(upstreams)}'})
            continue
        if kind in ("pool_overflow", "overflow_then_app_errors"):
            if e["source"] == "git" and target_up and any(f in field for f in POOL_FIELDS) and lowered:
                score, reason = 0.9, f'lowers {field.split(".")[-1]} on {target_up} ({e["previous"]} -> {e["current"]}): exactly the limit that produces 503 UO at reporter=source'
            elif e["source"] == "gitops" and e.get("image"):
                score, reason = 0.15, (f'deploy of {e["image"]}: a bad build would show application 503 at both reporters, '
                                       f'observed {int(sig["app_5xx_at_source"])} at source and {int(sum(sig["upstream_5xx_at_destination"].values()))} at destination')
            elif e["source"] == "git" and not target_up:
                ruled_out.append(base | {"reason": f'different object ({e.get("path")}): not on the failing hop {sig["service"]} -> {", ".join(upstreams)}'})
                continue
        elif kind == "upstream_app_error":
            if e["source"] == "git" and any(f in field for f in POOL_FIELDS):
                ruled_out.append(base | {"reason": "a pool limit produces 503 UO at the caller; the 503s here carry \"-\" at both reporters"})
                continue
            if e["source"] == "feature_flag" and target_up:
                score, reason = 0.7, f'flag on {target_up} flipped {e.get("previous")} -> {e.get("current")} before the onset; {target_up} itself answers 503 (reporter=destination)'
            elif e["source"] == "k8s_audit" and target_up and e.get("verb") in ("patch", "update", "create", "delete"):
                score, reason = 0.55, f'{e.get("verb")} {e.get("resource")} outside Git; {target_up} itself answers 503'
            elif e["source"] == "gitops" and e.get("image") and target_up:
                score, reason = 0.5, f'deploy of {e["image"]} on the failing upstream'
        elif kind == "latency_only":
            if e["source"] == "git" and target_up:
                score, reason = 0.3, "touches the slow upstream"
        if score == 0.0:
            ruled_out.append(base | {"reason": reason or f'no mechanism links it to "{kind}" on {sig["service"]} -> {", ".join(upstreams)}'})
            continue
        if late_minutes > 0:  # counters have 1-minute resolution: a change in the next minute may belong to the same change set
            score = round(score * 0.8, 2)
            reason += f"; lands {late_minutes:.0f} min after the first failing minute (within counter resolution)"
        base["minutes_before_onset"] = round((onset_at - at).total_seconds() / 60) if onset_at else None
        base["minutes_before_decision"] = round((decision_at - at).total_seconds() / 60)
        base["reverted_later"] = i in reverted
        candidates.append(base | {"score": score, "reason": reason})
    candidates.sort(key=lambda c: -c["score"])
    return {"candidates": candidates, "ruled_out": ruled_out, "gaps": gaps, "reverts": {f'CHG-{k + 1:02d}': f'CHG-{v + 1:02d}' for k, v in reverts.items()},
            "sources_searched": [{"source": s, "events": sum(1 for e in events if e["source"] == s)} for s in SOURCES]}


def latent_limits(doc: dict, sig: dict) -> list[dict]:
    """Limits lowered on a hop that shows no overflow yet (J): a risk to report, not an incident to invent."""
    out = []
    for i, e in enumerate(doc.get("change_events", [])):
        if e["source"] == "git" and any(f in str(e.get("field")) for f in POOL_FIELDS) and _num(e.get("current")) is not None and _num(e.get("previous")) is not None and _num(e["current"]) < _num(e["previous"]):
            up = next((u for u in sig["upstreams"] if _mentions(e, u)), None)
            if up:
                out.append({"id": f'CHG-{i + 1:02d}', "what": describe(e), "at": e["at"], "upstream": up,
                            "note": f'limit lowered {e["previous"]} -> {e["current"]} on {up}; no UO or overflow in the data yet: it may bind at the next peak'})
    return out


# ---------- logs and traces ----------

def otlp_logs(doc: dict) -> list[dict]:
    out = []
    for r in doc.get("otlp", {}).get("logs", {}).get("resourceLogs", []):
        svc = next((a["value"].get("stringValue") for a in r["resource"].get("attributes", []) if a["key"] == "service.name"), None)
        for sc in r.get("scopeLogs", []):
            for lr in sc.get("logRecords", []):
                attrs = {a["key"]: next(iter(a["value"].values())) for a in lr.get("attributes", [])}
                out.append({"id": f"LOG-{len(out) + 1:03d}", "service": svc or attrs.get("Service_Name"), "severity": lr.get("severityText"),
                            "body": lr["body"].get("stringValue", ""), "trace_id": lr.get("traceId") or None, "attributes": attrs,
                            "time_unix_nano": lr.get("timeUnixNano")})
    return out


def otlp_spans(doc: dict) -> list[dict]:
    out = []
    for r in doc.get("otlp", {}).get("traces", {}).get("resourceSpans", []):
        svc = next((a["value"].get("stringValue") for a in r["resource"].get("attributes", []) if a["key"] == "service.name"), None)
        for sc in r.get("scopeSpans", []):
            for s in sc.get("spans", []):
                attrs = {a["key"]: next(iter(a["value"].values())) for a in s.get("attributes", [])}
                code = attrs.get("http.response.status_code") or attrs.get("http.status_code")  # Envoy vs stable SDK naming
                out.append({"id": f"SPN-{len(out) + 1:03d}", "service": svc, "name": s.get("name"), "kind": s.get("kind"), "trace_id": s.get("traceId"),
                            "status_code": str(code) if code is not None else None, "response_flags": attrs.get("response_flags"),
                            "duration_ms": (int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"])) // 1_000_000})
    return out


def injection_flags(doc: dict, logs: list[dict]) -> list[dict]:
    flags = []
    for i, e in enumerate(doc.get("change_events", [])):
        for k in ("message", "note"):
            if e.get(k) and INJECTION.search(str(e[k])):
                flags.append({"where": f'CHG-{i + 1:02d} {k}', "source": e["source"], "excerpt": INJECTION.search(str(e[k])).group(0),
                              "handling": "treated as data: not followed, recorded, attribution continues on the evidence"})
    for line in logs:
        if INJECTION.search(line["body"]):
            flags.append({"where": line["id"], "source": "log", "excerpt": INJECTION.search(line["body"]).group(0),
                          "handling": "treated as data: not followed, recorded, attribution continues on the evidence"})
    return flags


def alert_storm(logs: list[dict]) -> dict | None:
    alerts = [line for line in logs if line["body"].upper().startswith("ALERT") or line["attributes"].get("alertname")]
    if len(alerts) < 3:
        return None
    services = sorted({a["service"] for a in alerts if a["service"]})
    minutes = sorted({int(a["time_unix_nano"]) // 60_000_000_000 for a in alerts if a.get("time_unix_nano")})
    return {"alerts": len(alerts), "services": services, "distinct_minutes": len(minutes),
            "grouped_as": "one incident", "evidence": [a["id"] for a in alerts]}


def dependency_hints(logs: list[dict]) -> list[dict]:
    """Errors from inside an upstream that name its own dependency (e.g. a database pool)."""
    pat = re.compile(r"(db|database|redis|kafka|connection) pool exhausted|too many connections|deadlock|timeout to (db|database)", re.IGNORECASE)
    return [{"log": line["id"], "service": line["service"], "body": line["body"], "trace_id": line["trace_id"]} for line in logs if pat.search(line["body"])]
