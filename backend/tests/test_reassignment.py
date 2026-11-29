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


def test_reassignment_records_both_officers_and_refreshes_the_snapshot(client):
    citizen = auth(client, "reassign-citizen@example.com")
    admin = login(client, "admin@example.com")
    first = login(client, "officer@example.com")
    second = login(client, "other-officer@example.com")
    first_id = client.get("/api/v1/users/me", headers=first).json()["id"]
    second_id = client.get("/api/v1/users/me", headers=second).json()["id"]
    description = "Damaged road surface near the ward office"
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": description, "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "reassign-case"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    opened = client.post(f"/api/v1/tasks/{task_id}/assign", headers={**admin, "Idempotency-Key": "first-officer"}, json={"officer_id": first_id})
    assert opened.status_code == 200 and opened.json()["previous_assigned_to"] is None and opened.json()["external_submission"] is False
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers={**admin, "Idempotency-Key": "first-officer"}, json={"officer_id": first_id}).json() == opened.json()
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers={**admin, "Idempotency-Key": "first-officer"}, json={"officer_id": second_id}).status_code == 409
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=first, json={"text": "Recorded for the file"}).status_code == 200
    before = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert before["checks_at_assessment"]["assigned_to"][task_id] == first_id
    assert before["checks_at_assessment"]["physical_resolution_established"] is False
    moved = client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": second_id})
    assert moved.status_code == 200
    assert moved.json()["previous_assigned_to"] == first_id and moved.json()["assigned_to"] == second_id
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": second_id}).status_code == 409
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=citizen, json={"officer_id": first_id}).status_code == 403
    after = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert after["version"] == before["version"] + 1
    assert after["checks_at_assessment"]["assigned_to"][task_id] == second_id
    assert after["checks_at_assessment"]["physical_resolution_established"] is False
    history = client.get(f"/api/v1/cases/{case_id}/resolution/history", headers=citizen).json()
    assert history[0]["checks"]["assigned_to"][task_id] == first_id
    assert client.get(f"/api/v1/officer/cases", headers=first).json() == []
    assert client.get(f"/api/v1/officer/cases", headers=second).json()[0]["id"] == case_id
    kinds = [item["kind"] for item in client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json()]
    assert kinds.count("task.assigned") == 2
    assert description not in client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).text
    assert drain() >= 1
    for headers in (first, second, citizen):
        notes = client.get("/api/v1/notifications", headers=headers).json()
        assert any(item["case_id"] == case_id and "assignment changed" in item["message"] and "not been sent to an authority" in item["message"] for item in notes)
        assert all(description not in item["message"] and first_id not in item["message"] and second_id not in item["message"] for item in notes)
    other = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "streetlight", "description": "Streetlight out on the corner", "location": "Second ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{other['id']}/confirm?version=1", headers=citizen).status_code == 200
    cancelled_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "reassign-cancel"}, json={"draft_id": other["id"]}).json()["id"]
    cancelled_task = client.get(f"/api/v1/cases/{cancelled_id}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/cases/{cancelled_id}/cancellation", headers=citizen, json={"reason": "Raised in error"}).status_code == 200
    assert client.post(f"/api/v1/tasks/{cancelled_task}/assign", headers=admin, json={"officer_id": first_id}).status_code == 409
