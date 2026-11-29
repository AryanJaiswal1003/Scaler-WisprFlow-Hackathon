import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from uuid import uuid4

from test_api import auth, client


def test_delete_conversation_preserves_case_and_retries_checkpoint_cleanup(client, monkeypatch):
    import app.conversation_deletion as deletion_service
    from app.checkpoints import checkpoint_store
    from app.db import session
    from app.intake_checkpoint import build_graph, start_clarification
    from app.main import app
    from app.models import ConversationMessage, ConversationTurn, VoiceSession, VoiceTurn
    owner = auth(client, "delete-owner@example.com")
    other = auth(client, "delete-other@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    start = client.post("/api/v1/conversations", headers=owner, json={}).json()
    cid, thread = start["id"], start["state"]["_workflow_thread"]
    orphan_thread = start_clarification(cid, {"pending": "category", "question": "Synthetic question"})["_workflow_thread"]
    sid = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": cid}).json()["id"]
    voice = client.post(f"/api/v1/voice/sessions/{sid}/turns", headers=owner, json={"turn_id": str(uuid4()), "transcript": "pothole", "expected_revision": 0})
    assert voice.status_code == 200
    for revision, answer in ((1, "Synthetic road damage"), (2, "Synthetic landmark")):
        response = client.post(f"/api/v1/conversations/{cid}/messages", headers={**owner, "Idempotency-Key": str(uuid4())}, json={"content": answer, "expected_revision": revision})
        assert response.status_code == 200
    draft_id = response.json()["draft_id"]
    from fixture_data import map_point
    assert client.patch(f"/api/v1/complaint-drafts/{draft_id}", headers=owner, json={"category": "pothole", "description": "Synthetic road damage", "location": "Synthetic landmark", **map_point()}).status_code == 200
    assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=2", headers=owner).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "delete-test"}, json={"draft_id": draft_id}).json()["id"]
    client.post("/api/v1/users/me/consents", headers=owner, json={**consent, "granted": False})
    assert client.delete(f"/api/v1/conversations/{cid}", headers=other).status_code == 404
    result = client.delete(f"/api/v1/conversations/{cid}", headers=owner)
    assert result.status_code == 202 and result.json()["status"] == "PENDING"
    job_id = result.json()["job_id"]
    assert client.delete(f"/api/v1/conversations/{cid}", headers=owner).json()["job_id"] == job_id
    assert client.get(f"/api/v1/conversation-deletions/{job_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/conversations/{cid}", headers=owner).status_code == 404
    assert client.get(f"/api/v1/voice/sessions/{sid}", headers=owner).status_code == 404
    assert client.get(f"/api/v1/cases/{case_id}", headers=owner).status_code == 200
    assert client.get(f"/api/v1/complaint-drafts/{draft_id}", headers=owner).status_code == 200
    for db in app.dependency_overrides[session]():
        assert db.scalar(select(func.count()).select_from(ConversationMessage).where(ConversationMessage.conversation_id == cid)) == 0
        assert db.scalar(select(func.count()).select_from(ConversationTurn).where(ConversationTurn.conversation_id == cid)) == 0
        assert db.scalar(select(func.count()).select_from(VoiceSession).where(VoiceSession.conversation_id == cid)) == 0
        assert db.scalar(select(func.count()).select_from(VoiceTurn).where(VoiceTurn.session_id == sid)) == 0
    original = deletion_service.checkpoint_store
    def unavailable(): raise RuntimeError("synthetic checkpoint outage")
    monkeypatch.setattr(deletion_service, "checkpoint_store", unavailable)
    assert client.post(f"/api/v1/conversation-deletions/{job_id}/retry", headers=owner).status_code == 503
    pending = client.get(f"/api/v1/conversation-deletions/{job_id}", headers=owner).json()
    assert pending["status"] == "PENDING" and pending["attempt_count"] == 1 and pending["last_error_code"] == "CHECKPOINT_CLEANUP_FAILED"
    monkeypatch.setattr(deletion_service, "checkpoint_store", original)
    completed = client.post(f"/api/v1/conversation-deletions/{job_id}/retry", headers=owner).json()
    assert completed["status"] == "COMPLETED" and completed["attempt_count"] == 2 and completed["last_error_code"] is None
    assert client.post(f"/api/v1/conversation-deletions/{job_id}/retry", headers=owner).json()["status"] == "COMPLETED"
    with checkpoint_store() as saver:
        graph = build_graph(saver)
        for deleted_thread in (thread, orphan_thread):
            assert not graph.get_state({"configurable": {"thread_id": deleted_thread}}).values


def test_checkpoint_cleanup_can_retry_after_completion_commit_failure(client, monkeypatch):
    from app.models import ConversationDeletion
    owner = auth(client, "delete-recovery@example.com")
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    job_id = client.delete(f"/api/v1/conversations/{cid}", headers=owner).json()["job_id"]
    original = Session.commit
    def fail_commit(db):
        if any(isinstance(item, ConversationDeletion) and item.status == "COMPLETED" for item in db.dirty):
            raise RuntimeError("synthetic completion commit failure")
        return original(db)
    monkeypatch.setattr(Session, "commit", fail_commit)
    assert client.post(f"/api/v1/conversation-deletions/{job_id}/retry", headers=owner).status_code == 503
    monkeypatch.setattr(Session, "commit", original)
    assert client.get(f"/api/v1/conversation-deletions/{job_id}", headers=owner).json()["status"] == "PENDING"
    assert client.post(f"/api/v1/conversation-deletions/{job_id}/retry", headers=owner).json()["status"] == "COMPLETED"


def test_domain_delete_rolls_back_and_worker_cleans_pending_job(client, monkeypatch):
    from app.conversation_deletion import cleanup_pending
    from app.db import session
    from app.main import app
    from app.models import ConversationDeletion
    from app.worker import celery_app
    owner = auth(client, "delete-atomic@example.com")
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    original = Session.commit
    def fail_commit(db):
        if any(isinstance(item, ConversationDeletion) for item in db.new):
            raise RuntimeError("synthetic deletion commit failure")
        return original(db)
    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError):
        client.delete(f"/api/v1/conversations/{cid}", headers=owner)
    monkeypatch.setattr(Session, "commit", original)
    assert client.get(f"/api/v1/conversations/{cid}", headers=owner).status_code == 200
    job_id = client.delete(f"/api/v1/conversations/{cid}", headers=owner).json()["job_id"]
    for db in app.dependency_overrides[session]():
        assert cleanup_pending(db) == {"completed": 1, "failed": 0}
    assert client.get(f"/api/v1/conversation-deletions/{job_id}", headers=owner).json()["status"] == "COMPLETED"
    assert celery_app.conf.beat_schedule["cleanup-conversation-checkpoints"]["task"] == "nagarsuno.cleanup_conversation_checkpoints"


def test_failed_cleanup_rotates_behind_untried_jobs(client, monkeypatch):
    import app.conversation_deletion as service
    from app.db import session
    from app.main import app
    owner = auth(client, "delete-fairness@example.com")
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    ids = []
    for _ in range(2):
        cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
        ids.append(client.delete(f"/api/v1/conversations/{cid}", headers=owner).json()["job_id"])
    original = service.cleanup_job
    def fail_first(db, job_id, owner_id=None):
        if job_id == ids[0]: raise RuntimeError("synthetic persistent failure")
        return original(db, job_id, owner_id)
    monkeypatch.setattr(service, "cleanup_job", fail_first)
    for db in app.dependency_overrides[session]():
        assert service.cleanup_pending(db, limit=1) == {"completed": 0, "failed": 1}
        assert service.cleanup_pending(db, limit=1) == {"completed": 1, "failed": 0}
    assert client.get(f"/api/v1/conversation-deletions/{ids[0]}", headers=owner).json()["status"] == "PENDING"
    assert client.get(f"/api/v1/conversation-deletions/{ids[1]}", headers=owner).json()["status"] == "COMPLETED"
