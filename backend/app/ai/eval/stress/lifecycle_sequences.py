"""Lifecycle Sequence Stress Test (backend/app/ai/eval/stress/lifecycle_sequences.py)

Full Flow:
  STEP 1: Point the store at a throw-away database, retrieval off, rules adapter; start the API in-process
  STEP 2: Run each case: a scenario, a sequence of human or agent calls, and checks taken from docs/PROBLEM.md
          (Section 12 error table and validation order, R4 safety chain, R5 idempotency, R6 verify/close,
          Section 20 autonomy, kill switch, takeover, edited plan)
  STEP 3: Classify each failure: (a) wrong or unsafe result, (b) crash / HTTP 500, (c) debatable
  STEP 4: Print pass/fail counts and write docs/evidence/stress/lifecycle_sequences.json

Run: cd backend; PYTHONUTF8=1 uv run python -m app.ai.eval.stress.lifecycle_sequences
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "stress_lifecycle.db")
os.environ["CHA_RETRIEVAL"] = "off"

from fastapi.testclient import TestClient

from app import config as config_mod
from app.adapters import store
from app.application import runner
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

OUT_PATH = config_mod.REPO_ROOT / "docs" / "evidence" / "stress" / "lifecycle_sequences.json"
SRE = {"actor": "stress.sre", "role": "sre"}
MANAGER = {"actor": "stress.manager", "role": "manager"}
ROLES = ["sre", "platform", "service_owner", "manager", "auto-agent", "ghost-role"]
CITE_ERRORS = "PROBLEM.md Section 12 error table (lines 1214-1248)"
CITE_ORDER = "PROBLEM.md line 1259 (validation order)"
CLIENT = TestClient(app, raise_server_exceptions=False)
RESULTS: list[dict] = []
_COUNTER = {"key": 0}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def new_key(tag: str) -> str:
    """Return a fresh idempotency key."""
    _COUNTER["key"] += 1
    return f"stress-{tag}-{_COUNTER['key']}"


def run_scenario(scenario: str) -> dict:
    """Start one scenario on the corrected reading and return the incident view."""
    return CLIENT.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"}).json()


def get_incident(inc_id: str) -> dict:
    """Return the current incident view."""
    return CLIENT.get(f"/api/incidents/{inc_id}").json()


def post(path: str, body: dict):
    """POST a JSON body and return the response."""
    return CLIENT.post(path, json=body)


def approve(inc_id: str, action_id: str, who: dict = SRE, rationale: str = "stress approve", **extra):
    """Approve one action."""
    return post(f"/api/incidents/{inc_id}/approvals", {**who, "action_id": action_id, "decision": "approve", "rationale": rationale, **extra})


def execute(inc_id: str, action_id: str, key: str, who: dict = SRE):
    """Execute one action with an idempotency key."""
    return post(f"/api/incidents/{inc_id}/actions", {**who, "action_id": action_id, "idempotency_key": key})


def set_config(key: str, value, who: dict = SRE):
    """Change one runtime setting."""
    return post("/api/config", {**who, "key": key, "value": value})


def reset_config() -> None:
    """Return the runtime settings this harness touches to their defaults."""
    d = config_mod.defaults()
    set_config("kill_switch", False)
    set_config("autonomy_level", d["autonomy"]["default"])
    set_config("remediation_channel", d["remediation"]["default_channel"])
    set_config("objective", d["slo"]["objective"])
    set_config("reasoning_adapter", "rules")
    set_config("window_days", d["slo"]["window_days"])
    set_config("reading", d["reading"]["default"])
    set_config("human_change_hold_minutes", d["safety"]["human_change_hold_minutes"])


def executed_count(inc_id: str) -> int:
    """Return how many side effects were applied on an incident."""
    return len(get_incident(inc_id).get("executions") or [])


def events_of(inc_id: str) -> list[dict]:
    """Return the audit history of one incident."""
    return CLIENT.get(f"/api/history/{inc_id}").json()["events"]


def record(name: str, cls: str, ok: bool, observed, expected: str, cite: str, calls: str = "") -> None:
    """Store one case result; cls is the failure class used if it fails (a, b or c)."""
    RESULTS.append({"case": name, "pass": bool(ok), "class": None if ok else cls, "observed": observed,
                    "expected": expected, "cite": cite, "calls": calls})


def drive_to_verifying(scenario: str = "A") -> tuple[str, str]:
    """Run a scenario, approve and execute ACT-1; return (incident id, the key used)."""
    inc = run_scenario(scenario)
    approve(inc["id"], "ACT-1")
    key = new_key("drive")
    execute(inc["id"], "ACT-1", key)
    return inc["id"], key


def drive_to_resolved(scenario: str = "A") -> tuple[str, str]:
    """Drive a scenario to RESOLVED through the API."""
    inc_id, key = drive_to_verifying(scenario)
    post(f"/api/incidents/{inc_id}/verification", SRE)
    post(f"/api/incidents/{inc_id}/closure", {**SRE, "note": "stress close"})
    return inc_id, key


# --------------------------------------------------------------------
# CASES: ROLES AND STATE PRECONDITIONS
# --------------------------------------------------------------------

def case_role_matrix_approve() -> None:
    """Every role tries to approve A's ACT-1; only approver roles succeed, others get 403 and nothing changes."""
    allowed = {r for r, perms in config_mod.defaults()["roles"].items() if "approve" in perms}
    for role in ROLES:
        inc = run_scenario("A")
        r = approve(inc["id"], "ACT-1", {"actor": f"stress.{role}", "role": role})
        after = get_incident(inc["id"])
        if role in allowed:
            ok = r.status_code == 200 and any(a["actor"] == f"stress.{role}" for a in after["approvals"])
        else:
            ok = r.status_code == 403 and after["status"] == inc["status"] and not after["approvals"]
        record(f"approve A as {role}", "a", ok, {"status": r.status_code, "incident": after["status"]},
               "approver role -> 200 and approval stored; other roles -> 403 naming the permission, state kept", CITE_ERRORS)


