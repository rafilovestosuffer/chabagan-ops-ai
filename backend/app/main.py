"""FastAPI entry point (the driving IncidentCommand adapter). All routes live under /api.
Boots without any API key; the database is created on start-up. Errors use one body shape: error, message, detail."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import config as config_mod
from app.adapters import fixtures, selfmetrics, store
from app.ai import breaker, reasoning
from app.application import advanced, controls, guardrail_board, observability, precedents, service
from app.application.service import ApiError
from app.domain.lifecycle import InvalidTransition
from app.routers import health as health_router
from app.routers import otlp
from app.schemas import GuardrailBoard, GuardrailCheck, GuardrailCheckRequest, Observability, Precedents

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


def warm_agent_engine() -> None:
    """Import the agent graph ahead of the first incident. The graph library takes many seconds to import on a small
    machine (21 s measured on the demo laptop), and the agent imports it on first use, so without this the first
    incident after a restart waits for it. A failed import is left to the agent, which falls back to its plain loop
    and records why."""
    from app.ai import agent as agent_mod

    if agent_mod.read_engine() != "langgraph":
        return
    try:
        from app.ai import agent_graph  # noqa: F401 - imported for its side effect: the modules are loaded
    except Exception:  # noqa: BLE001 - reported by run_agent on the first run, with the fallback it took
        return


def start_warm_up() -> None:
    """Start the warm-up in a background thread, so the server answers health checks while it runs."""
    threading.Thread(target=warm_agent_engine, name="warm-agent-engine", daemon=True).start()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Server start and stop: warm the agent engine in the background, then serve."""
    start_warm_up()
    yield


app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0", lifespan=lifespan)
INSTANCE = os.environ.get("INSTANCE_NAME", "api")
store.init()
app.include_router(otlp.router)


@app.middleware("http")
async def measure(request: Request, call_next):
    """14B: record the server-side wall time of every /api request (route template, status, concurrency at start)."""
    if not request.url.path.startswith("/api"):
        return await call_next(request)
    concurrency = selfmetrics.enter()
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        selfmetrics.leave(getattr(route, "path", request.url.path), request.method, status_code, (time.perf_counter() - start) * 1000, concurrency)


@app.exception_handler(ApiError)
async def api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": exc.code, "message": exc.message, "detail": exc.detail})


@app.exception_handler(InvalidTransition)
async def invalid_transition(_: Request, exc: InvalidTransition) -> JSONResponse:
    """The routes check the status first; if two requests race past that check, the loser gets a clear 409, not a 500."""
    return JSONResponse(status_code=409, content={"error": "INVALID_TRANSITION", "message": str(exc),
                                                  "detail": "reload the incident and retry from its current state"})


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


app.include_router(health_router.router)  # R17: /api/healthz (liveness) and /api/readyz (store read+write probe)


@app.get("/api/status")
def status() -> dict:
    cfg = config_mod.effective()
    incidents = store.list_incident_rows()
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
    return fixtures.catalogue(cfg["reading"]["corrected"]["fixtures"])


@app.get("/api/slo")
def slo_config() -> dict:
    cfg = config_mod.effective()
    return {"slo": cfg["slo"], "exclusions": cfg["exclusions"], "ladder": cfg["ladder"], "reading": cfg["reading"]}


@app.get("/api/scenarios")
def scenarios() -> dict:
    cfg = config_mod.effective()
    part2 = [{"id": e["id"], "title": e["title"], "variant": e["kind"] == "variant"} for e in advanced.scenario_names()]
    return {"scenarios": fixtures.list_scenarios(cfg["reading"]["corrected"]["fixtures"]), "part2": part2,
            "readings": ["corrected", "part1"]}


@app.post("/api/scenarios/{scenario_id}/run")
def run(scenario_id: str, body: RunRequest, request: Request) -> dict:
    edits = {"commit_message": body.commit_message, "log_message": body.log_message, "strip_span_flags": body.strip_span_flags}
    key = request.headers.get("Idempotency-Key")
    if not key:
        return service.run_scenario(scenario_id, body.reading, edits, body.actor)
    return run_once(scenario_id, body, edits, key)


