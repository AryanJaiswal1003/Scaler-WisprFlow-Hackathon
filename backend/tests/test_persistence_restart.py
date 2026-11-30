import io
from contextlib import contextmanager

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import session
from app.main import app
from app.models import Base, User
from fixture_data import map_point
from test_api import auth
from app.main import hasher


def png_bytes() -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (18, 12), "blue").save(image, "PNG")
    return image.getvalue()


@contextmanager
def persistent_client(db_path):
    engine = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[session] = override
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_file_database_persists_case_and_evidence_across_app_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    db_path = tmp_path / "nagarsuno.db"
    email = "restart-persistence@example.com"
    password = "test-password"

    with persistent_client(db_path) as client:
        headers = auth(client, email)
        draft = client.post(
            "/api/v1/complaint-drafts",
            headers=headers,
            json={
                "category": "pothole",
                "description": "Pothole beside the clinic with water leaking nearby.",
                "location": "Clinic road",
                **map_point(),
            },
        ).json()
        uploaded = client.post(
            "/api/v1/evidence",
            headers=headers,
            data={"draft_id": draft["id"], "consent": "true"},
            files={"file": ("evidence.png", png_bytes(), "image/png")},
        )
        assert uploaded.status_code == 201
        evidence_id = uploaded.json()["id"]
        current_draft = client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=headers).json()
        workflow = client.post(f"/api/v1/complaint-drafts/{draft['id']}/approval-workflows?version={current_draft['version']}", headers=headers)
        assert workflow.status_code == 201
        approved = client.post(
            f"/api/v1/approval-workflows/{workflow.json()['workflow_id']}/resume",
            headers=headers,
            json={"action": "approve", "draft_version": current_draft["version"]},
        )
        assert approved.status_code == 200
        created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": "restart-case"}, json={"draft_id": draft["id"]})
        assert created.status_code == 201
        case_id = created.json()["id"]

    with persistent_client(db_path) as client:
        login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        case = client.get(f"/api/v1/cases/{case_id}", headers=headers)
        assert case.status_code == 200
        body = case.json()
        assert body["id"] == case_id
        assert evidence_id in body["evidence_ids"]
        assert body["issue"]["latitude"] == map_point()["latitude"]
        assert body["routing_snapshot"]["jurisdiction_verified"] is False
        evidence = client.get(f"/api/v1/evidence/{evidence_id}", headers=headers)
        assert evidence.status_code == 200
        assert evidence.json()["draft_id"] == draft["id"]


def test_file_database_persists_resolution_dispute_and_escalation_across_app_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    db_path = tmp_path / "nagarsuno-principal.db"
    email = "restart-principal@example.com"
    password = "test-password"

    with persistent_client(db_path) as client:
        # Seed administrative and officer identities directly in this isolated database.
        dependency = app.dependency_overrides[session]()
        with next(dependency) as db:
            db.add_all(
                [
                    User(email="admin@example.com", password_hash=hasher.hash(password), role="admin"),
                    User(email="officer@example.com", password_hash=hasher.hash(password), role="officer"),
                ]
            )
            db.commit()
        dependency.close()
        headers = auth(client, email)
        admin_headers = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": password}).json()["access_token"]}
        officer_headers = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "officer@example.com", "password": password}).json()["access_token"]}
        officer_id = client.get("/api/v1/users/me", headers=officer_headers).json()["id"]
        draft = client.post(
            "/api/v1/complaint-drafts",
            headers=headers,
            json={
                "category": "pothole",
                "description": "Pothole with suspected water leakage for restart test.",
                "location": "Restart test road",
                **map_point(),
            },
        ).json()
        uploaded = client.post(
            "/api/v1/evidence",
            headers=headers,
            data={"draft_id": draft["id"], "consent": "true"},
            files={"file": ("citizen-evidence.png", png_bytes(), "image/png")},
        )
        assert uploaded.status_code == 201
        evidence_id = uploaded.json()["id"]
        assessment = client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=headers, json={"provider": "keyless"})
        assert assessment.status_code == 200 and assessment.json()["classification_available"] is False
        current_draft = client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=headers).json()
        assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={current_draft['version']}", headers=headers).status_code == 200
        created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": "restart-principal-case"}, json={"draft_id": draft["id"]})
        assert created.status_code == 201
        case_id = created.json()["id"]
        detail = client.get(f"/api/v1/cases/{case_id}", headers=headers).json()
        water = next(task for task in detail["tasks"] if task["depends_on"] is None)
        road = next(task for task in detail["tasks"] if task["depends_on"] is not None)
        for task in detail["tasks"]:
            assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin_headers, json={"officer_id": officer_id}).status_code == 200
        assert client.post(f"/api/v1/tasks/{water['id']}/complete", headers=officer_headers, json={"note": "Leak work recorded"}).status_code == 200
        assert client.post(f"/api/v1/tasks/{road['id']}/complete", headers=officer_headers, json={"note": "Road work recorded"}).status_code == 200
        work = client.post(
            f"/api/v1/tasks/{road['id']}/evidence",
            headers=officer_headers,
            data={"description": "Road work photo after restart scenario"},
            files={"file": ("work.png", png_bytes(), "image/png")},
        )
        assert work.status_code == 201
        response = client.post(
            f"/api/v1/cases/{case_id}/official-responses",
            headers=officer_headers,
            json={
                "text": "Administrative closure recorded after assigned work.",
                "administrative_outcome": "ADMINISTRATIVELY_CLOSED",
                "evidence_ids": [work.json()["id"]],
            },
        )
        assert response.status_code == 200
        review = response.json()["assessment"]
        assert review["checks"]["physical_resolution_established"] is False
        disputed = client.post(
            f"/api/v1/cases/{case_id}/dispute",
            headers=headers,
            json={"comment": "The pothole is still visible.", "assessment_version": review["version"]},
        )
        assert disputed.status_code == 200
        dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**headers, "Idempotency-Key": "restart-escalation"}).json()
        assert evidence_id in dossier["source_manifest"]["citizen_evidence_ids"]
        assert client.post(
            f"/api/v1/escalations/{dossier['id']}/approve",
            headers=headers,
            json={"version": dossier["version"], "content_hash": dossier["content_hash"]},
        ).status_code == 200
        escalation_id = dossier["id"]

    with persistent_client(db_path) as client:
        login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        replayed = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": "restart-principal-case"}, json={"draft_id": draft["id"]})
        assert replayed.status_code == 201 and replayed.json()["id"] == case_id
        case = client.get(f"/api/v1/cases/{case_id}", headers=headers)
        assert case.status_code == 200
        body = case.json()
        assert body["routing_snapshot"]["jurisdiction_verified"] is False
        assert len(body["tasks"]) == 2
        assert all(task["status"] == "COMPLETED" for task in body["tasks"])
        assert body["dimensions"]["administrative_outcome"] == "ADMINISTRATIVELY_CLOSED"
        assert body["dimensions"]["physical_resolution_established"] is False
        assert body["dimensions"]["citizen_verification"] == "DISPUTED"
        export = client.post(f"/api/v1/escalations/{escalation_id}/export.json", headers=headers)
        assert export.status_code == 200
        exported = export.json()
        assert exported["external_submission"] is False
        assert exported["government_reference"] is None
        assert evidence_id in exported["source_manifest"]["citizen_evidence_ids"]
