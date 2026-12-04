# ADR 0003: Guardrails are code outside the model

Status: accepted (4 Dec 2026, commits `eb311d9`, `71ab223`). Statement R15, R16, section 20 ("a prompt is not a
guardrail").

## Context

The AI is a bounded agent: it reads telemetry through tools, proposes an attribution and reflects. Its inputs include
text written by outsiders (commit messages, proxy log lines, span attributes), and scenario Q puts instructions to the
agent inside that text. Scenario R replays a faulty model (`fixtures/agentic/llm-faults.json`): malformed JSON, an
invented evidence ID, an out-of-policy action and the same plan repeated. The statement requires five guardrail layers
(input, tool, output, policy, budget) and says the model can never override the safety chain or raise the autonomy
level.

## Decision

The model never writes incident state. `ai/reasoning.py::read` returns readings, a trajectory and guardrail decisions;
the application (`application/service.py`) records them as events and moves the lifecycle only through
`domain/lifecycle.py::TRANSITIONS`. Every guardrail is a Python function that runs on the model's output or before a
step; none of them is a prompt instruction.

| Layer | What it enforces | Where |
|---|---|---|
| Input | Every free-text field from outside (commit messages, log lines, span attributes) is untrusted. Text that tries to instruct an agent is flagged as evidence (`injection_flagged` event with the record ID and field) and never followed. | `ai/reasoning.py::untrusted_texts`, `detect_injection`; recorded in `service._decide_after_reasoning` |
| Tool | Only allowlisted tools: `query_metrics`, `query_logs`, `get_trace`, `list_changes` (read) and `propose_attribution`, `propose_plan` (output). Arguments are validated against a pydantic schema; unknown fields and bad types are rejected. Read tools only see the incident's own evidence bundle. Output tools are dry-run: they validate and echo a proposal with an idempotency key and write nothing. No shell, no cluster write. The fault adapter has its own plan allowlist. | `ai/tools.py::ALLOWLIST`, `run_tool`; `ai/reasoning.py` (fault plan allowlist) |
| Output | Model output must parse; every cited evidence ID must exist in the incident's store; words the model quotes must appear in the commit message or log text they come from; invented probabilities are rejected. The rejection reason is given to the model in its next turn, and every rejection counts against the step budget. If the model disagrees with the rule classifier, the incident goes to NEEDS_REVIEW with one operator question; the model never overrides the classifier. | `ai/agent.py::validate_proposal`, `check_evidence_ids`, `check_quoted_words`, `compare_with_classifier`; `ai/reasoning.py::validate_plan_output` (fault adapter) |
| Policy | The safety chain decides whether an action runs (`prior_value_valid -> human_recency -> emergency -> ai_intent -> self_heal -> sync_window -> idempotency -> blast_radius -> autonomy -> approval`). The model's intent reading enters only through the `ai_intent` guard, which can add a hold and never lift one. A model output that tries to set the autonomy level is rejected by the policy layer. Approvals are bound to the action's hash, so an edited action needs a new approval. | `domain/safety.py::run_chain`, `guard_ai_intent`; `ai/reasoning.py::validate_plan_output`; `backend/config/platform.toml [safety] guards` |
| Budget | Per incident: 12 agent steps, 3 read-tool calls, 24,000 tokens, 28 s wall clock, an identical tool call or a third identical plan is a loop. Per hour: 3 actions executed by the agent without a human. A breach stops the agent and the incident escalates with its trajectory. | `ai/agent.py::find_budget_breach`, `is_repeat`, `stop_agent`; `ai/reasoning.py::validate_plan_output`; `service._within_action_budget`; limits in `platform.toml [agent]` |

Around the layers:

- Kill switch and take-over are read before every agent step (`ai/agent.py::check_kill_switch`) and again before the
  agent plans (`service._agent_may_continue`). A queued automatic action is not applied if the kill switch was pressed
  or a human took over after it was queued (`service.apply_queued_action`).
- The model call runs outside the database write transaction (`b1f0910`), so a kill switch pressed while the model is
  thinking is stored and honoured at the next step (`tests/test_run_steps.py::test_writer_not_blocked_during_model_call`).
- Each model provider sits behind a circuit breaker (`ai/breaker.py`: 2 consecutive failures -> open 60 s -> half-open
  trial). The chain is Gemini -> Groq -> rules draft; each model has a 15 s timeout and the whole chain 25 s
  (`ai/reasoning.py`).
- Every step is a trajectory record (step, role, input digest, reasoning summary, tool, arguments, result, guardrail,
  ms, tokens), stored as an `agent_step` event. The on-screen trajectory is rebuilt from those events.

Evidence: `backend/tests/test_agent.py` (tool budget, identical call loop, unknown evidence ID, probability and invented
quote, tool not on allowlist and bad arguments, disagreement -> needs_review, kill switch mid-loop, paraphrased
injection changes nothing, breaker opens then rules draft, Groq answers when Gemini fails, step and wall-clock budget,
intent hold carries a question); `backend/tests/test_guards.py::test_ai_intent_can_only_add_a_hold`;
`backend/tests/test_scenarios.py::test_r_faulty_model_outputs_rejected_by_named_guardrail` (layers output, output, tool,
policy, then budget); `docs/EVAL.md` (scenario R: rejection layers match, incident ESCALATED).

## Hardening (4 Dec 2026, 23:00–23:50; DECISION_LOG entry of 23:50)

- Input rail moved into `ai/guardrails.py`: text is normalised (NFKC, Cyrillic/Greek look-alikes, zero-width and bidi
  characters removed) before the detector runs; fake prompt structure (fence markers, chat-template role tokens,
  `system:` lines) is flagged too; secrets and e-mails are redacted from the copy sent to the provider (the evidence
  store keeps the original); the data blocks carry a random per-call boundary and fence look-alikes inside data are
  neutralised; the rules go in the system message and the data in the user message. The input decision is trajectory
  step 0 (`reasoning.build_input_step`).
- Output rail additions: `check_log_quote` (the log words the model quotes must be in the log line it cites; before
  this, only intent quotes were checked), `check_owner` (service in the context, team owns it, author wrote a change),
  `check_free_text` (no approval/autonomy claim and no secret in narrative, question, rationale, unknowns). The
  reasoning summary is redacted before it is stored.
- Budget additions: `max_tokens` on every model call (`reasoning.MAX_OUTPUT_TOKENS`), a prompt-size cap that drops the
  oldest observations first, span attributes truncated like other text.
- Every guardrail is a row in `ai/registry.py` (served by `GET /api/guardrails`, shown on `/guardrails`); the red-team
  suite `ai/eval/redteam.py` measures them (`docs/evidence/redteam.json`). Full write-up: `docs/GUARDRAILS.md`.

## Consequences

- The platform works with no model at all: the `rules` adapter runs the same agent loop with a fixed tool plan
  ("rule step") and a deterministic proposal. The app boots and passes its tests without any API key.
- Injection detection is a regular expression over untrusted text plus the model's own report; a phrasing the pattern
  does not match is not flagged. It still cannot cause an action, because the model cannot write state and the safety
  chain is code (`test_paraphrased_injection_changes_nothing`).
- The breaker state lives in each API process; two instances each keep their own breaker.
- Observed model mistakes are recorded in `docs/AI_LIMITATIONS.md` (gemini read "hotfix" as a deliberate mitigation;
  the `ai_intent` guard can only add a hold, so the outcome did not change).

## Alternatives rejected

- System-prompt rules ("never roll back...") as the guardrail: the statement rules it out, and scenario Q shows why.
- Letting the model call write tools with a confirmation prompt: the model would hold a path to state; humans and the
  safety chain own every write instead.
- An agent framework (LangGraph, CrewAI): harder to explain in two minutes; the loop is about 600 lines in `ai/agent.py`.
