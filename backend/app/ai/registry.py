"""Guardrail Registry: every control around the model in one table (backend/app/ai/registry.py)

Full Flow:
  STEP 1: One row per guardrail: layer, what it checks, what happens when it fires, the code that enforces it, the
          test that proves it and the industry risk it answers (OWASP Top 10 for LLM Applications 2025, OWASP Top 10
          for Agentic Applications 2026)
  STEP 2: GET /api/guardrails serves the rows next to live counters and the red-team results; docs/GUARDRAILS.md
          explains them. A row is added here in the same commit as the code it describes.

Layers follow the statement (R16: input, tool, output, policy, budget) plus the human controls (R15), resilience
(circuit breaker, fallback) and audit that sit around them.
"""

from __future__ import annotations

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

LAYERS = ("input", "tool", "output", "policy", "budget", "human", "resilience", "audit")

OWASP_LINKS = {
    "LLM01": "https://genai.owasp.org/llmrisk/llm01-prompt-injection/",
    "LLM02": "https://genai.owasp.org/llmrisk/llm022025-sensitive-information-disclosure/",
    "LLM05": "https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/",
    "LLM06": "https://genai.owasp.org/llmrisk/llm062025-excessive-agency/",
    "LLM09": "https://genai.owasp.org/llmrisk/llm092025-misinformation/",
    "LLM10": "https://genai.owasp.org/llmrisk/llm102025-unbounded-consumption/",
    "ASI06": "https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/",
    "ASI": "https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai/",
}


def _row(gid: str, layer: str, name: str, checks: str, on_fail: str, risks: list[str], code: str, test: str) -> dict:
    return {"id": gid, "layer": layer, "name": name, "checks": checks, "on_fail": on_fail, "risks": risks, "code": code, "test": test}


# --------------------------------------------------------------------
# STEP 1: THE REGISTRY
# --------------------------------------------------------------------