def run_once(scenario_id: str, body: RunRequest, edits: dict, key: str) -> Any:
    """R17: a retried submit with the same Idempotency-Key (to either instance) returns the first run's incident.
    The key is reserved in the shared store before the run starts, so a concurrent twin gets 409, never a second incident."""
    request_hash = hashlib.sha256(f"{scenario_id}|{body.model_dump_json()}".encode()).hexdigest()[:16]
    prior = store.claim_run_key(key, request_hash, f"run:{scenario_id}")
    if prior and prior["request_hash"] != request_hash:
        raise ApiError(422, "KEY_REUSED", "this idempotency key was used for a different request", f'key bound to {prior["action_id"]}')
    if prior and not prior["incident_id"]:
        raise ApiError(409, "RUN_IN_PROGRESS", "a run with this idempotency key is still in progress", "retry with the same key in a few seconds")
    if prior:
        return JSONResponse(content=service.view(prior["incident_id"]), headers={"Idempotent-Replayed": "true"})
    try:
        result = service.run_scenario(scenario_id, body.reading, edits, body.actor)
    except Exception:
        store.release_run_key(key)
        raise
    store.finish_run_key(key, result["id"])
    return result


@app.get("/api/incidents")
def incidents() -> dict:
    return {"incidents": store.list_incident_rows()}


@app.get("/api/incidents/{incident_id}")
def incident(incident_id: str) -> dict:
    return service.view(incident_id)


@app.get("/api/incidents/{incident_id}/precedents", response_model=Precedents)
def incident_precedents(incident_id: str) -> dict:
    """Similar past incidents (R14): closed, human-handled incidents with the same structure, ranked by meaning.
    Read-only; a suggestion is applied only when a human posts it as a correction."""
    return precedents.find_precedents(incident_id)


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


class HumanCommand(Actor):
    rationale: str = ""


class SeverityOverride(HumanCommand):
    severity: str


@app.post("/api/incidents/{incident_id}/takeover")
def takeover(incident_id: str, body: HumanCommand) -> dict:
    return controls.take_over(incident_id, body.actor, body.role, body.rationale)


@app.post("/api/incidents/{incident_id}/severity")
def severity(incident_id: str, body: SeverityOverride) -> dict:
    return controls.override_severity(incident_id, body.severity, body.actor, body.role, body.rationale)


@app.post("/api/incidents/{incident_id}/review")
def back_to_review(incident_id: str, body: HumanCommand) -> dict:
    return controls.send_back_to_review(incident_id, body.actor, body.role, body.rationale)


@app.post("/api/incidents/{incident_id}/reopen")
def reopen(incident_id: str, body: HumanCommand) -> dict:
    return controls.reopen(incident_id, body.actor, body.role, body.rationale)


@app.get("/api/incidents/{incident_id}/postmortem")
def postmortem(incident_id: str) -> dict:
    return controls.post_incident_review(incident_id)


@app.get("/api/incidents/{incident_id}/evidence/{evidence_id}")
def evidence(incident_id: str, evidence_id: str) -> dict:
    return controls.rerun_evidence(incident_id, evidence_id)


@app.get("/api/proof")
def proof() -> dict:
    """The Proof Board written by `uv run python -m app.proof` (requirement -> tests, labels, commit, environment)."""
    path = config_mod.REPO_ROOT / "docs" / "evidence" / "proof.json"
    if not path.exists():
        raise ApiError(404, "PROOF_NOT_GENERATED", "the proof board has not been generated yet", "run: cd backend; uv run python -m app.proof")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/ai/providers")
def ai_providers() -> dict:
    """R16 / Circuit Breaker: each model provider's breaker (closed, open, half-open) and the active reasoning adapter."""
    return {"adapter": reasoning.resolve_adapter(config_mod.effective()["agent"]["reasoning_adapter"]),
            "providers": breaker.list_breakers()}


@app.get("/api/guardrails", response_model=GuardrailBoard)
def guardrails_view() -> dict:
    """R15/R16: every guardrail around the model (layer, failure behaviour, code, test, OWASP), live counters from the
    event stream, the human controls right now, and the red-team results the suite last wrote."""
    return guardrail_board.build_board()


@app.post("/api/guardrails/check", response_model=GuardrailCheck)
def guardrails_check(body: GuardrailCheckRequest) -> dict:
    """Playground: run the input rail (or the output rail) on one pasted text. No language model; the semantic check
    embeds a new text once (cached). Changes no incident."""
    return guardrail_board.check_text(body.text, body.kind)


@app.get("/api/observability", response_model=Observability)
def observability_view() -> dict:
    """14B live dashboard: per-service indicator of the latest observation window, platform health and the three alerts."""
    return observability.build(INSTANCE)


@app.get("/api/history/{entity_id}")
def history(entity_id: str) -> dict:
    return {"entity_id": entity_id, "events": store.history(entity_id)}


@app.get("/api/events")
def events() -> dict:
    return {"events": store.all_events()}
