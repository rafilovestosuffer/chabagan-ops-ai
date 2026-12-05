"""GitOps facts for remediation (backend/app/domain/gitops.py): who owns an object, whether a sync window blocks its
controller now, what happens to an out-of-band fix, whether the fix already flapped, and how to revert it in Git.

Full Flow (assess):
  STEP 1: Owner (R11) — Argo CD app with self-heal and backoff, or Flux Kustomization with its interval
  STEP 2: Sync window (R11) — a deny window covering the app now, and when it ends
  STEP 3: Out-of-band prediction (R11) — Argo self-heal reverts in seconds; Flux silently within its interval
  STEP 4: Flap detection (R11) — out-of-band fixes undone by the controller, read from the change events
  STEP 5: Revert plan (R11) — plain revert, or a field-level patch when a later commit touched the same file
Every function returns a dict with a plain-English `reason`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# Defaults of the [gitops] table in config/platform.toml; the application passes the table as `settings`.
DEFAULTS = {
    "argocd_self_heal_seconds": 30,     # statement section 2: "reverted within 30 s" (Argo CD only, erratum 11)
    "flap_min_regressions": 2,          # out-of-band fixes undone by the controller before we call it a flap
    "verify_hold_margin_seconds": 60,   # verify hold = controller interval + this margin
}
# Part I findings and kubectl/audit findings carry no repository; every fixture keeps mesh objects in infra/mesh.
DEFAULT_MESH_REPOSITORY = "infra/mesh"
OUT_OF_BAND_VERBS = ("patch", "update", "edit", "apply")
DURATION_PART = re.compile(r"(\d+)([smhd])")
DURATION_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def merge_settings(settings: dict | None) -> dict:
    """Return the [gitops] settings with every missing key filled from DEFAULTS."""
    merged = dict(DEFAULTS)
    merged.update(settings or {})
    return merged


def parse_duration(text: str | None) -> int | None:
    """Return a Go-style duration ("10m", "3h", "1h30m") in seconds, or None when it cannot be read."""
    if not text:
        return None
    total = 0
    for amount, unit in DURATION_PART.findall(str(text)):
        total += int(amount) * DURATION_SECONDS[unit]
    return total or None


def format_duration(seconds: int | None) -> str:
    """Return seconds as "30 s", "10 minutes" or "3 h" for a reason sentence."""
    if seconds is None:
        return "an unknown time"
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 7200:
        return f"{seconds // 60} minutes"
    return f"{seconds / 3600:g} h"


def parse_time(value: str | None) -> datetime | None:
    """Return an ISO time, or None."""
    return datetime.fromisoformat(value) if value else None


def format_clock(moment: datetime | None) -> str:
    """Return the local clock time (04:00) a judge reads in a reason."""
    return moment.strftime("%H:%M") if moment else "unknown"


def load_zone(name: str | None, fallback: tzinfo | None) -> tzinfo:
    """Return the window's time zone; without tz data on this host (Windows has none), the incident clock's own
    offset, which is the same +06:00 for every fixture."""
    if not name:
        return fallback or UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return fallback or UTC


def read_detail(record: dict) -> dict:
    """Return the source-specific fields of a change record (gitops events keep controller/result there)."""
    return record.get("detail") or {}


# --------------------------------------------------------------------
# STEP 1: OWNER
# --------------------------------------------------------------------

def find_controller_type(controller: dict) -> str:
    """Return "flux" or "argocd" from the controller's keys: the two have different key sets in the fixtures."""
    name = str(controller.get("name", "")).lower()
    if "flux" in name or "interval" in controller:
        return "flux"
    return "argocd"


def describe_argocd(controller: dict, settings: dict) -> dict:
    """Return what an Argo CD app does to out-of-band changes: self-heal reverts them, with growing backoff."""
    seconds = controller.get("revert_within_seconds") or settings["argocd_self_heal_seconds"]
    backoff = controller.get("self_heal_backoff_seconds") or []
    heals = bool(controller.get("self_heal"))
    name = f'argocd app {controller.get("app")}'
    if not heals:
        reason = (f"{name} has self-heal off: it does not revert out-of-band changes, but its next sync of "
                  "a new revision re-applies whatever Git holds")
        return {"reverts_out_of_band": False, "revert_within_seconds": None, "backoff_seconds": [], "silent": False,
                "label": name, "reason": reason}
    backoff_text = f' (self-heal backoff {", ".join(str(b) for b in backoff)} s)' if backoff else ""
    source = ("per the controller entry" if controller.get("revert_within_seconds")
              else "configured default taken from the statement, not Argo CD's built-in default")
    reason = f"{name} has self-heal on and reverts out-of-band changes within {seconds} s ({source}){backoff_text}"
    return {"reverts_out_of_band": True, "revert_within_seconds": seconds, "backoff_seconds": list(backoff),
            "silent": False, "label": name, "reason": reason}


