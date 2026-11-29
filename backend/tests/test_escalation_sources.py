import io
from PIL import Image
import app.main as main
from test_api import auth, client, login
from app.db import session
from app.main import app
from app.models import EscalationExport
from app.outbox import drain_notifications
from app.submission_provider import SubmissionResult
from fixture_data import draft_json, map_point


def drain():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try:
        return drain_notifications(db)
    finally:
        dependency.close()


def test_cited_records_remain_attached_and_submission_is_refused(client):
    citizen = auth(client, "cite-citizen@example.com")
    stranger = auth(client, "cite-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    description = "Large damaged area of the road"
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": description, "location": "Test ward", **map_point()}).json()
    image = io.BytesIO()
    Image.new("RGB", (24, 16), "green").save(image, "PNG")
    uploaded = client.post("/api/v1/evidence", headers=citizen, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("photo.png", image.getvalue(), "image/png")})
    assert uploaded.status_code == 201
    evidence_id = uploaded.json()["id"]
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={uploaded.json()['draft_version']}", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "cite-case"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    reviewed = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "The damage remains", "assessment_version": reviewed["version"]}).status_code == 200
    dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**citizen, "Idempotency-Key": "cite-dossier"}).json()
    edited = client.patch(f"/api/v1/escalations/{dossier['id']}", headers=citizen, json={"content": "Follow-up for the ward file", "version": dossier["version"]}).json()
    assert edited["source_manifest"] is None and edited["sent"] is False
    foreign = client.put(f"/api/v1/escalations/{dossier['id']}/sources", headers=citizen, json={"version": edited["version"], "citizen_evidence_ids": ["missing-evidence"]})
    assert foreign.status_code == 404
    duplicate = client.put(f"/api/v1/escalations/{dossier['id']}/sources", headers=citizen, json={"version": edited["version"], "citizen_evidence_ids": [evidence_id, evidence_id]})
    assert duplicate.status_code == 422
    cited = client.put(f"/api/v1/escalations/{dossier['id']}/sources", headers=citizen, json={"version": edited["version"], "citizen_evidence_ids": [evidence_id], "response_ids": [reviewed["checks_at_assessment"]["response_id"]]})
    assert cited.status_code == 200
    assert cited.json()["sent"] is False
    assert cited.json()["source_manifest"]["citizen_evidence_ids"] == [evidence_id]
    assert description not in str(cited.json()["source_manifest"])
    approval = {"version": cited.json()["version"], "content_hash": cited.json()["content_hash"]}
    assert client.post(f"/api/v1/escalations/{dossier['id']}/approve", headers=citizen, json=approval).json()["sent"] is False
    exported = client.post(f"/api/v1/escalations/{dossier['id']}/export.json", headers=citizen).json()
    assert exported["external_submission"] is False and exported["government_reference"] is None
    assert exported["source_manifest"]["citizen_evidence_ids"] == [evidence_id]
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "EXTERNAL_ESCALATION_SUBMISSION", "granted": True, "policy_version": "v1"}).status_code == 201
    refused = client.post(f"/api/v1/escalations/{dossier['id']}/submit", headers=citizen)
    assert refused.status_code == 409
    assert "No authorised destination" in refused.json()["detail"]
    assert client.post(f"/api/v1/escalations/{dossier['id']}/submit", headers=stranger).status_code == 404
    current = client.get(f"/api/v1/escalations/{dossier['id']}", headers=citizen).json()
    assert current["sent"] is False and current["approved"] is True
    after_refusal = client.post(f"/api/v1/escalations/{dossier['id']}/export.json", headers=citizen).json()
    assert after_refusal["external_submission"] is False and after_refusal["government_reference"] is None
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "SUBMISSION_REFUSED"
    kinds = [item["kind"] for item in client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json()]
    assert "escalation.submission_refused" in kinds
    assert "escalation.submitted" not in kinds
    assert drain() >= 1
    notes = client.get("/api/v1/notifications", headers=officer).json()
    assert any(item["case_id"] == case_id and "send was refused" in item["message"] and "not been sent to an authority" in item["message"] for item in notes)
    assert all(description not in item["message"] for item in notes)
    for db in app.dependency_overrides[session]():
        formats = [item.format for item in db.query(EscalationExport).filter_by(escalation_id=dossier["id"]).all()]
        assert formats == ["json", "json"]


def test_configured_external_submission_records_reference(client, monkeypatch):
    monkeypatch.setenv("NAGARSUNO_ESCALATION_SUBMISSION_URL", "http://submission.test/escalations")
    calls = []
    def fake_submit(payload):
        calls.append(payload)
        return SubmissionResult(provider="configured_http_endpoint", reference="WARD-123")
    monkeypatch.setattr(main, "submit_escalation_payload", fake_submit)
    citizen = auth(client, "submit-live-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    capabilities = client.get("/api/v1/system/capabilities").json()
    assert capabilities["external_submission"] is True
    assert capabilities["submission"]["available"] is True
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Large damaged area of the road for submission", "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={draft['version']}", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "live-submit-case"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    reviewed = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "The damage remains", "assessment_version": reviewed["version"]}).status_code == 200
    dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**citizen, "Idempotency-Key": "live-submit-dossier"}).json()
    approval = {"version": dossier["version"], "content_hash": dossier["content_hash"]}
    assert client.post(f"/api/v1/escalations/{dossier['id']}/approve", headers=citizen, json=approval).status_code == 200
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "EXTERNAL_ESCALATION_SUBMISSION", "granted": True, "policy_version": "v1"}).status_code == 201
    submitted = client.post(f"/api/v1/escalations/{dossier['id']}/submit", headers=citizen)
    assert submitted.status_code == 200
    assert submitted.json()["sent"] is True and submitted.json()["reference"] == "WARD-123"
    assert calls[0]["dossier_id"] == dossier["id"] and calls[0]["case_id"] == case_id
    assert client.get(f"/api/v1/escalations/{dossier['id']}", headers=citizen).json()["sent"] is True
    exported = client.post(f"/api/v1/escalations/{dossier['id']}/export.json", headers=citizen).json()
    assert exported["external_submission"] is True and exported["government_reference"] == "configured_http_endpoint:WARD-123"
    detail = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()
    assert detail["external_submission"] is True
    assert detail["dimensions"]["escalation"] == "SUBMITTED"
    repeated = client.post(f"/api/v1/escalations/{dossier['id']}/submit", headers=citizen)
    assert repeated.status_code == 200 and repeated.json()["sent"] is True
    assert len(calls) == 1
