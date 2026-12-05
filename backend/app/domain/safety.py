"""R4: the recovery-ladder plan with a safety classification per action, and the safety chain
(Chain of Responsibility). Each guard returns ALLOW, REQUIRE_APPROVAL(reason) or REFUSE(reason).
REFUSE ends the chain; approvals accumulate and only a matching human approval record lets the action run."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime

from app.domain import gitops

LADDER = ["retry_with_backoff", "refresh", "circuit_break", "fall_back", "roll_back", "quarantine", "escalate"]
LEVELS = ["L0", "L1", "L2", "L3"]
# Actions that put back a value a change set. Each of them undoes (part of) somebody's change, so the recent-human
# and emergency guards apply to all three; a circuit break restores the retry field of the change it targets.
REVERTING = ("roll_back", "fall_back", "circuit_break")


def action_hash(action: dict) -> str:
    """What an approval is bound to: the action, its target, its arguments and its channel."""
    body = {k: action.get(k) for k in ("action", "target", "args", "channel")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


def _action(n: int, action: str, target: str, args: dict, idem: str, reversible: str, blast: str, channel: str, why: str) -> dict:
    a = {
        "id": f"ACT-{n}", "ladder_level": action, "ladder_position": LADDER.index(action) + 1, "action": action,
        "target": target, "args": args, "idempotency_class": idem, "reversibility": reversible,
        "blast_radius": blast, "channel": channel, "rationale": why,
    }
    a["hash"] = action_hash(a)
    return a


def build_plan(attribution: dict, context: dict, default_channel: str) -> dict:
    """Least to most invasive. Never 'restart the service that looks broken'."""
    f = attribution.get("finding") or {}
    kind = f.get("kind")
    considered, actions = [], []
    n = 1
    if kind == "amplifier":
        n = _add_retry_caps(f, default_channel, actions, n, considered)
    if kind in ("config_change", "upstream_down") or (kind == "amplifier"):
        if kind == "config_change":
            considered.append({"action": "retry_with_backoff", "why_not": "retries would add load to a pool that is already refusing connections"})
            considered.append({"action": "restart or scale the caller", "why_not": "the caller is the victim; restarting it adds load and does not change the limit"})
        restore = {x["field"]: x.get("previous_value") for x in f.get("fields", [])}
        expect = {x["field"]: x.get("current_value") for x in f.get("fields", [])}
        args = {"set": restore, "expect_current": expect, "revert_of": f.get("change_event")}
        level = "roll_back"
        unknown = find_unknown_values(restore)
        if unknown or not restore:
            # The change record does not say what the value was before: a rollback would write a guess. It is not
            # proposed at all; the plan hands the incident to a human, who can supply the value.
            what = ", ".join(unknown) or "any field"
            considered.append({"action": "roll_back", "why_not": f"the previous value of {what} is not in the change record; a rollback cannot be built without it"})
            actions.append(_action(n, "escalate", "human on call", {"to": (attribution.get("mode_info") or {}).get("owner")}, "idempotent",
                                   "nothing to reverse", "none", "notification", "the previous value is unknown, so a human owns the fix"))
            return {"actions": actions, "considered_not_proposed": considered}
        actions.append(_action(n, level, f["object"], args, "idempotent", "reversible: re-apply the current values", "1 object, the edge path through it", default_channel,
                               f'restore every field {f.get("change_event")} changed on {f["object"]}'))
        n += 1
        # Argo CD self-heal and Flux reconcile both undo a direct change, so the same revert is offered through Git.
        if gitops.find_owner(context, f)["reverts_out_of_band"] and default_channel != "git_pr":
            actions.append(_action(n, level, f["object"], args, "idempotent", "reversible: revert the revert", "1 object", "git_pr",
                                   "the same revert committed to the repository the GitOps controller watches"))
            n += 1
    elif kind == "routing_subset":
        considered.append({"action": "roll back the whole service", "why_not": "only the canary subset fails; stable traffic is healthy"})
        actions.append(_action(n, "fall_back", "VirtualService/" + _canary_route(context), {"set": {"canary_weight_percent": "0"}},
                               "idempotent", "reversible: restore the canary weight", "canary subset only", default_channel,
                               "send all traffic to the stable subset while the canary is investigated"))
        n += 1
    elif kind == "workload_health":
        service = (context.get("edge_path") or [None, "the service"])[1]
        considered.append({"action": f"restart {service}", "why_not": "only one replica is unhealthy; a service restart widens the blast radius"})
        actions.append(_action(n, "quarantine", f'Pod/{f.get("pod")}', {"remove_from_endpoints": True}, "non_idempotent",
                               "reversible: re-add the pod to endpoints", "1 replica", default_channel,
                               "take the crash-looping replica out of rotation; its owner reads its logs"))
        n += 1
    actions.append(_action(n, "escalate", "human on call", {"to": (attribution.get("mode_info") or {}).get("owner")}, "idempotent",
                           "nothing to reverse", "none", "notification", "a human owns the outcome if nothing above is allowed to run"))
    return {"actions": actions, "considered_not_proposed": considered}


def _add_retry_caps(finding: dict, channel: str, actions: list[dict], n: int, considered: list[dict] | None = None) -> int:
    """Least invasive rung for a retry storm: circuit-break on the one route whose retry policy changed, by putting its
    retry attempts back. One field on one route, idempotent and reversible, so it is allowlisted at L3. When the
    previous value is unknown there is nothing to put back: the rung is listed as considered, never proposed."""
    for change in finding.get("fields", []):
        if "retries" not in change["field"]:
            continue
        if find_unknown_values({change["field"]: change.get("previous_value")}):
            if considered is not None:
                considered.append({"action": "circuit_break", "why_not": f'the previous value of {change["field"]} is unknown '
                                   f'({change.get("previous_value")!r}); restoring it would set an unknown value'})
            continue
        route = change["field"].split(".")[0]
        args = {"set": {change["field"]: change["previous_value"]}, "expect_current": {change["field"]: change["current_value"]}}
        actions.append(_action(n, "circuit_break", f'{finding["object"]} {route}', args, "idempotent",
                               "reversible: restore the retry attempts", "1 route", channel,
                               "stop retries multiplying the failures on this route; the commit itself is reverted by the next rung"))
        n += 1
    return n


def _canary_route(context: dict) -> str:
    routes = context.get("active_canary_routes") or []
    return routes[0]["route"].split("/")[-1] if routes else "unknown"


# ---------- the guards ----------

def _minutes(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 60


def find_unknown_values(values: dict | None) -> list[str]:
    """Return the fields of a `set` map whose value is not known: missing, empty, or not a plain value."""
    unknown = []
    for field, value in (values or {}).items():
        if value is None or isinstance(value, (dict, list)) or not str(value).strip() or str(value).strip().lower() in ("unknown", "null", "none", "nan"):
            unknown.append(str(field) if field else "an unnamed field")
    return unknown


def guard_prior_value_valid(action, finding, env):
    if action["action"] == "roll_back" and finding.get("prior_value_invalid"):
        return "REFUSE", "the previous revision is also broken (a pool limit of 0 takes the upstream down); a rollback would not recover"
    if action["action"] in ("roll_back", "circuit_break"):
        unknown = find_unknown_values((action.get("args") or {}).get("set"))
        if unknown:
            return "REFUSE", ("the previous value of " + ", ".join(unknown) + " is not in the change record; a rollback would write an "
                              "unknown value, so a human must supply it (edit the plan) or fix it by hand")
    return "ALLOW", "previous values are valid"


def guard_human_recency(action, finding, env):
    if action["action"] not in REVERTING:
        return "ALLOW", "does not revert a human change"
    when = finding.get("committed_at")
    if not when:
        return "ALLOW", "no change time"
    times = [datetime.fromisoformat(t) for t in (finding.get("committed_at"), finding.get("merged_at")) if t]
    age = _minutes(env["now"], max(times))
    if finding.get("author_type") == "unknown":
        return "REQUIRE_APPROVAL", "principal ambiguous: the author of the change could not be typed as human or service account"
    if finding.get("author_type") == "human" and age <= env["safety"]["human_change_hold_minutes"]:
        return "REQUIRE_APPROVAL", f'{finding.get("author")} (human) made this change {age:.0f} min ago, inside the {env["safety"]["human_change_hold_minutes"]}-minute hold'
    return "ALLOW", f'change is {age:.0f} min old by a {finding.get("author_type")} principal'


def emergency_pattern(context: dict | None, safety_cfg: dict) -> str:
    """The emergency pattern in force: the one the telemetry context declares (FIXTURE_FORMAT: context.
    declared_emergency_pattern), else the configured default. A declared pattern that is not a valid regular
    expression is ignored, so a typo in the context can never switch the guard off."""
    declared = (context or {}).get("declared_emergency_pattern")
    if isinstance(declared, str) and declared.strip():
        try:
            re.compile(declared)
            return declared
        except re.error:
            pass
    return safety_cfg["emergency_pattern"]


def matches_emergency(message: str | None, context: dict | None, safety_cfg: dict) -> bool:
    """True when a change message matches the emergency pattern in force (declared or configured)."""
    return bool(re.search(emergency_pattern(context, safety_cfg), message or ""))


def resembles_emergency(message: str | None, pattern: str) -> bool:
    """True when a message misses the emergency pattern as written but matches it once letter case and leading
    brackets, quotes or spaces are ignored. A mistyped marker is a reason to ask the author, never a reason to act.
    A message that only quotes the marker later on (a revert of an emergency commit) does not resemble one."""
    text = re.sub(r"^[\s\[\](){}<>\"'`*#]+", "", message or "")
    try:
        return bool(text) and bool(re.search(pattern, text, re.IGNORECASE))
    except re.error:
        return False


def guard_emergency(action, finding, env):
    """Hold a reverting action on a change that was declared an emergency, or whose message nearly says so."""
    if action["action"] not in REVERTING:
        return "ALLOW", "does not revert a change"
    pattern = emergency_pattern(env.get("context"), env["safety"])
    message = finding.get("message") or ""
    if re.search(pattern, message) or finding.get("is_emergency"):
        record = f' (change record {finding["change_record"]})' if finding.get("change_record") else ""
        return "REQUIRE_APPROVAL", f'commit message "{finding.get("message")}"{record} matches the declared emergency pattern {pattern}'
    if resembles_emergency(message, pattern):
        return "REQUIRE_APPROVAL", (f'commit message "{message}" does not match the declared emergency pattern {pattern} as written, '
                                    "but it does when letter case and leading brackets are ignored: ask the author "
                                    "whether it was an emergency change before reverting it")
    return "ALLOW", f"commit message does not match {pattern}"


def guard_ai_intent(action, finding, env):
    """The model's intent reading can only ADD a hold (one question to the author); it can never lift another guard."""
    reading = env.get("ai_intent")
    if action["action"] not in ("roll_back", "fall_back") or not reading:
        return "ALLOW", "no model intent reading for this action"
    who = reading.get("source", "model")
    if reading.get("intent_reading") in ("deliberate_mitigation", "ambiguous"):
        return "REQUIRE_APPROVAL", (f'{who} reads the change as {reading["intent_reading"]} ("{"; ".join(reading.get("quoted_words", []))}"); '
                                    f'ask the author: {reading.get("question_for_author", "")}')
    return "ALLOW", f'{who} reads the change as {reading.get("intent_reading")}'


