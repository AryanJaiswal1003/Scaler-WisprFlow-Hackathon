import io
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import auth, client, login

from app.db import session
from app.main import app
from app.models import Evidence, StoredObject, Task, TaskEvidence
from app.object_store import StorageUnavailable
from app.storage_service import cleanup_one, cleanup_objects
from fixture_data import draft_json, map_point


class FakeStore:
    namespace = "a" * 64
    def __init__(self): self.objects = {}; self.fail_after_put = False; self.fail_delete = False
    def put(self, key, data, media_type, sha256):
        self.objects[key] = data
        if self.fail_after_put: raise StorageUnavailable("synthetic uncertain upload")
    def get(self, key, expected_sha256):
        import hashlib
        value = self.objects.get(key)
        if value is None or hashlib.sha256(value).hexdigest() != expected_sha256: raise StorageUnavailable("synthetic missing or corrupt object")
        return value
    def delete(self, key):
        if self.fail_delete: raise StorageUnavailable("synthetic delete outage")
        self.objects.pop(key, None)


@pytest.fixture
def object_store(monkeypatch):
    import app.storage_service as service
    store = FakeStore()
    monkeypatch.setenv("NAGARSUNO_EVIDENCE_STORAGE", "s3")
    def configured(expected_namespace=None):
        if expected_namespace is not None and expected_namespace != store.namespace: raise StorageUnavailable("wrong namespace")
        return store
    monkeypatch.setattr(service, "configured_store", configured)
    return store


def sample_image():
    output = io.BytesIO(); Image.new("RGB", (20, 20), "blue").save(output, "PNG")
    return output.getvalue()


def draft_for(client, headers):
    return client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "pothole", "description": "Synthetic pothole on a road", "location": "Synthetic location", **map_point()}).json()["id"]


def test_s3_citizen_evidence_permissions_integrity_and_deferred_delete(client, object_store):
    assert "S3-compatible" in client.get("/api/v1/privacy/policy").json()["evidence"]
    owner = auth(client, "s3-owner@example.com")
    other = auth(client, "s3-other@example.com")
    draft_id = draft_for(client, owner)
    upload = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft_id, "consent": "true"}, files={"file": ("untrusted-name.png", sample_image(), "image/png")})
    assert upload.status_code == 201, upload.text
    eid = upload.json()["id"]
    for db in app.dependency_overrides[session]():
        asset = db.get(Evidence, eid)
        obj = db.get(StoredObject, asset.storage_object_id)
        assert asset.data is None and obj.state == "ACTIVE" and "untrusted-name" not in obj.object_key
        object_id, key = obj.id, obj.object_key
    assert client.get(f"/api/v1/evidence/{eid}/content", headers=owner).status_code == 200
    assert client.get(f"/api/v1/evidence/{eid}/content", headers=other).status_code == 404
    original = object_store.objects[key]
    object_store.objects[key] = b"corrupt"
    assert client.get(f"/api/v1/evidence/{eid}/content", headers=owner).status_code == 503
    object_store.objects[key] = original
    deleted = client.delete(f"/api/v1/evidence/{eid}", headers=owner)
    assert deleted.status_code == 204 and deleted.headers["x-storage-cleanup"] == "pending"
    assert deleted.headers["x-storage-deletion-id"] == object_id
    assert client.get(f"/api/v1/evidence/{eid}/content", headers=owner).status_code == 404
    assert client.get(f"/api/v1/storage-deletions/{object_id}", headers=other).status_code == 404
    object_store.fail_delete = True
    for db in app.dependency_overrides[session]():
        assert cleanup_objects(db) == {"processed": 0, "failed": 1}
    assert client.get(f"/api/v1/storage-deletions/{object_id}", headers=owner).json()["status"] == "PENDING"
    object_store.fail_delete = False
    now = datetime.now(timezone.utc)
    for db in app.dependency_overrides[session]():
        assert cleanup_one(db, object_id, now)
        assert key not in object_store.objects
        assert cleanup_one(db, object_id, now + timedelta(minutes=16))
    assert client.get(f"/api/v1/storage-deletions/{object_id}", headers=owner).json()["status"] == "COMPLETED"


