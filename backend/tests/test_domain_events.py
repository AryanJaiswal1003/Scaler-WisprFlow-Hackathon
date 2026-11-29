import io
from PIL import Image
from sqlalchemy.orm import Session
from test_api import auth, client, login
from app.db import session
from app.main import app
from app.models import OutboxEvent, Task
from app.outbox import drain_notifications
from fixture_data import draft_json, map_point

def drain():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try: return drain_notifications(db)
    finally: dependency.close()

def submitted_case(client, owner, description="A pothole and a leaking water pipeline beside the market"):
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": description, "location": "Demonstration market", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200
    return client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "domain-events"}, json={"draft_id": draft["id"]}).json()["id"]

def test_dependencies_follow_stored_tasks_and_case_access(client):
    owner = auth(client, "deps-owner@example.com")
    stranger = auth(client, "deps-stranger@example.com")
    case_id = submitted_case(client, owner)
    denied = client.get(f"/api/v1/cases/{case_id}/dependencies", headers=stranger)
    graph = client.get(f"/api/v1/cases/{case_id}/dependencies", headers=owner).json()
    assert denied.status_code == 404
    assert graph["routing_mode"] == "source_backed_rules"
    assert graph["simulated"] is False and graph["jurisdiction_verified"] is False
    by_key = {task["key"]: task for task in graph["tasks"]}
    assert by_key["water"]["blocked"] is False and by_key["water"]["prerequisite_task_id"] is None
    assert by_key["road"]["blocked"] is True and by_key["road"]["depends_on"] == "water"
    assert by_key["road"]["prerequisite_task_id"] == by_key["water"]["id"]

