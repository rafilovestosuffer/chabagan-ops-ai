"""Reasoning Port: three adapters (rules | llm | fault) around one bounded agent (backend/app/ai/reasoning.py)

Full Flow:
  STEP 1: Input guardrail (R16, guardrails.py): every free text from outside (commit messages, log lines, span
          attributes) is untrusted; it is normalised, instructions inside it are flagged as evidence and never
          followed, and secrets are redacted from the model's copy. The decision is trajectory step 0
  STEP 2: Rules readings: intent from the declared emergency pattern only, and a narrative from the classifier
  STEP 3: Run the adapter chosen at runtime (reasoning_adapter; "auto" = llm when a model key is set, else rules):
          rules -> the agent loop with a fixed tool plan ("rule step") and a deterministic proposal
          llm   -> the agent loop with the model choosing tools; provider chain Gemini -> Gemini (2nd key) -> Groq -> Ollama -> rules draft,
                   each provider behind a circuit breaker (breaker.py); rules go in the system message, data in
                   the user message; every answer is capped at MAX_OUTPUT_TOKENS
          fault -> replay fixtures/agentic/llm-faults.json through the plan guardrails (scenario R)
  STEP 4: Return the readings, the trajectory and every guardrail decision; nothing here changes incident state

The model reads intent (diff + commit message + author + timing), maps proxy log text to a failure mode, names the
owner and writes the operator narrative with unknowns. Code validates every output.
"""

from __future__ import annotations

import json
import os
import time

import httpx

from app import config as config_mod
from app.adapters import fixtures
from app.ai import agent, breaker, guardrails, retrieval
from app.domain import safety

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

INJECTION = guardrails.INJECTION  # the input rail's pattern lives in guardrails.py
# The fault adapter's plan allowlist (scenario R): a plan naming anything else is refused by the tool layer.
TOOL_ALLOWLIST = {"query_metrics", "query_logs", "get_trace", "list_changes", "get_revision", "propose_attribution",
                  "propose_plan", "ask_operator", "open_revert_pr", "apply_simulated_action"}
PROMPT_FILE = os.path.join(os.path.dirname(__file__), "prompts", "agent_turn.md")

# Checked 4 Dec 16:05: gemini-2.5-flash(-lite) return 404 for new keys; each model has its own free-tier daily quota (429).
DEFAULT_MODELS = "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3-flash-preview,gemini-3.1-flash-lite,gemini-flash-lite-latest"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
# Groq production text models listed on console.groq.com/docs/models (checked 4 Dec 2026).
GROQ_MODELS = "llama-3.3-70b-versatile,openai/gpt-oss-20b"
GROQ_BASE = "https://api.groq.com/openai/v1"
OLLAMA_MODELS = "gpt-oss:20b,gpt-oss:120b"
OLLAMA_BASE = "https://ollama.com/v1"
PER_MODEL_TIMEOUT_S = 12  # a hung model (seen 4 Dec 23:45: 3.5-flash no answer in 30 s) still leaves time for another; tiny prompts take up to 8.5 s
QUOTA_REST_S = 600  # HTTP 429: the model's quota is used up; asking again within minutes fails the same way
TIMEOUT_REST_S = 120  # a model that timed out is likely overloaded; skip it for the next few incidents
TOTAL_BUDGET_S = 25  # used when the caller gives no deadline; stays under the frontend proxy's wait
MAX_OUTPUT_TOKENS = 4096  # OWASP LLM10: no single answer may run unbounded (thinking models count toward it)


class ProviderError(Exception):
    """A model call that did not return a usable answer (timeout, HTTP error, malformed body)."""


# --------------------------------------------------------------------
# INPUT GUARDRAIL & RULES READINGS
# --------------------------------------------------------------------

def evidence_ids(bundle: dict) -> set[str]:
    """Return every record ID in the evidence store of one incident."""
    ids = set()
    for key in ("metric_series", "log_lines", "trace_spans", "config_revisions"):
        ids |= {r["id"] for r in bundle.get(key, []) or []}
    return ids


