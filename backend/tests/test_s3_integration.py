from fixture_data import draft_json, map_point
"""Opt-in object-store integration; use only a disposable private test service."""
import io
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import boto3
import pytest
from PIL import Image
from test_api import auth, client

from app.db import session
from app.main import app
from app.models import Evidence, StoredObject
from app.storage_service import cleanup_one

URL = os.getenv("TEST_S3_ENDPOINT")
ACCESS = os.getenv("TEST_S3_ACCESS_KEY")
SECRET = os.getenv("TEST_S3_SECRET_KEY")
pytestmark = pytest.mark.skipif(not URL or not ACCESS or not SECRET, reason="requires an explicitly configured disposable S3-compatible service")


def test_live_bucket_bootstrap_is_repeatable_and_preserves_existing_content(monkeypatch):
    from app.init_storage import ensure_bucket
    bucket = f"nagarsuno-init-{uuid4().hex}"
    monkeypatch.setenv("NAGARSUNO_S3_ENDPOINT", URL)
    monkeypatch.setenv("NAGARSUNO_S3_BUCKET", bucket)
    monkeypatch.setenv("NAGARSUNO_S3_ACCESS_KEY", ACCESS)
    monkeypatch.setenv("NAGARSUNO_S3_SECRET_KEY", SECRET)
    ensure_bucket(attempts=1)
    s3 = boto3.client("s3", endpoint_url=URL, aws_access_key_id=ACCESS, aws_secret_access_key=SECRET, region_name="us-east-1")
    s3.put_object(Bucket=bucket, Key="synthetic-existing", Body=b"synthetic")
    ensure_bucket(attempts=1)
    assert s3.get_object(Bucket=bucket, Key="synthetic-existing")["Body"].read() == b"synthetic"


def test_live_private_s3_evidence_lifecycle(client, monkeypatch):
    bucket = f"nagarsuno-test-{uuid4().hex}"
    s3 = boto3.client("s3", endpoint_url=URL, aws_access_key_id=ACCESS, aws_secret_access_key=SECRET, region_name="us-east-1")
    s3.create_bucket(Bucket=bucket)
    monkeypatch.setenv("NAGARSUNO_EVIDENCE_STORAGE", "s3")
    monkeypatch.setenv("NAGARSUNO_S3_ENDPOINT", URL)
    monkeypatch.setenv("NAGARSUNO_S3_BUCKET", bucket)
    monkeypatch.setenv("NAGARSUNO_S3_ACCESS_KEY", ACCESS)
    monkeypatch.setenv("NAGARSUNO_S3_SECRET_KEY", SECRET)
    owner = auth(client, "live-s3-owner@example.test")
    other = auth(client, "live-s3-other@example.test")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Synthetic pothole for storage test", "location": "Synthetic street", **map_point()}).json()
    image = io.BytesIO(); Image.new("RGB", (24, 24), "purple").save(image, "PNG")
    uploaded = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("untrusted-name.png", image.getvalue(), "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    evidence_id = uploaded.json()["id"]
    for db in app.dependency_overrides[session]():
        evidence = db.get(Evidence, evidence_id)
        obj = db.get(StoredObject, evidence.storage_object_id)
        assert evidence.data is None and obj.state == "ACTIVE"
        object_id, key = obj.id, obj.object_key
    assert s3.head_object(Bucket=bucket, Key=key)["ContentType"] == "image/png"
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=owner).status_code == 200
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=other).status_code == 404
    assert client.delete(f"/api/v1/evidence/{evidence_id}", headers=owner).headers["x-storage-cleanup"] == "pending"
    now = datetime.now(timezone.utc)
    for db in app.dependency_overrides[session]():
        assert cleanup_one(db, object_id, now)
        assert cleanup_one(db, object_id, now + timedelta(minutes=16))
    assert client.get(f"/api/v1/storage-deletions/{object_id}", headers=owner).json()["status"] == "COMPLETED"
    assert s3.list_objects_v2(Bucket=bucket).get("KeyCount", 0) == 0
