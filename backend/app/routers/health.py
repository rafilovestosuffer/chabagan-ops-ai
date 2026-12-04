"""Health and readiness endpoints for the load balancer (backend/app/routers/health.py)

Full Flow:
  STEP 1: Liveness (R17) — GET /api/healthz answers while the process runs, without touching any dependency
  STEP 2: Readiness (R17, 14A) — GET /api/readyz probes the shared SQLite store with a real read and a rolled-back
          write; 503 names the failing dependency so the balancer and the operator see why
  STEP 3: Information only — the reasoning adapter and LLM key state are reported but never make the instance
          unready: a slow or missing model must not take both API instances out of rotation (docs/planning/PLAN.md rule 16)
"""

from __future__ import annotations

import os

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app import config as config_mod
from app.adapters import store

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

router = APIRouter()
INSTANCE = os.environ.get("INSTANCE_NAME", "api")


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def collect_llm_info() -> dict:
    """Return the reasoning adapter, kill switch and whether an LLM key is set (reads config; never calls a model)."""
    cfg = config_mod.effective()
    return {
        "reasoning_adapter": cfg["agent"]["reasoning_adapter"],
        "kill_switch": cfg["autonomy"]["kill_switch"],
        "llm_key_configured": bool(os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY")),
    }


# --------------------------------------------------------------------
# MAIN ENTRYPOINTS
# --------------------------------------------------------------------

@router.get("/api/healthz")
def healthz() -> dict:
    """Return 200 while this process can serve HTTP (liveness only, no dependency checks)."""
    return {"ok": True, "instance": INSTANCE}


@router.get("/api/readyz")
def readyz() -> JSONResponse:
    """Return 200 only when the shared state store can be read and written; else 503 naming the failing dependency."""
    # STEP 2: real read-and-write probe of the store (write rolled back)
    probe = store.probe_store()
    checks = {"state_store": {"ok": probe["ok"], "path": str(store.DB_PATH), "error": probe["error"]}}
    if not probe["ok"]:
        body = {"ready": False, "instance": INSTANCE, "failing": ["state_store"], "checks": checks}
        return JSONResponse(status_code=503, content=body)
    # STEP 3: information only, read after the store is known to work (config lives in the store)
    body = {"ready": True, "instance": INSTANCE, "failing": [], "checks": checks, "info": collect_llm_info()}
    return JSONResponse(status_code=200, content=body)
