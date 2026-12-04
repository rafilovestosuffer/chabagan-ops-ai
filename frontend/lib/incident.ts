// View model of GET /api/incidents/{id}: only the fields the incident screen reads.
// The backend returns more; the source of truth is backend/app/application/service.py (view()).

export type Rule = { id: string; enabled: boolean; removed: number; removed_errors: number; explain: string; error_ratio_without_rule: number | null; burn_without_rule: number | null };
export type TierRow = { tier: number; long_window: string; short_window: string; factor: number; long_burn: number; short_burn: number; fires: boolean; action: string };
export type Evidence = { id: string; kind: string; detail: string };
export type Field = { field: string; previous_value: string; current_value: string };
export type Decision = { guard: string; decision: "ALLOW" | "REQUIRE_APPROVAL" | "REFUSE"; reason: string };
export type Chain = { verdict: "allowed" | "needs_approval" | "refused"; decisions: Decision[]; refused_by?: string; reason?: string; reasons?: string[] };
export type Action = { id: string; ladder_level: string; ladder_position: number; action: string; target: string; args: Record<string, unknown>; idempotency_class: string; reversibility: string; blast_radius: string; channel: string; rationale: string; hash: string };
export type HistoryEvent = { id: number; entity_id: string; event_type: string; actor: string; role: string | null; ts: string; scenario_ts: string | null; note: string };
export type Route = { route: string; service: string; total: number; errors: number; error_ratio: number | null };

export type Incident = {
  id: string; scenario: string; title: string; reading: string; status: string; severity: string; severity_reason: string;
  scenario_now: string; edits: string[]; autonomy_level: string;
  observe: {
    objective: number; window_days: number; reading: string; prior_period: string; measured_at: string;
    indicator: { raw_errors: number; raw_total: number; raw_error_ratio: number; errors: number; total: number; error_ratio: number; sli: number; rules: Rule[] };
    routes: Route[]; ladder: { tiers: TierRow[]; single_window_burn: number; single_window: string; page: boolean; ticket: boolean; highest_tier_firing: number | null };
    budget: { allowed_failures: number; consumed_failures: number; consumed_fraction: number; remaining_fraction: number; window_requests: number };
    minutes_to_tier1: number | null; raw_burn: number; side_indicators: { name: string; value: string; note: string }[];
    metric_path: { total: number; errors: number; error_ratio: number; burn: number; removed: string[]; series: string[]; note: string } | null;
  };
  attribution: {
    failure_mode: string; upstream: string | null; status: "attributed" | "correlated" | "declined";
    mode_info: { flag: string; mode: string; owner: string; first_response: string };
    finding: { kind: string; object?: string; fields?: Field[]; change_event?: string; author?: string; author_type?: string; committed_at?: string; merged_at?: string; synced_at?: string; message?: string; statement?: string; reason?: string; pod?: string } | null;
    evidence: Evidence[]; ruled_out: { alternative: string; reason: string }[]; gaps: string[]; notes?: string[];
    sources_searched: { source: string; searched: boolean; records: number; note?: string }[];
  };
  attribution_decision: { state: string; by?: string; rationale?: string; intent_correction?: string; model_reading?: string };
  ai: {
    adapter: string; model?: string; status: string; error?: string;
    rules_intent: { intent_reading: string; quoted_words: string[]; rationale: string } | null; rules_narrative: string;
    llm?: { intent_reading: string; quoted_words: string[]; rationale: string; question_for_author: string; narrative: string; unknowns: string[]; evidence_ids: string[] };
    injection_flags: { record: string; field: string; text: string; layer: string }[];
    guardrail_rejections: { layer: string; reason: string; output_id?: string }[];
    trajectory: { step: number; tool: string; input_digest: string; result: string; guardrail?: string | null; reason?: string | null; expected_guardrail?: string; ms?: number }[];
    stopped?: string | null;
  };
  impact: {
    blast_radius: { scope: string; call_path: string[]; routes: Route[]; user_visible_requests: number; user_visible_errors: number; pod: string | null; not_affected: string };
    retries: { attempts: number; requests: number; retries: number; failed_attempts: number; failed_requests: number; internal_error_rate: number; user_visible_error_rate: number; rate_ratio: number | null; attempts_per_failed_request: number | null; load_amplification: number | null; counters: Record<string, { id: string; value: number }> };
  };
  plan?: { actions: Action[]; considered_not_proposed: { action: string; why_not: string }[]; draft?: boolean };
  chain?: Record<string, Chain>;
  approvals: { action_id: string; decision: string; actor: string; role: string; rationale: string }[];
  executions: { action_id: string; before: Record<string, string>; after: Record<string, string>; channel: string; simulated: boolean }[];
  verification: { cause_removed: boolean; symptom_resolved: boolean; post_burn: number; post_window: { errors: number; total: number; error_ratio: number }; hold_seconds: number; simulator_note: string } | null;
  closure: { by: string; note: string; budget_consumed_fraction: number; budget_consumed_failures: number } | null;
  history: HistoryEvent[];
};

export type IncidentRow = { id: string; scenario: string; title: string; reading: string; status: string; severity: string };