def test_task_transitions_notify_owner_and_assigned_officer_without_complaint_text(client, monkeypatch):
    owner = auth(client, "task-events-owner@example.com")
    stranger = auth(client, "task-events-stranger@example.com")
    admin = login(client, "admin@example.com")
    water_officer = login(client, "officer@example.com")
    road_officer = login(client, "other-officer@example.com")
    water_id = client.get("/api/v1/users/me", headers=water_officer).json()["id"]
    road_id = client.get("/api/v1/users/me", headers=road_officer).json()["id"]
    case_id = submitted_case(client, owner)
    graph = client.get(f"/api/v1/cases/{case_id}/dependencies", headers=owner).json()
    tasks = {task["key"]: task for task in graph["tasks"]}
    assert client.post(f"/api/v1/tasks/{tasks['water']['id']}/assign", headers=admin, json={"officer_id": water_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{tasks['road']['id']}/assign", headers=admin, json={"officer_id": road_id}).status_code == 200
    original = Session.commit
    def fail_completion(db):
        if any(isinstance(item, OutboxEvent) and item.event_type == "department.task.completed" for item in db.new):
            raise RuntimeError("synthetic completion failure")
        return original(db)
    monkeypatch.setattr(Session, "commit", fail_completion)
    with pytest_raises():
        client.post(f"/api/v1/tasks/{tasks['water']['id']}/actions", headers=water_officer, json={"action": "Leak inspected", "complete": True})
    monkeypatch.setattr(Session, "commit", original)
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        assert db.get(Task, tasks["water"]["id"]).status == "READY"
        assert db.get(Task, tasks["road"]["id"]).status == "BLOCKED_BY_DEPENDENCY"
        assert db.query(OutboxEvent).filter_by(event_type="department.task.completed").count() == 0
    finally:
        dependency.close()
    assert client.post(f"/api/v1/tasks/{tasks['water']['id']}/actions", headers=water_officer, json={"action": "Leak inspected", "complete": True}).status_code == 200
    assert drain() >= 1 and drain() == 0
    owner_messages = [item["message"] for item in client.get("/api/v1/notifications", headers=owner).json()]
    road_messages = [item["message"] for item in client.get("/api/v1/notifications", headers=road_officer).json()]
    assert any("recorded complete" in message for message in owner_messages)
    assert any("no longer blocked" in message for message in owner_messages)
    assert any("no longer blocked" in message for message in road_messages)
    assert client.get("/api/v1/notifications", headers=stranger).json() == []
    assert all("Demonstration market" not in message and "leaking" not in message for message in owner_messages + road_messages)
    assert client.get(f"/api/v1/cases/{case_id}/dependencies", headers=road_officer).json()["tasks"]
    refreshed = {task["key"]: task for task in client.get(f"/api/v1/cases/{case_id}/dependencies", headers=owner).json()["tasks"]}
    assert refreshed["water"]["blocked"] is False and refreshed["road"]["blocked"] is False

def pytest_raises():
    import pytest
    return pytest.raises(RuntimeError)

def test_dispute_confirmation_and_escalation_reach_the_assigned_officer(client):
    owner = auth(client, "decision-owner@example.com")
    stranger = auth(client, "decision-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id = submitted_case(client, owner, "Large pothole near the demonstration market")
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()["tasks"][0]["id"]
    response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers={**officer, "Idempotency-Key": "decision-response"}, json={"text": "Recorded for citizen review"})
    assert response.status_code == 404
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers={**officer, "Idempotency-Key": "decision-response"}, json={"text": "Recorded for citizen review"})
    version = response.json()["assessment"]["version"]
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=owner, json={"comment": "The pothole is still there", "assessment_version": version}).status_code == 200
    created = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**owner, "Idempotency-Key": "decision-dossier"})
    dossier = created.json()
    assert client.post(f"/api/v1/escalations/{dossier['id']}/approve", headers=owner, json={"version": dossier["version"], "content_hash": dossier["content_hash"]}).status_code == 200
    assert client.post(f"/api/v1/escalations/{dossier['id']}/export", headers=owner).status_code == 200
    assert drain() >= 1 and drain() == 0
    officer_text = " ".join(item["message"] for item in client.get("/api/v1/notifications", headers=officer).json())
    owner_text = " ".join(item["message"] for item in client.get("/api/v1/notifications", headers=owner).json())
    assert "disputed the latest response" in officer_text
    assert "escalation draft was created" in officer_text
    assert "approved for export" in officer_text
    assert "export was prepared" in officer_text
    assert "disputed the latest response" not in owner_text
    assert "pothole is still there" not in officer_text
    assert client.get("/api/v1/notifications", headers=stranger).json() == []

def test_missing_notification_recipient_is_retained(client):
    owner = auth(client, "recipient-owner@example.com")
    case_id = submitted_case(client, owner, "Large pothole near the demonstration market")
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        bad = OutboxEvent(event_type="department.task.assigned", aggregate_id=case_id, payload={"schema_version": 1, "case_id": case_id, "recipient_id": "missing-user"})
        db.add(bad); db.commit(); bad_id = bad.id
    finally:
        dependency.close()
    assert drain() >= 1
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        stored = db.get(OutboxEvent, bad_id)
        assert stored.failure_code == "RECIPIENT_NOT_FOUND" and stored.published_at is None
    finally:
        dependency.close()

def test_evidence_assessment_history_is_scoped_to_viewers(client):
    owner = auth(client, "history-owner@example.com")
    stranger = auth(client, "history-stranger@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Large damaged area of the road", "location": "Test location", **map_point()}).json()
    image = Image.new("RGB", (32, 32), "blue")
    buf = io.BytesIO(); image.save(buf, "PNG")
    uploaded = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("photo.png", buf.getvalue(), "image/png")})
    evidence_id = uploaded.json()["id"]
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessments", headers=stranger).status_code == 404
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessments", headers=owner).json() == []
    first = client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner).json()
    second = client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner).json()
    history = client.get(f"/api/v1/evidence/{evidence_id}/assessments", headers=owner).json()
    assert [item["id"] for item in history] == [first["id"], second["id"]]
    assert all(item["classification_available"] is False for item in history)
    assert client.get(f"/api/v1/evidence/missing/assessments", headers=owner).status_code == 404