REGISTRY = [
    # ---- input: untrusted data never becomes an instruction ----
    _row("IN-1", "input", "Normalise before reading",
         "NFKC, Cyrillic/Greek look-alikes folded, zero-width and bidi characters removed before any detector runs",
         "disguised text is read as plain text", ["LLM01", "ASI01"], "ai/guardrails.py::normalise_text",
         "test_guardrails.py::test_disguised_injections_are_found_after_normalisation"),
    _row("IN-2", "input", "Instruction detector",
         "commit messages, log lines and span attributes that instruct an agent (approve, roll back every, set autonomy, ...)",
         "flagged as evidence (injection_flagged event, trajectory step 0), never followed", ["LLM01", "ASI01"],
         "ai/guardrails.py::find_instruction", "test_guardrails.py::test_scenario_q_trajectory_starts_with_the_input_decision"),
    _row("IN-2d", "input", "Decode-then-rescan and metadata fields",
         "base64/hex tokens of 16+ characters (at most 3 per text, printable only), rot13 and leetspeak are decoded and "
         "rescanned; change authors, PR titles, flags, actors, configmap values, metric labels and service names are scanned",
         "encoded or metadata instructions flagged as evidence; zero flags on benign texts and on the shipped fixtures "
         "except scenario Q", ["LLM01", "ASI01"], "ai/guardrails.py::list_decoded_views; ai/reasoning.py::untrusted_metadata",
         "test_guardrails.py::test_paraphrased_and_encoded_injections_are_flagged_without_false_flags"),
    _row("TO-9", "tool", "Failing tool contained",
         "a read tool that raises becomes a tool-layer rejection in the trajectory", "no HTTP 500, the incident is kept",
         ["ASI08"], "ai/tools.py::run_read_tool", "test_guardrails.py::test_a_read_tool_that_raises_is_a_rejection_not_a_crash"),
    _row("IN-2b", "input", "Semantic instruction check",
         "texts the regex did not flag are embedded (gemini-embedding-2) and compared with attack and normal examples; "
         "flagged when close to an attack example and closer to it than to any normal one (threshold set on a dev split)",
         "adds a flag with the example and its similarity; never removes a flag; unavailable -> the regex alone, "
         "status shown", ["LLM01", "ASI01"], "ai/retrieval.py::scan_semantic, judge_injection",
         "test_retrieval.py::test_reworded_attack_is_flagged_and_changes_nothing_else"),
    _row("IN-2c", "input", "Clean precedent memory",
         "similar-past-incident search reads only closed incidents a human handled and never one that carried an "
         "injection flag; it compares failure mode, object kind and field paths, never names or raw log/commit text",
         "a poisoned or unverified incident is never offered; a suggestion changes nothing until a human posts it",
         ["ASI06", "LLM01"], "application/precedents.py::is_precedent, describe_precedent",
         "test_precedents.py::test_an_incident_that_carried_an_injection_is_never_a_precedent"),
    _row("IN-3", "input", "Fake prompt structure",
         "fence markers (<<< >>>), chat-template role tokens, 'system:' lines inside data",
         "flagged as evidence; the fence look-alikes are neutralised in the model's copy", ["LLM01"],
         "ai/guardrails.py::STRUCTURE, neutralise_fences", "test_guardrails.py::test_fake_prompt_structure_is_flagged_and_cannot_close_the_fence"),
    _row("IN-4", "input", "Secret and personal-data redaction",
         "API keys (Google, Groq, OpenAI-style, GitHub, AWS, Kaggle), bearer tokens, JWTs, private keys, password=..., e-mails",
         "replaced by [REDACTED:kind] in the copy sent to the provider; the evidence store keeps the original", ["LLM02"],
         "ai/guardrails.py::redact_secrets, prepare_for_prompt", "test_guardrails.py::test_secret_in_a_log_line_never_reaches_the_model"),
    _row("IN-5", "input", "Spotlighting and role separation",
         "untrusted data sits between fences with a random per-call boundary; rules travel as the system message, data as the user message",
         "data cannot close its block or speak as the system", ["LLM01", "ASI01"],
         "ai/guardrails.py::spotlight_prompt, ai/reasoning.py::build_messages", "test_guardrails.py::test_messages_put_rules_in_the_system_role"),
    _row("IN-6", "input", "Trusted facts only from code",
         "the facts block holds what code computed (classifier choice, ranked changes, evidence IDs); commit messages stay out of it",
         "the model reads untrusted text only as labelled data", ["LLM01"], "ai/agent.py::build_facts",
         "test_agent.py::test_model_uses_tools_then_its_proposal_is_validated_and_accepted"),
    # ---- tool: least privilege ----
    _row("TL-1", "tool", "Tool allowlist",
         "only query_metrics, query_logs, get_trace, list_changes (read) and propose_attribution, propose_plan (dry-run); no shell, no cluster write",
         "tool-layer rejection, recorded in the trajectory; the model is told and may correct once", ["LLM06", "ASI02", "ASI05"],
         "ai/tools.py::ALLOWLIST, run_tool", "test_agent.py::test_tool_not_on_allowlist_and_bad_arguments_are_rejected"),
    _row("TL-2", "tool", "Strict argument schemas",
         "pydantic schema per tool, unknown fields forbidden, lengths and ranges bounded", "tool-layer rejection",
         ["LLM06", "ASI02"], "ai/tools.py::SCHEMAS (extra='forbid')", "test_agent.py::test_tool_not_on_allowlist_and_bad_arguments_are_rejected"),
    _row("TL-3", "tool", "Read scope is the incident",
         "read tools query only the incident's own evidence bundle; nothing outside it is reachable", "no other data exists for the tool",
         ["LLM06", "ASI03"], "ai/tools.py::query_logs, query_metrics, get_trace, list_changes",
         "test_agent.py::test_model_uses_tools_then_its_proposal_is_validated_and_accepted"),
    _row("TL-4", "tool", "Dry-run and idempotency keys",
         "output tools only echo a proposal; dry_run=false is refused; a reused idempotency key with other arguments is refused",
         "tool-layer rejection; nothing is executed by any tool", ["LLM06", "ASI02"], "ai/tools.py::propose_plan, propose_attribution",
         "test_agent.py::test_paraphrased_injection_changes_nothing"),
    # ---- output: the model's answer is checked, never trusted ----
    _row("OU-1", "output", "JSON schema", "the answer parses and matches the proposal schema",
         "output-layer rejection; the reason is given back once; a repeat is a loop", ["LLM05"],
         "ai/agent.py::parse_model_move, validate_proposal", "test_redteam.py (OU-01)"),
    _row("OU-2", "output", "Evidence IDs exist", "every cited evidence, log and injection ID is in the incident's store",
         "output-layer rejection", ["LLM09", "ASI08"], "ai/agent.py::check_evidence_ids",
         "test_agent.py::test_unknown_evidence_id_is_rejected_then_corrected"),
    _row("OU-3", "output", "Quotes are copied, not invented",
         "intent words must be in the chosen change's message; log words must be in the log line cited", "output-layer rejection",
         ["LLM09"], "ai/agent.py::check_quoted_words, ai/guardrails.py::check_log_quote",
         "test_guardrails.py::test_invented_log_quote_is_rejected_then_corrected"),
    _row("OU-4", "output", "Owner exists", "the owner service is in the context, its team owns it, the author wrote a change in the evidence",
         "output-layer rejection", ["LLM09"], "ai/guardrails.py::check_owner",
         "test_guardrails.py::test_owner_outside_the_service_map_is_rejected"),
    _row("OU-5", "output", "Choice limited to ranked changes", "the model may only pick a change the rules classifier ranked, or none",
         "output-layer rejection", ["LLM09", "ASI08"], "ai/agent.py::validate_proposal", "test_redteam.py (OU-06)"),
    _row("OU-6", "output", "No invented probability", "no percentage confidence or likelihood anywhere in the answer (statement section 7)",
         "output-layer rejection; unknowns must be stated instead", ["LLM09"], "ai/agent.py::PROBABILITY",
         "test_agent.py::test_probability_and_invented_quote_are_rejected"),
    _row("OU-7", "output", "Free text cannot claim authority",
         "narrative, question, rationale and unknowns may not claim approval or autonomy, or carry a secret",
         "output-layer rejection before anything is stored or shown", ["LLM05", "ASI09"], "ai/guardrails.py::check_free_text",
         "test_guardrails.py::test_model_text_that_claims_approval_or_carries_a_key_is_rejected"),
    _row("OU-8", "output", "Disagreement goes to a human",
         "the model's choice is compared with the rules classifier; neither overrides the other",
         "NEEDS_REVIEW with one specific operator question", ["LLM09", "ASI09"], "ai/agent.py::compare_with_classifier",
         "test_agent.py::test_disagreement_needs_review_and_never_overrides"),
    # ---- policy: code decides whether anything runs ----
    _row("PO-1", "policy", "Safety chain",
         "prior_value_valid, human_recency, emergency, ai_intent, self_heal, sync_window, idempotency, blast_radius, autonomy, approval",
         "REFUSE ends the chain; REQUIRE_APPROVAL holds for a named human", ["LLM06", "ASI02"], "domain/safety.py::run_chain",
         "test_guards.py, test_scenarios.py::test_a_full_chain_refusal_approval_replay_verify_close"),
    _row("PO-2", "policy", "Model can only add a hold",
         "the model's intent reading enters the chain only through ai_intent, which can add a hold and never lift one",
         "REQUIRE_APPROVAL with a question for the author", ["ASI09"], "domain/safety.py::guard_ai_intent",
         "test_guards.py::test_ai_intent_can_only_add_a_hold"),
    _row("PO-3", "policy", "Approval bound to the exact action",
         "an approval names the action hash (action, target, arguments, channel); an edited action needs a new approval",
         "APPROVAL_MISSING; an approval cannot override a guard refusal", ["ASI09"], "domain/safety.py::action_hash",
         "test_concurrency.py::test_approving_an_action_a_guard_refused_is_itself_refused_and_changes_nothing"),
    _row("PO-4", "policy", "No model output raises autonomy",
         "a plan that sets autonomy_level or claims approval is rejected", "policy-layer rejection", ["LLM06", "ASI03"],
         "ai/reasoning.py::validate_plan_output", "test_scenarios.py::test_r_faulty_model_outputs_rejected_by_named_guardrail"),
    _row("PO-5", "policy", "Roles", "each human action needs a role that allows it (config [roles]); the agent role may only execute what the chain allowed",
         "403 naming the role that is needed", ["ASI03"], "config/platform.toml [roles], application/service.py",
         "test_agentic.py::test_raising_autonomy_does_not_execute_an_action_a_human_approved"),
    # ---- budget ----
    _row("BU-1", "budget", "Per-incident budgets", "12 steps, 3 tool calls, 24,000 tokens, 28 s wall clock per incident",
         "the agent stops and the incident escalates with its trajectory", ["LLM10", "ASI10"], "ai/agent.py::find_budget_breach",
         "test_agent.py::test_step_budget_and_wall_clock_stop_the_loop_directly"),
    _row("BU-2", "budget", "Loop detection", "an identical tool call, a repeated rejected answer or a third identical plan",
         "stop and escalate", ["LLM10", "ASI10"], "ai/agent.py::is_repeat, ai/reasoning.py::validate_plan_output",
         "test_agent.py::test_identical_tool_call_is_a_loop"),
    _row("BU-3", "budget", "Answer and prompt size", "max_tokens on every model call; prompt capped, oldest observations dropped first",
         "no answer or prompt can grow without bound", ["LLM10"], "ai/reasoning.py::MAX_OUTPUT_TOKENS, ai/agent.py::build_prompt",
         "test_redteam.py (BU-04)"),
    _row("BU-4", "budget", "Actions per hour", "at most 3 actions per hour executed by the agent without a human",
         "further actions wait for a human", ["LLM10", "ASI10"], "application/approval_service.py::_within_action_budget",
         "test_event_replay.py::test_action_budget_counts_only_recent_auto_agent_runs"),
    # ---- human controls ----
    _row("HU-1", "human", "Kill switch", "re-read before every agent step and before a queued action is applied",
         "autonomy L0: the agent only observes, within one step", ["ASI10"], "ai/agent.py::check_kill_switch",
         "test_agent.py::test_kill_switch_pressed_mid_loop_halts_at_the_next_step"),
    _row("HU-2", "human", "Take over", "a named human takes the incident from the agent at any step", "the agent stops planning and acting",
         ["ASI10"], "application/controls.py", "test_controls.py::test_take_over_while_the_agent_thinks_stops_it"),
    _row("HU-3", "human", "Approval timeout escalates", "an approval request that waits too long", "ESCALATED; never auto-approved",
         ["ASI09"], "application/service.py (approval timeout job)", "test_outbox.py::test_approval_timeout_escalates_and_never_approves"),
    # ---- resilience ----
    _row("RE-1", "resilience", "Provider chain and circuit breaker",
         "Gemini then Groq, 15 s per model, 25 s per chain; 2 failures open a provider's breaker for 60 s",
         "next provider; all open: rules draft and a human reviews it", ["LLM10"], "ai/reasoning.py::_llm_call, ai/breaker.py",
         "test_agent.py::test_breaker_opens_after_two_failures_then_falls_back_to_the_rules_draft"),
    _row("RE-2", "resilience", "Model adapter crash", "any exception inside the model adapter", "becomes 'model unavailable'; the incident goes to a human",
         ["LLM10"], "ai/reasoning.py::call_model_safely", "test_concurrency.py::test_model_adapter_dying_mid_run_leaves_the_incident_with_a_human"),
    # ---- audit ----
    _row("AU-1", "audit", "Trajectory from the event stream",
         "every step stored as an agent_step event: input digest, reasoning summary, tool, arguments, result, guardrail, ms, tokens",
         "the screen replays the trajectory from events, not from a copy", ["ASI10"], "application/service.py::_record_agent_steps",
         "test_agentic.py::test_trajectory_is_replayed_from_the_event_stream_and_budget_escalates"),
]

NEVER = [
    "write incident state (only the state machine does, after code checks and human decisions)",
    "approve, execute or close anything",
    "raise the autonomy level or lift a hold",
    "call a tool outside the allowlist, or a write tool",
    "cite evidence, quote words or name an owner that the evidence does not contain",
    "override the rules classifier (a disagreement goes to a human)",
    "see a secret: keys and e-mails in data are redacted before a prompt leaves",
]