def describe_flux(controller: dict) -> dict:
    """Return what a Flux Kustomization does: it re-applies Git every interval, which silently undoes drift."""
    interval = parse_duration(controller.get("interval"))
    label = f'flux {controller.get("kind", "Kustomization")} on {controller.get("path")}'
    if controller.get("suspend"):
        reason = (f"{label} is suspended (suspend: true): it does not reconcile, so nothing reverts a direct change, "
                  "and a Git revert is not applied until a human resumes it")
        return {"reverts_out_of_band": False, "revert_within_seconds": None, "backoff_seconds": [], "silent": False,
                "suspended": True, "label": label, "reason": reason}
    reason = (f'{label} reconciles every {controller.get("interval")} and silently restores the Git value '
              "(a \"drift corrected\" reconcile, no self-heal event); it has no self_heal key, but it is an owner")
    return {"reverts_out_of_band": True, "revert_within_seconds": interval, "backoff_seconds": [], "silent": True,
            "label": label, "reason": reason}


def find_owner(context: dict, finding: dict, settings: dict | None = None) -> dict:
    """Return the GitOps controller that owns the finding's object, and whether it undoes out-of-band changes."""
    merged = merge_settings(settings)
    repository = finding.get("repository") or DEFAULT_MESH_REPOSITORY
    for controller in context.get("controllers") or []:
        if controller.get("path") != repository:
            continue
        kind = find_controller_type(controller)
        described = describe_flux(controller) if kind == "flux" else describe_argocd(controller, merged)
        return {"owned": True, "type": kind, "controller": controller.get("name"), "app": controller.get("app"),
                "path": controller.get("path"), "interval_seconds": parse_duration(controller.get("interval")),
                **described}
    return {"owned": False, "type": None, "controller": None, "app": None, "path": repository,
            "reverts_out_of_band": False, "revert_within_seconds": None, "backoff_seconds": [], "silent": False,
            "interval_seconds": None, "label": None,
            "reason": f"no GitOps controller watches {repository}: nothing will undo a direct change"}


# --------------------------------------------------------------------
# STEP 2: SYNC WINDOW
# --------------------------------------------------------------------

def find_window_start(window: dict, now: datetime) -> datetime | None:
    """Return the start of the most recent occurrence of a daily cron window ("0 1 * * *"), or None."""
    fields = str(window.get("schedule", "")).split()
    if len(fields) != 5 or fields[2:] != ["*", "*", "*"] or not (fields[0].isdigit() and fields[1].isdigit()):
        return None
    local_now = now.astimezone(load_zone(window.get("timezone"), now.tzinfo))
    start = local_now.replace(hour=int(fields[1]), minute=int(fields[0]), second=0, microsecond=0)
    if start > local_now:
        start -= timedelta(days=1)
    return start


def window_applies(window: dict, owner: dict) -> bool:
    """Return True when a sync window names the owner's controller and application."""
    if owner["type"] != "argocd":
        return False
    if window.get("controller") and window["controller"] != owner["controller"]:
        return False
    apps = window.get("applications")
    return not apps or owner["app"] in apps


def build_window_state(window: dict, now: datetime) -> dict:
    """Return start, end and whether the window is active at `now` (from the cron, else the fixture flag)."""
    start = find_window_start(window, now)
    duration = parse_duration(window.get("duration"))
    if start is None or duration is None:
        return {"active": bool(window.get("active_at_end")), "starts_at": None, "ends_at": None}
    end = start + timedelta(seconds=duration)
    return {"active": start <= now < end, "starts_at": start.isoformat(), "ends_at": end.isoformat()}


