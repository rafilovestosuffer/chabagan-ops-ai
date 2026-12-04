"""Response schemas that the frontend types are generated from (node scripts/gen-types.mjs -> frontend/lib/api-types.ts).
For now this covers GET /api/observability (statement 14B); older endpoints return plain dicts described in docs/API_CONTRACT.md."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class ObservationWindow(BaseModel):
    incident_id: str
    scenario: str
    title: str | None
    reading: str
    status: str
    start: str
    end: str
    observed_minutes: float
    detected_at: str | None


class SloSettings(BaseModel):
    objective: float
    window_days: int
    measured_at: str
    prior_period: str | None


class ExclusionCount(BaseModel):
    id: str
    description: str
    enabled: bool
    removed: int | None


class TierBurn(BaseModel):
    tier: int
    long_window: str
    short_window: str
    long_burn: float
    short_burn: float
    factor: float
    action: str
    fires: bool


class ServiceRow(BaseModel):
    id: str
    owner: str
    edge_path: bool
    state: Literal["measured", "measurement_point", "downstream", "internal_only", "no_window"]
    note: str | None
    request_rate_rps: float | None
    requests: int | None
    user_visible_errors: int | None
    user_visible_total: int | None
    user_visible_error_rate: float | None
    page_tier: TierBurn | None
    tiers: list[TierBurn]
    highest_tier_firing: int | None
    budget_remaining: float | None
    budget_consumed: float | None
    exclusions: list[ExclusionCount]


class NotBuilt(BaseModel):
    built: Literal[False] = False
    reason: str


class ActionCounts(BaseModel):
    executed: int
    verified: int
    refused: int
    verification_failed: int
    duplicates_suppressed: int


class RouteLatency(BaseModel):
    method: str
    route: str
    samples: int
    p50_ms: float
    p95_ms: float
    max_concurrency: int
    errors: int


class PlatformTraffic(BaseModel):
    instance: str
    uptime_seconds: int
    rate_window_seconds: int
    requests_in_rate_window: int
    request_rate_rps: float
    server_errors_in_rate_window: int
    latency_window_seconds: int
    routes: list[RouteLatency]
    method: str


class WorkerBeat(BaseModel):
    name: str
    heartbeat_age_seconds: int
    jobs_done: int


class WorkerHealth(BaseModel):
    mode: Literal["inline", "worker"]
    workers: list[WorkerBeat]
    stalled: bool
    note: str


class QueueHealth(BaseModel):
    depth: int
    oldest_age_seconds: int | None
    done: int


class PlatformHealth(BaseModel):
    state_store: bool
    worker: WorkerHealth
    queue: QueueHealth
    actions: ActionCounts
    traffic: PlatformTraffic
    incidents_open: int
    incidents_total: int


class Alert(BaseModel):
    id: str
    name: str
    condition: str
    window: str
    recovery: str
    state: Literal["firing", "clear", "not_built"]
    reason: str | None
    last_fired_at: str | None
    last_cleared_at: str | None
    evidence: list[str]


class Observability(BaseModel):
    generated_at: str
    window: ObservationWindow | None
    slo: SloSettings
    services: list[ServiceRow]
    platform: PlatformHealth
    alerts: list[Alert]
