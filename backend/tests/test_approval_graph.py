from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from app.approval_graph import build_graph

def test_approval_interrupt_survives_reopening_checkpoint_store(tmp_path):
    path = str(tmp_path / "checkpoints.db")
    config = {"configurable": {"thread_id": "workflow-1"}, "recursion_limit": 8}
    with SqliteSaver.from_conn_string(path) as saver:
        graph = build_graph(saver)
        paused = graph.invoke({"draft_id": "draft-1", "draft_version": 3}, config)
        assert paused["__interrupt__"][0].value["type"] == "COMPLAINT_APPROVAL"
    with SqliteSaver.from_conn_string(path) as saver:
        graph = build_graph(saver)
        result = graph.invoke(Command(resume={"action": "approve", "draft_version": 3}), config)
        assert result["decision"] == "approve"

def test_stale_approval_never_becomes_an_approval(tmp_path):
    with SqliteSaver.from_conn_string(str(tmp_path / "checkpoint.db")) as saver:
        graph = build_graph(saver)
        config = {"configurable": {"thread_id": "workflow-2"}, "recursion_limit": 8}
        graph.invoke({"draft_id": "draft-2", "draft_version": 4}, config)
        result = graph.invoke(Command(resume={"action": "approve", "draft_version": 3}), config)
        assert result["decision"] == "stale"

def test_malformed_approval_is_invalid(tmp_path):
    with SqliteSaver.from_conn_string(str(tmp_path / "checkpoint.db")) as saver:
        graph = build_graph(saver)
        config = {"configurable": {"thread_id": "workflow-3"}}
        graph.invoke({"draft_id": "draft-3", "draft_version": 1}, config)
        result = graph.invoke(Command(resume={"action": ["approve"], "draft_version": 1}), config)
        assert result["decision"] == "invalid"
