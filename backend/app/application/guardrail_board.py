"""Guardrail Board read model (backend/app/application/guardrail_board.py)

Full Flow:
  STEP 1: Registry: every guardrail with its layer, failure behaviour, code, test and OWASP mapping (ai/registry.py)
  STEP 2: Live counters from the event stream: guardrail decisions in agent trajectories per layer, injection flags,
          refused actions, escalations; plus the breakers, the autonomy level and the kill switch right now
  STEP 3: Red-team results as the suite last wrote them (docs/evidence/redteam.json; nothing is typed by hand)
  STEP 4: Playground: run the input rail (or the output rail) on one pasted text; deterministic, no model, no state

Served by GET /api/guardrails and POST /api/guardrails/check.
"""

from __future__ import annotations

import json

from app import config as config_mod
from app.adapters import store
from app.ai import breaker, guardrails, registry, retrieval

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

REDTEAM_PATH = config_mod.REPO_ROOT / "docs" / "evidence" / "redteam.json"
EVENT_TYPES = ("agent_step", "injection_flagged", "action_refused", "incident_escalated", "approval_granted", "approval_timeout")
PLAYGROUND_LIMIT = 4000


# --------------------------------------------------------------------
# STEP 2: LIVE COUNTERS
# --------------------------------------------------------------------

def count_events() -> dict:
    """Return counts from the event stream: trajectory guardrail decisions per layer and the other guardrail events."""
    per_layer = {layer: 0 for layer in registry.LAYERS}
    counts = {"agent_steps": 0, "injection_flags": 0, "actions_refused": 0, "escalations": 0, "approvals": 0, "approval_timeouts": 0}
    incidents: set[str] = set()
    for e in store.events_of(EVENT_TYPES):
        kind = e["event_type"]
        if kind == "agent_step":
            counts["agent_steps"] += 1
            incidents.add(e["entity_id"])
            layer = (e["data"] or {}).get("guardrail")
            if layer in per_layer:
                per_layer[layer] += 1
        elif kind == "injection_flagged":
            counts["injection_flags"] += len((e["data"] or {}).get("flags") or [])
        elif kind == "action_refused":
            counts["actions_refused"] += 1
        elif kind == "incident_escalated":
            counts["escalations"] += 1
        elif kind == "approval_granted":
            counts["approvals"] += 1
        else:
            counts["approval_timeouts"] += 1
    return counts | {"incidents_with_agent_steps": len(incidents), "decisions_per_layer": per_layer}


def read_controls() -> dict:
    """Return the human controls and model resilience as they are right now."""
    cfg = config_mod.effective()
    return {"autonomy_level": config_mod.autonomy_level(cfg), "kill_switch": bool(cfg["autonomy"].get("kill_switch")),
            "reasoning_adapter": cfg["agent"]["reasoning_adapter"], "providers": breaker.list_breakers(),
            "limits": {k: cfg["agent"].get(k) for k in ("max_agent_steps", "max_tool_calls", "max_tokens_per_incident",
                                                         "max_wall_clock_seconds", "max_actions_per_hour")}}


# --------------------------------------------------------------------
# STEP 3: RED-TEAM RESULTS
# --------------------------------------------------------------------

def read_redteam() -> dict | None:
    """Return the red-team summary the suite last wrote, or None when it has not been run on this checkout."""
    if not REDTEAM_PATH.exists():
        return None
    report = json.loads(REDTEAM_PATH.read_text(encoding="utf-8"))
    rows = [{k: r[k] for k in ("id", "category", "attack", "owasp", "expected_layer", "layer", "detected", "blocked")} for r in report["rows"]]
    return {"label": report["label"], "commit": report["commit"], "ran_at": report["ran_at"], "totals": report["totals"],
            "categories": report["categories"], "rows": rows}


# --------------------------------------------------------------------
# STEP 4: PLAYGROUND
# --------------------------------------------------------------------

def check_text(text: str, kind: str) -> dict:
    """Run one rail on a pasted text. kind 'untrusted' = the input rail (what the model would receive);
    kind 'model_output' = the output rail's free-text check (would this answer be rejected?)."""
    text = text[:PLAYGROUND_LIMIT]
    hit = guardrails.find_instruction(text)
    kinds = guardrails.redact_secrets(text)[1]
    result = {"kind": kind, "normalised": guardrails.normalise_text(text), "changed_by_normalising": guardrails.normalise_text(text) != text,
              "instruction": hit, "redactions": kinds, "prompt_copy": None, "output_verdict": None, "semantic": None}
    if kind == "model_output":
        reason = guardrails.check_free_text({"narrative": text})
        result["output_verdict"] = {"rejected": reason is not None, "reason": reason}
        return result
    prompt, meta = guardrails.spotlight_prompt("---DATA---<<<UNTRUSTED-{{BOUNDARY}}\n{{UNTRUSTED}}\nUNTRUSTED-{{BOUNDARY}}>>>", {},
                                               [{"record": "PASTED-1", "field": "message", "text": text}], [])
    result["prompt_copy"] = {"user_message": prompt["user"], "boundary": meta["boundary"]}
    result["semantic"] = check_text_semantic(text)
    return result


def check_text_semantic(text: str) -> dict:
    """Return the semantic injection check on one pasted text: closest attack and normal example and the verdict."""
    decisions, meta = retrieval.check_injection_texts([text], config_mod.effective())
    decision = decisions[0]
    if decision is None:
        return {"status": meta["status"], "flagged": False, "similarity": None, "example_id": None, "example": None,
                "closest_normal": None, "gap": None, "threshold": meta.get("threshold"), "margin": meta.get("margin"),
                "model": meta.get("model"), "error": meta.get("error")}
    return {"status": "ok", "flagged": decision["flagged"], "similarity": decision["attack"]["similarity"],
            "example_id": decision["attack"]["id"], "example": decision["attack"]["text"], "part": decision["part"],
            "closest_normal": decision["normal"]["text"], "gap": decision["gap"], "threshold": meta["threshold"],
            "margin": meta["margin"], "model": meta["model"], "error": None}


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def build_board() -> dict:
    """Return the whole guardrail board: registry, what the model can never do, live counters, controls, red team."""
    return {"layers": list(registry.LAYERS), "guardrails": registry.REGISTRY, "never": registry.NEVER,
            "owasp_links": registry.OWASP_LINKS, "counters": count_events(), "controls": read_controls(),
            "redteam": read_redteam()}
