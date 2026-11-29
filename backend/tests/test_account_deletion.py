from test_api import auth, client, login


def test_closing_an_account_keeps_the_complaint_and_blocks_sign_in(client):
    owner = auth(client, "close-owner@example.com")
    stranger = auth(client, "close-stranger@example.com")
    description = "A pothole and suspected water leak"
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": description, "location": "Test ward", "latitude": 12.9, "longitude": 77.6, "location_source": "user_selected"}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "close-case"}, json={"draft_id": draft["id"]}).json()["id"]
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    conversation = client.post("/api/v1/conversations", headers=owner, json={"language": "en"}).json()
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "OPTIONAL_PERSONAL_MEMORY", "granted": True, "policy_version": "v1"}).status_code == 201
    memory = client.post("/api/v1/memory/records", headers=owner, json={"key": "preferred_locality", "value": "Koramangala"}).json()
    assert client.put("/api/v1/users/me/preferences", headers=owner, json={"language": "en", "communication": "text", "slow_speech": False}).status_code == 200
    closed = client.delete("/api/v1/users/me", headers=owner)
    assert closed.status_code == 202
    body = closed.json()
    assert body["account_closed"] is True
    assert body["backups_erased"] is False
    assert body["retained"]["submitted_complaints"] is True
    assert body["removed_from_active_database"]["conversation_messages"] is True
    assert body["removed_from_active_database"]["sign_in_email"] is True
    assert "backups" in " ".join(body["limitations"]).lower()
    assert client.get("/api/v1/users/me", headers=owner).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "close-owner@example.com", "password": "test-password"}).status_code == 401
    assert client.get(f"/api/v1/conversations/{conversation['id']}", headers=stranger).status_code == 404
    admin = login(client, "admin@example.com")
    case = client.get(f"/api/v1/cases/{case_id}", headers=admin).json()
    assert case["id"] == case_id
    assert case["description"] == description
    assert case["dimensions"]["physical_resolution_established"] is False
    assert client.get("/api/v1/memory/records", headers=owner).status_code == 401
    assert memory["id"]
    assert client.delete("/api/v1/users/me", headers=owner).status_code == 401
