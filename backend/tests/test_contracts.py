"""Generate and pin API handover contracts from the live application schema."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.contracts import assert_contracts_match, build_contracts, repo_contracts_dir, write_contracts
from app.db import session
from app.main import app, hasher
from app.models import Base, User
from fixture_data import map_point


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add_all([
            User(email="admin@example.com", password_hash=hasher.hash("test-password"), role="admin"),
            User(email="officer@example.com", password_hash=hasher.hash("test-password"), role="officer"),
        ])
        db.commit()

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[session] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


def auth(client, email):
    body = {"email": email, "password": "test-password"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    return {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json=body).json()["access_token"]}


def test_contracts_generated_from_running_schema(client):
    openapi = client.get("/openapi.json").json()
    capabilities = client.get("/api/v1/system/capabilities").json()
    assert openapi["info"]["title"] == "NagarSuno API"
    assert "paths" in openapi and len(openapi["paths"]) >= 90
    assert capabilities["schema_version"] == 1
    assert capabilities["external_submission"] is False

    target = repo_contracts_dir()
    artifacts = build_contracts(openapi=openapi, capabilities=capabilities)
    write_contracts(target, artifacts)
    assert_contracts_match(target, artifacts)

    examples = target / "examples"
    examples.mkdir(parents=True, exist_ok=True)

    caps_path = examples / "system_capabilities.json"
    caps_path.write_text(json.dumps(capabilities, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    assert json.loads(caps_path.read_text(encoding="utf-8")) == capabilities

    citizen = auth(client, "contracts-citizen@example.com")
    draft_body = {
        "category": "pothole",
        "description": "A pothole and leaking water pipeline on the test street",
        "location": "Bengaluru contract example",
        **map_point(),
    }
    draft = client.post("/api/v1/complaint-drafts", json=draft_body, headers=citizen).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={draft['version']}", headers=citizen).status_code == 200
    created = client.post("/api/v1/cases", json={"draft_id": draft["id"]}, headers={**citizen, "Idempotency-Key": "contracts-case"})
    assert created.status_code == 201
    case = client.get(f"/api/v1/cases/{created.json()['id']}", headers=citizen).json()
    case_path = examples / "case_created.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    assert json.loads(case_path.read_text(encoding="utf-8"))["id"] == case["id"]
    assert case["dimensions"]["physical_resolution_established"] is False

    assert (target / "openapi.json").stat().st_size > 1000
    assert set(json.loads((target / "events.json").read_text(encoding="utf-8"))["notification_events"]) 
    codes = json.loads((target / "error_codes.json").read_text(encoding="utf-8"))
    assert "SUBMISSION_REFUSED" in codes["http_codes"]
    assert Path(target / "capability_schema.json").exists()


def test_submission_refused_includes_stable_code(client):
    citizen = auth(client, "code-citizen@example.com")
    admin = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "test-password"}).json()["access_token"]}
    officer = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "officer@example.com", "password": "test-password"}).json()["access_token"]}
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post(
        "/api/v1/complaint-drafts",
        headers=citizen,
        json={"category": "pothole", "description": "Large damaged area of the road for coded refusal", "location": "Test ward", **map_point()},
    ).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={draft['version']}", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "coded-case"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    reviewed = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "The damage remains", "assessment_version": reviewed["version"]}).status_code == 200
    dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**citizen, "Idempotency-Key": "coded-dossier"}).json()
    refused = client.post(f"/api/v1/escalations/{dossier['id']}/submit", headers=citizen)
    assert refused.status_code == 409
    body = refused.json()
    assert body["code"] == "SUBMISSION_REFUSED"
    assert body["detail"] == "Escalation cannot be sent. No authorised destination is configured."
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "SUBMISSION_REFUSED"
    example = repo_contracts_dir() / "examples" / "submission_refused.json"
    example.parent.mkdir(parents=True, exist_ok=True)
    example.write_text(json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
