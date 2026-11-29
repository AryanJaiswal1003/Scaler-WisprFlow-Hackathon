from uuid import uuid4

from test_api import auth, client


def test_conversation_state_exposes_allowlisted_memory_and_suggested_location(client):
    owner = auth(client, "memory-intake@example.com")
    other = auth(client, "memory-stranger@example.com")
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    conversation = client.post("/api/v1/conversations", headers=owner, json={}).json()
    state = client.get(f"/api/v1/conversations/{conversation['id']}/state", headers=owner).json()
    assert state["pending"] == "category"
    assert state["interruption"] == "awaiting_input"
    assert state["permitted_actions"] == ["answer"]
    assert state["personal_memory"] == {}
    assert "suggested_location" not in state
    assert client.get(f"/api/v1/conversations/{conversation['id']}/state", headers=other).status_code == 404

    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "OPTIONAL_PERSONAL_MEMORY", "granted": True, "policy_version": "v1"}).status_code == 201
    assert client.post("/api/v1/memory/records", headers=owner, json={"key": "preferred_locality", "value": "Koramangala 5th Block"}).status_code == 201
    assert client.post("/api/v1/memory/records", headers=owner, json={"key": "accessibility_note", "value": "Prefer ground-level meetings"}).status_code == 201

    assert client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        headers={**owner, "Idempotency-Key": "cat"},
        json={"content": "pothole", "expected_revision": 0},
    ).status_code == 200
    after_description = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        headers={**owner, "Idempotency-Key": "desc"},
        json={"content": "A pothole and leaking water pipeline", "expected_revision": 1},
    ).json()
    assert after_description["state"]["pending"] == "location"
    assert after_description["state"]["personal_memory"]["preferred_locality"] == "Koramangala 5th Block"
    assert after_description["state"]["suggested_location"] == "Koramangala 5th Block"
    assert "accessibility_note" in after_description["state"]["personal_memory"]

    resource = client.get(f"/api/v1/conversations/{conversation['id']}/state", headers=owner).json()
    assert resource["suggested_location"] == "Koramangala 5th Block"
    assert "use_suggested_location" in resource["permitted_actions"]

    stored = client.get(f"/api/v1/conversations/{conversation['id']}", headers=owner).json()
    assert stored["state"]["personal_memory"]["preferred_locality"] == "Koramangala 5th Block"
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "OPTIONAL_PERSONAL_MEMORY", "granted": False, "policy_version": "v1"}).status_code == 201
    revoked = client.get(f"/api/v1/conversations/{conversation['id']}/state", headers=owner).json()
    assert revoked["personal_memory"] == {}
    assert "suggested_location" not in revoked
    assert "personal_memory" not in client.get(f"/api/v1/conversations/{conversation['id']}", headers=owner).json()["state"]


def test_voice_simulation_surfaces_suggested_location_without_audio(client):
    owner = auth(client, "voice-memory@example.com")
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "OPTIONAL_PERSONAL_MEMORY", "granted": True, "policy_version": "v1"}).status_code == 201
    assert client.post("/api/v1/memory/records", headers=owner, json={"key": "preferred_locality", "value": "Near the test market"}).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    session_id = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": conversation_id}).json()["id"]

    def send(transcript, revision):
        return client.post(
            f"/api/v1/voice/sessions/{session_id}/turns",
            headers=owner,
            json={"turn_id": str(uuid4()), "transcript": transcript, "is_final": True, "expected_revision": revision},
        )

    assert send("pothole", 0).json()["state"]["pending"] == "description"
    location_turn = send("Pothole and leaking water pipeline", 1).json()
    assert location_turn["mode"] == "simulation"
    assert location_turn["audio_processed"] is False
    assert location_turn["state"]["suggested_location"] == "Near the test market"
    final = send(location_turn["state"]["suggested_location"], 2).json()
    assert final["draft_id"]
    assert final["state"]["pending"] == "review"
    assert len(final["state"]["routing"]) == 2


def test_conversation_cancel_is_retained_and_blocks_new_intake(client):
    owner = auth(client, "cancel-intake@example.com")
    other = auth(client, "cancel-stranger@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    assert client.post("/api/v1/users/me/consents", headers=owner, json=consent).status_code == 201
    conversation = client.post("/api/v1/conversations", headers=owner, json={}).json()
    cid = conversation["id"]
    session_id = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": cid}).json()["id"]
    answered = client.post(
        f"/api/v1/conversations/{cid}/messages",
        headers={**owner, "Idempotency-Key": "category"},
        json={"content": "pothole", "expected_revision": 0},
    )
    assert answered.status_code == 200 and answered.json()["revision"] == 1

    assert client.post(f"/api/v1/conversations/{cid}/cancel", headers=other).status_code == 404
    cancelled = client.post(f"/api/v1/conversations/{cid}/cancel", headers=owner)
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert body["cancelled"] is True
    assert body["state"]["status"] == "CANCELLED"
    assert body["state"]["pending"] == "cancelled"
    assert body["revision"] == 2
    assert client.post(f"/api/v1/conversations/{cid}/cancel", headers=owner).json()["revision"] == 2

    state = client.get(f"/api/v1/conversations/{cid}/state", headers=owner).json()
    assert state["interruption"] == "cancelled"
    assert state["permitted_actions"] == []
    listed = client.get("/api/v1/conversations", headers=owner).json()[0]
    assert listed["id"] == cid and listed["status"] == "CANCELLED"
    assert client.get(f"/api/v1/voice/sessions/{session_id}", headers=owner).json()["status"] == "CLOSED"
    assert client.post(
        f"/api/v1/conversations/{cid}/messages",
        headers={**owner, "Idempotency-Key": "description"},
        json={"content": "A pothole remains open", "expected_revision": 2},
    ).status_code == 409
    assert client.post(
        f"/api/v1/voice/sessions/{session_id}/turns",
        headers=owner,
        json={"turn_id": str(uuid4()), "transcript": "A pothole remains open", "expected_revision": 2},
    ).status_code == 409
    assert client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": cid}).status_code == 409

    events = client.get(f"/api/v1/conversations/{cid}/events", headers=owner).json()
    assert [event["event_type"] for event in events] == ["conversation.turn", "conversation.cancelled"]
    assert events[-1]["payload"] == {"schema_version": 1, "revision": 2}
    assert "A pothole remains open" not in str(events)
