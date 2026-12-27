from __future__ import annotations

from functools import lru_cache
from typing import Any, Optional

from src.agents.calling_agent import run_calling_agent
from src.agents.decision_agent import run_decision_agent
from src.agents.detail_agent import run_detail_agent
from src.graph.state import ShramiiGraphState


def _calling_node(state: ShramiiGraphState) -> dict[str, Any]:
    update = run_calling_agent(dict(state))
    update["executed_nodes"] = [*state.get("executed_nodes", []), "calling_agent"]
    return update


def _detail_node(state: ShramiiGraphState) -> dict[str, Any]:
    update = run_detail_agent(dict(state))
    update["executed_nodes"] = [*state.get("executed_nodes", []), "detail_agent"]
    return update


def _decision_node(state: ShramiiGraphState) -> dict[str, Any]:
    update = run_decision_agent(dict(state))
    update["executed_nodes"] = [*state.get("executed_nodes", []), "decision_agent"]
    return update


def _human_handoff_node(state: ShramiiGraphState) -> dict[str, Any]:
    reason = state.get("escalation_reason") or state.get("decision_reason") or "Manual review required."
    return {
        "needs_human": True,
        "escalation_reason": reason,
        "decision": "escalated_human",
        "decision_reason": f"Human handoff triggered for {state.get('booking_id')}: {reason}",
        "executed_nodes": [*state.get("executed_nodes", []), "human_handoff"],
    }


def _end_pending_node(state: ShramiiGraphState) -> dict[str, Any]:
    action = state.get("call_action")
    decision_map = {
        "invalid": "pending_retry",
        "no_answer": "pending_no_answer",
        "dnc": "dnc_blocked",
    }
    return {
        "decision": decision_map.get(action, "pending_retry"),
        "executed_nodes": [*state.get("executed_nodes", []), "end_pending"],
    }


def _route_after_calling(state: ShramiiGraphState) -> str:
    action = state.get("call_action")
    if action in {"press_1", "press_3", "free_text"}:
        return "detail_agent"
    if action == "press_2":
        return "decision_agent"
    return "end_pending"


def _route_after_detail(state: ShramiiGraphState) -> str:
    if state.get("needs_human"):
        return "human_handoff"
    return "decision_agent"


def _route_after_decision(state: ShramiiGraphState) -> str:
    if state.get("needs_human"):
        return "human_handoff"
    return "end"


@lru_cache(maxsize=1)
def build_workflow():
    """Compile the executable LangGraph StateGraph for Shramii's three agents."""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(ShramiiGraphState)
    graph.add_node("calling_agent", _calling_node)
    graph.add_node("detail_agent", _detail_node)
    graph.add_node("decision_agent", _decision_node)
    graph.add_node("human_handoff", _human_handoff_node)
    graph.add_node("end_pending", _end_pending_node)

    graph.add_edge(START, "calling_agent")
    graph.add_conditional_edges(
        "calling_agent",
        _route_after_calling,
        {
            "detail_agent": "detail_agent",
            "decision_agent": "decision_agent",
            "end_pending": "end_pending",
        },
    )
    graph.add_conditional_edges(
        "detail_agent",
        _route_after_detail,
        {
            "human_handoff": "human_handoff",
            "decision_agent": "decision_agent",
        },
    )
    graph.add_conditional_edges(
        "decision_agent",
        _route_after_decision,
        {
            "human_handoff": "human_handoff",
            "end": END,
        },
    )
    graph.add_edge("human_handoff", END)
    graph.add_edge("end_pending", END)
    return graph.compile()


def run_workflow(
    initial_state: ShramiiGraphState,
    run_name: Optional[str] = None,
    tags: Optional[list[str]] = None,
) -> tuple[ShramiiGraphState, Optional[str]]:
    """Execute the compiled LangGraph workflow and return (final_state, langsmith_run_id)."""
    import uuid

    app = build_workflow()
    run_id = uuid.uuid4()
    config = {
        "run_id": run_id,
        "run_name": run_name or f"shramii-{initial_state.get('booking_id', 'visit')}",
        "tags": tags or ["shramii", "repair-ops"],
        "metadata": {
            "booking_id": initial_state.get("booking_id"),
            "customer_id": initial_state.get("customer_id"),
        },
    }
    result = app.invoke(initial_state, config=config)
    return result, str(run_id)