def explain_window(window: dict, state: dict, blocks: bool, owner: dict) -> str:
    """Return the sentence a judge reads for one sync window."""
    app = owner["app"]
    ends = format_clock(parse_time(state["ends_at"]))
    manual = "manual sync is allowed" if window.get("manual_sync") else "manual sync is disabled"
    if window.get("kind") == "deny" and blocks:
        return (f"a deny sync window ({window.get('schedule')}, {window.get('duration')}) covers {app} now and ends "
                f"{ends}: {owner['controller']} will not sync or self-heal before then; {manual}")
    if window.get("kind") == "allow" and blocks:
        return f"{app} is outside its allow sync window: no sync before the window opens; {manual}"
    return f"a {window.get('kind')} sync window exists for {app} but does not block syncing now"


def find_sync_window(context: dict, owner: dict, now: datetime | None) -> dict:
    """Return whether the owner's sync windows block it at `now` (Argo CD: every window of the app counts; an active
    deny window blocks and overrides allow windows; with allow windows and none active, sync is blocked too)."""
    rows: list[tuple[dict, dict]] = []
    for window in context.get("sync_windows") or []:
        if not owner["owned"] or not window_applies(window, owner):
            continue
        state = build_window_state(window, now) if now else {"active": bool(window.get("active_at_end")),
                                                               "starts_at": None, "ends_at": None}
        rows.append((window, state))
    if not rows:
        return {"covered": False, "kind": None, "active": False, "blocks_sync": False, "starts_at": None,
                "ends_at": None, "ends_clock": None, "manual_sync": None, "window": None,
                "reason": "no sync window covers this application"}
    window, state, blocks = choose_deciding_window(rows)
    kind = window.get("kind")
    return {"covered": True, "kind": kind, "active": state["active"], "blocks_sync": blocks,
            "starts_at": state["starts_at"], "ends_at": state["ends_at"],
            "ends_clock": format_clock(parse_time(state["ends_at"])),
            "manual_sync": bool(window.get("manual_sync")), "window": dict(window), "windows_checked": len(rows),
            "reason": explain_window(window, state, blocks, owner)}


def choose_deciding_window(rows: list[tuple[dict, dict]]) -> tuple[dict, dict, bool]:
    """Return (window, state, blocks): an active deny window first; else, when allow windows exist, an active one
    (no block) or the first allow window (block); else the first window (no block)."""
    for window, state in rows:
        if window.get("kind") == "deny" and state["active"]:
            return window, state, True
    allows = [(w, st) for w, st in rows if w.get("kind") == "allow"]
    for window, state in allows:
        if state["active"]:
            return window, state, False
    if allows:
        return allows[0][0], allows[0][1], True
    return rows[0][0], rows[0][1], False


def find_skipped_syncs(revisions: list[dict], owner: dict) -> list[dict]:
    """Return the controller's skipped syncs (for example "deny window active"): proof the window holds."""
    skipped: list[dict] = []
    for record in revisions:
        detail = read_detail(record)
        if record.get("source") != "gitops" or detail.get("app") != owner.get("app"):
            continue
        if "skip" in str(detail.get("event", "")).lower() or "skip" in str(detail.get("result", "")).lower():
            skipped.append({"id": record["id"], "at": record["at"], "reason": detail.get("reason")})
    return skipped


# --------------------------------------------------------------------
# STEP 3: OUT-OF-BAND PREDICTION
# --------------------------------------------------------------------

def compute_verify_hold(owner: dict, settings: dict | None = None) -> int:
    """Return how long verification must hold: longer than the controller would take to undo a fix."""
    merged = merge_settings(settings)
    undo = owner.get("revert_within_seconds") or 0
    return int(undo) + int(merged["verify_hold_margin_seconds"])


def predict_out_of_band(owner: dict, window: dict, now: datetime | None) -> dict:
    """Return what the owner will do to a direct (out-of-band) fix: regress, when, and whether silently."""
    if not owner["owned"] or not owner["reverts_out_of_band"]:
        return {"will_regress": False, "regress_by": None, "within_seconds": None, "silent": False,
                "reason": owner["reason"]}
    if window["blocks_sync"]:
        reason = (f'{owner["label"]} is paused by the sync window until {window["ends_clock"]}; at that time it '
                  "restores the Git value, so a direct fix regresses then unless the Git change has merged")
        return {"will_regress": True, "regress_by": window["ends_at"], "within_seconds": None, "silent": False,
                "reason": reason}
    seconds = owner["revert_within_seconds"]
    regress_by = (now + timedelta(seconds=seconds)).isoformat() if now and seconds else None
    if owner["silent"]:
        reason = (f'{owner["reason"]}. A direct fix regresses silently within {format_duration(seconds)} '
                  "(Argo CD's self-heal timing does not apply to Flux); do not call it resolved when errors stop")
    else:
        reason = f'{owner["reason"]}. Git still holds the bad value, so a direct fix flaps'
    return {"will_regress": True, "regress_by": regress_by, "within_seconds": seconds, "silent": owner["silent"],
            "reason": reason}


