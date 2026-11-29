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


def open_case(client, citizen, key):
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Pothole and leaking water pipeline", "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    created = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201
    case_id = created.json()["id"]
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    water, road = tasks
    assert road["depends_on"] == water["key"]
    return case_id, water, road


def test_administrative_closure_is_declared_and_is_not_physical_resolution(client):
    citizen = auth(client, "closure-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id, water, _road = open_case(client, citizen, "declared-closure")
    assert client.post(f"/api/v1/tasks/{water['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    declared = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the ward file", "administrative_outcome": "ADMINISTRATIVELY_CLOSED"}).json()
    assert declared["assessment"]["checks"]["physical_resolution_established"] is False
    assert declared["assessment"]["checks"]["administrative_outcome"] == "ADMINISTRATIVELY_CLOSED"
    assert "The officer declared an administrative closure." in declared["assessment"]["explanation"]
    assert "does not establish physical resolution" in declared["assessment"]["explanation"]
    dimensions = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert dimensions["administrative_outcome"] == "ADMINISTRATIVELY_CLOSED"
    assert dimensions["physical_resolution_established"] is False
    assert dimensions["lifecycle"] != "CLOSED"
    assert dimensions["citizen_verification"] == "PENDING"

    other = auth(client, "wording-citizen@example.com")
    other_case, other_water, _other_road = open_case(client, other, "wording-only")
    assert client.post(f"/api/v1/tasks/{other_water['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    wording = client.post(f"/api/v1/cases/{other_case}/official-responses", headers=officer, json={"text": "Please treat this as administratively closed"}).json()
    assert wording["assessment"]["checks"]["administrative_outcome"] == "RESPONSE_RECORDED"
    assert "The officer declared an administrative closure." not in wording["assessment"]["explanation"]
    assert client.get(f"/api/v1/cases/{other_case}", headers=other).json()["dimensions"]["administrative_outcome"] == "RESPONSE_RECORDED"
    assert client.get(f"/api/v1/cases/{other_case}", headers=other).json()["dimensions"]["physical_resolution_established"] is False


def test_owner_cancellation_stops_open_work_and_replays(client):
    citizen = auth(client, "cancel-citizen@example.com")
    stranger = auth(client, "cancel-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id, water, road = open_case(client, citizen, "cancel-case")
    assert client.post(f"/api/v1/tasks/{water['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=officer, json={"action": "Leak checked", "complete": True}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=stranger, json={"reason": "Not mine"}).status_code == 404
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=citizen, json={"reason": "   "}).status_code == 422
    headers = {**citizen, "Idempotency-Key": "cancel-once"}
    first = client.post(f"/api/v1/cases/{case_id}/cancellation", headers=headers, json={"reason": "Raised in error"})
    assert first.status_code == 200
    assert first.json() == {"status": "CANCELLED", "lifecycle": "CANCELLED"}
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=headers, json={"reason": "Raised in error"}).json() == first.json()
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=headers, json={"reason": "A different reason"}).status_code == 409
    tasks = {item["id"]: item["status"] for item in client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]}
    assert tasks[water["id"]] == "COMPLETED"
    assert tasks[road["id"]] == "CANCELLED"
    assert client.post(f"/api/v1/tasks/{road['id']}/actions", headers=officer, json={"action": "Too late"}).status_code == 409
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "After cancellation"}).status_code == 409
    assert drain() >= 1
    officer_notes = client.get("/api/v1/notifications", headers=officer).json()
    assert any(item["case_id"] == case_id and "cancelled this complaint" in item["message"] and "not been sent to an authority" in item["message"] for item in officer_notes)
    assert all(item["case_id"] != case_id or "cancelled this complaint" not in item["message"] for item in client.get("/api/v1/notifications", headers=stranger).json())