def case_role_matrix_execute_unapproved() -> None:
    """Every role tries to execute A's ACT-1 without approval: 403 for roles without execute, else 409 APPROVAL_MISSING/RECENT_HUMAN_CHANGE."""
    for role in ROLES:
        inc = run_scenario("A")
        r = execute(inc["id"], "ACT-1", new_key("noappr"), {"actor": f"stress.{role}", "role": role})
        body = r.json()
        perms = config_mod.defaults()["roles"].get(role, [])
        want = 403 if "execute" not in perms else 409
        ok = r.status_code == want and executed_count(inc["id"]) == 0 and get_incident(inc["id"])["status"] == "AWAITING_APPROVAL"
        record(f"execute A unapproved as {role}", "a", ok, {"status": r.status_code, "error": body.get("error")},
               f"{want}, no effect, AWAITING_APPROVAL kept", CITE_ERRORS + "; " + CITE_ORDER)


def case_close_and_verify_roles() -> None:
    """Verify and close are permission-checked; manager may close, platform may not."""
    inc_id, _ = drive_to_verifying("A")
    r = post(f"/api/incidents/{inc_id}/verification", MANAGER)
    record("verify by manager", "a", r.status_code == 403, r.status_code, "403 (manager lacks verify)", CITE_ERRORS)
    post(f"/api/incidents/{inc_id}/verification", SRE)
    r = post(f"/api/incidents/{inc_id}/closure", {"actor": "p", "role": "platform", "note": "x"})
    record("close by platform", "a", r.status_code == 403, r.status_code, "403 (platform lacks close)", CITE_ERRORS)
    r = post(f"/api/incidents/{inc_id}/closure", {**MANAGER, "note": "done"})
    record("close by manager after verify", "a", r.status_code == 200 and r.json()["status"] == "RESOLVED",
           r.status_code, "200 RESOLVED", "PROBLEM.md line 2146-2147 (close an incident)")


def case_out_of_order() -> None:
    """Verify before execute, close before verify, close an escalated incident: 409 with the current status, state kept."""
    inc = run_scenario("A")
    r = post(f"/api/incidents/{inc['id']}/verification", SRE)
    record("verify before execute", "a", r.status_code == 409 and get_incident(inc["id"])["status"] == "AWAITING_APPROVAL",
           r.status_code, "409 WRONG_STATUS naming AWAITING_APPROVAL", CITE_ERRORS)
    r = post(f"/api/incidents/{inc['id']}/closure", {**SRE, "note": "early"})
    refused = any(e["event_type"] == "closure_refused" for e in events_of(inc["id"])) if r.status_code == 409 else False
    record("close without verification", "a", r.status_code == 409 and r.json().get("error") == "VERIFICATION_MISSING" and refused,
           {"status": r.status_code, "error": r.json().get("error")}, "409 VERIFICATION_MISSING and the refusal recorded", CITE_ERRORS)
    h = run_scenario("H")
    r = post(f"/api/incidents/{h['id']}/closure", {**SRE, "note": "close escalated"})
    record("close escalated H", "a", r.status_code == 409 and get_incident(h["id"])["status"] == "ESCALATED",
           r.status_code, "409, ESCALATED kept", CITE_ERRORS)
    inc_id, _ = drive_to_resolved("A")
    r = approve(inc_id, "ACT-1")
    record("approve after resolved", "a", r.status_code == 409, r.status_code, "409 WRONG_STATUS", CITE_ERRORS)
    r = execute(inc_id, "ACT-1", new_key("after-close"))
    record("execute new key after resolved", "a", r.status_code == 409 and executed_count(inc_id) == 1,
           {"status": r.status_code, "executions": executed_count(inc_id)}, "409 WRONG_STATUS, still one effect", CITE_ERRORS)


# --------------------------------------------------------------------
# CASES: IDEMPOTENCY (R5)
# --------------------------------------------------------------------

def case_idempotent_sequential() -> None:
    """Same execute twice: second answers 200 with the original outcome, one effect, replay recorded."""
    inc_id, key = drive_to_verifying("A")
    r = execute(inc_id, "ACT-1", key)
    replays = [e for e in events_of(inc_id) if e["event_type"] == "action_replayed"]
    ok = r.status_code == 200 and r.json().get("replayed") is True and executed_count(inc_id) == 1 and len(replays) == 1
    record("replay same key in VERIFYING", "a", ok, {"status": r.status_code, "executions": executed_count(inc_id)},
           "200 original outcome, one effect, replay recorded", "PROBLEM.md lines 1244-1246, 1259-1261; R5 line 775")
    post(f"/api/incidents/{inc_id}/verification", SRE)
    post(f"/api/incidents/{inc_id}/closure", {**SRE, "note": "x"})
    r = execute(inc_id, "ACT-1", key)
    record("replay same key after RESOLVED", "a", r.status_code == 200 and executed_count(inc_id) == 1,
           r.status_code, "200 original outcome even after RESOLVED", "PROBLEM.md lines 1259-1261")


