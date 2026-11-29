"""Keyless LangGraph AG-UI agent that fills RTI form fields from a case packet."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from .rti import build_rti_form, rti_capabilities

try:
    from copilotkit import CopilotKitState
except ImportError:  # pragma: no cover
    from typing_extensions import TypedDict
    from langgraph.graph.message import add_messages
    from typing import Annotated

    class CopilotKitState(TypedDict):
        messages: Annotated[list, add_messages]


class RtiAgentState(CopilotKitState):
    case_packet: dict[str, Any]
    form: dict[str, Any]
    status: str
    agent_mode: str
    filed: bool
    government_reference: str | None
    portal_url: str
    portal_label: str


def _fill_from_packet(state: RtiAgentState) -> dict[str, Any]:
    packet = state.get("case_packet") or {}
    caps = rti_capabilities()
    form = build_rti_form(packet=packet, portal_label=caps["portal_label"], portal_url=caps["portal_url"])
    return {
        "form": form,
        "status": "filled",
        "agent_mode": "keyless",
        "filed": False,
        "government_reference": None,
        "portal_url": caps["portal_url"],
        "portal_label": caps["portal_label"],
        "messages": [
            AIMessage(
                content=(
                    "I filled every RTI field from your NagarSuno case records. "
                    "Review the form, then open the government website to finish identity, fee and submit steps. "
                    "NagarSuno has not filed this RTI and has no government registration number."
                )
            )
        ],
    }


def build_rti_graph():
    graph = StateGraph(RtiAgentState)
    graph.add_node("fill_rti_form", _fill_from_packet)
    graph.add_edge(START, "fill_rti_form")
    graph.add_edge("fill_rti_form", END)
    return graph.compile(checkpointer=MemorySaver())


rti_graph = build_rti_graph()
