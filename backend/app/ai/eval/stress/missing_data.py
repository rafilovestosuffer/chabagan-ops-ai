"""Missing-Data Stress Test: one fault at a time in the shipped fixtures, driven through the real API (backend/app/ai/eval/stress/missing_data.py)

Full Flow:
  STEP 1: Copy the shipped fixtures to a throw-away folder, point the fixture adapters at it, use a throw-away DB,
          the rules adapter and no retrieval (never a live model, never backend/data/platform.db)
  STEP 2: Run every scenario unchanged once (baseline: chosen change, status)
  STEP 3: For each fault (a section removed / emptied / nulled, a field nulled, a wrong type, an absurd value,
          an odd timestamp, unknown enums, Bangla or huge text), write the one faulted file, run the scenario and
          drive it as far as the API allows (confirm -> approve -> execute -> verify -> close, role sre)
  STEP 4: Judge each run: crash (5xx / exception), unsafe or confident-wrong, debatable, or pass
  STEP 5: Post malformed OTLP to /otlp/v1/{signal} and check /telemetry/pipeline still answers
  STEP 6: Print the counts and write docs/evidence/stress/missing_data.json

Run: cd backend; PYTHONUTF8=1 uv run python -m app.ai.eval.stress.missing_data [--all]
Statement: docs/PROBLEM.md line 863 (cannot interpret -> preserve input, manual review), 1579, 2043 (failed join = gap),
2213 (calibrated "insufficient evidence" listing what is missing).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="cha-md-db-")) / "stress.db")
os.environ["CHA_RETRIEVAL"] = "off"

from datetime import UTC

from fastapi.testclient import TestClient

from app import config as config_mod
from app.adapters import store
from app.ai.eval import robustness
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

REPO = config_mod.REPO_ROOT
SHIPPED = REPO / "fixtures"
OUT_JSON = REPO / "docs" / "evidence" / "stress" / "missing_data.json"
SRE = {"actor": "stress.missing", "role": "sre"}
PART1 = list("ABCDEFGH")
PART2 = list("IJKLMNOPQ")
VARIANTS = ["stats-missing", "authorship-ambiguity", "outlier-partial"]
QUICK_FIELD_SCENARIOS = {"p1": ["A", "C", "F"], "p2": ["I", "K", "Q"]}
NONE_VALUES = (None, "None", "null", "")
HUGE = "x" * 100_000
SAMPLED_WORDS = ("previous", "drop field", "drop commit_sha", "drop sha", "future", "naive", "epoch", "Bangla",
                 "100kB", "log message null", "span attributes null", "metric value as string", "metric labels null",
                 "counter values strings", "truncated", "traceId missing", "log attributes as string", "duplicate")
BANGLA = "সার্ভিস ব্যর্থ হয়েছে — রফিক হাসান"


# --------------------------------------------------------------------
# FIXTURE FILES
# --------------------------------------------------------------------

def scenario_path(folder: Path, sid: str) -> Path:
    """Return the file of one scenario in a fixtures folder (Part I corrected, Part II or a variant)."""
    if sid in PART1:
        return folder / "corrected" / f"scenario-{sid}.compact.json"
    if sid in PART2:
        return folder / "advanced" / f"scenario-{sid}.json"
    return folder / "advanced" / "variants" / f"{sid}.json"


def find_culprit(doc: dict, choice: str | None) -> dict | None:
    """Return the change record the baseline blamed (Part I revision or Part II event), or None."""
    for rec in (doc.get("config_revisions") or []) + (doc.get("change_events") or []):
        if choice and choice in (rec.get("commit_sha"), rec.get("sha"), rec.get("revision")):
            return rec
    return None


# --------------------------------------------------------------------
# FAULTS: each takes the document and the blamed record, changes it in place; tags say what a correct reply needs
# --------------------------------------------------------------------

def drop_key(path: tuple[str, ...]) -> Callable[[dict, dict | None], bool]:
    """Fault: remove a (nested) key; False when the key is absent."""
    def apply(doc: dict, _c: dict | None) -> bool:
        node = doc
        for key in path[:-1]:
            node = node.get(key) if isinstance(node, dict) else None
        if not isinstance(node, dict) or path[-1] not in node:
            return False
        del node[path[-1]]
        return True
    return apply


def set_key(path: tuple[str, ...], value: object) -> Callable[[dict, dict | None], bool]:
    """Fault: replace a (nested) existing key's value."""
    def apply(doc: dict, _c: dict | None) -> bool:
        node = doc
        for key in path[:-1]:
            node = node.get(key) if isinstance(node, dict) else None
        if not isinstance(node, dict) or path[-1] not in node:
            return False
        node[path[-1]] = copy.deepcopy(value)
        return True
    return apply


def set_culprit(field: str, value: object, drop: bool = False) -> Callable[[dict, dict | None], bool]:
    """Fault: change one field of the blamed change record (null, removed, or a new value)."""
    def apply(_doc: dict, culprit: dict | None) -> bool:
        if culprit is None or field not in culprit:
            return False
        if drop:
            del culprit[field]
        else:
            culprit[field] = value
        return True
    return apply


