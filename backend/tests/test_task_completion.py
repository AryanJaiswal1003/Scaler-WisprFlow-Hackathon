from test_api import auth, client, login
from app.db import session
from app.main import app
from app.outbox import drain_notifications
from fixture_data import draft_json, map_point


def drain():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try:
        return drain_notifications(db)
    finally:
        dependency.close()


def test_completing_the_prerequisite_unblocks_the_road_task(client):
    citizen = auth(client, "complete-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    description = "A pothole and leaking water pipeline"
    note = "The leak inspection was recorded"
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": description, "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "complete-case"}, json={"draft_id": draft["id"]}).json()["id"]
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    water, road = tasks
    assert road["status"] == "BLOCKED_BY_DEPENDENCY"
    for task in tasks:
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/complete", headers=officer, json={"note": note}).status_code == 409
    assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers=citizen, json={"note": note}).status_code == 403
    assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers=officer, json={"note": "   "}).status_code == 422
    done = client.post(f"/api/v1/tasks/{water['id']}/complete", headers={**officer, "Idempotency-Key": "water-done"}, json={"note": note})
    assert done.status_code == 200 and done.json()["status"] == "COMPLETED" and done.json()["external_submission"] is False
    assert road["id"] in done.json()["unblocked_task_ids"]
    assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers={**officer, "Idempotency-Key": "water-done"}, json={"note": note}).json() == done.json()
    assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers=officer, json={"note": note}).status_code == 409
    current = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    assert next(item for item in current if item["id"] == road["id"])["status"] == "READY"
    assert client.post(f"/api/v1/tasks/{road['id']}/complete", headers=officer, json={"note": "Road work recorded"}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Both tasks recorded"}).status_code == 200
    resolution = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert resolution["checks_at_assessment"]["physical_resolution_established"] is False
    assert resolution["checks_at_assessment"]["work_action_recorded"] is True
    assert resolution["checks_at_assessment"]["incomplete_task_ids"] == []
    timeline = client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json()
    assert any(item["kind"] == "task.completed" and item["detail"] == note for item in timeline)
    assert drain() >= 1
    notes = client.get("/api/v1/notifications", headers=citizen).json()
    assert any("recorded complete" in item["message"] and "physically resolved" in item["message"] for item in notes)
    assert all(note not in item["message"] and description not in item["message"] for item in notes)