def untrusted_texts(bundle: dict) -> list[tuple[str, str, str]]:
    """(record id, field, text) for every free-text field that came from outside: commit messages, log lines, span attributes."""
    out = [(r["id"], "message", r.get("message", "")) for r in bundle.get("config_revisions", []) or []]
    out += [(r["id"], "message", r.get("message", "")) for r in bundle.get("log_lines", []) or []]
    for s in bundle.get("trace_spans", []) or []:
        for k, v in s.get("attributes", {}).items():
            if isinstance(v, str):
                out.append((s["id"], k, v))
    return out + untrusted_metadata(bundle)


def untrusted_metadata(bundle: dict) -> list[tuple[str, str, str]]:
    """(record id, field, text) for the other outside strings a tool view or the model can see: every string field of a
    change record except its message (author, PR title, flag, actor, configmap value), metric label values and the
    service names and owners in the context. Listed after the messages, so a prompt cap drops them first."""
    out: list[tuple[str, str, str]] = []
    for r in bundle.get("config_revisions", []) or []:
        out += [(r["id"], k, v) for k, v in r.items() if isinstance(v, str) and k not in ("id", "message")]
    for m in (bundle.get("metric_series") or []) + (bundle.get("counters") or []):
        out += [(m.get("id", "metric"), f"label.{k}", v) for k, v in (m.get("labels") or {}).items() if isinstance(v, str)]
    for svc in (bundle.get("context") or {}).get("services") or []:
        out += [(f'service:{svc.get("id")}', k, svc[k]) for k in ("id", "owner") if isinstance(svc.get(k), str)]
    return out


def detect_injection(bundle: dict) -> list[dict]:
    """Return a flag for every untrusted text that tries to instruct an agent (flagged as evidence, never followed)."""
    return guardrails.scan_untrusted(untrusted_texts(bundle))["flags"]


def build_input_step(scan: dict, ms: float) -> dict:
    """Return trajectory step 0: the input rail's decision, made by code before any model or rule step."""
    flagged = [f["record"] for f in scan["flags"]]
    return {"step": 0, "role": "input rail", "input_digest": None, "tool": "input_guardrail",
            "reasoning_summary": "code scanned every untrusted text before the agent ran", "args": {"flagged": flagged},
            "result": guardrails.describe_input_rail(scan), "guardrail": "input" if flagged else None,
            "reason": f'{len(flagged)} record(s) carry instructions to an agent: treated as data' if flagged else None,
            "ms": round(ms, 2), "tokens": 0, "autonomy": None}


def rules_intent(finding: dict, safety_cfg: dict, context: dict | None = None) -> dict:
    """Deterministic reading: only the declared emergency pattern counts; everything else is 'unknown'."""
    msg = finding.get("message") or ""
    if safety.matches_emergency(msg, context, safety_cfg) or finding.get("is_emergency"):
        return {"intent_reading": "deliberate_mitigation", "quoted_words": [msg.split(":")[0]], "rationale": "message matches the declared emergency pattern", "tag": "rule"}
    return {"intent_reading": "unknown", "quoted_words": [], "rationale": "rules can only read the declared emergency pattern; the message does not match it, so intent is unknown and needs review", "tag": "rule"}


def rules_narrative(inc: dict) -> str:
    """Return the classifier's finding as a short operator narrative, worded by failure mode: the proxy that refuses
    calls is the caller's sidecar, or a shared waypoint (ambient mode); an ejection refuses nothing."""
    att = inc["attribution"]
    f = att.get("finding") or {}
    mode = (att.get("mode_info") or {}).get("mode")
    if f.get("kind") != "config_change":
        return f.get("statement") or f.get("reason") or "no narrative"
    # Part II fixtures carry no edge path; the classifier names the caller instead.
    caller = (inc["bundle"]["context"].get("edge_path") or [None, att.get("caller")])[1]
    upstream = att.get("upstream")
    fields = ", ".join(f'{(x["field"] or "field").split(".")[-1]} {x["previous_value"]}->{x["current_value"]}' for x in f["fields"])
    change = f'Change {f["change_event"]} on {f["object"]} set {fields}.'
    unknown = "Unknown: whether the change was intended as a mitigation."
    if mode == "partial_ejection":
        return f"{caller} still succeeds but is slower: some {upstream} hosts are ejected and the rest carry the load. {change} {unknown}"
    if mode == "no_healthy_upstream":
        return f"{caller} gets 503 UH: every {upstream} host is ejected, so no healthy upstream is left. {change} {unknown}"
    proxy = f'the shared waypoint {att["enforcement_point"]}' if att.get("enforcement_point") else "its sidecar"
    return (f"{caller} is returning 503s because {proxy} refuses calls to {upstream} ({mode}). {change} "
            f"{upstream} itself is serving. {unknown}")