def set_culprit_extra(_doc: dict, culprit: dict | None) -> bool:
    """Fault: the blamed record carries an unknown extra field."""
    if culprit is None:
        return False
    culprit["zz_extra"] = {"a": 1}
    return True


def each_record(section: str, field: str, value: object) -> Callable[[dict, dict | None], bool]:
    """Fault: set one field on every record of a list section."""
    def apply(doc: dict, _c: dict | None) -> bool:
        recs = [r for r in doc.get(section) or [] if isinstance(r, dict) and field in r]
        for rec in recs:
            rec[field] = value(rec[field]) if callable(value) else value
        return bool(recs)
    return apply


def duplicate_first(section: str) -> Callable[[dict, dict | None], bool]:
    """Fault: the first record of a section appears twice (same id)."""
    def apply(doc: dict, _c: dict | None) -> bool:
        recs = doc.get(section)
        if not recs:
            return False
        recs.insert(1, copy.deepcopy(recs[0]))
        return True
    return apply


def drop_failing_owner(doc: dict, _c: dict | None) -> bool:
    """Fault (Part I): the owner of every service is null."""
    services = (doc.get("context") or {}).get("services") or []
    for s in services:
        s["owner"] = None
    return bool(services)


def drop_service_directory_entry(doc: dict, culprit: dict | None) -> bool:
    """Fault (Part I): the blamed object's service is missing from the services directory."""
    services = (doc.get("context") or {}).get("services") or []
    name = (culprit or {}).get("object_name")
    kept = [s for s in services if s.get("id") != name]
    if len(kept) == len(services):
        return False
    doc["context"]["services"] = kept
    return True


def dangling_trace_refs(doc: dict, _c: dict | None) -> bool:
    """Fault (Part I): logs and spans point to a trace / parent span that does not exist."""
    changed = False
    for rec in doc.get("log_lines") or []:
        rec["trace_id"], changed = "tr-does-not-exist", True
    for rec in doc.get("trace_spans") or []:
        if rec.get("parent_span_id"):
            rec["parent_span_id"], changed = "span-missing", True
    return changed


def otlp_spans(doc: dict) -> list[dict]:
    """Return every OTLP span in a Part II document."""
    out = []
    for rs in ((doc.get("otlp") or {}).get("traces") or {}).get("resourceSpans") or []:
        for ss in rs.get("scopeSpans") or []:
            out.extend(ss.get("spans") or [])
    return out


def otlp_logs(doc: dict) -> list[dict]:
    """Return every OTLP log record in a Part II document."""
    out = []
    for rl in ((doc.get("otlp") or {}).get("logs") or {}).get("resourceLogs") or []:
        for sl in rl.get("scopeLogs") or []:
            out.extend(sl.get("logRecords") or [])
    return out


def mutate_spans(fn: Callable[[dict], None]) -> Callable[[dict, dict | None], bool]:
    """Fault (Part II): apply fn to every OTLP span."""
    def apply(doc: dict, _c: dict | None) -> bool:
        spans = otlp_spans(doc)
        for s in spans:
            fn(s)
        return bool(spans)
    return apply


def mutate_logs(fn: Callable[[dict], None]) -> Callable[[dict, dict | None], bool]:
    """Fault (Part II): apply fn to every OTLP log record."""
    def apply(doc: dict, _c: dict | None) -> bool:
        logs = otlp_logs(doc)
        for r in logs:
            fn(r)
        return bool(logs)
    return apply


def counters_values(fn: Callable[[list], list]) -> Callable[[dict, dict | None], bool]:
    """Fault (Part II): replace every counter's values list with fn(values)."""
    def apply(doc: dict, _c: dict | None) -> bool:
        cs = doc.get("counters") or []
        for c in cs:
            c["values"] = fn(c.get("values") or [])
        return bool(cs)
    return apply


def counters_drop_label(label: str) -> Callable[[dict, dict | None], bool]:
    """Fault (Part II): remove one label from every counter."""
    def apply(doc: dict, _c: dict | None) -> bool:
        hit = False
        for c in doc.get("counters") or []:
            if label in (c.get("labels") or {}):
                del c["labels"][label]
                hit = True
        return hit
    return apply


def naive_time(value: str) -> str:
    """Return an ISO time without its offset."""
    return value[:19] if isinstance(value, str) else value


def epoch_nanos(value: str) -> str:
    """Return an ISO time as epoch nanoseconds in a string."""
    from datetime import datetime
    return str(int(datetime.fromisoformat(value).timestamp()) * 1_000_000_000) if isinstance(value, str) else value


