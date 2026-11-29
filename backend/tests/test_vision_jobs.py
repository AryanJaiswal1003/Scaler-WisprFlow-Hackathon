import io
import pytest
from PIL import Image
from test_api import auth, client
from app.db import session
from app.main import app
from app.models import ProcessingJob
from app import vision_jobs
from fixture_data import draft_json, map_point

def upload(client, owner):
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Large pothole in the road", "location": "Test street", **map_point()}).json()
    image = io.BytesIO(); Image.new("RGB", (20, 20), "white").save(image, "PNG")
    return client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("image.png", image.getvalue(), "image/png")}).json()["id"]

def run_one():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try: return vision_jobs.process_next_image_job(db)
    finally: dependency.close()

def test_keyless_job_idempotency_and_access(client):
    owner = auth(client, "job-owner@example.com"); other = auth(client, "job-other@example.com")
    evidence_id = upload(client, owner)
    headers = {**owner, "Idempotency-Key": "image-one"}
    url = f"/api/v1/evidence/{evidence_id}/analysis-jobs"
    job = client.post(url, headers=headers, json={"provider": "keyless"}).json()
    assert job["status"] == "QUEUED"
    queued_events = client.get(f"/api/v1/jobs/{job['id']}/events", headers=owner)
    assert queued_events.status_code == 200
    assert queued_events.json()["live_stream"] is False
    assert [item["type"] for item in queued_events.json()["events"]] == ["job.queued"]
    assert client.post(url, headers=headers, json={"provider": "keyless"}).json()["id"] == job["id"]
    assert client.post(url, headers=headers, json={"provider": "gemini", "share_with_google": True}).status_code == 409
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=other).status_code == 404
    assert client.get(f"/api/v1/jobs/{job['id']}/events", headers=other).status_code == 404
    assert run_one() == job["id"] and run_one() is None
    result = client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()
    assert result["status"] == "SUCCEEDED" and result["attempt_count"] == 1 and result["result_reference"]
    events = client.get(f"/api/v1/jobs/{job['id']}/events", headers=owner).json()
    assert events["schema_version"] == 1 and events["ordered"] is True
    assert [item["type"] for item in events["events"]] == ["job.queued", "job.started", "job.succeeded"]
    assert events["events"][-1]["result_reference"] == result["result_reference"]
    assert events["events"][-1]["error_code"] is None
    specific = f"/api/v1/evidence/{evidence_id}/assessments/{result['result_reference']}"
    assert client.get(specific, headers=owner).status_code == 200
    assert client.get(specific, headers=other).status_code == 404
    assert not client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=owner).json()["classification_available"]

def test_external_job_checks_consent_at_execution_and_does_not_repeat_unknown_call(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret"); monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    owner = auth(client, "job-consent@example.com")
    evidence_id = upload(client, owner)
    consent = {"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    calls = []
    class FakeProvider:
        def analyze(self, image, media_type):
            calls.append(1)
            raise RuntimeError("simulated process failure")
    monkeypatch.setattr(vision_jobs, "GeminiVision", FakeProvider)
    def enqueue(key):
        return client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": key}, json={"provider": "gemini", "share_with_google": True}).json()
    revoked = enqueue("revoked")
    client.post("/api/v1/users/me/consents", headers=owner, json={**consent, "granted": False})
    run_one()
    assert client.get(f"/api/v1/jobs/{revoked['id']}", headers=owner).json()["status"] == "CANCELLED" and not calls
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    uncertain = enqueue("uncertain")
    with pytest.raises(RuntimeError): run_one()
    assert len(calls) == 1 and client.get(f"/api/v1/jobs/{uncertain['id']}", headers=owner).json()["status"] == "RUNNING"
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        started = db.get(ProcessingJob, uncertain["id"]).started_at
        assert vision_jobs.expire_uncertain_jobs(db, now=started + 121) == 1
    dependency.close()
    assert client.get(f"/api/v1/jobs/{uncertain['id']}", headers=owner).json()["status"] == "UNKNOWN"
    assert run_one() is None and len(calls) == 1

def test_queued_job_can_be_cancelled(client):
    owner = auth(client, "job-cancel@example.com")
    evidence_id = upload(client, owner)
    job = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "cancel"}, json={"provider": "keyless"}).json()
    assert client.post(f"/api/v1/jobs/{job['id']}/cancel", headers=owner).json()["status"] == "CANCELLED"
    events = client.get(f"/api/v1/jobs/{job['id']}/events", headers=owner).json()["events"]
    assert [item["type"] for item in events] == ["job.queued", "job.cancelled"]
    assert events[-1]["error_code"] == "USER_CANCELLED"
    assert run_one() is None