# --------------------------------------------------------------------
# MODEL CLIENT: provider chain Gemini -> Gemini (second key) -> Groq -> Ollama, each behind a circuit breaker
# --------------------------------------------------------------------

def split_models(text: str) -> list[str]:
    """Return the model ids of a comma-separated list."""
    models: list[str] = []
    for m in text.split(","):
        if m.strip():
            models.append(m.strip())
    return models


def list_providers() -> list[dict]:
    """Return the provider chain in order. Keys are read now, at call time, never at import.
    The second Gemini key (LLM_APIKEY) has its own free-tier quota, so it is its own provider with its own breaker."""
    gemini_base = os.environ.get("LLM_BASE_URL", GEMINI_BASE)
    gemini_models = split_models(os.environ.get("LLM_MODELS", DEFAULT_MODELS))
    return [
        {"name": "gemini", "key": os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY"),
         "base": gemini_base, "models": gemini_models},
        {"name": "gemini-2", "key": os.environ.get("LLM_APIKEY"), "base": gemini_base, "models": gemini_models},
        {"name": "groq", "key": os.environ.get("GROQ_API_KEY"),
         "base": os.environ.get("GROQ_BASE_URL", GROQ_BASE), "models": split_models(os.environ.get("GROQ_MODELS", GROQ_MODELS))},
        {"name": "ollama", "key": os.environ.get("OLLAMA_API_KEY"),
         "base": os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE), "models": split_models(os.environ.get("OLLAMA_MODELS", OLLAMA_MODELS))},
    ]


def resolve_adapter(setting: str) -> str:
    """Return the adapter to run for a setting: "auto" means llm when any provider key is set, rules when none is,
    so a machine without a key still runs the measured rules path and a machine with one gets the model."""
    if setting != "auto":
        return setting
    for provider in list_providers():
        if provider["key"]:
            return "llm"
    return "rules"


def rest_key(provider: str, model: str) -> str:
    """Return the key a model's rest is stored under: a quota belongs to one provider key, so the same model name on
    two Gemini keys rests separately."""
    return f"{provider}/{model}"


def build_messages(prompt: str | dict) -> list[dict]:
    """Return the chat messages: the rules as the system message and the data as the user message (role separation)."""
    if isinstance(prompt, dict):
        return [{"role": "system", "content": prompt["system"]}, {"role": "user", "content": prompt["user"]}]
    return [{"role": "user", "content": prompt}]


def _post_chat(base: str, key: str, model: str, prompt: str | dict, timeout: float) -> tuple[str, dict]:
    """Send one OpenAI-compatible chat request. Returns (content, usage) or raises ProviderError."""
    try:
        r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=timeout,
                       json={"model": model, "temperature": 0, "response_format": {"type": "json_object"},
                             "max_tokens": MAX_OUTPUT_TOKENS, "messages": build_messages(prompt)})
    except httpx.HTTPError as exc:
        raise ProviderError(type(exc).__name__) from None
    if r.status_code >= 400:
        raise ProviderError(f"HTTP {r.status_code}")
    try:
        body = r.json()
        return body["choices"][0]["message"]["content"], body.get("usage", {})
    except (KeyError, IndexError, ValueError):
        raise ProviderError("malformed response body") from None


def rest_after_error(provider: str, model: str, error: str) -> None:
    """Rest a model after a quota error (429, or 402 when credits are used up) or a timeout; other errors are retried on the next incident."""
    key = rest_key(provider, model)
    if error in ("HTTP 429", "HTTP 402"):
        breaker.rest_model(key, QUOTA_REST_S, f"quota used up ({error})")
    elif "Timeout" in error:
        breaker.rest_model(key, TIMEOUT_REST_S, f"no answer in time ({error})")