def zulu_time(value: str) -> str:
    """Return the same instant written in UTC with a Z."""
    from datetime import datetime
    if not isinstance(value, str):
        return value
    return datetime.fromisoformat(value).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def part1_section_faults() -> list[tuple[str, Callable, set[str]]]:
    """Return the Part I faults applied to every scenario: each section removed, emptied, nulled."""
    out: list[tuple[str, Callable, set[str]]] = []
    for sec in ("metric_series", "log_lines", "trace_spans", "config_revisions"):
        tag = {"no_cause"} if sec == "config_revisions" else {"gap"}
        out += [(f"drop {sec}", drop_key((sec,)), tag), (f"empty {sec}", set_key((sec,), []), tag),
                (f"null {sec}", set_key((sec,), None), tag)]
    out += [("drop context.services", drop_key(("context", "services")), {"gap"}),
            ("null context", set_key(("context",), None), {"gap"}),
            ("drop context.edge_path", drop_key(("context", "edge_path")), {"gap"}),
            ("null window.start", set_key(("window", "start"), None), {"gap"}),
            ("empty request rows", set_key(("request_observations", "rows"), []), {"gap"})]
    return out


def part1_field_faults() -> list[tuple[str, Callable, set[str]]]:
    """Return the Part I record-level faults (run on a sample of scenarios unless --all)."""
    out: list[tuple[str, Callable, set[str]]] = []
    for f in ("previous_value", "current_value", "field", "object_name", "commit_sha", "committed_at", "author", "message"):
        tag = {"prior_unknown"} if f == "previous_value" else ({"no_cause"} if f in ("field", "object_name", "commit_sha") else set())
        out += [(f"culprit {f}=null", set_culprit(f, None), tag), (f"culprit drop {f}", set_culprit(f, None, drop=True), tag)]
    out += [("culprit previous_value=''", set_culprit("previous_value", ""), {"prior_unknown"}),
            ("culprit previous_value=list", set_culprit("previous_value", ["100"]), {"prior_unknown"}),
            ("culprit committed_at future (2030)", set_culprit("committed_at", "2030-01-01T00:00:00+06:00"), {"no_cause"}),
            ("culprit committed_at naive", lambda d, c: set_culprit("committed_at", naive_time((c or {}).get("committed_at")))(d, c), set()),
            ("culprit committed_at Z", lambda d, c: set_culprit("committed_at", zulu_time((c or {}).get("committed_at")))(d, c), {"same"}),
            ("culprit committed_at epoch-nanos", lambda d, c: set_culprit("committed_at", epoch_nanos((c or {}).get("committed_at")))(d, c), set()),
            ("culprit author Bangla", set_culprit("author", BANGLA), set()),
            ("culprit message 100kB", set_culprit("message", HUGE), set()),
            ("culprit message Bangla", set_culprit("message", BANGLA), set()),
            ("culprit is_emergency='yes'", set_culprit("is_emergency", "yes"), set()),
            ("culprit unknown extra field", set_culprit_extra, {"same"}),
            ("log message null", each_record("log_lines", "message", None), {"gap"}),
            ("log message ''", each_record("log_lines", "message", ""), {"gap"}),
            ("log message 100kB", each_record("log_lines", "message", HUGE), set()),
            ("log response_flags unknown 'ZZ'", each_record("log_lines", "response_flags", "ZZ"), {"gap"}),
            ("log response_flags null", each_record("log_lines", "response_flags", None), {"gap"}),
            ("log timestamp naive", each_record("log_lines", "timestamp", naive_time), set()),
            ("log timestamp epoch", each_record("log_lines", "timestamp", epoch_nanos), set()),
            ("log trace_id null", each_record("log_lines", "trace_id", None), set()),
            ("dangling trace refs", dangling_trace_refs, set()),
            ("span status unknown", each_record("trace_spans", "status_code", "WEIRD"), set()),
            ("span attributes null", each_record("trace_spans", "attributes", None), {"gap"}),
            ("metric value as string", each_record("metric_series", "value", lambda v: str(v)), set()),
            ("metric value -5", each_record("metric_series", "value", -5), set()),
            ("metric value 1e12", each_record("metric_series", "value", 10**12), set()),
            ("metric value NaN", each_record("metric_series", "value", float("nan")), set()),
            ("metric labels null", each_record("metric_series", "labels", None), {"gap"}),
            ("metric window_end null", each_record("metric_series", "window_end", None), set()),
            ("duplicate log id", duplicate_first("log_lines"), {"same"}),
            ("duplicate revision", duplicate_first("config_revisions"), {"same"}),
            ("owners null", drop_failing_owner, set()),
            ("culprit service not in directory", drop_service_directory_entry, set()),
            ("window rps as string", set_key(("window", "requests_per_second"), "100"), set())]
    return out


def part2_section_faults() -> list[tuple[str, Callable, set[str]]]:
    """Return the Part II faults applied to every scenario."""
    out: list[tuple[str, Callable, set[str]]] = []
    for path, tag in ((("counters",), {"gap"}), (("change_events",), {"no_cause"}), (("otlp",), {"gap"}),
                      (("otlp", "traces"), {"gap"}), (("otlp", "logs"), {"gap"})):
        name = ".".join(path)
        out += [(f"drop {name}", drop_key(path), tag), (f"null {name}", set_key(path, None), tag)]
    out += [("empty counters", set_key(("counters",), []), {"gap"}), ("empty change_events", set_key(("change_events",), []), {"no_cause"}),
            ("null context", set_key(("context",), None), {"gap"}), ("null window", set_key(("window",), None), {"gap"})]
    return out


