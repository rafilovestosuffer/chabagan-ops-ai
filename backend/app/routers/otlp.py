"""Telemetry Routes (backend/app/routers/otlp.py)

Routes only: parse the request, call application.telemetry, return its result.

Full Flow:
  STEP 1: OTLP/HTTP receivers for the Collector's exporters — POST /api/otlp/v1/{traces|metrics|logs} (R7)
  STEP 2: Pipeline fault findings and degraded flag — GET /api/telemetry/pipeline (R7)
  STEP 3: Evidence queries on the three backends — GET /api/telemetry/query (R9)
  STEP 4: Own telemetry — POST /api/telemetry/export, GET /api/metrics, GET /api/telemetry/self (R13)
"""

from __future__ import annotations

import gzip
import json
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from app.adapters import telemetry_store
from app.application import service, telemetry

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

router = APIRouter(prefix="/api")
INSTANCE = os.environ.get("INSTANCE_NAME", "api")


class ExportRequest(BaseModel):
    incident_id: str | None = None


# --------------------------------------------------------------------
# STEP 1: OTLP/HTTP RECEIVERS
# --------------------------------------------------------------------

async def read_otlp_json(request: Request) -> dict:
    """Return the decoded OTLP/JSON body (gzip allowed); protobuf is refused with a hint."""
    content_type = request.headers.get("content-type", "")
    if "json" not in content_type:
        raise service.ApiError(415, "OTLP_JSON_ONLY", f"content type {content_type or 'none'} is not supported",
                               "set encoding: json on the Collector's otlphttp exporter")
    body = await request.body()
    if request.headers.get("content-encoding", "") == "gzip":
        body = gzip.decompress(body)
    try:
        return json.loads(body or b"{}")
    except ValueError:
        raise service.ApiError(400, "OTLP_BAD_JSON", "body is not valid OTLP/JSON", "send an ExportServiceRequest") from None


@router.post("/otlp/v1/{signal}")
async def receive_otlp(signal: str, request: Request) -> JSONResponse:
    """Store one OTLP/JSON export request; counts go in a header so the body stays a valid OTLP response."""
    payload = await read_otlp_json(request)
    source = request.headers.get("user-agent", "unknown")[:80]
    result = telemetry.ingest_signal(signal, payload, source)
    header = f'accepted={result["accepted"]}; duplicates={result["duplicates"]}; records={result["records"]}'
    return JSONResponse({}, headers={"X-Cha-Ingest": header})


# --------------------------------------------------------------------
# STEP 2-3: PIPELINE FINDINGS AND EVIDENCE QUERIES
# --------------------------------------------------------------------

@router.get("/telemetry/pipeline")
def pipeline() -> dict:
    """Return the R7 pipeline fault findings and the degraded-mode verdict."""
    return telemetry.build_pipeline_view()


@router.get("/telemetry/query")
def query(signal: str, trace_id: str | None = None, service_name: str | None = None, name: str | None = None,
          contains: str | None = None, limit: int = 200) -> dict:
    """Run one evidence query on a signal backend and return its evidence record and rows."""
    if signal == "traces":
        return telemetry_store.query_spans(trace_id=trace_id, service=service_name, limit=limit)
    if signal == "logs":
        return telemetry_store.query_logs(trace_id=trace_id, service=service_name, contains=contains, limit=limit)
    if signal == "metrics":
        return telemetry_store.query_metric(name=name, limit=limit)
    raise service.ApiError(400, "UNKNOWN_SIGNAL", f"unknown signal {signal}", "use traces, logs or metrics")


# --------------------------------------------------------------------
# STEP 4: OWN TELEMETRY
# --------------------------------------------------------------------

@router.post("/telemetry/export")
def export(body: ExportRequest) -> dict:
    """Export the platform's own spans and logs (one incident or all) through the Collector."""
    return telemetry.export_own_telemetry(body.incident_id, INSTANCE)


@router.get("/metrics")
def metrics(request: Request) -> Response:
    """Serve the platform's own metrics for the Collector's prometheus receiver (the dead-man's heartbeat)."""
    body, content_type = telemetry.render_metrics(request.headers.get("accept", ""))
    return Response(content=body, media_type=content_type)


@router.get("/telemetry/self")
def self_telemetry() -> dict:
    """Return own SLO, dead-man's switch and degraded mode."""
    return telemetry.build_self_view()
