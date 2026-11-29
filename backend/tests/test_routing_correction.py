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


def test_published_rules_are_labelled_and_an_officer_can_correct_the_agency(client):
    assert client.get("/api/v1/routing/rules").status_code in (401, 403)
    assert client.get("/api/v1/agencies").status_code in (401, 403)
    citizen = auth(client, "agency-citizen@example.com")
    stranger = auth(client, "agency-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    rules = client.get("/api/v1/routing/rules", headers=citizen).json()
    assert rules["mode"] == "source_backed_rules" and rules["jurisdiction_verified"] is False
    assert rules["ruleset_id"] == "bengaluru-civic-knowledge-pilot" and "official" in rules["source"].lower()
    assert len(rules["sources"]) >= 5
    assert {rule["key"] for rule in rules["rules"]} >= {"water", "road"}
    agencies = client.get("/api/v1/agencies", headers=citizen).json()
    names = {item["name"] for item in agencies["agencies"]}
    assert "BBMP Road Infrastructure / relevant Bengaluru city corporation road authority" in names
    assert "BWSSB water/sewerage service division" in names
    assert all(item["simulated"] is False and item["jurisdiction_verified"] is False for item in agencies["agencies"])
    description = "Pothole and leaking water pipeline"
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": description, "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "agency-case"}, json={"draft_id": draft["id"]}).json()["id"]
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    road = next(task for task in tasks if task["key"] == "road")
    original = road["agency"]
    body = {"agency": "Records desk (simulated)", "reason": "The loaded suggestion does not match the ward file"}
    assert client.post(f"/api/v1/tasks/{road['id']}/agency", headers=citizen, json=body).status_code == 403
    assert client.post(f"/api/v1/tasks/{road['id']}/agency", headers=officer, json=body).status_code == 404
    assert client.post(f"/api/v1/tasks/{road['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/agency", headers=officer, json={"agency": "  ", "reason": "blank"}).status_code == 422
    assert client.post(f"/api/v1/tasks/{road['id']}/agency", headers=officer, json={"agency": original, "reason": "Same label"}).status_code == 409
    headers = {**officer, "Idempotency-Key": "agency-once"}
    corrected = client.post(f"/api/v1/tasks/{road['id']}/agency", headers=headers, json=body)
    assert corrected.status_code == 200
    assert corrected.json()["agency"] == "Records desk (simulated)"
    assert corrected.json()["previous_agency"] == original
    assert corrected.json()["jurisdiction_verified"] is False
    assert client.post(f"/api/v1/tasks/{road['id']}/agency", headers=headers, json=body).json() == corrected.json()
    assert client.post(f"/api/v1/tasks/{road['id']}/agency", headers=headers, json={**body, "reason": "A different reason"}).status_code == 409
    saved = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()
    assert saved["description"] == description
    assert next(task["agency"] for task in saved["tasks"] if task["id"] == road["id"]) == "Records desk (simulated)"
    correction = saved["routing_snapshot"]["corrections"][-1]
    assert correction["previous_agency"] == original and correction["agency"] == "Records desk (simulated)"
    assert correction["mode"] == "officer_correction" and correction["jurisdiction_verified"] is False
    assert saved["routing_snapshot"]["rules_hash"] == rules["rules_hash"]
    assert "Records desk (simulated)" not in names
    assert drain() >= 1
    notes = client.get("/api/v1/notifications", headers=citizen).json()
    assert any(item["case_id"] == case_id and "corrected the suggested department" in item["message"] and "not been sent to an authority" in item["message"] for item in notes)
    assert all("ward file" not in item["message"] for item in notes)
    assert client.get("/api/v1/notifications", headers=stranger).json() == []


def test_agency_correction_does_not_reopen_a_confirmed_case_and_rejects_a_cancelled_one(client):
    citizen = auth(client, "agency-closed@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "streetlight", "description": "Streetlight out on the corner", "location": "Test ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "agency-closed"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id})
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    version = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()["version"]
    assert client.post(f"/api/v1/cases/{case_id}/feedback", headers=citizen, json={"comment": "I believe it is fixed", "assessment_version": version}).status_code == 200
    corrected = client.post(f"/api/v1/tasks/{task_id}/agency", headers=officer, json={"agency": "Lighting records (simulated)", "reason": "Label corrected after confirmation"})
    assert corrected.status_code == 200
    saved = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()
    assert saved["status"] == "RESOLVED"
    assert saved["dimensions"]["lifecycle"] == "CLOSED"
    assert saved["dimensions"]["physical_resolution_established"] is False
    assert saved["tasks"][0]["agency"] == "Lighting records (simulated)"
    other = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "streetlight", "description": "Another streetlight is out", "location": "Second ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{other['id']}/confirm?version=1", headers=citizen)
    cancelled_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "agency-cancel"}, json={"draft_id": other["id"]}).json()["id"]
    cancelled_task = client.get(f"/api/v1/cases/{cancelled_id}", headers=citizen).json()["tasks"][0]["id"]
    client.post(f"/api/v1/tasks/{cancelled_task}/assign", headers=admin, json={"officer_id": officer_id})
    assert client.post(f"/api/v1/cases/{cancelled_id}/cancellation", headers=citizen, json={"reason": "Raised in error"}).status_code == 200
    assert client.post(f"/api/v1/tasks/{cancelled_task}/agency", headers=officer, json={"agency": "Lighting records (simulated)", "reason": "Too late"}).status_code == 409
