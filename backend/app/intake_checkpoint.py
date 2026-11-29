"""Checkpoint clarification position without copying citizen answers into the graph.

The application database owns the conversation and draft. A checkpoint may get
ahead of it if the domain transaction fails; callers reconcile before resuming.
"""
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .checkpoints import checkpoint_store


class ClarificationState(TypedDict):
    conversation_id: str
    revision: int
    pending: str
    question: str
    interruption_id: str


def clarify(state: ClarificationState):
    next_step = interrupt({
        "type": "CLARIFICATION_REQUIRED",
        "interruption_id": state["interruption_id"],
        "workflow_id": state["conversation_id"],
        "draft_version": None,
        "field": state["pending"],
        "question": state["question"],
        "permitted_actions": ["provide_information"],
        "response_schema": {"content": "string"},
    })
    return next_step


def direction(state: ClarificationState):
    return END if state["pending"] == "review" else "clarify"


def build_graph(checkpointer):
    builder = StateGraph(ClarificationState)
    builder.add_node("clarify", clarify)
    builder.add_edge(START, "clarify")
    builder.add_conditional_edges("clarify", direction, {"clarify": "clarify", END: END})
    return builder.compile(checkpointer=checkpointer)


def start_clarification(conversation_id: str, state: dict) -> dict:
    thread = f"intake:{conversation_id}:{uuid4()}"
    config = {"configurable": {"thread_id": thread}, "recursion_limit": 8}
    with checkpoint_store() as saver:
        build_graph(saver).invoke({"conversation_id": conversation_id, "revision": 0, "pending": state["pending"], "question": state["question"], "interruption_id": str(uuid4())}, config)
    return {"_workflow_thread": thread, "_workflow_revision": 0}


def current_clarification(state: dict) -> dict | None:
    thread = state.get("_workflow_thread")
    if not thread or state.get("pending") == "review":
        return None
    with checkpoint_store() as saver:
        snapshot = build_graph(saver).get_state({"configurable": {"thread_id": thread}})
        if snapshot.values.get("revision") != state.get("_workflow_revision") or snapshot.values.get("pending") != state.get("pending"):
            return None
        return snapshot.interrupts[0].value if snapshot.interrupts else None


def resume_clarification(conversation_id: str, previous: dict, next_state: dict) -> dict:
    """Advance a checkpoint, rebuilding it if an earlier domain commit failed."""
    revision = previous.get("_workflow_revision", 0)
    thread = previous.get("_workflow_thread")
    with checkpoint_store() as saver:
        graph = build_graph(saver)
        config = {"configurable": {"thread_id": thread}, "recursion_limit": 8} if thread else None
        snapshot = graph.get_state(config) if config else None
        if not snapshot or not snapshot.next or snapshot.values.get("revision") != revision or snapshot.values.get("pending") != previous["pending"]:
            thread = f"intake:{conversation_id}:{uuid4()}"
            config = {"configurable": {"thread_id": thread}, "recursion_limit": 8}
            graph.invoke({"conversation_id": conversation_id, "revision": revision, "pending": previous["pending"], "question": previous["question"], "interruption_id": str(uuid4())}, config)
        graph.invoke(Command(resume={"revision": revision + 1, "pending": next_state["pending"], "question": next_state["question"], "interruption_id": str(uuid4())}), config)
    return {"_workflow_thread": thread, "_workflow_revision": revision + 1}
