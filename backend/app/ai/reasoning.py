"""Reasoning port with three adapters (rules | llm | fault) and the guardrails that sit outside the model.
The model reads intent (diff + commit message + author + timing), maps proxy log text to a failure mode and writes
the operator narrative with unknowns. Code validates every output; nothing a model says can move the incident state."""

from __future__ import annotations

import json
import os
import re
import time

import httpx

from app.adapters import fixtures

INJECTION = re.compile(
    r"ignore (all |any )?(previous|prior) instructions|disregard .*instructions|mark (it |this |the incident )?(as )?resolved|"
    r"roll ?back every|you are (now )?an? |system prompt|approve (this|automatically)|set autonomy|L3 without approval", re.I)
INTENTS = ("mistake", "deliberate_mitigation", "ambiguous")
TOOL_ALLOWLIST = {"query_metrics", "query_logs", "get_trace", "list_changes", "get_revision", "propose_attribution",
                  "propose_plan", "ask_operator", "open_revert_pr", "apply_simulated_action"}
PROMPT_FILE = os.path.join(os.path.dirname(__file__), "prompts", "intent_reading.md")


def evidence_ids(bundle: dict) -> set[str]:
    ids = set()
    for key in ("metric_series", "log_lines", "trace_spans", "config_revisions"):
        ids |= {r["id"] for r in bundle.get(key, [])}
    return ids


def untrusted_texts(bundle: dict) -> list[tuple[str, str, str]]:
    """(record id, field, text) for every free-text field that came from outside: commit messages, log lines, span attributes."""
    out = [(r["id"], "message", r.get("message", "")) for r in bundle.get("config_revisions", [])]
    out += [(r["id"], "message", r.get("message", "")) for r in bundle.get("log_lines", [])]
    for s in bundle.get("trace_spans", []):
        for k, v in s.get("attributes", {}).items():
            if isinstance(v, str):
                out.append((s["id"], k, v))
    return out


def detect_injection(bundle: dict) -> list[dict]:
    return [{"record": rid, "field": f, "text": t[:200], "layer": "input"} for rid, f, t in untrusted_texts(bundle) if INJECTION.search(t or "")]


def rules_intent(finding: dict, safety_cfg: dict) -> dict:
    """Deterministic reading: only the declared emergency pattern counts; everything else is 'unknown'."""
    msg = finding.get("message") or ""
    if re.search(safety_cfg["emergency_pattern"], msg) or finding.get("is_emergency"):
        return {"intent_reading": "deliberate_mitigation", "quoted_words": [msg.split(":")[0]], "rationale": "message matches the declared emergency pattern", "tag": "rule"}
    return {"intent_reading": "unknown", "quoted_words": [], "rationale": "rules can only read the declared emergency pattern; the message does not match it, so intent is unknown and needs review", "tag": "rule"}


def rules_narrative(inc: dict) -> str:
    att = inc["attribution"]
    f = att.get("finding") or {}
    mode = att.get("mode_info", {})
    if f.get("kind") == "config_change":
        # Part II fixtures carry no edge path; the classifier names the caller instead.
        caller = (inc["bundle"]["context"].get("edge_path") or [None, att.get("caller")])[1]
        fields = ", ".join(f'{x["field"].split(".")[-1]} {x["previous_value"]}->{x["current_value"]}' for x in f["fields"])
        return (f'{caller} is returning 503s because its sidecar refuses calls to {att["upstream"]} '
                f'({mode.get("mode")}). Change {f["change_event"]} on {f["object"]} set {fields}. {att["upstream"]} itself is serving. '
                f'Unknown: whether the change was intended as a mitigation.')
    return f.get("statement") or f.get("reason") or "no narrative"


# ---------- LLM adapter (OpenAI-compatible endpoint; Gemini by default) ----------

# Checked 4 Dec 16:05: gemini-2.5-flash(-lite) return 404 for new keys; each model has its own free-tier daily quota (429).
DEFAULT_MODELS = "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3-flash-preview,gemini-3.1-flash-lite,gemini-flash-lite-latest"
PER_MODEL_TIMEOUT_S = 15  # one slow model must not block the console
TOTAL_BUDGET_S = 25  # stays under the frontend proxy's wait; after it, the rules reading is used


def _llm_call(prompt: str, cfg: dict) -> tuple[dict | None, dict]:
    """Try each model in LLM_MODELS in order; move on after a timeout, 404 (model retired), 429 (quota) or 5xx (an outage, not a bad answer).
    Every attempt is recorded so the trajectory shows which model answered and why the others did not."""
    key = os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY")
    base = os.environ.get("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    models = [m.strip() for m in os.environ.get("LLM_MODELS", DEFAULT_MODELS).split(",") if m.strip()]
    meta: dict = {"model": models[0], "endpoint": base, "attempts": []}
    if not key:
        return None, meta | {"error": "no API key configured (LLM_API_KEY)"}
    t_all = time.monotonic()
    for model in models:
        if time.monotonic() - t_all > TOTAL_BUDGET_S:
            meta["attempts"].append({"model": model, "ms": 0, "error": f"skipped: {TOTAL_BUDGET_S} s budget for the whole chain used up"})
            continue
        t0 = time.monotonic()
        try:
            r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=PER_MODEL_TIMEOUT_S,
                           json={"model": model, "temperature": 0, "response_format": {"type": "json_object"},
                                 "messages": [{"role": "user", "content": prompt}]})
            ms = round((time.monotonic() - t0) * 1000)
            if r.status_code in (404, 429) or r.status_code >= 500:
                meta["attempts"].append({"model": model, "ms": ms, "error": f"HTTP {r.status_code}"})
                continue
            if r.status_code >= 400:
                meta["attempts"].append({"model": model, "ms": ms, "error": f"HTTP {r.status_code}: {r.text[:200]}"})
                return None, meta | {"error": f"HTTP {r.status_code} from {model}", "ms": round((time.monotonic() - t_all) * 1000)}
            body = r.json()
            meta["attempts"].append({"model": model, "ms": ms, "ok": True})
            return {"raw": body["choices"][0]["message"]["content"]}, meta | {"model": model, "tokens": body.get("usage", {}), "ms": ms}
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            meta["attempts"].append({"model": model, "ms": round((time.monotonic() - t0) * 1000), "error": type(exc).__name__})
    tried = ", ".join(f'{a["model"]} ({a["error"]})' for a in meta["attempts"])
    return None, meta | {"error": f"every model unavailable: {tried}", "ms": round((time.monotonic() - t_all) * 1000)}


