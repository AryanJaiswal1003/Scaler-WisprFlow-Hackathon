"""Checkpointable approval decision; never writes or approves a domain record.

The caller must authenticate, verify ownership and compare the resulting version
against the current database record in the same transaction as any domain write.
"""
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

class ApprovalState(TypedDict, total=False):
    draft_id: str
    draft_version: int
    decision: str

def request_approval(state: ApprovalState):
    answer = interrupt({"type": "COMPLAINT_APPROVAL", "draft_id": state["draft_id"], "draft_version": state["draft_version"], "allowed_actions": ["approve", "reject"]})
    if not isinstance(answer, dict): return {"decision": "invalid"}
    if answer.get("draft_version") != state["draft_version"] or type(answer.get("draft_version")) is not int:
        return {"decision": "stale"}
    if not isinstance(answer.get("action"), str) or answer["action"] not in {"approve", "reject"}: return {"decision": "invalid"}
    return {"decision": answer["action"]}

def build_graph(checkpointer):
    builder = StateGraph(ApprovalState)
    builder.add_node("request_approval", request_approval)
    builder.add_edge(START, "request_approval")
    builder.add_edge("request_approval", END)
    return builder.compile(checkpointer=checkpointer)