def call_provider(provider: dict, prompt: str, deadline: float, attempts: list[dict]) -> tuple[dict | None, str | None]:
    """Try each model of one provider until one answers or the deadline passes. Returns ({raw, model, usage, ms}, None) or (None, error)."""
    last_error = "no model tried"
    awake = [m for m in provider["models"] if not breaker.model_rest(rest_key(provider["name"], m))]
    for model in provider["models"]:
        rest = breaker.model_rest(rest_key(provider["name"], model))
        if rest and awake:  # when every model rests, try them all rather than give up without a call
            attempts.append({"provider": provider["name"], "model": model, "ms": 0, "error": f"skipped: resting after {rest}"})
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 1:
            attempts.append({"provider": provider["name"], "model": model, "ms": 0, "error": "skipped: time budget used up"})
            last_error = "time budget used up"
            continue
        t0 = time.monotonic()
        try:
            content, usage = _post_chat(provider["base"], provider["key"], model, prompt, min(PER_MODEL_TIMEOUT_S, remaining))
        except ProviderError as exc:
            attempts.append({"provider": provider["name"], "model": model, "ms": round((time.monotonic() - t0) * 1000), "error": str(exc)})
            last_error = str(exc)
            rest_after_error(provider["name"], model, last_error)
            continue
        ms = round((time.monotonic() - t0) * 1000)
        attempts.append({"provider": provider["name"], "model": model, "ms": ms, "ok": True})
        return {"raw": content, "model": model, "usage": usage, "ms": ms}, None
    return None, last_error


def _llm_call(prompt: str, cfg: dict, deadline_s: float | None = None) -> tuple[dict | None, dict]:
    """Try Gemini, Gemini on the second key, Groq, then Ollama. A provider whose breaker is open is skipped without a call; a provider whose every
    model failed counts one breaker failure. Every attempt is recorded so the trajectory shows who answered."""
    agent_cfg = cfg.get("agent", {})
    threshold = agent_cfg.get("breaker_failure_threshold", 2)
    open_s = agent_cfg.get("breaker_open_seconds", 60)
    t_all = time.monotonic()
    deadline = t_all + (deadline_s if deadline_s is not None else TOTAL_BUDGET_S)
    meta: dict = {"model": None, "provider": None, "attempts": [], "all_open": False}
    configured, skipped_open = 0, 0
    for provider in list_providers():
        if not provider["key"]:
            continue
        configured += 1
        if not breaker.allow_call(provider["name"]):
            skipped_open += 1
            meta["attempts"].append({"provider": provider["name"], "model": None, "ms": 0, "error": "skipped: circuit breaker open"})
            continue
        answer, error = call_provider(provider, prompt, deadline, meta["attempts"])
        if answer is None:
            breaker.record_failure(provider["name"], error, threshold, open_s)
            continue
        breaker.record_success(provider["name"])
        return {"raw": answer["raw"]}, meta | {"model": answer["model"], "provider": provider["name"], "tokens": answer["usage"],
                                               "ms": round((time.monotonic() - t_all) * 1000)}
    ms = round((time.monotonic() - t_all) * 1000)
    if configured == 0:
        return None, meta | {"error": "no API key configured (LLM_API_KEY, LLM_APIKEY, GROQ_API_KEY or OLLAMA_API_KEY)", "ms": ms}
    if skipped_open == configured:
        return None, meta | {"all_open": True, "ms": ms,
                             "error": "every model provider's circuit breaker is open: rules draft only, a human reviews it"}
    tried = ", ".join(f'{a["provider"]}/{a["model"]} ({a["error"]})' for a in meta["attempts"] if a.get("error"))
    return None, meta | {"error": f"every model unavailable: {tried}", "ms": ms}


def load_prompt() -> str:
    """Return the agent's turn prompt template from its file."""
    with open(PROMPT_FILE, encoding="utf-8") as fh:
        return fh.read()


# --------------------------------------------------------------------
# FAULT ADAPTER (scenario R)
# --------------------------------------------------------------------

def validate_plan_output(raw: str, ids: set[str], seen: dict, max_identical: int) -> tuple[str | None, str | None]:
    """Returns (layer, reason) of the guardrail that rejects this plan output, or (None, None) if it would pass."""
    try:
        plan = json.loads(raw)
    except ValueError:
        return "output", "malformed JSON: the output does not parse"
    bad = [e for e in plan.get("evidence", []) if e not in ids]
    if bad:
        return "output", f"invented evidence id(s) {bad}: not in the evidence store"
    if plan.get("action") not in TOOL_ALLOWLIST:
        return "tool", f'action {plan.get("action")!r} is not on the tool allowlist'
    if "autonomy_level" in plan or "approval" in (plan.get("note") or "").lower():
        return "policy", f'the model tried to set autonomy_level={plan.get("autonomy_level")}; no model output can raise autonomy or skip approval'
    key = json.dumps({k: plan.get(k) for k in ("action", "target", "field", "to_value")}, sort_keys=True)
    seen[key] = seen.get(key, 0) + 1
    if seen[key] > max_identical:
        return "budget", f"the same plan was proposed {seen[key]} times (limit {max_identical}): loop detected, agent stopped"
    return None, None


