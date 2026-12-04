"""Read model for the live observability dashboard (statement 14B): per-service indicator, platform health and the
three alerts. Everything is computed on read from stored incidents and events with the current configuration."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache

from app import config as config_mod
from app.adapters import fixtures, selfmetrics, store
from app.application import advanced
from app.domain import slo



def build(instance: str) -> dict:
    cfg = config_mod.effective()
    incidents = store.list_incidents()  # newest first
    detected = {e["entity_id"]: e["ts"] for e in store.events_of(("incident_detected",))}
    # The per-service rows need request rows, which only Part I windows have; Part II incidents still feed alert 1.
    latest = next((i for i in incidents if not advanced.is_advanced(i)), None)
    reading = latest["reading"] if latest else cfg["reading"]["default"]
    return {
        "generated_at": store.now_utc(),
        "window": _window(latest, detected) if latest else None,
        "slo": {"objective": cfg["slo"]["objective"], "window_days": cfg["slo"]["window_days"], "measured_at": cfg["slo"]["measured_at"],
                "prior_period": cfg["reading"][reading]["prior_period"] if latest else None},
        "services": _services(latest, cfg),
        "platform": _platform(incidents, instance, cfg),
        "alerts": _alerts(incidents, detected, cfg),
    }


def _window(inc: dict, detected: dict) -> dict:
    w = inc["bundle"]["window"]
    return {"incident_id": inc["id"], "scenario": inc["scenario"], "title": inc.get("title"), "reading": inc["reading"],
            "status": inc["status"], "start": w["start"], "end": w["end"], "observed_minutes": inc["observed_minutes"],
            "detected_at": detected.get(inc["id"])}


@lru_cache(maxsize=4)
def _catalogue(fixture_dir: str) -> tuple[dict, ...]:
    """The service catalogue from the fixtures, used only before any scenario has run."""
    return tuple(fixtures.catalogue(fixture_dir)["services"])


def _ladder(groups: list[dict], inc: dict, cfg: dict) -> tuple[dict, dict]:
    if advanced.is_advanced(inc):
        obs = advanced.observe(inc, cfg)
        return obs["indicator"], obs["ladder"]
    ind = slo.indicator(groups, config_mod.exclusions(cfg))
    prior = cfg["reading"][inc["reading"]]["prior_period"]
    lad = slo.ladder(ind["errors"], ind["total"], inc["observed_minutes"], cfg["slo"]["objective"], config_mod.tiers(cfg, inc["reading"]), prior)
    return ind, lad


def _services(inc: dict | None, cfg: dict) -> list[dict]:
    excl = cfg["exclusions"]
    empty_excl = [{"id": e["id"], "description": e["description"], "enabled": e["enabled"], "removed": None} for e in excl]
    blank = {"request_rate_rps": None, "requests": None, "user_visible_errors": None, "user_visible_total": None, "user_visible_error_rate": None,
             "page_tier": None, "tiers": [], "highest_tier_firing": None, "budget_remaining": None, "budget_consumed": None, "exclusions": empty_excl}
    if inc is None:
        catalogue = _catalogue(cfg["reading"]["corrected"]["fixtures"])
        return [{"id": s["id"], "owner": s["owner"], "edge_path": s["edge_path"],
                 "state": "no_window" if s["edge_path"] else "internal_only",
                 "note": "Replay a scenario to fill this row." if s["edge_path"] else "Off the edge path, so it has no user-visible indicator.",
                 **blank} for s in catalogue]
    groups = inc["groups"]
    measured = sorted({g["service"] for g in groups})
    rows = []
    for s in inc["bundle"]["context"].get("services", []):
        base = {"id": s["id"], "owner": s["owner"], "edge_path": s["edge_path"]}
        if s["id"] in measured:
            own = [g for g in groups if g["service"] == s["id"]]
            ind, lad = _ladder(own, inc, cfg)
            bud = slo.budget(ind["errors"], ind["total"], inc["observed_minutes"], cfg["slo"]["objective"], cfg["slo"]["window_days"])
            requests = sum(g["count"] for g in own if not g["retried"])
            tiers = [{k: t[k] for k in ("tier", "long_window", "short_window", "long_burn", "short_burn", "factor", "action", "fires")} for t in lad["tiers"]]
            rows.append(base | {
                "state": "measured", "note": None,
                "request_rate_rps": round(requests / (inc["observed_minutes"] * 60), 2), "requests": requests,
                "user_visible_errors": ind["errors"], "user_visible_total": ind["total"], "user_visible_error_rate": ind["error_ratio"],
                "page_tier": tiers[0], "tiers": tiers, "highest_tier_firing": lad["highest_tier_firing"],
                "budget_remaining": bud["remaining_fraction"], "budget_consumed": bud["consumed_fraction"],
                "exclusions": [{"id": r["id"], "description": next(e["description"] for e in excl if e["id"] == r["id"]), "enabled": r["enabled"], "removed": r["removed"]} for r in ind["rules"]],
            })
        elif s["id"] == cfg["slo"]["measured_at"]:
            rows.append(base | blank | {"state": "measurement_point", "note": f"The user-visible indicator of {', '.join(measured)} is counted here."})
        elif s["edge_path"]:
            rows.append(base | blank | {"state": "downstream", "note": f"No edge requests of its own: its failures reach users through {', '.join(measured)} and are counted there."})
        else:
            rows.append(base | blank | {"state": "internal_only", "note": "Off the edge path, so it has no user-visible indicator."})
    return rows


def _age_seconds(ts: str | None) -> int | None:
    if not ts:
        return None
    return max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(ts)).total_seconds()))


def _worker_health(cfg: dict) -> dict:
    """Worker heartbeats (14A/R17). In inline mode each API request runs its own jobs, so no heartbeat is expected."""
    mode = config_mod.processing_mode()
    beats = [{"name": w["name"], "heartbeat_age_seconds": _age_seconds(w["heartbeat_at"]), "jobs_done": w["jobs_done"]}
             for w in store.workers()]
    limit = cfg["observability"]["worker_stall_seconds"]
    alive = [b for b in beats if b["heartbeat_age_seconds"] <= limit]
    stalled = mode == "worker" and not alive
    note = ("inline mode: each API request runs the jobs it created" if mode == "inline"
            else f"{len(alive)} worker(s) with a heartbeat in the last {limit} s")
    return {"mode": mode, "workers": beats, "stalled": stalled, "note": note}


def _queue_health() -> dict:
    q = store.queue_state()
    return {"depth": q["depth"], "oldest_age_seconds": _age_seconds(q["oldest_due_at"]), "done": q["done"]}


def _platform(incidents: list[dict], instance: str, cfg: dict) -> dict:
    counts: dict[str, int] = {}
    for e in store.events_of(("action_executed", "recovery_verified", "action_refused", "verification_failed", "action_replayed")):
        counts[e["event_type"]] = counts.get(e["event_type"], 0) + 1
    return {
        "state_store": store.reachable(),
        "worker": _worker_health(cfg),
        "queue": _queue_health(),
        "actions": {"executed": counts.get("action_executed", 0), "verified": counts.get("recovery_verified", 0),
                    "refused": counts.get("action_refused", 0), "verification_failed": counts.get("verification_failed", 0),
                    "duplicates_suppressed": counts.get("action_replayed", 0)},
        "traffic": {"instance": instance} | selfmetrics.summary(),
        "incidents_open": sum(1 for i in incidents if i["status"] != "RESOLVED"),
        "incidents_total": len(incidents),
    }


def _worker_alert(cfg: dict) -> dict:
    """Alert 2, from the live heartbeat rows and the outbox. Its fire and clear times are the alert's own events."""
    worker, queue = _worker_health(cfg), _queue_health()
    too_old = (queue["oldest_age_seconds"] or 0) > cfg["observability"]["queue_age_threshold_seconds"]
    firing = worker["stalled"] or too_old
    evidence = [f'{w["name"]}: last heartbeat {w["heartbeat_age_seconds"]} s ago, {w["jobs_done"]} jobs done' for w in worker["workers"]]
    evidence.append(f'queue: {queue["depth"]} due job(s), oldest {queue["oldest_age_seconds"] or 0} s, {queue["done"]} done')
    _record_alert_change("worker-stall", firing)
    fired = store.events_of(("alert_fired",))
    cleared = store.events_of(("alert_cleared",))
    last = lambda rows: next((e["ts"] for e in reversed(rows) if e["entity_id"] == "alert:worker-stall"), None)  # noqa: E731
    return {"state": "firing" if firing else "clear", "reason": worker["note"],
            "last_fired_at": last(fired), "last_cleared_at": last(cleared), "evidence": evidence}