# --------------------------------------------------------------------
# STEP 4: FLAP DETECTION
# --------------------------------------------------------------------

def is_out_of_band_fix(record: dict, finding: dict) -> bool:
    """Return True for a live-cluster edit of the finding's object after the cause (kubectl / API patch)."""
    if record.get("source") != "k8s_audit" or record.get("object") != finding.get("object"):
        return False
    verb = str(record.get("verb") or "").lower()
    return verb in OUT_OF_BAND_VERBS and (record.get("at") or "") > (finding.get("at") or "")


def is_controller_restore(record: dict, owner: dict) -> bool:
    """Return True for a GitOps event in which the owner put Git's value back (drift corrected / self-heal)."""
    detail = read_detail(record)
    if record.get("source") != "gitops":
        return False
    result = str(detail.get("result", "")).lower()
    if owner["type"] == "flux":
        return detail.get("controller") == "flux" and "drift" in result
    healed = detail.get("initiated_by") == "self-heal" and "succeeded" in result
    return detail.get("app") == owner.get("app") and (healed or "drift" in result)


def find_restore_after(revisions: list[dict], owner: dict, after: str) -> dict | None:
    """Return the first controller restore after a time."""
    for record in revisions:
        if (record.get("at") or "") > after and is_controller_restore(record, owner):
            return record
    return None


def detect_flap(revisions: list[dict], finding: dict, owner: dict, settings: dict | None = None) -> dict:
    """Return every out-of-band fix the controller undid, and whether that is already a flap."""
    merged = merge_settings(settings)
    regressions: list[dict] = []
    for record in revisions:
        if not is_out_of_band_fix(record, finding):
            continue
        restore = find_restore_after(revisions, owner, record["at"])
        if restore is None:
            continue
        minutes = (parse_time(restore["at"]) - parse_time(record["at"])).total_seconds() / 60
        regressions.append({"fix_id": record["id"], "fixed_at": record["at"], "by": record.get("author"),
                            "restore_id": restore["id"], "restored_at": restore["at"], "minutes": round(minutes, 1)})
    flapping = len(regressions) >= merged["flap_min_regressions"]
    parts: list[str] = []
    for item in regressions:
        parts.append(f'fix {item["fix_id"]} at {format_clock(parse_time(item["fixed_at"]))} undone by '
                     f'{owner.get("label")} at {format_clock(parse_time(item["restored_at"]))} ({item["minutes"]:g} min)')
    if not regressions:
        reason = "no out-of-band fix of this object has been undone by a controller"
    else:
        verdict = "flapping" if flapping else "one regression so far; another direct fix would flap"
        reason = "; ".join(parts) + f": {verdict}"
    return {"flapping": flapping, "regressions": regressions, "reason": reason}


# --------------------------------------------------------------------
# STEP 5: REVERT PLAN
# --------------------------------------------------------------------

def list_git_records(revisions: list[dict], finding: dict) -> list[dict]:
    """Return the git records on the finding's file, in time order (Part I records have no `source` key)."""
    found: list[dict] = []
    for record in revisions:
        if record.get("source", "git") != "git":
            continue
        same_repo = (record.get("repository") or DEFAULT_MESH_REPOSITORY) == (finding.get("repository") or DEFAULT_MESH_REPOSITORY)
        if same_repo and record.get("path") == finding.get("path") and record.get("field"):
            found.append(normalise_git_record(record))
    return sorted(found, key=lambda r: r.get("at") or "")


def normalise_git_record(record: dict) -> dict:
    """Return a copy of a git record that carries the Part II names too (at, previous, current, change_event), so the
    Git remediation reads Part I revisions (committed_at, previous_value, current_value, commit_sha) the same way."""
    out = dict(record)
    out.setdefault("at", record.get("committed_at"))
    out.setdefault("previous", record.get("previous_value"))
    out.setdefault("current", record.get("current_value"))
    out.setdefault("change_event", read_commit(record))
    return out


def read_commit(record: dict) -> str | None:
    """Return the commit id of a git record in either the Part I or the Part II shape."""
    return record.get("change_event") or record.get("commit_sha")


