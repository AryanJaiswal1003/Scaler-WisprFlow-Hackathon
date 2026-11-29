from fixture_data import draft_json, map_point
"""Opt-in real broker/worker/beat test; use only disposable infrastructure."""
import io
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4
import pytest
import redis
from fastapi.testclient import TestClient
from PIL import Image

PG_URL = os.getenv("TEST_POSTGRES_URL")
BROKER_URL = os.getenv("TEST_BROKER_URL")
pytestmark = pytest.mark.skipif(not PG_URL or not BROKER_URL or os.getenv("DATABASE_URL") != PG_URL or os.getenv("CELERY_BROKER_URL") != BROKER_URL, reason="requires explicit matching dedicated PostgreSQL and broker test URLs")

def test_broker_worker_and_scheduler_process_persisted_work(tmp_path):
    from app.main import app
    from app.db import SessionLocal
    from app.models import Notification
    from sqlalchemy import func, select
    assert redis.Redis.from_url(BROKER_URL, socket_connect_timeout=3).ping()
    with TestClient(app) as client:
        credentials = {"email": f"broker-{uuid4()}@example.test", "password": "synthetic-password"}
        assert client.post("/api/v1/auth/register", json=credentials).status_code == 201
        token = client.post("/api/v1/auth/login", json=credentials).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        draft = client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "pothole", "description": "Synthetic pothole near a test road", "location": "Synthetic location", **map_point()}).json()
        draft_id = draft["id"]
        photo = io.BytesIO(); Image.new("RGB", (20, 20), "white").save(photo, "PNG")
        upload = client.post("/api/v1/evidence", headers=headers, data={"draft_id": draft_id, "consent": "true"}, files={"file": ("fixture.png", photo.getvalue(), "image/png")})
        assert upload.status_code == 201, upload.text
        evidence_id = upload.json()["id"]
        version = upload.json()["draft_version"]
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version={version}", headers=headers).status_code == 200
        created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": f"broker-case-{uuid4()}"}, json={"draft_id": draft_id})
        assert created.status_code == 201, created.text
        case_id = created.json()["id"]
        queued = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**headers, "Idempotency-Key": f"broker-job-{uuid4()}"}, json={"provider": "keyless"})
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["id"]

        root = Path(__file__).resolve().parents[1]
        common = [sys.executable, "-m", "celery", "-A", "app.worker:celery_app"]
        options = {"cwd": root, "env": os.environ.copy(), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if sys.platform == "win32": options["creationflags"] = subprocess.CREATE_NO_WINDOW
        processes = []
        try:
            processes.append(subprocess.Popen(common + ["worker", "--pool=solo", "--concurrency=1", "--loglevel=WARNING", "--without-gossip", "--without-mingle"], **options))
            processes.append(subprocess.Popen(common + ["beat", "--loglevel=WARNING", "--schedule", str(tmp_path / "celerybeat-schedule")], **options))
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if any(p.poll() is not None for p in processes): pytest.fail("Celery worker or scheduler exited before processing")
                job = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
                notifications = client.get("/api/v1/notifications", headers=headers).json()
                if job["status"] == "SUCCEEDED" and any(item["case_id"] == case_id for item in notifications): break
                time.sleep(0.25)
            else: pytest.fail("Worker did not finish the image job and notification before timeout")
            assert job["attempt_count"] == 1 and job["result_reference"]
            assert not client.get(f"/api/v1/evidence/{evidence_id}/assessments/{job['result_reference']}", headers=headers).json()["classification_available"]
            assert sum(item["case_id"] == case_id for item in notifications) == 1
            with SessionLocal() as db:
                assert db.scalar(select(func.count()).select_from(Notification).where(Notification.case_id == case_id)) == 1
        finally:
            for process in processes:
                if process.poll() is None: process.terminate()
            for process in processes:
                try: process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait(timeout=5)