def test_s3_uncertain_upload_and_failed_commit_remain_tracked(client, object_store, monkeypatch):
    owner = auth(client, "s3-failure@example.com")
    did = draft_for(client, owner)
    path = "/api/v1/evidence"
    def upload(): return client.post(path, headers=owner, data={"draft_id": did, "consent": "true"}, files={"file": ("image.png", sample_image(), "image/png")})
    object_store.fail_after_put = True
    assert upload().status_code == 503
    object_store.fail_after_put = False
    original_commit = Session.commit
    def fail_asset_commit(db):
        if any(isinstance(item, Evidence) for item in db.new): raise RuntimeError("synthetic asset commit failure")
        return original_commit(db)
    monkeypatch.setattr(Session, "commit", fail_asset_commit)
    with pytest.raises(RuntimeError): upload()
    monkeypatch.setattr(Session, "commit", original_commit)
    for db in app.dependency_overrides[session]():
        objects = db.scalars(select(StoredObject).where(StoredObject.state == "PENDING")).all()
        assert len(objects) == 2 and all(item.object_key in object_store.objects for item in objects)
        assert not db.scalars(select(Evidence).where(Evidence.draft_id == did)).all()
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        for item in objects: item.created_at = old
        db.commit()
        assert cleanup_objects(db) == {"processed": 2, "failed": 0}
        assert not object_store.objects


def test_s3_assigned_officer_evidence_is_private(client, object_store):
    citizen = auth(client, "s3-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    other = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    did = draft_for(client, citizen)
    client.post(f"/api/v1/complaint-drafts/{did}/confirm?version=1", headers=citizen)
    cid = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": str(uuid4())}, json={"draft_id": did}).json()["id"]
    tid = client.get(f"/api/v1/cases/{cid}", headers=citizen).json()["tasks"][0]["id"]
    client.post(f"/api/v1/tasks/{tid}/assign", headers=admin, json={"officer_id": officer_id})
    upload = client.post(f"/api/v1/tasks/{tid}/evidence", headers=officer, data={"description": "Synthetic work photo"}, files={"file": ("image.png", sample_image(), "image/png")})
    assert upload.status_code == 201, upload.text
    eid = upload.json()["id"]
    for db in app.dependency_overrides[session]():
        assert db.get(TaskEvidence, eid).data is None
    assert client.get(f"/api/v1/task-evidence/{eid}/content", headers=citizen).status_code == 200
    assert client.get(f"/api/v1/task-evidence/{eid}/content", headers=other).status_code == 404
    other_id = client.get("/api/v1/users/me", headers=other).json()["id"]
    original_get = object_store.get
    def reassign_during_read(key, checksum):
        data = original_get(key, checksum)
        for db in app.dependency_overrides[session]():
            db.get(Task, tid).assigned_to = other_id
            db.commit()
        return data
    object_store.get = reassign_during_read
    assert client.get(f"/api/v1/task-evidence/{eid}/content", headers=officer).status_code == 404


def test_s3_external_analysis_rechecks_consent_after_storage_read(client, object_store, monkeypatch):
    from app import vision_jobs
    owner = auth(client, "s3-consent@example.com")
    did = draft_for(client, owner)
    upload = client.post("/api/v1/evidence", headers=owner, data={"draft_id": did, "consent": "true"}, files={"file": ("image.png", sample_image(), "image/png")})
    eid = upload.json()["id"]
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "synthetic-model")
    consent = {"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    job = client.post(f"/api/v1/evidence/{eid}/analysis-jobs", headers={**owner, "Idempotency-Key": "s3-consent"}, json={"provider": "gemini", "share_with_google": True}).json()
    original_get = object_store.get
    def revoke_during_read(key, checksum):
        data = original_get(key, checksum)
        client.post("/api/v1/users/me/consents", headers=owner, json={**consent, "granted": False})
        return data
    object_store.get = revoke_during_read
    called = []
    class Provider:
        def analyze(self, image, media_type): called.append(True); return {}
    monkeypatch.setattr(vision_jobs, "GeminiVision", Provider)
    for db in app.dependency_overrides[session]():
        assert vision_jobs.process_next_image_job(db) == job["id"]
    status = client.get(f"/api/v1/jobs/{job['id']}", headers=owner).json()
    assert status["status"] == "CANCELLED" and status["error_code"] == "EVIDENCE_OR_CONSENT_CHANGED"
    assert not called
