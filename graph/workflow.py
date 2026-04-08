"""LangGraph workflow definition and compilation for the Benefits Eligibility Agent."""

from langgraph.graph import StateGraph, END

from graph.state import BenefitsAgentState
from graph.nodes import (
    profile_loader,
    rule_engine,
    notification_drafter,
    human_review,
    audit_logger,
)


def should_draft_notification(state: BenefitsAgentState) -> str:
    """Route after rule_engine: draft notification only if eligible."""
    if state.get("error"):
        return "audit_logger"
    if state.get("eligibility_result"):
        return "notification_drafter"
    return "audit_logger"


def build_graph() -> StateGraph:
    """Construct and compile the benefits eligibility agent graph."""
    graph = StateGraph(BenefitsAgentState)

    # Add nodes
    graph.add_node("profile_loader", profile_loader)
    graph.add_node("rule_engine", rule_engine)
    graph.add_node("notification_drafter", notification_drafter)
    graph.add_node("human_review", human_review)
    graph.add_node("audit_logger", audit_logger)

    # Define edges
    graph.set_entry_point("profile_loader")
    graph.add_edge("profile_loader", "rule_engine")
    graph.add_conditional_edges(
        "rule_engine",
        should_draft_notification,
        {
            "notification_drafter": "notification_drafter",
            "audit_logger": "audit_logger",
        },
    )
    graph.add_edge("notification_drafter", "human_review")
    graph.add_edge("human_review", "audit_logger")
    graph.add_edge("audit_logger", END)

    return graph.compile()


# Compiled graph singleton
agent_graph = build_graph()


def run_agent_workflow(profile: dict, scheme: dict) -> dict:
    """
    Run the full eligibility workflow for a single citizen-scheme pair.
    Returns the final state dict.
    """
    initial_state = {
        "citizen_profile": profile,
        "scheme_name": scheme["name"],
        "fields_accessed": [],
        "eligibility_result": False,
        "eligibility_reason": "",
        "confidence": 0.0,
        "requires_human_review": True,
        "is_borderline": False,
        "draft_notification": "",
        "human_decision": None,
        "audit_entry": {},
        "error": None,
    }
    result = agent_graph.invoke(initial_state)
    return result
