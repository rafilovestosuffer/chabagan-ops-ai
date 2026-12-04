"""FastAPI entry point (the driving IncidentCommand adapter). All routes live under /api.
Boots without any API key; the database is created on start-up. Errors use one body shape: error, message, detail."""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import config as config_mod
from app.adapters import fixtures, store
from app.application import advanced, service
from app.application.service import ApiError

def load_dotenv(path: str = os.path.join(os.path.dirname(__file__), "..", ".env")) -> None:
    """Read backend/.env (git-ignored) into the environment without overriding variables already set.
    Keys are only read when a model call is made, so the app boots without any key."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


load_dotenv()
app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0")
INSTANCE = os.environ.get("INSTANCE_NAME", "api")
store.init()


@app.exception_handler(ApiError)
async def api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": exc.code, "message": exc.message, "detail": exc.detail})


class Actor(BaseModel):
    actor: str = Field(min_length=1, examples=["sre-demo"])
    role: str = Field(min_length=1, examples=["sre"])


class RunRequest(BaseModel):
    reading: str | None = Field(default=None, examples=["corrected"])
    commit_message: str | None = None
    log_message: str | None = None
    strip_span_flags: bool = False
    actor: str = "sre-demo"


class AttributionDecision(Actor):
    decision: str = Field(examples=["confirm"])
    rationale: str = ""
    correction: dict[str, Any] | None = None


class ApprovalRequest(Actor):
    action_id: str
    decision: str = Field(examples=["approve"])
    rationale: str = ""
    edited_args: dict[str, Any] | None = None


class ActionRequest(Actor):
    action_id: str
    idempotency_key: str


class ClosureRequest(Actor):
    note: str = ""


class ConfigChange(Actor):
    key: str
    value: Any


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "instance": INSTANCE}


@app.get("/api/healthz")
def healthz() -> dict:
    return {"ok": True, "instance": INSTANCE}


@app.get("/api/readyz")
def readyz() -> JSONResponse:
    """Ready = this instance reaches its state store. Not the LLM, not the worker: those must not take the API out of rotation."""
    ok = store.reachable()
    return JSONResponse(status_code=200 if ok else 503, content={"ready": ok, "instance": INSTANCE, "checks": {"state_store": ok}})


@app.get("/api/status")
def status() -> dict:
    cfg = config_mod.effective()
    incidents = store.list_incidents()
    return {
        "instance": INSTANCE, "state_store": store.reachable(), "autonomy_level": config_mod.autonomy_level(cfg),
        "kill_switch": cfg["autonomy"]["kill_switch"], "reasoning_adapter": cfg["agent"]["reasoning_adapter"],
        "llm_key_configured": bool(os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY")),
        "incidents_open": sum(1 for i in incidents if i["status"] != "RESOLVED"), "incidents_total": len(incidents),
    }


@app.get("/api/config")
def get_config() -> dict:
    return config_mod.effective()


@app.post("/api/config")
def set_config(body: ConfigChange) -> dict:
    return service.change_config(body.key, body.value, body.actor, body.role)


@app.get("/api/services")
def services() -> dict:
    cfg = config_mod.effective()
    data = fixtures.load(cfg["reading"]["corrected"]["fixtures"], "A")
    return {"services": data["context"]["services"], "edge_path": data["context"]["edge_path"]}


@app.get("/api/slo")
def slo_config() -> dict:
    cfg = config_mod.effective()
    return {"slo": cfg["slo"], "exclusions": cfg["exclusions"], "ladder": cfg["ladder"], "reading": cfg["reading"]}


@app.get("/api/scenarios")
def scenarios() -> dict:
    cfg = config_mod.effective()
    return {"scenarios": fixtures.list_scenarios(cfg["reading"]["corrected"]["fixtures"]), "readings": ["corrected", "part1"]}


@app.post("/api/scenarios/{scenario_id}/run")
def run(scenario_id: str, body: RunRequest) -> dict:
    edits = {"commit_message": body.commit_message, "log_message": body.log_message, "strip_span_flags": body.strip_span_flags}
    return service.run_scenario(scenario_id, body.reading, edits, body.actor)


@app.get("/api/incidents")
def incidents() -> dict:
    rows = store.list_incidents()
    return {"incidents": [{k: i.get(k) for k in ("id", "scenario", "title", "reading", "status", "severity", "severity_reason")} for i in rows]}


@app.get("/api/incidents/{incident_id}")
def incident(incident_id: str) -> dict:
    return service.view(incident_id)


@app.post("/api/incidents/{incident_id}/attribution")
def attribution(incident_id: str, body: AttributionDecision) -> dict:
    return service.decide_attribution(incident_id, body.decision, body.actor, body.role, body.rationale, body.correction)


@app.post("/api/incidents/{incident_id}/approvals")
def approvals(incident_id: str, body: ApprovalRequest) -> dict:
    return service.approve(incident_id, body.action_id, body.decision, body.actor, body.role, body.rationale, body.edited_args)


@app.post("/api/incidents/{incident_id}/actions")
def actions(incident_id: str, body: ActionRequest) -> JSONResponse:
    code, result = service.execute(incident_id, body.action_id, body.idempotency_key, body.actor, body.role)
    return JSONResponse(status_code=code, content=result)


@app.post("/api/incidents/{incident_id}/verification")
def verification(incident_id: str, body: Actor) -> dict:
    return service.verify(incident_id, body.actor, body.role)


@app.post("/api/incidents/{incident_id}/closure")
def closure(incident_id: str, body: ClosureRequest) -> dict:
    return service.close(incident_id, body.actor, body.role, body.note)


# ---------- Part II: 72 h fixtures (scenarios I-Q) ----------

@app.exception_handler(advanced.AdvancedError)
async def advanced_error(_: Request, exc: advanced.AdvancedError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": exc.code, "message": exc.message, "detail": "see GET /api/advanced/scenarios"})


class AdvancedRun(BaseModel):
    actor: str = "sre-demo"


@app.get("/api/advanced/scenarios")
def advanced_scenarios() -> dict:
    return {"scenarios": advanced.list_scenarios()}


@app.post("/api/advanced/scenarios/{scenario_id}/run")
def advanced_run(scenario_id: str, body: AdvancedRun) -> dict:
    """R8 evaluation + R10 ranking + held plan for one 72 h scenario; recorded as RUN-<id>-<n> events."""
    return advanced.run(scenario_id, body.actor) | {"instance": INSTANCE}


@app.get("/api/history/{entity_id}")
def history(entity_id: str) -> dict:
    return {"entity_id": entity_id, "events": store.history(entity_id)}


@app.get("/api/events")
def events() -> dict:
    return {"events": store.all_events()}