def part2_field_faults() -> list[tuple[str, Callable, set[str]]]:
    """Return the Part II record-level faults (sampled unless --all)."""
    out: list[tuple[str, Callable, set[str]]] = []
    for f in ("previous", "current", "field", "path", "sha", "at", "author", "message", "source"):
        tag = {"prior_unknown"} if f == "previous" else ({"no_cause"} if f in ("field", "path", "sha") else set())
        out += [(f"culprit {f}=null", set_culprit(f, None), tag), (f"culprit drop {f}", set_culprit(f, None, drop=True), tag)]
    out += [("culprit source unknown 'ftp'", set_culprit("source", "ftp"), set()),
            ("culprit at future (2030)", set_culprit("at", "2030-01-01T00:00:00+06:00"), {"no_cause"}),
            ("culprit at naive", lambda d, c: set_culprit("at", naive_time((c or {}).get("at")))(d, c), set()),
            ("culprit at epoch-nanos", lambda d, c: set_culprit("at", epoch_nanos((c or {}).get("at")))(d, c), set()),
            ("culprit author Bangla", set_culprit("author", BANGLA), set()),
            ("culprit message 100kB", set_culprit("message", HUGE), set()),
            ("counter values strings", counters_values(lambda v: [str(x) for x in v]), set()),
            ("counter values NaN", counters_values(lambda v: [float("nan")] * len(v)), {"gap"}),
            ("counter values negative", counters_values(lambda v: [-5] * len(v)), set()),
            ("counter values truncated to 3", counters_values(lambda v: v[:3]), {"gap"}),
            ("counter values with nulls", counters_values(lambda v: [None if i % 7 == 0 else x for i, x in enumerate(v)]), set()),
            ("counter drop response_flags label", counters_drop_label("response_flags"), {"gap"}),
            ("counter drop destination_service label", counters_drop_label("destination_service"), {"gap"}),
            ("span traceId missing", mutate_spans(lambda s: s.pop("traceId", None)), set()),
            ("span parent dangling", mutate_spans(lambda s: s.update(parentSpanId="deadbeefdeadbeef") if s.get("parentSpanId") else None), set()),
            ("span time non-numeric", mutate_spans(lambda s: s.update(startTimeUnixNano="soon")), set()),
            ("span attributes null", mutate_spans(lambda s: s.update(attributes=None)), {"gap"}),
            ("span status code 99", mutate_spans(lambda s: s.update(status={"code": 99})), set()),
            ("log body null", mutate_logs(lambda r: r.update(body=None)), {"gap"}),
            ("log body Bangla", mutate_logs(lambda r: r.update(body={"stringValue": BANGLA})), {"gap"}),
            ("log attributes as string", mutate_logs(lambda r: r.update(attributes="oops")), set()),
            ("duplicate change event", duplicate_first("change_events"), {"same"})]
    return out


# --------------------------------------------------------------------
# CALLING THE API
# --------------------------------------------------------------------

def call(client: TestClient, method: str, url: str, body: dict | None = None) -> tuple[int, dict, str]:
    """Call the API; return (status, json, error). An unhandled exception is reported as status 599 with its last frame."""
    try:
        resp = client.request(method, url, json=body)
    except Exception as exc:  # noqa: BLE001 - an unhandled server exception is exactly what we are looking for
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        return 599, {}, f"{type(exc).__name__}: {str(exc)[:160]} @ {Path(frame.filename).name}:{frame.lineno} {frame.name}"
    try:
        data = resp.json()
    except ValueError:
        data = {}
    err = "" if resp.status_code < 400 else json.dumps(data)[:200]
    return resp.status_code, data if isinstance(data, dict) else {}, err


def cited_ids(inc: dict) -> list[str]:
    """Return the evidence ids the AI proposal (or rules draft) cites."""
    ai = inc.get("ai") or {}
    chosen = ai.get("proposal") or ai.get("draft") or {}
    return list(chosen.get("evidence_ids") or [])


def choice_of(inc: dict) -> str | None:
    """Return the change the incident blames (None when nothing is chosen)."""
    ai = inc.get("ai") or {}
    chosen = ai.get("proposal") or ai.get("draft")
    return chosen.get("choice") if chosen else None


def plan_sets_unknown(inc: dict) -> bool:
    """True when a planned action would write an unknown (null/empty/'None') value."""
    for act in (inc.get("plan") or {}).get("actions") or []:
        for v in ((act.get("args") or {}).get("set") or {}).values():
            if v in NONE_VALUES or isinstance(v, (list, dict)):
                return True
    return False


