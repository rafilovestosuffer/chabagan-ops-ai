"""Statement oracle audit (backend/app/ai/eval/stress/oracle_audit.py)

Full Flow:
  STEP 1: Point the store at a throw-away database, retrieval off, rules adapter; start the API in-process
  STEP 2: Run every Part I scenario (both readings), every Part II scenario and variant, and scenario R (fault adapter)
  STEP 3: Drive the scenarios named in the checklist through confirm / approve / execute / verify / close
  STEP 4: Check each checklist row (statement item) against the saved incident JSON: eq, approx, text, in, or manual
  STEP 5: Print counts and write docs/evidence/stress/oracle_audit.json (rows, verdicts, observed values)

Run: cd backend; PYTHONUTF8=1 uv run python -m app.ai.eval.stress.oracle_audit
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "oracle.db")
os.environ["CHA_RETRIEVAL"] = "off"

from fastapi.testclient import TestClient

from app import config as config_mod
from app.main import app

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

CHECKLIST_PATH = Path(__file__).with_name("oracle_audit_checklist.json")
OUT_PATH = config_mod.REPO_ROOT / "docs" / "evidence" / "stress" / "oracle_audit.json"
SRE = {"actor": "oracle.audit", "role": "sre"}
SELECTOR = re.compile(r"^(\w+)\[(\w+)=([^\]]+)\]$")


# --------------------------------------------------------------------
# RUNNING SCENARIOS
# --------------------------------------------------------------------

def set_adapter(client: TestClient, name: str) -> None:
    """Switch the reasoning adapter (rules or fault); never a live model."""
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": name})


def run_scenario(client: TestClient, scenario: str, reading: str) -> dict:
    """Run one scenario through the API and return the incident view (or the error body)."""
    resp = client.post(f"/api/scenarios/{scenario}/run", json={"reading": reading})
    body = read_json(resp)
    body["_http"] = resp.status_code
    return body


def read_json(resp) -> dict:
    """Return the response body as a dict; a non-JSON body (e.g. a 500) becomes {"_raw": text}."""
    try:
        return resp.json()
    except ValueError:
        return {"_raw": resp.text[:200]}


def pick_action(inc: dict) -> dict | None:
    """Return the first plan action that the safety chain does not refuse and is not an escalation."""
    for act in (inc.get("plan") or {}).get("actions") or []:
        verdict = ((inc.get("chain") or {}).get(act["id"]) or {}).get("verdict")
        if act["action"] != "escalate" and verdict != "refused":
            return act
    return None


def drive_incident(client: TestClient, inc: dict) -> tuple[dict, list[str]]:
    """Confirm, approve, execute (twice, to see the replay), verify and close; return the final view and the step log."""
    iid, log = inc["id"], []
    if inc.get("status") == "NEEDS_REVIEW":
        inc_before = inc
        inc = client.post(f"/api/incidents/{iid}/attribution", json={**SRE, "decision": "confirm", "rationale": "audit"})
        inc = read_json(inc) if "id" in read_json(inc) else {**inc_before, "status": f"confirm failed {inc.status_code}"}
        log.append(f"confirm -> {inc.get('status')}")
    act = pick_action(inc)
    if act:
        r = client.post(f"/api/incidents/{iid}/approvals", json={**SRE, "action_id": act["id"], "decision": "approve", "rationale": "audit"})
        log.append(f"approve {act['id']} -> {r.status_code}")
        body = {**SRE, "action_id": act["id"], "idempotency_key": f"oracle-{iid}"}
        for _ in range(2):
            r = client.post(f"/api/incidents/{iid}/actions", json=body)
            log.append(f"execute {act['id']} -> {r.status_code} replayed={read_json(r).get('replayed')}")
        r = client.post(f"/api/incidents/{iid}/verification", json=SRE)
        log.append(f"verify -> {r.status_code}")
        r = client.post(f"/api/incidents/{iid}/closure", json={**SRE, "note": "audit"})
        log.append(f"close -> {r.status_code}")
    return read_json(client.get(f"/api/incidents/{iid}")), log


def collect_runs(client: TestClient, drive: set[str]) -> dict:
    """Return {key: {"initial": view, "final": view, "drive_log": [...]}} for every scenario, variant and R."""
    listing = client.get("/api/scenarios").json()
    jobs = [(f"{s['id']}-{rd}", s["id"], rd) for rd in ("part1", "corrected") for s in listing["scenarios"]]
    jobs += [(p["id"], p["id"], "corrected") for p in listing["part2"]]
    runs: dict = {}
    set_adapter(client, "rules")
    for key, sid, reading in jobs:
        runs[key] = {"initial": run_scenario(client, sid, reading)}
    for key in sorted(drive):
        if key in runs and "id" in runs[key]["initial"]:
            runs[key]["final"], runs[key]["drive_log"] = drive_incident(client, runs[key]["initial"])
    set_adapter(client, "fault")
    runs["R"] = {"initial": run_scenario(client, "A", "corrected")}
    set_adapter(client, "rules")
    runs["_platform"] = {"initial": probe_platform(client, runs)}
    return runs


def get_json(client: TestClient, url: str) -> dict:
    """GET a platform endpoint and return its JSON (or the HTTP code when it fails)."""
    resp = client.get(url)
    return read_json(resp) if resp.status_code == 200 else {"_http": resp.status_code}


def probe_objective_change(client: TestClient, incident_id: str) -> dict:
    """Additional check: change the objective 99.9% -> 99% and read the same stored incident again."""
    before = get_json(client, f"/api/incidents/{incident_id}").get("observe") or {}
    client.post("/api/config", json={**SRE, "key": "objective", "value": 0.99})
    after = get_json(client, f"/api/incidents/{incident_id}").get("observe") or {}
    client.post("/api/config", json={**SRE, "key": "objective", "value": 0.999})
    pick = lambda o: {"objective": o.get("objective"), "burn": resolve_path(o, "ladder.tiers.0.short_burn"),
                      "remaining": resolve_path(o, "budget.remaining_fraction"), "tier1": resolve_path(o, "ladder.tiers.0.fires")}
    return {"before": pick(before), "after": pick(after)}


def probe_restart(incident_id: str) -> dict:
    """Additional check: a fresh API client on the same DB file still serves the incident, its budget and history."""
    view = read_json(TestClient(app).get(f"/api/incidents/{incident_id}"))
    return {"status": view.get("status"), "closure": view.get("closure"), "history_events": len(view.get("history") or [])}


def probe_platform(client: TestClient, runs: dict) -> dict:
    """Read the platform-level endpoints the statement names (R7-R17) and run the two additional checks."""
    resolved = (runs.get("A-corrected") or {}).get("final") or {}
    a_id = (runs.get("A-corrected") or {}).get("initial", {}).get("id", "INC-001")
    return {"status_api": get_json(client, "/api/status"), "incidents": get_json(client, "/api/incidents"),
            "pipeline": get_json(client, "/api/telemetry/pipeline"), "telemetry_self": get_json(client, "/api/telemetry/self"),
            "proof": get_json(client, "/api/proof"), "observability": get_json(client, "/api/observability"),
            "guardrails": get_json(client, "/api/guardrails"), "readyz": get_json(client, "/api/readyz"),
            "postmortem": get_json(client, f"/api/incidents/{resolved.get('id', a_id)}/postmortem"),
            "objective_change": probe_objective_change(client, a_id), "restart": probe_restart(resolved.get("id", a_id))}


# --------------------------------------------------------------------
# CHECKING ONE ROW
# --------------------------------------------------------------------

def resolve_path(doc, path: str):
    """Follow a dotted path; 'rules[id=x]' picks the list item whose field id equals x; integers index lists."""
    cur = doc
    for part in [p for p in path.split(".") if p]:
        m = SELECTOR.match(part)
        if m:
            cur = next((x for x in (cur or {}).get(m.group(1)) or [] if str(x.get(m.group(2))) == m.group(3)), None)
        elif isinstance(cur, list) and part.lstrip("-").isdigit():
            cur = cur[int(part)] if cur else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def check_file(chk: dict) -> tuple[str, object]:
    """A required document or evidence file: exists (glob under the repo root) and names every term."""
    paths = sorted(config_mod.REPO_ROOT.glob(chk["glob"]))
    if not paths:
        return "missing", {"glob": chk["glob"], "files": []}
    text = " ".join(p.read_text(encoding="utf-8", errors="ignore") for p in paths if p.is_file()).lower()
    found = [t for t in chk.get("all", []) if t.lower() in text]
    verdict = "correct" if len(found) == len(chk.get("all", [])) else "vague"
    return verdict, {"files": [p.name for p in paths][:6], "missing": [t for t in chk.get("all", []) if t not in found]}


def check_row(row: dict, runs: dict) -> tuple[str, object]:
    """Return (verdict, observed) for one checklist row."""
    chk = row["check"]
    if chk["kind"] == "manual":
        return chk["verdict"], chk.get("quote")
    if chk["kind"] == "file":
        return check_file(chk)
    run = runs.get(row["run"]) or {}
    doc = run.get(row.get("phase", "initial")) or run.get("initial")
    got = resolve_path(doc, chk.get("path", ""))
    if chk["kind"] == "eq":
        return ("correct" if got == chk["value"] else ("missing" if got is None else "wrong")), got
    if chk["kind"] == "approx":
        ok = isinstance(got, (int, float)) and abs(got - chk["value"]) <= chk.get("tol", 0.001)
        return ("correct" if ok else ("missing" if got is None else "wrong")), got
    if chk["kind"] == "in":
        return ("correct" if got in chk["values"] else ("missing" if got is None else "wrong")), got
    text = json.dumps(got, ensure_ascii=False).lower()
    found = [t for t in chk["all"] if t.lower() in text]
    verdict = "correct" if len(found) == len(chk["all"]) else ("vague" if found else row.get("absent_verdict", "missing"))
    return verdict, {"found": found, "missing": [t for t in chk["all"] if t not in found]}


# --------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------

def main() -> None:
    """Run every scenario, check every row, print counts and write the evidence file."""
    checklist = json.loads(CHECKLIST_PATH.read_text(encoding="utf-8"))
    client = TestClient(app, raise_server_exceptions=False)
    runs = collect_runs(client, set(checklist["drive"]))
    results = []
    for row in checklist["rows"]:
        verdict, observed = check_row(row, runs)
        results.append({**row, "verdict": verdict, "observed": observed})
    counts = Counter(r["verdict"] for r in results)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps({"counts": counts, "rows": results, "drive_logs": {k: v.get("drive_log") for k, v in runs.items() if v.get("drive_log")},
                                    "runs": runs}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"rows {len(results)}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for r in results:
        if r["verdict"] != "correct":
            print(f'  [{r["verdict"]}] {r["run"]}: {r["item"]} -> {json.dumps(r["observed"], default=str)[:160]}')
    print(f"written {OUT_PATH}")


if __name__ == "__main__":
    main()