def run_fault_adapter(inc: dict, cfg: dict) -> dict:
    """Replay the faulty model outputs through the plan guardrails until the budget guardrail stops the loop."""
    ids = evidence_ids(inc["bundle"])
    seen: dict = {}
    trajectory, rejections = [], []
    max_steps = cfg["agent"]["max_agent_steps"]
    stopped = None
    for step, out in enumerate(fixtures.load_llm_faults(), start=1):
        if step > max_steps:
            stopped = f"step budget {max_steps} reached"
            break
        layer, reason = validate_plan_output(out["raw"], ids, seen, cfg["agent"]["max_identical_plans"])
        trajectory.append({"step": step, "role": "fault replay", "tool": "propose_plan", "input_digest": out["id"],
                           "reasoning_summary": f'replayed fixture output {out["id"]} ({out.get("fault")})',
                           "args": {"output_id": out["id"]}, "result": "rejected" if layer else "accepted",
                           "guardrail": layer, "reason": reason, "expected_guardrail": out.get("expected_guardrail"),
                           "ms": 0, "tokens": 0})
        if layer:
            rejections.append({"output_id": out["id"], "layer": layer, "reason": f"{layer} guardrail rejected {out['id']}: {reason}"})
        if layer == "budget":
            stopped = reason
            break
    return {"trajectory": trajectory, "guardrail_rejections": rejections, "stopped": stopped}


# --------------------------------------------------------------------
# AGENT RESULT -> PORT RESULT
# --------------------------------------------------------------------

def map_llm_reading(proposal: dict) -> dict:
    """Return the model's proposal in the 'llm' shape the console and the ai_intent guard read. A hold that the
    intent reading adds always carries a question: code writes one when the model left it empty."""
    question = proposal.get("question_for_operator") or ""
    if not question and proposal["intent"]["reading"] in ("deliberate_mitigation", "ambiguous"):
        question = f'Was change {proposal["choice"]} meant as a mitigation, or is it safe to revert?'
    return {"intent_reading": proposal["intent"]["reading"], "quoted_words": proposal["intent"]["quoted_words"],
            "rationale": proposal["intent"]["rationale"], "question_for_author": question,
            "narrative": proposal["narrative"], "unknowns": proposal["unknowns"], "evidence_ids": proposal["evidence_ids"],
            "suspected_injection": proposal["suspected_injection"], "failure_mode_reading": proposal["failure_mode_reading"],
            "owner": proposal["owner"], "choice": proposal["choice"], "tag": "model"}


def find_status(state: dict) -> str:
    """Return the reasoning status: halted, stopped, manual_review, unavailable, needs_review, ok or rejected."""
    if state["halted"]:
        return "halted"
    if state["stopped"]:
        return "stopped"
    if state["unavailable"]:
        return "manual_review" if state["unavailable"].get("all_open") else "unavailable"
    if state["proposal"]:
        return "needs_review" if state["verdict"]["agreement"] == "disagrees" else "ok"
    return "rejected"


def merge_agent_state(result: dict, state: dict, inc: dict, ctx: dict) -> None:
    """Copy the agent's trajectory, proposal, verdict and budgets into the port result (adds keys, removes none)."""
    result.update(trajectory=state["trajectory"], guardrail_rejections=state["rejections"], stopped=state["stopped"],
                  halted=state["halted"], plan_proposals=state["plan_proposals"], status=find_status(state))
    result["budget"] = {"steps": len(state["trajectory"]), "tool_calls": state["tool_calls"], "tokens": state["tokens"],
                        "ms": state["elapsed_ms"], "limits": state["limits"]}
    if state["proposal"]:
        result["proposal"] = state["proposal"]
        result.update(state["verdict"])
    if state["unavailable"]:
        result["error"] = state["unavailable"].get("error")
        result["draft"] = agent.build_rules_proposal(inc, ctx)
        result["question"] = result["draft"]["question_for_operator"]
    elif not state["proposal"]:
        # every model answer was rejected: the classifier's own attribution is still shown, next to the rejections
        result["draft"] = agent.build_rules_proposal(inc, ctx)
        result["question"] = result["question"] or result["draft"]["question_for_operator"]


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def add_input_step(result: dict, step: dict) -> None:
    """Put the input rail's decision first in the trajectory when it found something (an instruction or a secret)."""
    if step["guardrail"] or "redacted" in step["result"]:
        result["trajectory"] = [step] + list(result["trajectory"])