def test_reopening_a_completed_task_restores_the_dependency_and_verification(client):
    citizen = auth(client, "reopen-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id, water, road = open_case(client, citizen, "reopen-case")
    for task in (water, road):
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=officer, json={"action": "Leak checked", "complete": True}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/actions", headers=officer, json={"action": "Road inspection started", "complete": False}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/reopen", headers=officer, json={"reason": "Road is not complete"}).status_code == 409
    headers = {**officer, "Idempotency-Key": "reopen-water"}
    reopened = client.post(f"/api/v1/tasks/{water['id']}/reopen", headers=headers, json={"reason": "Leak needs another look"})
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "READY"
    assert road["id"] in reopened.json()["reblocked_task_ids"]
    assert client.post(f"/api/v1/tasks/{water['id']}/reopen", headers=headers, json={"reason": "Leak needs another look"}).json() == reopened.json()
    assert client.post(f"/api/v1/tasks/{water['id']}/reopen", headers=headers, json={"reason": "Different reason"}).status_code == 409
    statuses = {item["id"]: item["status"] for item in client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]}
    assert statuses[water["id"]] == "READY" and statuses[road["id"]] == "BLOCKED_BY_DEPENDENCY"
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=officer, json={"action": "Leak checked again", "complete": True}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/actions", headers=officer, json={"action": "Road work recorded", "complete": True}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Both tasks recorded"}).status_code == 200
    reviewed = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert client.post(f"/api/v1/cases/{case_id}/feedback", headers=citizen, json={"comment": "I believe it is fixed", "assessment_version": reviewed["version"]}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=citizen, json={"reason": "Too late to cancel"}).status_code == 409
    confirmed = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert confirmed["lifecycle"] == "CLOSED" and confirmed["citizen_verification"] == "CONFIRMED"
    assert confirmed["physical_resolution_established"] is False
    again = client.post(f"/api/v1/tasks/{water['id']}/reopen", headers=officer, json={"reason": "Leak reported again"})
    assert again.status_code == 200 and again.json()["status"] == "READY" and again.json()["reblocked_task_ids"] == []
    resumed = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()
    assert resumed["status"] == "ASSIGNED"
    assert resumed["dimensions"]["lifecycle"] == "IN_PROGRESS"
    assert resumed["dimensions"]["citizen_verification"] == "PENDING"
    assert resumed["dimensions"]["administrative_outcome"] == "RESPONSE_RECORDED"
    assert resumed["dimensions"]["physical_resolution_established"] is False
    assert {item["id"]: item["status"] for item in resumed["tasks"]}[road["id"]] == "COMPLETED"
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=officer, json={"action": "Checking the leak", "complete": False}).status_code == 200
    blocked = client.post(f"/api/v1/tasks/{road['id']}/reopen", headers=officer, json={"reason": "Road depends on the leak check"})
    assert blocked.status_code == 200 and blocked.json()["status"] == "BLOCKED_BY_DEPENDENCY"
    assert drain() >= 1
    owner_notes = client.get("/api/v1/notifications", headers=citizen).json()
    assert any(item["case_id"] == case_id and "reopened" in item["message"] and "physically resolved" in item["message"] for item in owner_notes)


def test_reopening_task_preserves_permissions_and_closed_case_boundary(client):
    citizen = auth(client, "reopen-boundary-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    other_officer = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id, water, _road = open_case(client, citizen, "reopen-boundaries")
    assert client.post(f"/api/v1/tasks/{water['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers=officer, json={"note": "Leak task recorded complete"}).status_code == 200

    assert client.post(f"/api/v1/tasks/{water['id']}/reopen", headers=other_officer, json={"reason": "Trying another ward task"}).status_code == 404
    assert client.post(f"/api/v1/tasks/{water['id']}/reopen", headers=officer, json={"reason": "   "}).status_code == 422

    cancelled_case_id, cancelled_water, _cancelled_road = open_case(client, citizen, "reopen-cancelled-boundary")
    assert client.post(f"/api/v1/tasks/{cancelled_water['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{cancelled_water['id']}/complete", headers=officer, json={"note": "Completed before cancellation"}).status_code == 200
    assert client.post(f"/api/v1/cases/{cancelled_case_id}/cancellation", headers=citizen, json={"reason": "Duplicate manual entry"}).status_code == 200
    reopened = client.post(f"/api/v1/tasks/{cancelled_water['id']}/reopen", headers=officer, json={"reason": "Should stay closed"})
    assert reopened.status_code == 409
    assert client.get(f"/api/v1/cases/{cancelled_case_id}", headers=citizen).json()["dimensions"]["lifecycle"] == "CANCELLED"
