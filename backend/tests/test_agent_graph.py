"""The LangGraph engine (app/ai/agent_graph.py) runs the same bounded agent as the plain loop: every scenario gives the
same trajectory, proposal, verdict and stop reasons on both engines, and the graph has its own hard node limit."""

import pytest
from fastapi.testclient import TestClient

from app.adapters import store
from app.ai import agent, agent_graph, breaker
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}
SCENARIOS = list("ABCDEFGHIJKLMNOPQ")
TIMING_KEYS = ("ms",)


def strip_timing(trajectory: list[dict]) -> list[dict]:
    """Return the trajectory without wall-clock fields (the only thing allowed to differ between runs)."""
    return [{k: v for k, v in step.items() if k not in TIMING_KEYS} for step in trajectory]


def run_ai(engine: str, scenario: str, monkeypatch) -> dict:
    """Run one scenario through the API on the given engine with the rules adapter; return the AI section."""
    monkeypatch.setenv("CHA_AGENT_ENGINE", engine)
    store.reset()
    breaker.reset_breakers()
    client = TestClient(app)
    client.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    inc = client.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"})
    assert inc.status_code == 200, inc.text
    return inc.json()["ai"]


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_both_engines_give_the_same_result(scenario, monkeypatch):
    native = run_ai("native", scenario, monkeypatch)
    graph = run_ai("langgraph", scenario, monkeypatch)
    assert strip_timing(graph["trajectory"]) == strip_timing(native["trajectory"])
    for key in ("status", "stopped", "halted", "proposal", "agreement", "classifier_choice", "question", "draft",
                "guardrail_rejections", "plan_proposals"):
        assert graph.get(key) == native.get(key), key
    assert graph["budget"]["steps"] == native["budget"]["steps"]
    assert graph["budget"]["tool_calls"] == native["budget"]["tool_calls"]


def test_langgraph_is_the_default_engine(monkeypatch):
    monkeypatch.delenv("CHA_AGENT_ENGINE", raising=False)
    assert agent.read_engine() == "langgraph"
    monkeypatch.setenv("CHA_AGENT_ENGINE", "native")
    assert agent.read_engine() == "native"


def minimal_incident() -> tuple[dict, dict, dict]:
    """Return an incident with an empty bundle, a config and the agent context for direct runs."""
    inc = {"id": "INC-G", "scenario_now": None,
           "bundle": {"log_lines": [], "metric_series": [], "trace_spans": [], "config_revisions": []},
           "attribution": {"status": "declined", "finding": {}, "evidence": [], "gaps": []}}
    cfg = {"agent": {"max_agent_steps": 12, "max_tool_calls": 10, "min_step_interval_ms": 0},
           "autonomy": {"per_action": {"roll_back": "L2"}, "kill_switch": False, "default": "L1"},
           "safety": {"emergency_pattern": "^EMERGENCY-"}}
    return inc, cfg, agent.build_context(inc, cfg, set(), [], [], None, "n/a")


def test_graph_records_engine_and_nodes_and_keeps_the_step_budget(monkeypatch):
    monkeypatch.setenv("CHA_AGENT_ENGINE", "langgraph")
    inc, cfg, ctx = minimal_incident()
    cfg["agent"]["max_agent_steps"] = 2
    counter = iter(range(100))

    def planner(state):
        return {"kind": "tools", "calls": [{"tool": "query_logs", "args": {"limit": next(counter) % 20 + 1}}],
                "ms": 0, "tokens": 0, "summary": ""}

    state = agent.run_agent(inc, cfg, ctx, planner, lambda: cfg)
    assert state["engine"] == "langgraph" and state["graph_nodes"] > 0
    assert "step budget 2" in state["stopped"] and len(state["trajectory"]) == 3


def test_graph_node_limit_is_a_hard_stop_even_if_the_step_budget_never_fires(monkeypatch):
    inc, cfg, ctx = minimal_incident()
    monkeypatch.setattr(agent, "find_budget_breach", lambda state, limits: None)
    monkeypatch.setattr(agent, "run_tool_calls", lambda state, move, inc, limits, read_config: None)

    def planner(state):
        return {"kind": "tools", "calls": [], "ms": 0, "tokens": 0, "summary": ""}

    state = agent_graph.run_graph(inc, cfg, ctx, planner, lambda: cfg)
    assert "graph node limit" in state["stopped"]
    assert state["trajectory"][-1]["guardrail"] == "budget"


def test_kill_switch_halts_the_graph_before_the_first_step():
    inc, cfg, ctx = minimal_incident()
    halted = {**cfg, "autonomy": {**cfg["autonomy"], "kill_switch": True}}
    calls = []

    def planner(state):
        calls.append(1)
        return {"kind": "tools", "calls": [], "ms": 0, "tokens": 0, "summary": ""}

    state = agent_graph.run_graph(inc, cfg, ctx, planner, lambda: halted)
    assert state["halted"] and not calls


def test_a_missing_langgraph_falls_back_to_the_native_loop_and_says_so(monkeypatch):
    import builtins
    import sys

    real_import = builtins.__import__

    def refuse_graph(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "langgraph" or name.startswith("langgraph.") or (fromlist and "agent_graph" in fromlist):
            raise ImportError("No module named 'langgraph' (forced by the test)")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.delitem(sys.modules, "app.ai.agent_graph", raising=False)
    monkeypatch.setattr(builtins, "__import__", refuse_graph)
    monkeypatch.setenv("CHA_AGENT_ENGINE", "langgraph")
    inc, cfg, ctx = minimal_incident()
    cfg["agent"]["max_agent_steps"] = 2
    counter = iter(range(100))

    def planner(state):
        return {"kind": "tools", "calls": [{"tool": "query_logs", "args": {"limit": next(counter) % 20 + 1}}],
                "ms": 0, "tokens": 0, "summary": ""}

    state = agent.run_agent(inc, cfg, ctx, planner, lambda: cfg)
    assert state["engine"] == "native (fallback)"
    assert state["trajectory"][0]["tool"] == "agent_engine" and "ImportError" in state["trajectory"][0]["result"]
    assert "step budget 2" in state["stopped"]


def test_a_crash_inside_the_graph_falls_back_to_the_native_loop(monkeypatch):
    inc, cfg, ctx = minimal_incident()
    monkeypatch.setenv("CHA_AGENT_ENGINE", "langgraph")

    def broken_build(nodes):
        raise RuntimeError("graph compile failed (forced by the test)")

    monkeypatch.setattr(agent_graph, "build_graph", broken_build)
    cfg["agent"]["max_agent_steps"] = 2
    counter = iter(range(100))

    def planner(state):
        return {"kind": "tools", "calls": [{"tool": "query_logs", "args": {"limit": next(counter) % 20 + 1}}],
                "ms": 0, "tokens": 0, "summary": ""}

    state = agent.run_agent(inc, cfg, ctx, planner, lambda: cfg)
    assert state["engine"] == "native (fallback)" and "RuntimeError" in state["engine_fallback"]


def test_graph_shape_is_the_documented_one():
    diagram = agent_graph.draw_mermaid()
    for edge in ("__start__ --> guard", "guard -.-> plan", "plan -.-> act", "plan -.-> judge", "plan -.-> reject",
                 "plan -.-> unavailable", "act -.-> guard", "judge -.-> __end__", "unavailable --> __end__"):
        assert edge in diagram, edge