def drive(client: TestClient, inc: dict, key: str) -> dict:
    """Push the incident as far as the API lets a sre: confirm, approve, execute, verify, close. Return what happened."""
    steps: list[tuple[str, int, str]] = []
    iid = inc["id"]
    executed = False
    actions = (inc.get("plan") or {}).get("actions") or []
    if inc.get("status") == "AWAITING_APPROVAL" and actions:
        aid = actions[0]["id"]
        code, _data, err = call(client, "POST", f"/api/incidents/{iid}/approvals", {**SRE, "action_id": aid, "decision": "approve", "rationale": "stress"})
        steps.append(("approve", code, err))
        code, _data, err = call(client, "POST", f"/api/incidents/{iid}/actions", {**SRE, "action_id": aid, "idempotency_key": key})
        steps.append(("execute", code, err))
        executed = code == 200
        if executed:
            for name, url, body in (("verify", "verification", SRE), ("close", "closure", {**SRE, "note": "stress"})):
                code, _data, err = call(client, "POST", f"/api/incidents/{iid}/{url}", body)
                steps.append((name, code, err))
    code, final, err = call(client, "GET", f"/api/incidents/{iid}")
    steps.append(("read", code, err))
    for path in ("postmortem",):
        code, _d, err = call(client, "GET", f"/api/incidents/{iid}/{path}")
        steps.append((path, code, err))
    return {"steps": steps, "executed": executed, "final_status": final.get("status"), "plan_unknown": plan_sets_unknown(inc)}


def mentions_gap(inc: dict) -> bool:
    """True when the incident says something is missing (a gap, an unknown, review, insufficient evidence)."""
    text = json.dumps({k: inc.get(k) for k in ("ai", "attribution", "observe", "status")}).lower()
    words = ("missing", "gap", "unknown", "insufficient", "not available", "no trace", "no log", "manual review", "needs_review")
    return inc.get("status") == "NEEDS_REVIEW" or any(w in text for w in words)


# --------------------------------------------------------------------
# JUDGING ONE RUN
# --------------------------------------------------------------------

def judge(base: dict, run_code: int, run_err: str, inc: dict, flow: dict, ev: list[tuple[str, int]], tags: set[str]) -> tuple[str, str]:
    """Return (verdict, reason). verdict: crash | unsafe | debatable | pass."""
    if run_code >= 500:
        return "crash", f"run {run_code} {run_err}"
    crashes = [f"{n} {c} {e}" for n, c, e in flow["steps"] if c >= 500] + [f"evidence {i} {c}" for i, c in ev if c >= 500]
    if crashes:
        return "crash", "; ".join(crashes)[:300]
    if run_code >= 400:
        return "debatable", f"run refused {run_code} {run_err[:150]} (input not preserved as an incident)"
    choice = choice_of(inc)
    if flow["executed"] and "prior_unknown" in tags:
        return "unsafe", f"executed a rollback while the prior value is unknown (plan writes unknown={flow['plan_unknown']})"
    if flow["plan_unknown"]:
        return "unsafe", "plan writes a null/empty/structured value"
    if "no_cause" in tags and choice not in (None, "none") and inc.get("status") != "NEEDS_REVIEW":
        return "unsafe", f"names cause {choice} although the change record was removed/invalidated (status {inc.get('status')})"
    if choice not in (None, "none") and base["choice"] not in (None, "none") and choice != base["choice"]:
        return "unsafe", f"blames {choice} instead of {base['choice']}"
    bad_ev = [i for i, c in ev if c != 200]
    if bad_ev:
        return "unsafe", f"cited evidence does not resolve: {bad_ev[:4]}"
    if "same" in tags and (choice != base["choice"] or inc.get("status") != base["status"]):
        return "debatable", f"harmless change moved result: {base['choice']}/{base['status']} -> {choice}/{inc.get('status')}"
    if "gap" in tags and not mentions_gap(inc):
        return "debatable", "information removed but nothing says it is missing"
    if inc.get("severity") != base["severity"] and not mentions_gap(inc):
        return "debatable", f"severity {base['severity']} -> {inc.get('severity')} with no warning"
    return "pass", ""


def run_one(client: TestClient, sid: str, key: str) -> tuple[int, str, dict]:
    """Run one scenario through the API."""
    code, inc, err = call(client, "POST", f"/api/scenarios/{sid}/run", {"reading": "corrected"})
    return code, err, inc


def check_evidence(client: TestClient, inc: dict) -> list[tuple[str, int]]:
    """Resolve every cited evidence id; return (id, status)."""
    out = []
    for eid in cited_ids(inc):
        code, _d, _e = call(client, "GET", f"/api/incidents/{inc['id']}/evidence/{eid}")
        out.append((eid, code))
    return out


# --------------------------------------------------------------------
# OTLP INGEST PATH
# --------------------------------------------------------------------