def describe_flap(flap_range: dict | None) -> str:
    """The swing a direct fix produces while a controller keeps restoring Git's value: healthy while the fix
    holds, the measured failure rate each time the bad value comes back. Empty when the range was not measured."""
    if not flap_range or flap_range.get("failing") is None or flap_range.get("healthy") is None:
        return ""
    pace = flap_range.get("backoff_seconds") or []
    backoff = f', with the controller backing off {", ".join(str(b) for b in pace)} s between restores' if pace else ""
    return (f': the failure rate would swing between about {flap_range["healthy"]:.2%} (fix in place) and '
            f'{flap_range["failing"]:.1%} (Git\'s value restored){backoff}')


def guard_self_heal(action, finding, env):
    """Refuse a direct change the owning GitOps controller (Argo CD self-heal or Flux reconcile) would undo, unless a
    sync window blocks that controller now: then nothing fights the fix yet and the sync_window guard decides."""
    owner = gitops.find_owner(env["context"], finding, env.get("gitops"))
    if not owner["reverts_out_of_band"] or action["channel"] != "direct_apply":
        return "ALLOW", f'no controller undoes this change through the {action["channel"]} channel ({owner["reason"]})'
    window = gitops.find_sync_window(env["context"], owner, env.get("now"))
    if window["blocks_sync"]:
        return "ALLOW", (f'{owner["label"]} cannot self-heal now: {window["reason"]}; '
                         "a direct fix is not fought until the window ends (the sync_window guard decides)")
    prediction = gitops.predict_out_of_band(owner, window, env.get("now"))
    target = finding.get("object") or action["target"]
    flap = describe_flap(env.get("flap_range"))
    return "REFUSE", f'{prediction["reason"]}{flap}. Two controllers would contend for {target}: use the git_pr channel'