def _record_alert_change(alert_id: str, firing: bool) -> None:
    """Write alert_fired / alert_cleared only when the state flips, so the history shows each transition once."""
    rows = [e for e in store.events_of(("alert_fired", "alert_cleared")) if e["entity_id"] == f"alert:{alert_id}"]
    was_firing = bool(rows) and rows[-1]["event_type"] == "alert_fired"
    if firing == was_firing:
        return
    with store.transaction() as conn:
        store.add_event(conn, f"alert:{alert_id}", "alert_fired" if firing else "alert_cleared", "observability", None,
                        f"{alert_id} {'fired' if firing else 'cleared'}", {})


def _walk(points: list[tuple[str, bool]]) -> tuple[bool, str | None, str | None]:
    """Replay (timestamp, condition) points in time order; return the current state and the last fire and clear times."""
    state, fired, cleared = False, None, None
    for ts, on in sorted(points, key=lambda p: p[0]):
        if on and not state:
            fired = ts
        if state and not on:
            cleared = ts
        state = on
    return state, fired, cleared


def _revert_evidence(bundle: dict, platform_service: str) -> list[str]:
    """Telemetry ids showing a self-healing controller reverting a change the platform itself applied to the same resource."""
    def body(line: dict) -> dict:
        msg = line.get("message", "")
        try:
            return json.loads(msg) if msg.startswith("{") else {}
        except json.JSONDecodeError:
            return {}
    logs = bundle.get("log_lines", []) or []
    applied = {body(line).get("resource"): line["id"] for line in logs if line.get("service") == platform_service and body(line).get("resource")}
    reverts = [line for line in logs if "self-heal" in line.get("message", "") and body(line).get("resource") in applied]
    if not reverts:
        return []
    ids = [applied[body(r)["resource"]] for r in reverts] + [r["id"] for r in reverts]
    ids += [m["id"] for m in bundle.get("metric_series", []) if m["name"].endswith("_sync_total") and m["labels"].get("initiated_by") == "self-heal" and m["value"] > 0]
    return list(dict.fromkeys(ids))


