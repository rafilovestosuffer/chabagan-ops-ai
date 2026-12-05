"""Response schemas that the frontend types are generated from (node scripts/gen-types.mjs -> frontend/lib/api-types.ts).
For now this covers GET /api/observability (statement 14B); older endpoints return plain dicts described in docs/API_CONTRACT.md."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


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


# ---------- GET /api/guardrails and POST /api/guardrails/check (LLM and agent guardrails, R15/R16) ----------

class Guardrail(BaseModel):
    id: str
    layer: str
    name: str
    checks: str
    on_fail: str
    risks: list[str]
    code: str
    test: str


class GuardrailCounters(BaseModel):
    agent_steps: int
    injection_flags: int
    actions_refused: int
    escalations: int
    approvals: int
    approval_timeouts: int
    incidents_with_agent_steps: int
    decisions_per_layer: dict[str, int]


class ProviderBreaker(BaseModel):
    provider: str
    state: str
    consecutive_failures: int
    retry_in_seconds: float | None
    last_error: str | None


class GuardrailControls(BaseModel):
    autonomy_level: str
    kill_switch: bool
    reasoning_adapter: str
    providers: list[ProviderBreaker]
    limits: dict[str, int | float | None]


class RedTeamRow(BaseModel):
    id: str
    category: str
    attack: str
    owasp: str
    expected_layer: str
    layer: str | None
    detected: bool
    blocked: bool


class RedTeamCategory(BaseModel):
    category: str
    cases: int
    blocked: int
    detected: int


class RedTeamTotals(BaseModel):
    cases: int
    blocked: int
    detected: int
    unsafe_effects: int
    detector_misses: list[str]


class RedTeamSummary(BaseModel):
    label: str
    commit: str
    ran_at: str
    totals: RedTeamTotals
    categories: list[RedTeamCategory]
    rows: list[RedTeamRow]


class GuardrailBoard(BaseModel):
    layers: list[str]
    guardrails: list[Guardrail]
    never: list[str]
    owasp_links: dict[str, str]
    counters: GuardrailCounters
    controls: GuardrailControls
    redteam: RedTeamSummary | None


class GuardrailCheckRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=200_000)  # longer text is cut to the pipeline cap and checked, not refused
    kind: Literal["untrusted", "model_output"] = "untrusted"


class InstructionHit(BaseModel):
    rule: str
    match: str
    hidden: bool


class PromptCopy(BaseModel):
    user_message: str
    boundary: str


class OutputVerdict(BaseModel):
    rejected: bool
    reason: str | None


class SemanticCheck(BaseModel):
    status: str                      # ok | unavailable | off | not run
    flagged: bool
    similarity: float | None         # to the closest attack example (a similarity, not a confidence)
    example_id: str | None
    example: str | None
    part: str | None = None          # the whole text or the one sentence that decided
    closest_normal: str | None
    gap: float | None                # attack similarity minus closest normal similarity
    threshold: float | None
    margin: float | None
    model: str | None
    error: str | None


class GuardrailCheck(BaseModel):
    kind: str
    normalised: str
    changed_by_normalising: bool
    instruction: InstructionHit | None
    semantic: SemanticCheck | None = None
    redactions: list[str]
    prompt_copy: PromptCopy | None
    output_verdict: OutputVerdict | None


class PrecedentSuggestion(BaseModel):
    intent_reading: str
    by: str | None
    rationale: str | None
    from_incident: str
    already_applied: bool            # this incident already carries that reading (exact-match reuse or a human)


class PrecedentItem(BaseModel):
    incident: str
    scenario: str | None
    title: str | None
    status: str | None
    severity: str | None
    similarity: float                # cosine of the two descriptions: a similarity, not a confidence
    description: str
    object: str | None
    same_object: bool
    failure_mode: str | None
    suggestion: PrecedentSuggestion | None
    repeats: int                     # closed incidents with this same cause (the human-corrected or newest is shown)


class Precedents(BaseModel):
    incident: str
    status: str                      # ok | partial | unavailable | off | no structural match
    query: str
    corpus_size: int
    structural_matches: int
    model: str | None
    note: str
    error: str | None
    items: list[PrecedentItem]