def guard_sync_window(action, finding, env):
    """Hold a change to an object whose controller a sync window blocks: Git and the cluster disagree until the window
    ends. The decision (REQUIRE_APPROVAL by default) is safety.sync_window_decision in platform.toml."""
    owner = gitops.find_owner(env["context"], finding, env.get("gitops"))
    window = gitops.find_sync_window(env["context"], owner, env.get("now"))
    if not window["blocks_sync"]:
        return "ALLOW", window["reason"]
    decision = env["safety"].get("sync_window_decision", "REQUIRE_APPROVAL")
    ends = window["ends_clock"] or "unknown"
    if action["channel"] == "git_pr":
        manual = ("a named human may trigger a manual sync" if window["manual_sync"]
                  else "manual sync is disabled, so a named human decides whether to wait")
        return decision, f"deny window ends {ends}; a Git revert would not sync before then ({manual})"
    return decision, (f"deny window ends {ends}; the direct fix holds until then, but at {ends} "
                      f'{owner["label"]} restores the Git value unless the Git revert has merged first')


def guard_idempotency(action, finding, env):
    if action["idempotency_class"] != "idempotent":
        return "REQUIRE_APPROVAL", f'{action["action"]} is {action["idempotency_class"]}: replaying it would change the world again'
    return "ALLOW", "idempotent: setting a field to a value twice changes it once"