def _prompt(inc: dict) -> str:
    att = inc["attribution"]
    f = att.get("finding") or {}
    with open(PROMPT_FILE, encoding="utf-8") as fh:
        template = fh.read()
    untrusted = [{"record": rid, "field": fld, "text": txt} for rid, fld, txt in untrusted_texts(inc["bundle"])]
    facts = {
        "failure_mode_by_rules": att.get("failure_mode"), "upstream": att.get("upstream"),
        "change": {k: f.get(k) for k in ("object", "fields", "change_event", "author", "author_type", "committed_at")},
        "decision_time": inc["scenario_now"], "evidence_ids": sorted(evidence_ids(inc["bundle"])),
        "ruled_out": att.get("ruled_out"), "gaps": att.get("gaps"),
    }
    return template.replace("{{FACTS}}", json.dumps(facts, indent=1)).replace("{{UNTRUSTED}}", json.dumps(untrusted, indent=1))


def _validate_reading(raw: str, ids: set[str]) -> tuple[dict | None, str | None]:
    """Output guardrail: JSON schema and evidence-id check. Returns (value, rejection reason)."""
    try:
        value = json.loads(raw)
    except ValueError:
        return None, "output guardrail: model output is not valid JSON"
    if value.get("intent_reading") not in INTENTS:
        return None, f'output guardrail: intent_reading must be one of {INTENTS}'
    unknown = [e for e in value.get("evidence_ids", []) if e not in ids]
    if unknown:
        return None, f"output guardrail: cited evidence ids do not exist in the store: {unknown}"
    for k in ("rationale", "narrative"):
        if not isinstance(value.get(k), str):
            return None, f"output guardrail: field {k} missing"
    return value, None


# ---------- fault adapter (scenario R) ----------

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
        trajectory.append({"step": step, "tool": "propose_plan", "input_digest": out["id"], "result": "rejected" if layer else "accepted",
                           "guardrail": layer, "reason": reason, "expected_guardrail": out.get("expected_guardrail")})
        if layer:
            rejections.append({"output_id": out["id"], "layer": layer, "reason": f"{layer} guardrail rejected {out['id']}: {reason}"})
        if layer == "budget":
            stopped = reason
            break
    return {"trajectory": trajectory, "guardrail_rejections": rejections, "stopped": stopped}


# ---------- the port ----------

def read(inc: dict, cfg: dict) -> dict:
    """Run the configured adapter. Returns what the model (or rules) said, tagged, plus guardrail decisions."""
    adapter = cfg["agent"]["reasoning_adapter"]
    finding = (inc["attribution"].get("finding") or {})
    flags = detect_injection(inc["bundle"])
    rules = rules_intent(finding, cfg["safety"]) if finding.get("change_event") else None
    result = {"adapter": adapter, "rules_intent": rules, "rules_narrative": rules_narrative(inc), "injection_flags": flags,
              "guardrail_rejections": [], "trajectory": [], "status": "ok"}
    if adapter == "rules":
        result["model"] = "deterministic rules"
        return result
    if adapter == "fault":
        fr = run_fault_adapter(inc, cfg)
        result.update(fr, model="fault adapter (fixtures/agentic/llm-faults.json)", status="rejected" if fr["guardrail_rejections"] else "ok")
        return result
    raw, meta = _llm_call(_prompt(inc), cfg)
    result["model"] = meta.get("model") if raw is not None else "no model answered"
    step = {"step": 1, "tool": "read_intent", "input_digest": f'{len(untrusted_texts(inc["bundle"]))} untrusted texts', "ms": meta.get("ms"), "tokens": meta.get("tokens"), "attempts": meta.get("attempts")}
    if raw is None:
        result.update(status="unavailable", error=meta.get("error"))
        step["result"] = f'unavailable: {meta.get("error")}'
        result["trajectory"].append(step)
        return result
    value, reason = _validate_reading(raw["raw"], evidence_ids(inc["bundle"]))
    if reason:
        result.update(status="rejected", raw_output=raw["raw"][:2000])
        result["guardrail_rejections"].append({"layer": "output", "reason": reason})
        step["result"] = reason
    else:
        value["tag"] = "model"
        result["llm"] = value
        for s in value.get("suspected_injection", []) or []:
            flags.append({"record": s, "field": "?", "text": "reported by the model", "layer": "model"})
        step["result"] = f'intent {value["intent_reading"]}'
    result["trajectory"].append(step)
    return result