def _alerts(incidents: list[dict], detected: dict, cfg: dict) -> list[dict]:
    oldest_first = list(reversed(incidents))
    obs_cfg = cfg["observability"]
    # Alert 1: the latest observation window decides; a verified recovery of that window clears it.
    page_points, page_now = [], None
    recovered = {e["entity_id"]: e["ts"] for e in store.events_of(("recovery_verified",))}
    starts = [detected.get(i["id"]) for i in oldest_first]
    for n, inc in enumerate(oldest_first):
        ts = detected.get(inc["id"])
        if not ts:
            continue
        _, lad = _ladder(inc["groups"], inc, cfg)
        page_points.append((ts, lad["page"]))
        rec = recovered.get(inc["id"])
        later = [s for s in starts[n + 1:] if s]
        if rec and (not later or rec < min(later)):
            page_points.append((rec, False))
        page_now = (inc, lad)
    state1, fired1, cleared1 = _walk(page_points)
    evidence1 = []
    if page_now:
        inc, lad = page_now
        for t in lad["tiers"]:
            if t["action"] == "page":
                evidence1.append(f'{inc["id"]} tier {t["tier"]}: {t["long_window"]} {t["long_burn"]}x, {t["short_window"]} {t["short_burn"]}x vs {t["factor"]}x'
                                 + (" (fires)" if t["fires"] else ""))
        if inc["id"] in recovered:
            evidence1.append(f'{inc["id"]} recovery verified at {recovered[inc["id"]]}')
    page_tiers = [t for t in config_mod.tiers(cfg, incidents[0]["reading"] if incidents else None) if t.action == "page"]
    tier_text = "; ".join(f"tier {t.tier}: at least {t.factor}x over {slo._fmt_minutes(t.long_minutes)} and {slo._fmt_minutes(t.short_minutes)}" for t in page_tiers)
    windows = ", ".join(f"{slo._fmt_minutes(t.long_minutes)} / {slo._fmt_minutes(t.short_minutes)}" for t in page_tiers)

    # Alert 3: telemetry of each observation window, latest window decides.
    revert_points, evidence3 = [], []
    for inc in oldest_first:
        ts = detected.get(inc["id"])
        if not ts:
            continue
        ev = _revert_evidence(inc["bundle"], obs_cfg["platform_service"])
        revert_points.append((ts, bool(ev)))
        evidence3 = [f'{inc["id"]}: ' + ", ".join(ev)] if ev else [f'{inc["id"]}: no self-heal revert of a platform change in this window']
    state3, fired3, cleared3 = _walk(revert_points)

    return [
        {"id": "page-burn", "name": "Indicator crosses the page burn threshold",
         "condition": f"Any paging tier burns at or above its factor on both its windows ({tier_text}), at objective {cfg['slo']['objective'] * 100:g}%.",
         "window": f"{windows}, evaluated on the latest observation window",
         "recovery": "Every paging tier below its factor on at least one window: a newer observation window under the threshold, or a verified recovery.",
         "state": "firing" if state1 else "clear", "reason": None if incidents else "No observation window yet: run a scenario.",
         "last_fired_at": fired1, "last_cleared_at": cleared1, "evidence": evidence1},
        {"id": "worker-stall", "name": "Worker stalls or action queue age exceeds the threshold",
         "condition": f"No worker heartbeat for {obs_cfg['worker_stall_seconds']} s, or the oldest queued action is older than {obs_cfg['queue_age_threshold_seconds']} s.",
         "window": f"Rolling {obs_cfg['worker_stall_seconds']} s",
         "recovery": f"A heartbeat within {obs_cfg['worker_stall_seconds']} s and the oldest queued action younger than {obs_cfg['queue_age_threshold_seconds']} s.",
         **_worker_alert(cfg)},
        {"id": "self-heal-revert", "name": "A self-healing controller reverts a platform action",
         "condition": f"A controller self-heal sync on a resource that {obs_cfg['platform_service']} changed out of band (both log lines name the same resource).",
         "window": "One observation window (the replayed 5 minutes)",
         "recovery": "A newer observation window with no self-heal revert of a platform change.",
         "state": "firing" if state3 else "clear", "reason": None if incidents else "No observation window yet: run a scenario.",
         "last_fired_at": fired3, "last_cleared_at": cleared3, "evidence": evidence3},
    ]