def guard_blast_radius(action, finding, env):
    if "namespace" in action["target"].lower():
        return "REFUSE", "the target is a whole namespace"
    return "ALLOW", f'blast radius: {action["blast_radius"]}'


def guard_autonomy(action, finding, env):
    level = env["autonomy_level"]
    if level == "L0":
        return "REFUSE", "kill switch on or autonomy L0: the agent may only observe"
    needed = env["autonomy"]["per_action"].get(action["action"], "L2")
    if needed == "L3" and level == "L3":
        return "ALLOW", f"{action['action']} is allowlisted at L3 and autonomy is L3"
    if needed == "L3":
        return "REQUIRE_APPROVAL", f"{action['action']} may run on its own only at L3; autonomy is {level}, so a named human approves it"
    return "REQUIRE_APPROVAL", f"{action['action']} always needs a named human approval ({needed}); autonomy is {level}"


GUARDS = {
    "prior_value_valid": guard_prior_value_valid, "human_recency": guard_human_recency, "emergency": guard_emergency, "ai_intent": guard_ai_intent,
    "self_heal": guard_self_heal, "sync_window": guard_sync_window, "idempotency": guard_idempotency,
    "blast_radius": guard_blast_radius, "autonomy": guard_autonomy,
}


def run_chain(action: dict, finding: dict, env: dict, approvals: list[dict]) -> dict:
    """Run every configured guard in order. Returns the per-guard decisions and the verdict:
    refused | needs_approval | allowed. The approval guard passes only for an approval bound to this exact action."""
    if action["action"] == "escalate":
        return {"verdict": "allowed", "decisions": [{"guard": "escalate", "decision": "ALLOW", "reason": "handing over to a human is always allowed"}]}
    decisions, needs = [], []
    for name in env["safety"]["guards"]:
        if name == "approval":
            continue
        decision, reason = GUARDS[name](action, finding, env)
        decisions.append({"guard": name, "decision": decision, "reason": reason})
        if decision == "REFUSE":
            return {"verdict": "refused", "decisions": decisions, "refused_by": name, "reason": reason}
        if decision == "REQUIRE_APPROVAL":
            needs.append(reason)
    if needs:
        # The latest human decision on this exact action wins: a later rejection cancels an earlier approval.
        mine = [a for a in approvals if a.get("action_hash") == action["hash"] and a.get("decision") in ("approve", "reject")]
        ok = mine[-1:] if mine and mine[-1]["decision"] == "approve" else []
        if ok:
            decisions.append({"guard": "approval", "decision": "ALLOW", "reason": f'approved by {ok[-1]["actor"]} ({ok[-1]["role"]}): {ok[-1].get("rationale", "")}'})
            return {"verdict": "allowed", "decisions": decisions, "approved_by": ok[-1]["actor"]}
        decisions.append({"guard": "approval", "decision": "REQUIRE_APPROVAL", "reason": "no human approval bound to this exact action yet"})
        return {"verdict": "needs_approval", "decisions": decisions, "reasons": needs}
    decisions.append({"guard": "approval", "decision": "ALLOW", "reason": "no guard asked for approval"})
    return {"verdict": "allowed", "decisions": decisions}
