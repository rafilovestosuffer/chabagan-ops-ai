// Shapes returned by POST /api/advanced/scenarios/{id}/run (backend/app/application/advanced.py).
// Only the fields the Part II console reads are typed here.

export type Tier = {
  tier: number | string; long: string; short: string; factor: number; first_fired_minute: number | null; first_fired_at?: string | null;
  firing_now: boolean; long_burn_now: number | null; short_burn_now: number | null;
};
export type Candidate = {
  id: string; source: string; at: string; what: string; score: number; reason: string; actor: string | null; actor_kind: string;
  merged_by?: string; merger_kind?: string; minutes_before_onset?: number | null; reverted_later?: boolean; unverifiable?: boolean;
};
export type RuledOut = { id: string; source: string; at: string; what: string; reason: string; actor_kind: string; is_revert?: boolean };
export type Guard = { guard: string; decision: "ALLOW" | "REQUIRE_APPROVAL" | "REFUSE"; reason: string };
export type PlanAction = { id: string; action: string; target: string; channel: string; verdict: string; why: string; args?: Record<string, unknown>; guards?: Guard[] };

export type AdvancedRun = {
  run_id: string; scenario: string; title: string; instance?: string;
  status: "AWAITING_APPROVAL" | "NO_INCIDENT" | "MONITORING" | "ESCALATED" | "NEEDS_REVIEW";
  severity: string | null; headline: string; question: string | null; autonomy_level: string; decision_at: string;
  mechanism: { kind: string; statement: string; expects: string; onset: number | null };
  signals: { uo_at_source: number; app_5xx_at_source: number; upstream_5xx_at_destination: Record<string, number>; cx_overflow: number; pending_overflow: number; upstreams: string[] };
  ranking: { candidates: Candidate[]; ruled_out: RuledOut[]; gaps: string[]; sources_searched: { source: string; events: number }[]; reverts: Record<string, string> };
  plan: PlanAction[];
  evidence: { metrics: string[]; logs: string[]; spans: string[]; joined_by_trace_id: string[] };
  missing_evidence: string[];
  injection_flags: { where: string; source: string; excerpt: string; handling: string }[];
  alert_storm: { alerts: number; services: string[]; distinct_minutes: number; grouped_as: string } | null;
  dependency_hints: { log: string; service: string; body: string }[];
  latent_limits: { id: string; what: string; note: string }[];
  blast_radius: { routes: string[]; upstreams: string[]; merchants_burning: string[] };
  separate_findings: string[];
  trajectory: { n: number; tool: string; detail: string; ms: number }[];
  counts: { series: number; logs: number; spans: number; change_events: number };
  evaluation: {
    objective: number; tiers: Tier[];
    windows_now: Record<string, { burn: number | null; bad: number; total: number }>;
    no_data_alerts: { from: string; to: string; minutes: number; note: string }[];
    counter_resets: { at: string; series: string; before: number; after: number; labels: Record<string, string> }[];
    occurrences: { sli: number | null; burn: number | null; bad: number; total: number };
    timeslices: { sli: number | null; burn: number | null; valid_minutes: number; bad_minutes: number };
    budget_30d_share: number | null; budget_assumption: string;
    latency: { routes: { route: string; threshold_ms: string; objective: number; rules: Tier[]; fraction_last_30m: number | null; fraction_baseline_3d: number | null }[] } | null;
    merchants: { merchant: string; rules: Tier[]; last_1h: { bad: number; total: number; burn: number | null } }[];
    low_traffic_routes: { route: string; requests_per_hour: number; failures_3d: number; tiers_without_guard: number[]; tiers_with_guard: number[] }[];
    timeline: { minute: number; at: string; burn_5m?: number | null; burn_1h?: number | null; no_data?: boolean }[];
    selectors: { good: string; bad: string };
  };
  history: { id: number; event_type: string; actor: string; note: string; ts: string }[];
};