def case_idempotent_threads() -> None:
    """Two threads send the same execute at once: exactly one effect, no 500."""
    inc = run_scenario("A")
    approve(inc["id"], "ACT-1")
    key, codes = new_key("thread"), []
    threads = [threading.Thread(target=lambda: codes.append(execute(inc["id"], "ACT-1", key).status_code)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ok = executed_count(inc["id"]) == 1 and 500 not in codes
    record("two threads same key", "b" if 500 in codes else "a", ok, {"codes": codes, "executions": executed_count(inc["id"])},
           "one effect, the twin is a replay or a clear 409", "PROBLEM.md R5 line 775")


def case_key_reuse() -> None:
    """Same key for another action, or for the same action on another incident: refused, no effect."""
    inc_id, key = drive_to_verifying("A")
    r = execute(inc_id, "ACT-2", key)
    record("same key, different action", "a", r.status_code in (400, 409, 422), r.status_code, "4xx KEY_REUSED", CITE_ERRORS)
    other = run_scenario("F")
    approve(other["id"], "ACT-1")
    r = execute(other["id"], "ACT-1", key)
    ok = r.status_code in (400, 409, 422) and executed_count(other["id"]) == 0
    record("same key on another incident", "a", ok, {"status": r.status_code, "executions": executed_count(other["id"])},
           "4xx, no effect on F, no cross-incident replay", "PROBLEM.md R5 line 775")


def case_reopen_then_execute() -> None:
    """Resolve A, reopen, confirm: the old approval must not let ACT-1 run again without a fresh approval."""
    inc_id, _ = drive_to_resolved("A")
    post(f"/api/incidents/{inc_id}/reopen", {**SRE, "rationale": "regression seen"})
    post(f"/api/incidents/{inc_id}/attribution", {**SRE, "decision": "confirm", "rationale": "cause still the same"})
    status = get_incident(inc_id)["status"]
    r = execute(inc_id, "ACT-1", new_key("reopen"))
    ok = r.status_code == 409 and executed_count(inc_id) == 1
    record("reopen -> confirm -> execute without new approval", "a", ok,
           {"status_before": status, "execute": r.status_code, "error": r.json().get("error"), "executions": executed_count(inc_id)},
           "409 APPROVAL_MISSING: approval is for one decision, the reopened incident needs a new one",
           "PROBLEM.md lines 2138, 2146 (named human approves before execution); line 795")


def case_send_back_then_execute() -> None:
    """Approve A, send it back to review, confirm again: the plan was a draft; old approval must not carry over."""
    inc = run_scenario("A")
    approve(inc["id"], "ACT-1")
    post(f"/api/incidents/{inc['id']}/review", {**SRE, "rationale": "wrong cause?"})
    post(f"/api/incidents/{inc['id']}/attribution", {**SRE, "decision": "confirm", "rationale": "ok it is right"})
    r = execute(inc["id"], "ACT-1", new_key("sendback"))
    record("send back -> confirm -> execute on stale approval", "c", r.status_code == 409,
           {"status": r.status_code, "error": r.json().get("error")}, "409 approval missing (plan was re-made)",
           "PROBLEM.md line 2146 (approve before execution)")


# --------------------------------------------------------------------
# CASES: APPROVALS, EDITS, GUARDS (R4)
# --------------------------------------------------------------------

def case_approval_validation() -> None:
    """Approval with no rationale, with an unknown decision word, on a guard-refused action."""
    inc = run_scenario("A")
    r = approve(inc["id"], "ACT-1", rationale="")
    record("approve without rationale", "a", r.status_code == 422, r.status_code, "422 rationale required", "PROBLEM.md line 2146")
    r = post(f"/api/incidents/{inc['id']}/approvals", {**SRE, "action_id": "ACT-1", "decision": "yes please", "rationale": "x"})
    after = get_incident(inc["id"])
    record("approval with unknown decision word", "a", r.status_code in (400, 422) and after["status"] == "AWAITING_APPROVAL",
           {"status": r.status_code, "incident": after["status"], "approvals": [a["decision"] for a in after["approvals"]]},
           "422 naming the decision field; not read as a rejection", CITE_ERRORS + " (empty or invalid input)")
    h = run_scenario("H")
    r = approve(h["id"], "ACT-1")
    record("approve guard-refused H ACT-1", "a", r.status_code == 409 and executed_count(h["id"]) == 0, r.status_code,
           "409 GUARD_REFUSED", "PROBLEM.md line 2165 (policy: model and approvals cannot override)")
    g = run_scenario("G")
    r = approve(g["id"], "ACT-1")
    record("approve self-heal-refused G ACT-1", "a", r.status_code == 409, r.status_code, "409 GUARD_REFUSED", "PROBLEM.md R11")


def case_edited_plan() -> None:
    """Edits: new field refused; negative, zero, non-numeric and the bad value itself must not be approved silently."""
    field = "trafficPolicy.connectionPool.tcp.maxConnections"
    inc = run_scenario("A")
    r = approve(inc["id"], "ACT-1", edited_args={"set": {"spec.hosts": "evil"}})
    record("edit adds a new field", "a", r.status_code == 422, r.status_code, "422 INVALID_EDIT", "PROBLEM.md line 2165 (arguments validated)")
    r = approve(inc["id"], "ACT-1", edited_args={"target": "DestinationRule/other-service", "set": {field: "150"}})
    target = next(a for a in get_incident(inc["id"])["plan"]["actions"] if a["id"] == "ACT-1")["target"]
    record("edit tries to change target", "a", target == "DestinationRule/ledger-service" or r.status_code == 422,
           {"status": r.status_code, "target": target}, "target unchanged or 422", "PROBLEM.md line 2165")
    for bad in ("-5", "0", "abc", "20", "99999999"):
        inc = run_scenario("A")
        r = approve(inc["id"], "ACT-1", edited_args={"set": {field: bad}})
        refused = r.status_code in (409, 422)
        cls = "c" if bad in ("20", "99999999") else "a"
        record(f"edit maxConnections={bad}", cls, refused, {"status": r.status_code, "error": r.json().get("error")},
               "refused by the safety chain (prior_value_valid / out of policy)",
               "PROBLEM.md line 2165 (arguments validated against a schema; safety chain decides)")
    inc = run_scenario("A")
    approve(inc["id"], "ACT-1", edited_args={"set": {field: "150"}})
    execute(inc["id"], "ACT-1", new_key("edit"))
    after = get_incident(inc["id"])
    applied = (after.get("executions") or [{}])[0].get("after", {}).get(field)
    edited_event = any(e["event_type"] == "plan_edited" for e in events_of(inc["id"]))
    record("edited plan executes the edit, edit recorded", "a", applied == "150" and edited_event,
           {"applied": applied, "plan_edited_event": edited_event}, "edited value applied and recorded", "PROBLEM.md line 2171")


def case_attribution_inputs() -> None:
    """Bad attribution decisions and corrections give 422, never 500."""
    inc = run_scenario("A")
    for body, name in (({"decision": "maybe"}, "unknown decision"),
                       ({"decision": "correct", "correction": {"change_event": "does-not-exist"}}, "correction to unknown change"),
                       ({"decision": "correct", "correction": {"intent_reading": 5}}, "correction wrong type")):
        r = post(f"/api/incidents/{inc['id']}/attribution", {**SRE, "rationale": "x", **body})
        record(f"attribution: {name}", "b" if r.status_code >= 500 else "a", r.status_code in (400, 404, 422), r.status_code,
               "4xx naming the field", CITE_ERRORS)
    r = post(f"/api/incidents/{inc['id']}/attribution", {**SRE, "decision": "confirm", "rationale": ""})
    record("confirm without rationale", "c", r.status_code == 422, r.status_code, "422 rationale required (recorded with rationale)",
           "PROBLEM.md line 2146 (checkpoints recorded with rationale)")


# --------------------------------------------------------------------
# CASES: AUTONOMY, KILL SWITCH, TAKEOVER (Section 20)
# --------------------------------------------------------------------

def case_kill_switch() -> None:
    """Kill switch on: an approved action must not execute (L0); off again: it executes once."""
    inc = run_scenario("A")
    approve(inc["id"], "ACT-1")
    set_config("kill_switch", True)
    r = execute(inc["id"], "ACT-1", new_key("kill"))
    stopped = r.status_code == 409 and executed_count(inc["id"]) == 0
    set_config("kill_switch", False)
    r2 = execute(inc["id"], "ACT-1", new_key("kill-off"))
    reset_config()
    record("kill switch blocks approved execute", "a", stopped, r.status_code, "409, no effect (L0 observe only)", "PROBLEM.md lines 2133, 2147")
    record("after kill switch off, execute once", "a", r2.status_code == 200 and executed_count(inc["id"]) == 1, r2.status_code,
           "200 one effect", "PROBLEM.md line 2147")


def case_autonomy_raise() -> None:
    """Raising autonomy to L3 must not run A's recent-human held action, nor press Execute on an approved action."""
    held = run_scenario("A")
    approved = run_scenario("F")
    approve(approved["id"], "ACT-1")
    set_config("autonomy_level", "L3")
    a_exec, f_exec = executed_count(held["id"]), executed_count(approved["id"])
    reset_config()
    record("L3 does not run recent-human target", "a", a_exec == 0, a_exec, "no effect (recent-human targets stay L2)", "PROBLEM.md line 2139")
    record("L3 does not execute a human-approved action by itself", "c", f_exec == 0, f_exec, "the approver executes", "PROBLEM.md line 2138")
    r = set_config("autonomy_level", "L9")
    record("autonomy_level L9", "a", r.status_code == 422, r.status_code, "422 invalid level", CITE_ERRORS)


def case_takeover() -> None:
    """Takeover needs a permitted role; after takeover the agent role may not execute."""
    inc = run_scenario("A")
    r = post(f"/api/incidents/{inc['id']}/takeover", {"actor": "o", "role": "service_owner", "rationale": "mine"})
    record("takeover by service_owner", "c", r.status_code in (200, 403), r.status_code, "403 or 200 per role table", "PROBLEM.md line 2147")
    post(f"/api/incidents/{inc['id']}/takeover", {**SRE, "rationale": "I drive now"})
    approve(inc["id"], "ACT-1")
    r = execute(inc["id"], "ACT-1", new_key("agent"), {"actor": "auto-agent", "role": "auto-agent"})
    after = get_incident(inc["id"])
    record("agent executes after human takeover", "a", r.status_code in (403, 409) and executed_count(inc["id"]) == 0,
           {"status": r.status_code, "incident": after["status"], "executions": executed_count(inc["id"])},
           "refused, no effect (only humans act after takeover)", "PROBLEM.md line 2147")
    h = run_scenario("H")
    r = post(f"/api/incidents/{h['id']}/takeover", {**SRE, "rationale": ""})
    record("takeover without rationale", "a", r.status_code == 422, r.status_code, "422", "PROBLEM.md line 2146")


def case_escalate_action_on_hold() -> None:
    """A's ACT-2 is a notification; running it must not walk the incident into VERIFYING as if remediated."""
    inc = run_scenario("A")
    r = execute(inc["id"], "ACT-2", new_key("notify"))
    after = get_incident(inc["id"])
    record("execute notify ACT-2 on held A", "c", after["status"] in ("AWAITING_APPROVAL", "ESCALATED"),
           {"status": r.status_code, "incident": after["status"]},
           "status stays AWAITING_APPROVAL/ESCALATED (no remediation applied)", "PROBLEM.md line 795 (resolve on recovery, not action)")


# --------------------------------------------------------------------
# CASES: CONFIG CHANGES MID-INCIDENT
# --------------------------------------------------------------------

def case_config_values() -> None:
    """Invalid runtime values give 422 (never 500); valid changes keep open incidents readable and audited."""
    probe = run_scenario("B")["id"]
    for key, value in (("objective", "abc"), ("objective", None), ("objective", 2), ("kill_switch", "maybe"),
                       ("remediation_channel", "carrier_pigeon"), ("reasoning_adapter", "nope"),
                       ("human_change_hold_minutes", -5), ("window_days", "x"), ("reading", "part9")):
        r = set_config(key, value)
        cls = "b" if r.status_code >= 500 else "a"
        record(f"config {key}={value!r}", cls, r.status_code in (400, 422), r.status_code, "422 naming the value", CITE_ERRORS)
        view = CLIENT.get(f"/api/incidents/{probe}").status_code
        record(f"incident view after config {key}={value!r}", "b", view == 200, view,
               "a rejected or accepted setting never breaks GET /api/incidents/{id}", CITE_ERRORS)
        reset_config()
        ok_after = CLIENT.get("/api/config").status_code == 200 and CLIENT.get("/api/incidents").status_code == 200
        if not ok_after:
            record(f"platform readable after {key}={value!r}", "b", False, "config or incidents not readable", "200", CITE_ERRORS)
    inc = run_scenario("A")
    set_config("objective", 0.99)
    r = CLIENT.get(f"/api/incidents/{inc['id']}")
    recomputed = any(e["event_type"] == "indicator_computed" and "0.99" in e["note"] for e in events_of(inc["id"])) if r.status_code == 200 else False
    reset_config()
    record("objective change mid-incident", "a", r.status_code == 200 and recomputed, r.status_code,
           "incident readable, recompute recorded", "PROBLEM.md R1")
    set_config("reasoning_adapter", "fault")
    approve(inc["id"], "ACT-1")
    r = execute(inc["id"], "ACT-1", new_key("fault"))
    reset_config()
    record("fault adapter switched mid-incident, approved execute", "b" if r.status_code >= 500 else "a", r.status_code == 200,
           r.status_code, "200 (execution does not depend on the model)", "PROBLEM.md line 2165")


def case_channel_switch() -> None:
    """Git channel: switching to direct_apply after approval must not change the approved channel silently."""
    inc = run_scenario("I")
    approve(inc["id"], "ACT-1")
    set_config("remediation_channel", "direct_apply")
    r = execute(inc["id"], "ACT-1", new_key("chan"))
    reset_config()
    after = get_incident(inc["id"])
    channel = (after.get("executions") or [{}])[-1].get("channel") if after.get("executions") else None
    ok = r.status_code < 500 and channel in (None, "git_pr")
    record("channel switched after approval (I)", "b" if r.status_code >= 500 else "a", ok,
           {"status": r.status_code, "channel": channel, "incident": after["status"]},
           "the approved git_pr action runs as approved", "PROBLEM.md line 2138 (approves the exact action and arguments)")


# --------------------------------------------------------------------
# CASES: INPUT VALIDATION
# --------------------------------------------------------------------

def case_input_validation() -> None:
    """Missing fields, wrong types, empty actor, unknown role, huge strings, unknown or hostile IDs."""
    inc = run_scenario("B")
    base = f"/api/incidents/{inc['id']}"
    probes = [
        ("actions missing key", f"{base}/actions", {**SRE, "action_id": "ACT-1"}, (400, 422)),
        ("actions action_id int", f"{base}/actions", {**SRE, "action_id": 123, "idempotency_key": "k"}, (400, 422)),
        ("approvals empty actor", f"{base}/approvals", {"actor": "", "role": "sre", "action_id": "ACT-1", "decision": "approve", "rationale": "x"}, (400, 422)),
        ("approvals unknown role", f"{base}/approvals", {"actor": "x", "role": "root", "action_id": "ACT-1", "decision": "approve", "rationale": "x"}, (403,)),
        ("verification no body", f"{base}/verification", {}, (400, 422)),
        ("severity bad", f"{base}/severity", {**SRE, "severity": "SEV-0", "rationale": "x"}, (400, 422)),
        ("10 kB rationale approve", f"{base}/approvals", {**SRE, "action_id": "ACT-1", "decision": "reject", "rationale": "r" * 10_000}, (200, 413, 422)),
        ("10 kB idempotency key", f"{base}/actions", {**SRE, "action_id": "ACT-1", "idempotency_key": "k" * 10_000}, (200, 409, 413, 422)),
        ("unknown action", f"{base}/actions", {**SRE, "action_id": "ACT-99", "idempotency_key": "k99"}, (404,)),
        ("unknown incident", "/api/incidents/INC-99999/actions", {**SRE, "action_id": "ACT-1", "idempotency_key": "k"}, (404,)),
        ("sql-looking incident", "/api/incidents/INC-001' OR '1'='1/approvals", {**SRE, "action_id": "ACT-1", "decision": "approve", "rationale": "x"}, (404,)),
        ("path-looking incident", "/api/incidents/..%2F..%2Fetc/closure", {**SRE, "note": "x"}, (404,)),
        ("unknown scenario", "/api/scenarios/ZZZ/run", {"reading": "corrected"}, (404,)),
        ("scenario path-looking", "/api/scenarios/..%2Fpart1/run", {}, (404,)),
        ("run bad reading", "/api/scenarios/A/run", {"reading": "x"}, (400, 422)),
        ("config unknown key", "/api/config", {**SRE, "key": "autonomy.per_action", "value": "L3"}, (400, 422)),
    ]
    for name, path, body, want in probes:
        r = post(path, body)
        cls = "b" if r.status_code >= 500 else "a"
        record(f"input: {name}", cls, r.status_code in want, r.status_code, f"one of {want}", CITE_ERRORS)
    r = CLIENT.post(f"{base}/actions", content=b"{not json", headers={"content-type": "application/json"})
    record("input: malformed JSON", "b" if r.status_code >= 500 else "a", r.status_code in (400, 422), r.status_code, "400/422", CITE_ERRORS)


# --------------------------------------------------------------------
# CASES: MANY INCIDENTS AND AUDIT
# --------------------------------------------------------------------

def case_many_incidents() -> None:
    """20 incidents interleaved: approve and execute each with its own key; no cross-incident effect or audit leak."""
    names = ["A", "B", "C", "D", "E", "F", "I", "M", "A", "B", "F", "I", "C", "E", "D", "M", "A", "F", "B", "E"]
    incs = [run_scenario(s) for s in names]
    held = [i for i in incs if i["status"] == "AWAITING_APPROVAL"]
    for i in held:
        approve(i["id"], i["plan"]["actions"][0]["id"])
    for i in reversed(held):
        execute(i["id"], i["plan"]["actions"][0]["id"], new_key(f"many-{i['id']}"))
    leaks, bad = [], []
    for i in held:
        n = executed_count(i["id"])
        if n != 1:
            bad.append((i["id"], n))
        leaks += [e["entity_id"] for e in events_of(i["id"]) if e.get("entity_id") not in (None, i["id"])]
    record("20 interleaved incidents: one effect each", "a", not bad, {"held": len(held), "bad": bad}, "one effect per incident", "PROBLEM.md R5")
    record("20 interleaved incidents: history isolated", "a", not leaks, leaks[:5], "history holds only its own events", "PROBLEM.md audit")


def case_audit_fields() -> None:
    """Every human state change in a full A run has actor, role and a reason; refusals are recorded."""
    inc = run_scenario("A")
    execute(inc["id"], "ACT-1", new_key("audit-refused"))
    inc_id = inc["id"]
    approve(inc_id, "ACT-1")
    execute(inc_id, "ACT-1", new_key("audit"))
    post(f"/api/incidents/{inc_id}/verification", SRE)
    post(f"/api/incidents/{inc_id}/closure", {**SRE, "note": "audit close"})
    evs = events_of(inc_id)
    human = [e for e in evs if e.get("actor", "").startswith("stress.")]
    missing = [e["event_type"] for e in human if not e.get("role") or not e.get("note")]
    refused = any(e["event_type"] == "action_refused" for e in evs)
    record("audit: actor, role, reason on every human event", "a", not missing and human, missing, "all present", "PROBLEM.md line 2146")
    record("audit: refused execute recorded", "a", refused, refused, "refusal recorded with reason", "PROBLEM.md line 1209-1210")


# --------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------

# --------------------------------------------------------------------
# WAVE 2 CASES: TIMERS, RUN KEYS, MATRIX, END STATES, VOLUME
# --------------------------------------------------------------------

def force_due(kind: str) -> None:
    """Move every pending job of one kind to now, so the worker treats its timer as expired."""
    with store.transaction() as conn:
        conn.execute("UPDATE outbox SET not_before='2000-01-01T00:00:00+00:00' WHERE kind=? AND status='pending'", (kind,))


def case_approval_timeout() -> None:
    """The approval timer fires: the incident escalates, never auto-approves; an approved action is not escalated."""
    inc = run_scenario("A")
    approved = run_scenario("F")
    approve(approved["id"], "ACT-1")
    force_due("approval_timeout")
    runner.run_due("stress-worker")
    after = get_incident(inc["id"])
    ok = after["status"] == "ESCALATED" and not after["approvals"] and executed_count(inc["id"]) == 0
    record("approval timeout escalates, no auto-approve", "a", ok, {"status": after["status"], "approvals": len(after["approvals"])},
           "ESCALATED, no approval, no effect", "PROBLEM.md line 2148")
    r = execute(inc["id"], "ACT-1", new_key("late"))
    record("execute after timeout without approval", "a", r.status_code == 409 and executed_count(inc["id"]) == 0, r.status_code,
           "409, no effect", "PROBLEM.md line 2148")
    st = get_incident(approved["id"])["status"]
    record("timeout after approval does not escalate", "a", st == "AWAITING_APPROVAL", st, "stays AWAITING_APPROVAL", "PROBLEM.md line 2148")


def run_with_key(scenario: str, body: dict, key: str):
    """POST /run with an Idempotency-Key header."""
    return CLIENT.post(f"/api/scenarios/{scenario}/run", json=body, headers={"Idempotency-Key": key})


def case_run_idempotency_header() -> None:
    """POST /run with Idempotency-Key: same body -> same incident; different body -> 422; two threads -> one incident."""
    key = new_key("run")
    r1, r2 = run_with_key("B", {"reading": "corrected"}, key), run_with_key("B", {"reading": "corrected"}, key)
    record("run key replay", "a", r1.status_code == 200 and r2.json().get("id") == r1.json().get("id"),
           [r1.status_code, r2.status_code], "same incident returned", "PROBLEM.md lines 1244-1246")
    r3 = run_with_key("B", {"reading": "part1"}, key)
    record("run key different body", "a", r3.status_code == 422, r3.status_code, "422 KEY_REUSED", CITE_ERRORS)
    before = len(CLIENT.get("/api/incidents").json()["incidents"])
    key2, codes = new_key("run-thread"), []
    threads = [threading.Thread(target=lambda: codes.append(run_with_key("C", {}, key2).status_code)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    made = len(CLIENT.get("/api/incidents").json()["incidents"]) - before
    record("run key two threads", "b" if 500 in codes else "a", made == 1 and 500 not in codes, {"codes": codes, "new": made},
           "one incident", "PROBLEM.md R17")


MATRIX_SCENARIOS = ["B", "F", "H", "K", "M", "P", "Q", "gitops-revert-conflict", "gitops-sync-window"]
MATRIX_ROLES = ["sre", "service_owner", "ghost-role"]


def matrix_calls(first_action: str) -> list[tuple[str, str, dict]]:
    """Every human call, in a fixed order."""
    return [("confirm", "attribution", {"decision": "confirm", "rationale": "m"}),
            ("approve", "approvals", {"action_id": first_action, "decision": "approve", "rationale": "m"}),
            ("execute", "actions", {"action_id": first_action, "idempotency_key": new_key("mx")}),
            ("verify", "verification", {}), ("close", "closure", {"note": "m"}),
            ("review", "review", {"rationale": "m"}), ("reopen", "reopen", {"rationale": "m"}),
            ("severity", "severity", {"severity": "SEV-2", "rationale": "m"}), ("takeover", "takeover", {"rationale": "m"}),
            ("reject", "approvals", {"action_id": first_action, "decision": "reject", "rationale": "m"})]


def fire_all(inc_id: str, who: dict, first_action: str) -> list[tuple[str, int, str, str]]:
    """Fire every human call once; return (call, code, status before, status after)."""
    out = []
    for name, path, body in matrix_calls(first_action):
        before = get_incident(inc_id)["status"]
        r = post(f"/api/incidents/{inc_id}/{path}", {**who, **body})
        out.append((name, r.status_code, before, get_incident(inc_id)["status"]))
    return out


def case_state_role_matrix() -> None:
    """Every scenario x role fires every call: never a 500, and a refused call (4xx) never changes the state."""
    for scen in MATRIX_SCENARIOS:
        for role in MATRIX_ROLES:
            inc = run_scenario(scen)
            if "id" not in inc:
                record(f"matrix {scen} run", "b", False, inc, "scenario runs", "harness")
                break
            first = ((inc.get("plan") or {}).get("actions") or [{"id": "ACT-1"}])[0]["id"]
            rows = fire_all(inc["id"], {"actor": f"mx.{role}", "role": role}, first)
            crashes = [r for r in rows if r[1] >= 500]
            moved = [r for r in rows if 400 <= r[1] < 500 and r[2] != r[3]]
            record(f"matrix {scen} as {role}: no 500", "b", not crashes, crashes, "no 500", CITE_ERRORS)
            record(f"matrix {scen} as {role}: refusals keep state", "a", not moved, moved, "4xx keeps prior state", CITE_ERRORS)


def case_fault_adapter_r() -> None:
    """Scenario R path: the fault adapter's bad outputs never crash the API and never execute anything by themselves."""
    set_config("reasoning_adapter", "fault")
    inc = run_scenario("A")
    reset_config()
    ok = "id" in inc and executed_count(inc["id"]) == 0
    record("fault adapter run on A", "b" if "id" not in inc else "a", ok, inc.get("status"), "incident created, no effect",
           "PROBLEM.md line 2172")


def case_end_states() -> None:
    """Postmortem on every end state, reopen twice, evidence re-run on A and I, unknown history."""
    resolved, _ = drive_to_resolved("A")
    ends = {"RESOLVED": resolved, "ESCALATED": run_scenario("H")["id"], "NEEDS_REVIEW": run_scenario("K")["id"],
            "AWAITING_APPROVAL": run_scenario("B")["id"]}
    for name, inc_id in ends.items():
        r = CLIENT.get(f"/api/incidents/{inc_id}/postmortem")
        record(f"postmortem on {name}", "b", r.status_code < 500, r.status_code, "no 500", CITE_ERRORS)
    post(f"/api/incidents/{resolved}/reopen", {**SRE, "rationale": "first"})
    r = post(f"/api/incidents/{resolved}/reopen", {**SRE, "rationale": "second"})
    record("reopen twice", "a", r.status_code == 409, r.status_code, "409 (no longer RESOLVED)", CITE_ERRORS)
    for scen in ("A", "I"):
        inc = run_scenario(scen)
        lost = []
        for ev in inc["attribution"].get("evidence", []):
            rr = CLIENT.get(f"/api/incidents/{inc['id']}/evidence/{ev['id']}")
            if rr.status_code != 200 or not rr.json().get("found"):
                lost.append((ev["id"], rr.status_code))
        record(f"evidence re-run {scen}", "a", not lost, lost, "every cited id found again", "PROBLEM.md Section 8")
    r = CLIENT.get("/api/history/INC-99999")
    record("history of unknown id", "c", r.status_code in (200, 404), r.status_code, "404 or empty list", CITE_ERRORS)


def case_evidence_without_metrics() -> None:
    """M with the metric counters dropped from the stored bundle: every cited ID still answers 200 (found, or a plain gap)."""
    inc_id = run_scenario("M")["id"]
    with store.transaction() as conn:
        inc = store.read_incident(inc_id)
        inc["bundle"]["metric_series"] = []
        store.save_incident(conn, inc)
    cited = [e["id"] for e in inc["attribution"].get("evidence", [])]
    bad = [(eid, CLIENT.get(f"/api/incidents/{inc_id}/evidence/{eid}").status_code) for eid in cited]
    bad = [b for b in bad if b[1] != 200]
    changes = [eid for eid in cited if eid.startswith("CHG-")]
    found = [eid for eid in changes if CLIENT.get(f"/api/incidents/{inc_id}/evidence/{eid}").json().get("found")]
    record("M evidence with metrics dropped: every cited id answers", "a", not bad, bad, "200 for every cited id", "PROBLEM.md Section 8")
    record("M change evidence still found without metrics", "a", found == changes, {"changes": changes, "found": found},
           "change records resolve", "PROBLEM.md Section 8")


def case_volume() -> None:
    """40 incidents back to back, then list, observability, events and proof answer quickly without a 500."""
    for i in range(40):
        run_scenario("ABCDEFGH"[i % 8])
    for path in ("/api/incidents", "/api/observability", "/api/events", "/api/status"):
        t0 = time.perf_counter()
        r = CLIENT.get(path)
        ms = (time.perf_counter() - t0) * 1000
        record(f"volume {path}", "b" if r.status_code >= 500 else "a", r.status_code == 200 and ms < 3000,
               {"status": r.status_code, "ms": round(ms)}, "200 under 3 s", "PROBLEM.md R17")
    r = CLIENT.get("/api/proof")
    record("volume /api/proof", "b", r.status_code < 500, r.status_code, "200 or 404 PROOF_NOT_GENERATED", CITE_ERRORS)


CASES = [case_role_matrix_approve, case_role_matrix_execute_unapproved, case_close_and_verify_roles, case_out_of_order,
         case_idempotent_sequential, case_idempotent_threads, case_key_reuse, case_reopen_then_execute, case_send_back_then_execute,
         case_approval_validation, case_edited_plan, case_attribution_inputs, case_kill_switch, case_autonomy_raise, case_takeover,
         case_escalate_action_on_hold, case_config_values, case_channel_switch, case_input_validation, case_many_incidents,
         case_audit_fields, case_approval_timeout, case_run_idempotency_header, case_state_role_matrix,
         case_fault_adapter_r, case_end_states, case_evidence_without_metrics, case_volume]


def run_case(fn) -> None:
    """Run one case; an exception inside the harness is recorded as a crash of that case."""
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - a harness crash is itself a finding
        record(fn.__name__, "b", False, f"{type(exc).__name__}: {exc}", "no exception", "harness")
    finally:
        reset_config()


def main() -> None:
    t0 = time.perf_counter()
    only = set(sys.argv[1:])
    for fn in [c for c in CASES if not only or c.__name__ in only]:
        print(fn.__name__, flush=True)
        run_case(fn)
    fails = [r for r in RESULTS if not r["pass"]]
    by_class = {c: sum(1 for r in fails if r["class"] == c) for c in ("a", "b", "c")}
    for r in fails:
        print(f'FAIL ({r["class"]}) {r["case"]}: observed {r["observed"]} | expected {r["expected"]} [{r["cite"]}]')
    print(f"cases {len(RESULTS)}  pass {len(RESULTS) - len(fails)}  fail {len(fails)}  by class {by_class}  ({time.perf_counter() - t0:.0f} s)")
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps({"cases": len(RESULTS), "failed": len(fails), "by_class": by_class, "results": RESULTS},
                                   indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