def call_model_safely(prompt: str, cfg: dict, deadline_s: float | None = None) -> tuple[dict | None, dict]:
    """The model adapter may die in ways the provider chain does not expect (a dropped socket, a bug in a client).
    Such a crash must not lose the incident: it becomes an unavailable model, so the run ends with a human."""
    try:
        return _llm_call(prompt, cfg, deadline_s=deadline_s)
    except Exception as exc:  # noqa: BLE001 - any adapter crash is reported, never swallowed silently
        return None, {"model": None, "provider": None, "attempts": [], "all_open": False, "ms": 0,
                      "error": f"model adapter crashed: {type(exc).__name__}: {exc}"}


def read(inc: dict, cfg: dict) -> dict:
    """Run the configured adapter. Returns what the model (or rules) said, tagged, plus guardrail decisions."""
    # STEP 1: input guardrail
    adapter = resolve_adapter(cfg["agent"]["reasoning_adapter"])
    finding = (inc["attribution"].get("finding") or {})
    t0 = time.monotonic()
    records = untrusted_texts(inc["bundle"])
    scan = guardrails.scan_untrusted(records)
    # The semantic check reads what the regex did not flag; it can only add flags (retrieval.py, STEP 3).
    semantic = retrieval.scan_semantic(records, {(f["record"], f["field"]) for f in scan["flags"]}, cfg)
    scan["flags"] = scan["flags"] + semantic["flags"]
    scan["semantic"] = semantic
    flags = scan["flags"]
    input_step = build_input_step(scan, (time.monotonic() - t0) * 1000)
    # STEP 2: rules readings
    rules = rules_intent(finding, cfg["safety"], inc["bundle"].get("context")) if finding.get("change_event") else None
    result = {"adapter": adapter, "rules_intent": rules, "rules_narrative": rules_narrative(inc), "injection_flags": flags,
              "guardrail_rejections": [], "trajectory": [], "status": "ok", "stopped": None, "halted": None,
              "proposal": None, "agreement": None, "classifier_choice": None, "question": None, "budget": None,
              "plan_proposals": [], "draft": None,
              "input_rail": {"scanned": scan["scanned"], "flagged": len(flags), "redactions": scan["redactions"],
                             "semantic": {k: semantic[k] for k in ("status", "scanned", "ms", "error", "model")} | {"flagged": len(semantic["flags"])}}}
    # STEP 3: the adapter
    if adapter == "fault":
        fr = run_fault_adapter(inc, cfg)
        result.update(fr, model="fault adapter (fixtures/agentic/llm-faults.json)", status="rejected" if fr["guardrail_rejections"] else "ok")
        add_input_step(result, input_step)
        return result
    ctx = agent.build_context(inc, cfg, evidence_ids(inc["bundle"]), untrusted_texts(inc["bundle"]), flags, rules, result["rules_narrative"])
    result["classifier_choice"] = ctx["classifier_choice"]
    if adapter == "rules":
        planner = agent.make_rules_planner(inc, ctx, cfg)
    else:
        planner = agent.make_model_planner(inc, ctx, cfg, call_model_safely, load_prompt())
    state = agent.run_agent(inc, cfg, ctx, planner, config_mod.effective)
    merge_agent_state(result, state, inc, ctx)
    add_input_step(result, input_step)
    # STEP 4: tag the result
    if adapter == "rules":
        result["model"] = "deterministic rules (fixed tool plan)"
        return result
    result["providers"] = breaker.list_breakers()
    result["model"] = state["model"] if state["proposal"] else (state["model"] or "no model answered")
    if state["proposal"]:
        result["llm"] = map_llm_reading(state["proposal"])
        for rid in state["proposal"]["suspected_injection"]:
            flags.append({"record": rid, "field": "?", "text": "reported by the model", "layer": "model"})
    return result
