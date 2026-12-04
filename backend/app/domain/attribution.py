"""R2/R10: attribute a failure to a control-plane object, field and change event by mechanism, with evidence,
ruled-out alternatives and stated gaps; or decline. "Attributed" is decided here in code, never by a model."""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

from app.domain.classify import mode_of, normalise_service, signals

# Which failure mode a dominant flag stands for, and which metric names prove it.
MODE_METRICS = {
    "UO": ["upstream_rq_pending_overflow", "upstream_cx_overflow", "circuit_breakers", "upstream_rq_active_overflow"],
    "UH": ["outlier_detection_ejections_active", "replicas_ready", "up"],
    "RL": ["local_rate_limited", "local_rate_limit_enforced"],
    "URX": ["upstream_rq_retry", "upstream_rq_total", "retry_limit_exceeded"],
    "UC": ["pod_status_ready", "restarts_total", "replicas_ready", "spec_replicas"],
    "canary": ["rollout_canary_weight_percent", "rollout"],
}


def parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _metric_evidence(metrics: list[dict], key: str, flag: str | None = None) -> list[dict]:
    names = MODE_METRICS.get(key, [])
    out = []
    for m in metrics:
        labels = m.get("labels", {})
        hit = any(n in m["name"] for n in names)
        if key == "canary":
            hit = hit or labels.get("rollout") == "canary"
        if key == "RL":
            hit = hit or labels.get("status") == "429"
        if flag and labels.get("response_flags") == flag:
            hit = True
        if hit:
            out.append({"id": m["id"], "kind": "metric_series", "name": m["name"], "labels": labels, "value": m["value"]})
    return out


def _dominant(sigs: list[dict]) -> str | None:
    """The failure mode most signals agree on. Canary subset and crash-looping pods are checked first because
    they confine the failure to a subset whatever flag the proxy reported."""
    if any(s.get("subset") == "canary" for s in sigs):
        return "canary"
    if any(s.get("pod") for s in sigs) and any(s.get("flag") == "UC" for s in sigs):
        return "UC"
    flags = Counter(s["flag"] for s in sigs if s.get("flag") and s["flag"] != "-")
    if flags:
        return flags.most_common(1)[0][0]
    if sigs:
        return "-"
    return None


def principal_type(name: str, non_human_patterns: list[str]) -> str:
    if not name:
        return "unknown"
    return "non_human" if any(re.search(p, name) for p in non_human_patterns) else "human"


def _group_by_commit(revs: list[dict]) -> list[dict]:
    """One change event can change several fields (erratum 3): group revisions by commit."""
    commits: dict[str, dict] = {}
    for r in revs:
        c = commits.setdefault(r["commit_sha"], {
            "commit_sha": r["commit_sha"], "author": r.get("author"), "committed_at": r.get("committed_at"),
            "merged_at": r.get("merged_at"), "synced_at": r.get("synced_at"), "message": r.get("message"),
            "is_emergency": r.get("is_emergency", False), "repository": r.get("repository"), "path": r.get("path"),
            "object": f'{r["object_kind"]}/{r["object_name"]}', "fields": [], "revision_ids": [],
        })
        c["fields"].append({"field": r["field"], "previous_value": r["previous_value"], "current_value": r["current_value"]})
        c["revision_ids"].append(r["id"])
    return sorted(commits.values(), key=lambda c: c["committed_at"] or "")


def _candidates(mode: str, upstream: str | None, revisions: list[dict], decision_time: datetime | None) -> tuple[list[dict], list[dict]]:
    """Revisions whose mechanism could produce this failure mode, and the ones ruled out with the reason."""
    picked, ruled_out = [], []
    for r in revisions:
        when = parse_time(r.get("committed_at"))
        if decision_time and when and when > decision_time:
            continue
        obj = normalise_service(r["object_name"])
        prev, cur = _num(r["previous_value"]), _num(r["current_value"])
        lowered = prev is not None and cur is not None and cur < prev
        reason = None
        if mode in ("UO", "UH"):
            if r["object_kind"] != "DestinationRule" or obj != upstream:
                reason = f'{r["object_kind"]}/{r["object_name"]} does not configure the {upstream} upstream pool'
            elif "connectionPool" not in r["field"]:
                reason = f'{r["field"]} is not a connection-pool limit'
            elif not lowered and mode == "UO":
                reason = f'{r["commit_sha"]} raised {r["field"].split(".")[-1]} {r["previous_value"]} -> {r["current_value"]}; a higher limit cannot cause overflow'
        elif mode == "canary":
            if "canary" not in r["object_name"] and "canary" not in r["field"]:
                reason = "does not touch the canary subset"
        elif mode == "RL":
            if r["object_kind"] != "EnvoyFilter" or not lowered:
                reason = "is not a lowered rate limit"
        elif mode == "URX":
            if "retries" not in r["field"]:
                reason = "is not a retry policy"
        else:
            reason = f"no mechanism links a configuration change to failure mode {mode}"
        if reason:
            ruled_out.append({"revision_id": r["id"], "commit_sha": r["commit_sha"], "reason": reason})
        else:
            picked.append(r)
    return picked, ruled_out