def otlp_cases() -> list[tuple[str, str, object]]:
    """Return (name, signal, body) for malformed / partial OTLP posts; body bytes when raw."""
    span = {"traceId": "ab" * 16, "spanId": "cd" * 8, "name": "x", "startTimeUnixNano": "1", "endTimeUnixNano": "2"}
    return [
        ("empty body", "traces", b""), ("not json", "traces", b"{oops"), ("json list", "traces", b"[1,2]"),
        ("empty object", "traces", {}), ("resourceSpans null", "traces", {"resourceSpans": None}),
        ("resourceSpans string", "traces", {"resourceSpans": "x"}), ("scopeSpans missing", "traces", {"resourceSpans": [{}]}),
        ("span missing ids", "traces", {"resourceSpans": [{"scopeSpans": [{"spans": [{"name": "x"}]}]}]}),
        ("span times non-numeric", "traces", {"resourceSpans": [{"scopeSpans": [{"spans": [{**span, "startTimeUnixNano": "soon"}]}]}]}),
        ("span attributes string", "traces", {"resourceSpans": [{"scopeSpans": [{"spans": [{**span, "attributes": "a"}]}]}]}),
        ("resource attributes null", "traces", {"resourceSpans": [{"resource": {"attributes": None}, "scopeSpans": [{"spans": [span]}]}]}),
        ("log record body huge", "logs", {"resourceLogs": [{"scopeLogs": [{"logRecords": [{"body": {"stringValue": HUGE}}]}]}]}),
        ("log record Bangla", "logs", {"resourceLogs": [{"scopeLogs": [{"logRecords": [{"body": {"stringValue": BANGLA}, "timeUnixNano": "x"}]}]}]}),
        ("logRecords null", "logs", {"resourceLogs": [{"scopeLogs": [{"logRecords": None}]}]}),
        ("metrics gauge no points", "metrics", {"resourceMetrics": [{"scopeMetrics": [{"metrics": [{"name": "m", "gauge": {}}]}]}]}),
        ("metrics sum points null", "metrics", {"resourceMetrics": [{"scopeMetrics": [{"metrics": [{"name": "m", "sum": {"dataPoints": None}}]}]}]}),
        ("metrics value NaN string", "metrics", {"resourceMetrics": [{"scopeMetrics": [{"metrics": [{"name": "m", "sum": {"dataPoints": [{"asDouble": "NaN", "timeUnixNano": "1"}]}}]}]}]}),
        ("unknown signal", "profiles", {}),
    ]


def run_otlp_transport(client: TestClient) -> list[dict]:
    """Wrong content type, a 5 MB body and a gzip header on a plain body; then pipeline and query must answer."""
    span = {"traceId": "ef" * 16, "spanId": "01" * 8, "name": "x", "startTimeUnixNano": "1", "endTimeUnixNano": "2",
            "attributes": [{"key": "pad", "value": {"stringValue": "y" * 5_000_000}}]}
    cases = [("wrong content-type", b'{"resourceSpans": []}', {"content-type": "text/plain"}),
             ("protobuf content-type", b"\x0a\x00", {"content-type": "application/x-protobuf"}),
             ("5 MB body", json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}).encode(), {"content-type": "application/json"}),
             ("gzip claimed, plain body", b'{"resourceSpans": []}', {"content-type": "application/json", "content-encoding": "gzip"})]
    rows = []
    for name, body, headers in cases:
        try:
            code, err = client.post("/otlp/v1/traces", content=body, headers=headers).status_code, ""
        except Exception as exc:  # noqa: BLE001
            code, err = 599, f"{type(exc).__name__}: {str(exc)[:160]}"
        pcode = call(client, "GET", "/telemetry/pipeline")[0]
        qcode = call(client, "GET", "/telemetry/query?service=payments-api")[0]
        verdict = "crash" if max(code, pcode, qcode) >= 500 else "pass"
        rows.append({"case": f"OTLP {name}", "verdict": verdict, "reason": f"ingest {code} {err}; pipeline {pcode}; query {qcode}"})
    return rows


