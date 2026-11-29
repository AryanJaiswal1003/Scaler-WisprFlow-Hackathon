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


def open_case(client, citizen, key, description="Pothole and leaking water pipeline"):
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": description, "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    created = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201
    case_id = created.json()["id"]
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    water = next(task for task in tasks if task["key"] == "water")
    road = next(task for task in tasks if task["key"] == "road")
    return case_id, water, road


def test_assigned_officer_acknowledges_a_ready_task(client):
    citizen = auth(client, "ack-citizen@example.com")
    stranger = auth(client, "ack-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    other = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id, water, road = open_case(client, citizen, "ack-case")
    assert client.get("/api/v1/officer/cases", headers=citizen).status_code == 403
    assert client.get(f"/api/v1/tasks/{water['id']}", headers=stranger).status_code == 404
    owned = client.get(f"/api/v1/tasks/{water['id']}", headers=citizen).json()
    assert owned["status"] == "READY" and owned["blocked"] is False and "description" not in owned
    assert client.post(f"/api/v1/tasks/{water['id']}/acknowledge", headers=citizen).status_code == 403
    assert client.post(f"/api/v1/tasks/{water['id']}/acknowledge", headers=officer).status_code == 404
    assert case_id not in {item["id"] for item in client.get("/api/v1/officer/cases", headers=officer).json()}
    assert client.post(f"/api/v1/tasks/{road['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/acknowledge", headers=officer).status_code == 409
    assert client.post(f"/api/v1/tasks/{water['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    listed = client.get("/api/v1/officer/cases", headers=officer).json()
    assert {"id": case_id, "status": "ASSIGNED", "lifecycle": "ASSIGNED", "external_submission": False} in listed
    assert client.get("/api/v1/officer/cases", headers=other).json() == []
    headers = {**officer, "Idempotency-Key": "ack-once"}
    acknowledged = client.post(f"/api/v1/tasks/{water['id']}/acknowledge", headers=headers)
    assert acknowledged.status_code == 200
    assert acknowledged.json()["status"] == "ACKNOWLEDGED" and acknowledged.json()["assigned_to"] == officer_id
    assert client.post(f"/api/v1/tasks/{water['id']}/acknowledge", headers=headers).json() == acknowledged.json()
    saved = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()
    assert saved["dimensions"]["lifecycle"] == "IN_PROGRESS"
    assert saved["description"] == "Pothole and leaking water pipeline"
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=officer, json={"action": "Leak checked", "complete": True}).status_code == 200
    assert client.get(f"/api/v1/tasks/{road['id']}", headers=officer).json()["status"] == "READY"
    assert drain() >= 1
    notes = client.get("/api/v1/notifications", headers=citizen).json()
    assert any(item["case_id"] == case_id and "acknowledged a department task" in item["message"] and "not been sent to an authority" in item["message"] for item in notes)
    assert all("Pothole and leaking water pipeline" not in item["message"] for item in notes)


def test_cancellation_refreshes_the_resolution_and_a_closed_case_cannot_be_acknowledged(client):
    citizen = auth(client, "ack-closed@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "streetlight", "description": "Streetlight out on the corner", "location": "Test ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "ack-closed"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id})
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    before = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()["version"]
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=citizen, json={"reason": "Raised in error"}).status_code == 200
    resolution = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert resolution["version"] == before + 1
    assert resolution["checks_at_assessment"]["physical_resolution_established"] is False
    assert task_id in resolution["checks_at_assessment"]["incomplete_task_ids"]
    assert client.get(f"/api/v1/tasks/{task_id}", headers=citizen).json()["status"] == "CANCELLED"
    assert client.post(f"/api/v1/tasks/{task_id}/acknowledge", headers=officer).status_code == 409
    other = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "streetlight", "description": "Another streetlight is out", "location": "Second ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{other['id']}/confirm?version=1", headers=citizen)
    closed_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "ack-confirmed"}, json={"draft_id": other["id"]}).json()["id"]
    closed_task = client.get(f"/api/v1/cases/{closed_id}", headers=citizen).json()["tasks"][0]["id"]
    client.post(f"/api/v1/tasks/{closed_task}/assign", headers=admin, json={"officer_id": officer_id})
    assert client.post(f"/api/v1/cases/{closed_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    version = client.get(f"/api/v1/cases/{closed_id}/resolution", headers=citizen).json()["version"]
    assert client.post(f"/api/v1/cases/{closed_id}/feedback", headers=citizen, json={"comment": "I believe it is fixed", "assessment_version": version}).status_code == 200
    assert client.post(f"/api/v1/tasks/{closed_task}/acknowledge", headers=officer).status_code == 409