def attribute(bundle: dict, safety_cfg: dict) -> dict:
    """Run the deterministic attribution. Returns a finding (tagged union by `kind`), its evidence, ruled-out
    alternatives, gaps, the sources searched and `status` attributed | correlated | declined."""
    sigs = signals(bundle)
    metrics = bundle.get("metric_series", [])
    revisions = bundle.get("config_revisions", [])
    context = bundle.get("context", {})
    decision_time = parse_time(context.get("decision_time") or bundle.get("window", {}).get("end"))
    mode = _dominant(sigs)
    upstreams = Counter(s["upstream"] for s in sigs if s.get("upstream"))
    upstream = upstreams.most_common(1)[0][0] if upstreams else None
    mode_info = mode_of(mode if mode not in ("canary", None) else "-")

    sources = [
        {"source": "git (" + (", ".join(sorted({r["repository"] for r in revisions if r.get("repository")})) or "no repository named") + ")",
         "searched": True, "records": len(revisions)},
        {"source": "gitops sync history", "searched": True, "records": sum(1 for r in revisions if r.get("synced_at"))},
        {"source": "kubernetes audit log", "searched": False, "records": 0, "note": "not present in the Part I fixtures"},
        {"source": "feature flags", "searched": False, "records": 0, "note": "not present in the Part I fixtures"},
    ]
    result = {
        "failure_mode": mode, "mode_info": mode_info, "upstream": upstream, "signals": sigs,
        "sources_searched": sources, "ruled_out": [], "gaps": [], "evidence": [], "finding": None, "status": "declined", "notes": [],
    }
    if mode is None:
        result["gaps"].append("no failing span or warn/error log line in the window")
        result["finding"] = {"kind": "declined", "reason": "no failure signal to attribute"}
        return result

    span_ev = [s for s in sigs if s["kind"] == "trace_span"]
    log_ev = [s for s in sigs if s["kind"] == "log_line"]
    metric_ev = _metric_evidence(metrics, mode, None if mode in ("canary",) else mode)
    notes = []
    if not metric_ev:
        # Erratum 8: Istio trims Envoy cluster stats, so the distinguishing counter may be absent. Fall back to the
        # edge error counter as the metric evidence and say that the distinguishing metric is unavailable.
        metric_ev = [{"id": m["id"], "kind": "metric_series", "name": m["name"], "labels": m.get("labels", {}), "value": m["value"]}
                     for m in metrics if m["name"] == "http_requests_errors_total" and m.get("labels", {}).get("source") == "gateway-edge"][:1]
        notes.append(f"distinguishing counter for {mode} is not exported in this telemetry; the edge error counter is the metric evidence")
    result["notes"] = notes
    result["evidence"] = (
        [{"id": m["id"], "kind": "metric_series", "detail": f'{m["name"]} {m["labels"]} = {m["value"]}'} for m in metric_ev]
        + [{"id": s["evidence_id"], "kind": "log_line", "detail": f'{s.get("message")} (flag {s.get("flag")} from {s.get("flag_from")})'} for s in log_ev]
        + [{"id": s["evidence_id"], "kind": "trace_span", "detail": f'{s["service"]} {s["reporter"]} span, status {s.get("status")}, flag {s.get("flag") or "none"}'} for s in span_ev]
    )

    # Ruled-out alternatives that hold for every mode.
    ready = [m for m in metrics if m["name"] == "kube_deployment_status_replicas_ready" and m["labels"].get("deployment") == upstream]
    if ready and ready[0]["value"] > 0 and mode not in ("UH",):
        result["ruled_out"].append({"alternative": f"{upstream} pod failure", "reason": f'{ready[0]["value"]:g} replicas Ready ({ready[0]["id"]})'})
    if mode in ("UO", "RL", "URX", "UH") and not any(s.get("flag") == "UT" or s.get("status") == 504 for s in sigs):
        result["ruled_out"].append({"alternative": "deadline exceeded (UT, 504)", "reason": "no 504 or UT flag in any span or log line"})
    if mode == "UO":
        callers = {s["service"] for s in span_ev if s["reporter"] == "source"}
        for caller in callers:
            result["ruled_out"].append({"alternative": f"{caller} is broken", "reason": f"the 503s carry flag UO at reporter=source: {caller}'s own sidecar refused the call; {caller} is the victim"})
        result["ruled_out"].append({"alternative": f"{upstream} is down", "reason": "UO means the caller's pool limit was reached; an upstream that is down shows UH (no healthy upstream) instead"})

    if mode == "canary":
        stable_t = [m for m in metrics if m["name"] == "http_requests_total" and m["labels"].get("rollout") == "stable"]
        stable_e = [m for m in metrics if m["name"] == "http_requests_errors_total" and m["labels"].get("rollout") == "stable"]
        if stable_t and stable_e and stable_t[0]["value"]:
            r = stable_e[0]["value"] / stable_t[0]["value"]
            result["ruled_out"].append({"alternative": f"{upstream} as a whole is failing", "reason": f'stable subset {stable_e[0]["value"]:g} / {stable_t[0]["value"]:g} = {r:.2%} ({stable_e[0]["id"]}, {stable_t[0]["id"]}); only the canary subset fails'})
    if mode == "UC":
        pods = sorted({s["pod"] for s in sigs if s.get("pod")})
        result["finding"] = {"kind": "workload_health", "pod": pods[0] if pods else None, "pods": pods,
                             "service": next((s["service"] for s in sigs if s.get("pod")), None),
                             "statement": f"one replica is failing ({', '.join(pods)}); the service is not the cause"}
        result["status"] = "correlated"
        result["gaps"].append("no configuration change explains the crash; a human must read the pod's logs")
        return result

    if mode == "UH" and any(m["name"].endswith("replicas_ready") and m["value"] == 0 for m in metrics):
        result["finding"] = {"kind": "upstream_down", "service": upstream,
                             "statement": f"{upstream} has no ready replicas and every host is ejected (UH)"}

    picked, ruled = _candidates(mode, upstream, revisions, decision_time)
    result["ruled_out"] += [{"alternative": f'change {x["commit_sha"]} ({x["revision_id"]})', "reason": x["reason"]} for x in ruled]
    commits = _group_by_commit(picked)
    if not commits:
        if mode in ("-",):
            result["finding"] = {"kind": "upstream_dependency", "service": upstream,
                                 "statement": f"{upstream} returns genuine errors; mesh configuration is exonerated"}
        result["finding"] = result["finding"] or {"kind": "declined", "reason": f"no configuration change has a mechanism for {mode_info['mode']}"}
        result["status"] = "correlated" if result["finding"]["kind"] != "declined" else "declined"
        result["gaps"].append("no change event introduces the failure; review requested")
        return result

    change = commits[-1]
    for older in commits[:-1]:
        result["ruled_out"].append({"alternative": f'change {older["commit_sha"]}', "reason": f'older change on the same mechanism; {change["commit_sha"]} is the latest that matches it'})
    if mode == "URX":
        kind = "amplifier"
    elif mode == "canary":
        kind = "routing_subset"
    else:
        kind = "config_change"
    result["finding"] = {
        "kind": kind, "object": change["object"], "fields": change["fields"], "change_event": change["commit_sha"],
        "revision_ids": change["revision_ids"], "author": change["author"], "committed_at": change["committed_at"],
        "merged_at": change["merged_at"], "synced_at": change["synced_at"], "message": change["message"],
        "is_emergency": change["is_emergency"], "repository": change["repository"], "path": change["path"],
        "author_type": principal_type(change["author"], safety_cfg["non_human_patterns"]),
    }
    if kind == "amplifier":
        result["finding"]["statement"] = f"{upstream} returns genuine 503s; the retry policy in {change['commit_sha']} multiplies the attempts"
    if mode == "UH":
        bad_prior = [f for f in change["fields"] if _num(f["previous_value"]) == 0]
        result["finding"]["prior_value_invalid"] = bool(bad_prior)
    if context.get("remediation_attempt"):
        ra = context["remediation_attempt"]
        result["finding"]["prior_remediation"] = ra
        result["finding"]["statement"] = (f'a remediation already ran: {ra.get("action")} on {ra.get("target")} at {ra.get("at")} applied value '
                                          f'{ra.get("applied_value")}; the upstream is now down (UH). The previous revision is also broken.')

    kinds = {e["kind"] for e in result["evidence"]}
    missing = [k for k in ("metric_series", "log_line", "trace_span") if k not in kinds]
    if missing:
        result["gaps"].append("missing evidence kinds: " + ", ".join(missing))
    if not result["ruled_out"]:
        result["gaps"].append("no alternative was ruled out")
    if kind == "amplifier":
        result["gaps"].append("the retry policy amplifies the failure but does not introduce it")
    result["status"] = "attributed" if not result["gaps"] else "correlated"
    return result
