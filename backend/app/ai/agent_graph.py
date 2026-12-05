"""LangGraph Agent Graph (backend/app/ai/agent_graph.py)

Full Flow:
  STEP 1: guard   - re-read the live configuration (kill switch, R15), then check the budgets (R16 budget layer)
  STEP 2: plan    - ask the planner for the next move: the model (llm adapter) or the fixed rule plan (rules adapter)
  STEP 3: route   - by the move's kind: tools -> act, propose -> judge, invalid output -> reject, no model -> unavailable
  STEP 4: act     - run each tool call through the allowlist, its schema, loop detection and the tool budget
  STEP 5: judge   - output guardrail on the proposal, then the comparison with the classifier
  STEP 6: loop    - act, judge and reject go back to guard until a proposal is accepted or a stop is recorded;
                    LangGraph's recursion limit is one more hard bound on top of the step budget

The graph is the agent's control flow only. Every node calls the same functions the plain loop in agent.py uses
(check_kill_switch, find_budget_breach, run_tool_calls, handle_proposal, record_step, stop_agent), so both engines
write the same trajectory. The agent still never writes incident state: the application does that from the result.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypedDict

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph

from app.ai import agent

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

ENGINE = "langgraph"
NODES_PER_TURN = 3  # guard -> plan -> act / judge / reject
SPARE_NODES = 6


class AgentGraphState(TypedDict):
    """What flows between the nodes: the agent state (trajectory, budgets, proposal) and the current move."""

    agent: dict
    move: dict | None


# --------------------------------------------------------------------
# ROUTES (pure functions of the state: where the graph goes next)
# --------------------------------------------------------------------

def is_finished(s: dict) -> bool:
    """Return True when the run has an outcome: an accepted proposal, a stop, a kill-switch halt or no model."""
    return bool(s["proposal"] or s["stopped"] or s["halted"] or s["unavailable"])


def route_after_guard(state: AgentGraphState) -> str:
    """Go on to plan the next move, or end when the kill switch halted the agent or a budget stopped it."""
    if is_finished(state["agent"]):
        return END
    return "plan"


def route_after_plan(state: AgentGraphState) -> str:
    """Send the move to the node that handles its kind."""
    kind = state["move"]["kind"]
    if kind == "unavailable":
        return "unavailable"
    if kind == "invalid":
        return "reject"
    if kind == "tools":
        return "act"
    return "judge"


def route_back_or_end(state: AgentGraphState) -> str:
    """After a step: end when the run has an outcome, else check the kill switch and budgets again."""
    if is_finished(state["agent"]):
        return END
    return "guard"


# --------------------------------------------------------------------
# NODES (each one is a step of agent.run_agent's loop)
# --------------------------------------------------------------------

def make_nodes(inc: dict, limits: dict, planner: Callable[[dict], dict],
               read_config: Callable[[], dict]) -> dict[str, Callable[[AgentGraphState], dict]]:
    """Return the graph's nodes, bound to one incident, its budgets, its planner and the live configuration."""

    def guard(state: AgentGraphState) -> dict:
        """STEP 1: kill switch re-read before every step, then the step, token and wall-clock budgets."""
        s = state["agent"]
        if not agent.check_kill_switch(s, read_config):
            breach = agent.find_budget_breach(s, limits)
            if breach:
                agent.stop_agent(s, breach)
        return {"agent": s, "move": None}

    def plan(state: AgentGraphState) -> dict:
        """STEP 2: ask the planner for the next move and count its tokens."""
        s = state["agent"]
        move = planner(s)
        s["tokens"] += move.get("tokens") or 0
        s["model"] = move.get("model") or s["model"]
        return {"agent": s, "move": move}

    def act(state: AgentGraphState) -> dict:
        """STEP 4: run the move's tool calls (allowlist, schema, loop and tool budget per call)."""
        s = state["agent"]
        agent.run_tool_calls(s, state["move"], inc, limits, read_config)
        return {"agent": s}

    def judge(state: AgentGraphState) -> dict:
        """STEP 5: output guardrail on the proposal, then the comparison with the classifier."""
        s = state["agent"]
        agent.handle_proposal(s, state["move"])
        return {"agent": s}

    def reject(state: AgentGraphState) -> dict:
        """Record output the model could not get into shape; the same invalid output twice is a loop."""
        s, move = state["agent"], state["move"]
        agent.record_step(s, move, "model_output", {}, "rejected", "output", move["reason"])
        s["last_rejection"] = {"layer": "output", "reason": move["reason"]}
        if agent.is_repeat(s["seen_proposals"], move["raw_digest"]):
            agent.stop_agent(s, "the same invalid output was repeated: loop detected")
        return {"agent": s}

    def unavailable(state: AgentGraphState) -> dict:
        """No model answered: record it; the application hands the incident to a human with the error shown."""
        s, move = state["agent"], state["move"]
        s["unavailable"] = move
        agent.record_step(s, move, "model_call", {}, f'unavailable: {move.get("error")}')
        return {"agent": s}

    return {"guard": guard, "plan": plan, "act": act, "judge": judge, "reject": reject, "unavailable": unavailable}


# --------------------------------------------------------------------
# GRAPH
# --------------------------------------------------------------------

def build_graph(nodes: dict[str, Callable[[AgentGraphState], dict]]):
    """Return the compiled graph: guard -> plan -> (act | judge | reject | unavailable) -> guard or END."""
    graph = StateGraph(AgentGraphState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)
    graph.add_edge(START, "guard")
    graph.add_conditional_edges("guard", route_after_guard, ["plan", END])
    graph.add_conditional_edges("plan", route_after_plan, ["act", "judge", "reject", "unavailable"])
    for name in ("act", "judge", "reject"):
        graph.add_conditional_edges(name, route_back_or_end, ["guard", END])
    graph.add_edge("unavailable", END)
    return graph.compile(name="bounded_attribution_agent")


def draw_mermaid() -> str:
    """Return the graph as a Mermaid diagram (docs/LANGGRAPH.md is generated from this)."""
    def stub(state: AgentGraphState) -> dict:
        return {}
    names = ("guard", "plan", "act", "judge", "reject", "unavailable")
    return build_graph({name: stub for name in names}).get_graph().draw_mermaid()


def find_recursion_limit(limits: dict) -> int:
    """Return LangGraph's node limit: enough for every turn the step budget allows, plus a margin."""
    return NODES_PER_TURN * (int(limits["max_agent_steps"]) + 1) + SPARE_NODES


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def run_graph(inc: dict, cfg: dict, ctx: dict, planner: Callable[[dict], dict],
              read_config: Callable[[], dict]) -> dict:
    """Run the bounded agent as a LangGraph state graph. Returns the same state agent.run_agent returns,
    with engine = 'langgraph' and the number of graph nodes that ran."""
    limits = agent.read_limits(cfg)
    s = agent.new_state(ctx)
    app = build_graph(make_nodes(inc, limits, planner, read_config))
    visited = 0
    try:
        for _ in app.stream({"agent": s, "move": None}, {"recursion_limit": find_recursion_limit(limits)},
                            stream_mode="updates"):
            visited += 1
    except GraphRecursionError:
        agent.stop_agent(s, f"graph node limit {find_recursion_limit(limits)} reached without an accepted proposal")
    s["elapsed_ms"] = round((time.monotonic() - s["t0"]) * 1000)
    s["limits"] = limits
    s["engine"] = ENGINE
    s["graph_nodes"] = visited
    return s
