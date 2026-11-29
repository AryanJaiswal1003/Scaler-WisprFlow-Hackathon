import io
from uuid import uuid4

from PIL import Image

from fixture_data import map_point
from test_api import auth, client, login


def png_bytes() -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (24, 16), "green").save(image, "PNG")
    return image.getvalue()


def test_voice_to_refused_escalation_principal_workflow(client, monkeypatch):
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    citizen = auth(client, "principal-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]

    assert client.post(
        "/api/v1/users/me/consents",
        headers=citizen,
        json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"},
    ).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=citizen, json={}).json()["id"]
    session = client.post("/api/v1/voice/sessions", headers=citizen, json={"conversation_id": conversation_id}).json()
    assert session["mode"] == "simulation" and session["audio_processed"] is False

    def say(transcript: str, revision: int):
        return client.post(
            f"/api/v1/voice/sessions/{session['id']}/turns",
            headers=citizen,
            json={"turn_id": str(uuid4()), "transcript": transcript, "expected_revision": revision},
        )

    assert say("pothole", 0).json()["state"]["pending"] == "description"
    assert say("Pothole and leaking water pipeline", 1).json()["state"]["pending"] == "location"
    final_turn = say("Near the test market", 2).json()
    assert final_turn["mode"] == "simulation" and final_turn["draft_id"]
    assert final_turn["audio_processed"] is False
    assert len(final_turn["state"]["routing"]) == 2

    draft_id = final_turn["draft_id"]
    uploaded = client.post(
        "/api/v1/evidence",
        headers=citizen,
        data={"draft_id": draft_id, "consent": "true"},
        files={"file": ("pothole.png", png_bytes(), "image/png")},
    )
    assert uploaded.status_code == 201
    evidence_id = uploaded.json()["id"]
    assessment = client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=citizen, json={"provider": "keyless"}).json()
    assert assessment["provider"] == "keyless"
    assert assessment["classification_available"] is False

    draft = client.get(f"/api/v1/complaint-drafts/{draft_id}", headers=citizen).json()
    patched = client.patch(
        f"/api/v1/complaint-drafts/{draft_id}",
        headers=citizen,
        json={
            "category": draft["category"],
            "description": draft["description"],
            "location": draft["location"],
            **map_point(),
            "public_issue": True,
        },
    ).json()
    workflow = client.post(
        f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version={patched['version']}",
        headers=citizen,
    )
    assert workflow.status_code == 201
    approved = client.post(
        f"/api/v1/approval-workflows/{workflow.json()['workflow_id']}/resume",
        headers=citizen,
        json={"action": "approve", "draft_version": patched["version"]},
    )
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVE"

    created = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "principal-case"}, json={"draft_id": draft_id})
    assert created.status_code == 201
    replayed = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "principal-case"}, json={"draft_id": draft_id})
    assert replayed.json()["id"] == created.json()["id"]
    case_id = created.json()["id"]

    detail = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()
    assert detail["external_submission"] is False
    assert detail["issue"]["latitude"] == map_point()["latitude"]
    assert detail["issue"]["location_source"] == map_point()["location_source"]
    assert detail["routing_snapshot"]["jurisdiction_verified"] is False
    rules = client.get("/api/v1/routing/rules", headers=citizen).json()
    assert detail["routing_snapshot"]["source"] == rules["source"]
    assert evidence_id in detail["evidence_ids"]
    tasks = detail["tasks"]
    assert len(tasks) == 2
    water = next(task for task in tasks if task["depends_on"] is None)
    road = next(task for task in tasks if task["depends_on"] is not None)
    assert road["depends_on"] == water["key"]

    for task in tasks:
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/complete", headers=officer, json={"note": "Road work before leak"}).status_code == 409
    assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers={**officer, "Idempotency-Key": "water-complete"}, json={"note": "Leak work recorded"}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/complete", headers={**officer, "Idempotency-Key": "road-complete"}, json={"note": "Road work recorded"}).status_code == 200
    response = client.post(
        f"/api/v1/cases/{case_id}/official-responses",
        headers={**officer, "Idempotency-Key": "admin-closure"},
        json={"text": "Administratively closed after recorded work", "administrative_outcome": "ADMINISTRATIVELY_CLOSED"},
    )
    assert response.status_code == 200
    review = response.json()["assessment"]
    assert review["checks"]["physical_resolution_established"] is False
    dimensions = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert dimensions["administrative_outcome"] == "ADMINISTRATIVELY_CLOSED"
    assert dimensions["physical_resolution_established"] is False

    disputed = client.post(
        f"/api/v1/cases/{case_id}/dispute",
        headers={**citizen, "Idempotency-Key": "principal-dispute"},
        json={"comment": "The pothole remains visible", "assessment_version": review["version"]},
    )
    assert disputed.status_code == 200 and disputed.json()["status"] == "DISPUTED"
    dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**citizen, "Idempotency-Key": "principal-escalation"}).json()
    assert evidence_id in dossier["source_manifest"]["citizen_evidence_ids"]
    assert review["version"]
    approved_dossier = client.post(
        f"/api/v1/escalations/{dossier['id']}/approve",
        headers=citizen,
        json={"version": dossier["version"], "content_hash": dossier["content_hash"]},
    )
    assert approved_dossier.status_code == 200
    exported = client.post(f"/api/v1/escalations/{dossier['id']}/export.json", headers=citizen)
    assert exported.status_code == 200
    export_body = exported.json()
    assert export_body["external_submission"] is False
    assert export_body["government_reference"] is None
    assert evidence_id in export_body["source_manifest"]["citizen_evidence_ids"]
    refused = client.post(f"/api/v1/escalations/{dossier['id']}/submit", headers=citizen)
    assert refused.status_code == 409
    assert refused.json()["code"] == "SUBMISSION_REFUSED"
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "SUBMISSION_REFUSED"