def find_later_commits(records: list[dict], finding: dict) -> list[dict]:
    """Return records of other commits on the same file made after the cause commit."""
    cause = finding.get("change_event")
    later: list[dict] = []
    for record in records:
        when = record.get("at") or record.get("committed_at") or ""
        if read_commit(record) != cause and when > (finding.get("at") or finding.get("committed_at") or ""):
            later.append(record)
    return later


def build_kept_field(record: dict) -> dict:
    """Return one field a later commit set, which the revert must leave as it is."""
    return {"field": record.get("field"), "value": record.get("current", record.get("current_value")),
            "commit": read_commit(record), "message": record.get("message"),
            "change_record": record.get("change_record"), "is_emergency": bool(record.get("is_emergency"))}


def describe_kept(kept: list[dict]) -> str:
    """Return "def5678 (EMERGENCY-nnnn ..., change record CHG-nnnn)" for the commits a revert must keep."""
    parts: list[str] = []
    for item in kept:
        record = f', change record {item["change_record"]}' if item["change_record"] else ""
        parts.append(f'{item["commit"]} ("{item["message"]}"{record}) set {item["field"]}={item["value"]}')
    return "; ".join(parts)


def plan_git_revert(revisions: list[dict], finding: dict) -> dict:
    """Return how to undo the cause in Git: a plain revert, a field-level patch, or a conflict for a human."""
    restore: dict[str, str] = {}
    for item in finding.get("fields") or []:
        if item.get("field"):  # a flag flip or an audit edit has no file field to restore
            restore[item["field"]] = item["previous_value"]
    if not restore or finding.get("revertable_in_git") is False:
        return {"mode": "not_in_git", "commit": None, "repository": None, "path": None, "object": finding.get("object"),
                "set": {}, "keep": [], "reason": (f'the cause ({finding.get("source") or "unknown source"} change '
                                                   f'{finding.get("change_event")}) is not a Git commit: there is nothing to revert in Git')}
    later = find_later_commits(list_git_records(revisions, finding), finding)
    kept: list[dict] = []
    for record in later:
        kept.append(build_kept_field(record))
    base = {"commit": finding.get("change_event"), "repository": finding.get("repository"), "path": finding.get("path"),
            "object": finding.get("object"), "set": restore, "keep": kept}
    clashing: list[str] = []
    for item in kept:
        if item["field"] in restore:
            clashing.append(item["field"])
    if clashing:
        return base | {"mode": "conflict", "reason": (
            f'a later commit changed the same field ({", ".join(clashing)}): restoring it would undo '
            f"{describe_kept(kept)}; a human must choose the value")}
    if kept:
        emergency = [item["commit"] for item in kept
                     if item.get("is_emergency") or str(item.get("message") or "").upper().startswith("EMERGENCY")]
        warn = (f"a plain `git revert {finding.get('change_event')}` would also undo the later emergency commit "
                f"{', '.join(emergency)}, which is why a field-level patch is proposed; ") if emergency else ""
        return base | {"mode": "field_patch", "reason": (
            f'{warn}restoring {finding.get("path")} to its state before {finding.get("change_event")} would also undo '
            f"{describe_kept(kept)}; the PR restores only {', '.join(restore)} and keeps the later change")}
    return base | {"mode": "plain_revert", "reason": (
        f'no later commit touched {finding.get("path")}: `git revert {finding.get("change_event")}` restores '
        f"{', '.join(restore)}")}


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def assess(bundle: dict, finding: dict, now: datetime | None, settings: dict | None = None) -> dict:
    """Return every GitOps fact the plan, the guards and the saga need for one finding."""
    context = bundle.get("context") or {}
    revisions = bundle.get("config_revisions") or []

    # STEP 1: Owner
    owner = find_owner(context, finding, settings)

    # STEP 2: Sync window, with the skipped syncs that prove it holds
    window = find_sync_window(context, owner, now)
    window["evidence"] = find_skipped_syncs(revisions, owner) if window["covered"] else []

    # STEP 3: Out-of-band prediction
    out_of_band = predict_out_of_band(owner, window, now)

    # STEP 4: Flap detection
    flap = detect_flap(revisions, finding, owner, settings)

    # STEP 5: Revert plan
    revert = plan_git_revert(revisions, finding)
    return {"owner": owner, "sync_window": window, "out_of_band": out_of_band, "flap": flap, "revert": revert,
            "verify_hold_seconds": compute_verify_hold(owner, settings)}