def test_consent_revoked_during_provider_call_discards_result(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret"); monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    owner = auth(client, "job-inflight@example.com")
    evidence_id = upload(client, owner)
    consent = {"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    job = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "inflight"}, json={"provider": "gemini", "share_with_google": True}).json()
    class RevokingProvider:
        def analyze(self, image, media_type):
            assert client.post("/api/v1/users/me/consents", headers=owner, json={**consent, "granted": False}).status_code == 201
            return {"provider": "gemini", "mode": "live", "classification_available": True}
    monkeypatch.setattr(vision_jobs, "GeminiVision", RevokingProvider)
    assert run_one() == job["id"]
    result = client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()
    assert result["status"] == "CANCELLED" and result["error_code"] == "EVIDENCE_OR_CONSENT_CHANGED"
    assert result["result_reference"] is None
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=owner).status_code == 404

def test_external_job_saves_one_assessment_for_one_request(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret"); monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    owner = auth(client, "job-live-mock@example.com")
    evidence_id = upload(client, owner)
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"})
    calls = []
    class FakeProvider:
        def analyze(self, image, media_type):
            calls.append(1)
            return {"provider": "gemini", "mode": "live", "classification_available": True, "candidate_categories": []}
    monkeypatch.setattr(vision_jobs, "GeminiVision", FakeProvider)
    job = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "mock-live"}, json={"provider": "gemini", "share_with_google": True}).json()
    assert run_one() == job["id"] and run_one() is None and len(calls) == 1
    stored = client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()
    assert stored["status"] == "SUCCEEDED" and stored["result_reference"]
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=owner).json()["id"] == stored["result_reference"]

def test_external_job_provider_unavailable_is_not_successful_assessment(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret"); monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    owner = auth(client, "job-provider-unavailable@example.com")
    evidence_id = upload(client, owner)
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}).status_code == 201
    class UnavailableProvider:
        def analyze(self, image, media_type):
            raise vision_jobs.VisionUnavailable()
    monkeypatch.setattr(vision_jobs, "GeminiVision", UnavailableProvider)
    job = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "provider-unavailable"}, json={"provider": "gemini", "share_with_google": True}).json()
    assert run_one() == job["id"]
    stored = client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()
    assert stored["status"] == "UNKNOWN"
    assert stored["error_code"] == "GEMINI_UNAVAILABLE"
    assert stored["result_reference"] is None
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=owner).status_code == 404
    events = client.get(f"/api/v1/evidence/{evidence_id}/events", headers=owner).json()
    assert [item["event_type"] for item in events] == ["provider.degraded"]

def test_celery_image_job_wiring_without_broker(client, monkeypatch):
    from contextlib import contextmanager
    from app import worker
    owner = auth(client, "job-worker@example.com")
    evidence_id = upload(client, owner)
    job = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "worker"}, json={"provider": "keyless"}).json()
    @contextmanager
    def session_factory():
        dependency = app.dependency_overrides[session]()
        db = next(dependency)
        try: yield db
        finally: dependency.close()
    monkeypatch.setattr(worker, "SessionLocal", session_factory)
    assert worker.process_image_jobs.apply(throw=True).result == job["id"]
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()["status"] == "SUCCEEDED"

def test_deleting_evidence_cancels_queued_work_on_processing(client):
    owner = auth(client, "job-deleted@example.com")
    evidence_id = upload(client, owner)
    job = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "deleted"}, json={"provider": "keyless"}).json()
    assert client.delete(f"/api/v1/evidence/{evidence_id}", headers=owner).status_code == 204
    assert run_one() == job["id"]
    result = client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()
    assert result["status"] == "CANCELLED" and result["error_code"] == "EVIDENCE_OR_CONSENT_UNAVAILABLE"