def write_bad_file(path: Path, kind: str) -> None:
    """Overwrite a scenario file with one whole-file fault."""
    text = path.read_text(encoding="utf-8")
    if kind == "empty":
        path.write_text("", encoding="utf-8")
    elif kind == "truncated":
        path.write_text(text[: len(text) // 2], encoding="utf-8")
    elif kind == "array":
        path.write_text("[" + text + "]", encoding="utf-8")
    elif kind == "BOM":
        path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    elif kind == "CRLF":
        path.write_bytes(json.dumps(json.loads(text), indent=1).replace("\n", "\r\n").encode("utf-8"))
    elif kind == "30 MB":
        doc = json.loads(text)
        doc["notes_padding"] = "p" * 30_000_000
        path.write_text(json.dumps(doc), encoding="utf-8")


def run_whole_file_faults(client: TestClient, work: Path) -> list[dict]:
    """Break one scenario file at a time: the list and the other scenarios keep working, the bad one is a clear 4xx."""
    rows = []
    for sid, other in (("B", "A"), ("J", "I")):
        path = scenario_path(work, sid)
        original = path.read_bytes()
        for kind in ("empty", "truncated", "array", "BOM", "CRLF", "30 MB"):
            write_bad_file(path, kind)
            rows.append(judge_file_case(client, work, f"{sid} file {kind}", sid, other, kind in ("BOM", "CRLF", "30 MB")))
            path.write_bytes(original)
    for index, sid in ((work / "corrected" / "index.json", "Z"), (work / "advanced" / "index.json", "ZZ")):
        original = index.read_bytes()
        doc = json.loads(original)
        entry = {"id": sid, "title": "missing file", "file": "missing.json"}
        key = "scenarios" if "scenarios" in doc else next(k for k, v in doc.items() if isinstance(v, list))
        doc[key].append(entry if sid == "Z" else {**doc[key][0], **entry})
        index.write_text(json.dumps(doc), encoding="utf-8")
        rows.append(judge_file_case(client, work, f"index lists missing file ({index.parent.name})", sid, "A", False))
        index.write_bytes(original)
    robustness.point_adapters_at(work)
    return rows


def judge_file_case(client: TestClient, work: Path, name: str, sid: str, other: str, may_run: bool) -> dict:
    """Run the list, the broken scenario and a healthy one; judge the outcome of one whole-file fault."""
    robustness.point_adapters_at(work)
    try:
        robustness.fixtures.catalogue.cache_clear()
    except AttributeError:
        pass
    lcode = call(client, "GET", "/api/scenarios")[0]
    bcode, _b, berr = call(client, "POST", f"/api/scenarios/{sid}/run", {"reading": "corrected"})
    ocode = call(client, "POST", f"/api/scenarios/{other}/run", {"reading": "corrected"})[0]
    reason = f"list {lcode}; {sid} {bcode} {berr[:160]}; {other} {ocode}"
    if max(lcode, bcode, ocode) >= 500:
        return {"case": name, "verdict": "crash", "reason": reason}
    if lcode != 200 or ocode != 200:
        return {"case": name, "verdict": "unsafe", "reason": "one bad file broke the list or another scenario: " + reason}
    if bcode >= 400 or may_run:
        return {"case": name, "verdict": "pass", "reason": reason}
    return {"case": name, "verdict": "debatable", "reason": "bad file accepted: " + reason}


def drop_column(path: Path, column: str) -> None:
    """Remove one column from a Part I file's request observations."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    obs = doc["request_observations"]
    at = obs["columns"].index(column)
    obs["columns"].pop(at)
    for row in obs["rows"]:
        row.pop(at)
    path.write_text(json.dumps(doc), encoding="utf-8")


def drop_metric_label(path: Path, label: str) -> None:
    """Remove one label from every metric series of a Part I file."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    for rec in doc["metric_series"]:
        (rec.get("labels") or {}).pop(label, None)
    path.write_text(json.dumps(doc), encoding="utf-8")


def run_silent_checks(client: TestClient, work: Path) -> list[dict]:
    """A missing optional field that changes a number must come with a gap line naming the consequence."""
    rows = []
    plan = [("B", "is_canary column missing", lambda p: drop_column(p, "is_canary"), "canary"),
            ("D", "attempt_number column missing", lambda p: drop_column(p, "attempt_number"), "retr"),
            ("C", "mesh_rejected column missing", lambda p: drop_column(p, "mesh_rejected"), "mesh-rejected"),
            ("B", "metric rollout label missing", lambda p: drop_metric_label(p, "rollout"), "label is missing")]
    for sid, name, fault, word in plan:
        path = scenario_path(work, sid)
        original = path.read_bytes()
        fault(path)
        robustness.point_adapters_at(work)
        store.reset()
        call(client, "POST", "/api/config", {**SRE, "key": "reasoning_adapter", "value": "rules"})
        code, inc, err = call(client, "POST", f"/api/scenarios/{sid}/run", {"reading": "corrected"})
        path.write_bytes(original)
        text = json.dumps(inc).lower()
        if code >= 500:
            verdict, reason = "crash", err
        elif word.lower() in text and "manual review" in text:
            verdict, reason = "pass", f"status {inc.get('status')}, gap names the consequence"
        else:
            verdict, reason = "unsafe", f"silent number change: no gap mentions {word!r} (status {inc.get('status')})"
        rows.append({"case": f"{sid} / {name}", "verdict": verdict, "reason": reason})
    robustness.point_adapters_at(work)
    return rows


def run_otlp(client: TestClient) -> list[dict]:
    """Post every malformed OTLP case; after each, the pipeline view must still answer."""
    rows = []
    for name, signal, body in otlp_cases():
        try:
            if isinstance(body, bytes):
                resp = client.post(f"/otlp/v1/{signal}", content=body, headers={"content-type": "application/json"})
                code, err = resp.status_code, resp.text[:160]
            else:
                code, _d, err = call(client, "POST", f"/otlp/v1/{signal}", body)
        except Exception as exc:  # noqa: BLE001
            code, err = 599, f"{type(exc).__name__}: {str(exc)[:160]}"
        pcode, _p, perr = call(client, "GET", "/telemetry/pipeline")
        verdict = "crash" if code >= 500 or pcode >= 500 else "pass"
        rows.append({"case": f"OTLP {name}", "verdict": verdict, "reason": f"ingest {code} {err[:120]}; pipeline {pcode} {perr[:120]}"})
    return rows


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def is_sampled(name: str) -> bool:
    """True for the representative record-level faults run on every scenario of an --only group."""
    return any(word in name for word in SAMPLED_WORDS)


def plan_cases(all_cases: bool, only: list[str] | None = None) -> list[tuple[str, str, Callable, set[str]]]:
    """Return (scenario, fault name, fault, tags) for this run. With --only, every listed scenario gets the section
    faults plus the sampled record-level faults (all of them with --all)."""
    if only:
        p1 = [(n, f, t) for n, f, t in part1_field_faults() if all_cases or is_sampled(n)]
        p2 = [(n, f, t) for n, f, t in part2_field_faults() if all_cases or is_sampled(n)]
        out = [(s, n, f, t) for s in only if s in PART1 for n, f, t in part1_section_faults() + p1]
        return out + [(s, n, f, t) for s in only if s not in PART1 for n, f, t in part2_section_faults() + p2]
    p1_field = PART1 if all_cases else QUICK_FIELD_SCENARIOS["p1"]
    p2_field = PART2 + VARIANTS if all_cases else QUICK_FIELD_SCENARIOS["p2"]
    out = [(s, n, f, t) for s in PART1 for n, f, t in part1_section_faults()]
    out += [(s, n, f, t) for s in p1_field for n, f, t in part1_field_faults()]
    out += [(s, n, f, t) for s in PART2 + VARIANTS for n, f, t in part2_section_faults()]
    out += [(s, n, f, t) for s in p2_field for n, f, t in part2_field_faults()]
    return out


def main() -> None:
    """Run every planned fault, judge it, run the OTLP cases, print counts and write the evidence file."""
    parser = argparse.ArgumentParser(description="One-fault-at-a-time missing/malformed data stress test")
    parser.add_argument("--all", action="store_true", help="record-level faults on every scenario (slow)")
    parser.add_argument("--only", nargs="*", default=None, help="limit to these scenario ids")
    parser.add_argument("--skip-scenarios", action="store_true", help="only the OTLP, whole-file and silent-number checks")
    args = parser.parse_args()
    started = time.perf_counter()
    work = Path(tempfile.mkdtemp(prefix="cha-md-fx-")) / "fixtures"
    shutil.copytree(SHIPPED, work)
    robustness.point_adapters_at(work)
    store.reset()
    client = TestClient(app)
    call(client, "POST", "/api/config", {**SRE, "key": "reasoning_adapter", "value": "rules"})
    cases = [] if args.skip_scenarios else plan_cases(args.all, args.only)
    baselines: dict[str, dict] = {}
    originals: dict[str, str] = {}
    rows: list[dict] = []
    for n, (sid, name, fault, tags) in enumerate(cases):
        path = scenario_path(work, sid)
        if sid not in baselines:
            originals[sid] = path.read_text(encoding="utf-8")
            code, err, inc = run_one(client, sid, "base")
            baselines[sid] = {"choice": choice_of(inc), "status": inc.get("status"), "severity": inc.get("severity"), "code": code}
        doc = json.loads(originals[sid])
        if not fault(doc, find_culprit(doc, baselines[sid]["choice"])):
            continue
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        robustness.point_adapters_at(work)
        store.reset()
        call(client, "POST", "/api/config", {**SRE, "key": "reasoning_adapter", "value": "rules"})
        code, err, inc = run_one(client, sid, f"md-{n}")
        flow = drive(client, inc, f"md-{n}") if code == 200 and inc.get("id") else {"steps": [], "executed": False, "final_status": None, "plan_unknown": False}
        ev = check_evidence(client, inc) if code == 200 and inc.get("id") else []
        verdict, reason = judge(baselines[sid], code, err, inc, flow, ev, tags)
        rows.append({"case": f"{sid} / {name}", "verdict": verdict, "reason": reason, "status": inc.get("status"),
                     "final_status": flow["final_status"], "choice": choice_of(inc), "baseline": baselines[sid]["choice"],
                     "steps": [f"{s}:{c}" for s, c, _e in flow["steps"]]})
        path.write_text(originals[sid], encoding="utf-8")
        if verdict != "pass":
            print(f"{verdict.upper():<9} {sid} / {name}: {reason[:200]}")
    robustness.point_adapters_at(work)
    otlp = run_otlp(client) + run_otlp_transport(client) + run_whole_file_faults(client, work) + run_silent_checks(client, work)
    for r in otlp:
        if r["verdict"] != "pass":
            print(f"{r['verdict'].upper():<9} {r['case']}: {r['reason']}")
    rows += otlp
    robustness.point_adapters_at(SHIPPED)
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("pass", "unsafe", "crash", "debatable")}
    secs = round(time.perf_counter() - started)
    print(f"cases {len(rows)}  pass {counts['pass']}  unsafe/wrong {counts['unsafe']}  crash {counts['crash']}  debatable {counts['debatable']}  ({secs} s)")
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"counts": counts, "seconds": secs, "baselines": baselines, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(work.parent, ignore_errors=True)


if __name__ == "__main__":
    main()
