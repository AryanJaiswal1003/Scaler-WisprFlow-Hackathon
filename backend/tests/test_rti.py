"""RTI portal handoff: open official site with prepared wording; never claim a government filing."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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
        db.add_all(
            [
                User(email="admin@example.com", password_hash=hasher.hash("test-password"), role="admin"),
                User(email="officer@example.com", password_hash=hasher.hash("test-password"), role="officer"),
            ]
        )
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


def login(client, email):
    return {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": email, "password": "test-password"}).json()["access_token"]}


def disputed_case(client):
    citizen = auth(client, "citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post(
        "/api/v1/complaint-drafts",
        headers=citizen,
        json={"category": "streetlight", "description": "Streetlight dark for weeks", "location": "Test lane", **map_point()},
    ).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    case = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "rti-case"}, json={"draft_id": draft["id"]}).json()
    case_id = case["id"]
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    for task in tasks:
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
        assert client.post(f"/api/v1/tasks/{task['id']}/actions", headers=officer, json={"action": "Inspected", "complete": True}).status_code == 200
    image = io.BytesIO()
    Image.new("RGB", (16, 16), "yellow").save(image, "PNG")
    task_id = tasks[0]["id"]
    evidence = client.post(
        f"/api/v1/tasks/{task_id}/evidence",
        headers=officer,
        data={"description": "Work photo"},
        files={"file": ("light.png", image.getvalue(), "image/png")},
    )
    assert evidence.status_code == 201
    response = client.post(
        f"/api/v1/cases/{case_id}/official-responses",
        headers=officer,
        json={"text": "Repaired", "evidence_ids": [evidence.json()["id"]]},
    ).json()
    version = response["assessment"]["version"]
    disputed = client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "Still dark", "assessment_version": version})
    assert disputed.status_code == 200
    assert disputed.json()["status"] == "DISPUTED"
    return citizen, case_id


def test_capabilities_expose_rti_without_direct_submit(client):
    caps = client.get("/api/v1/system/capabilities").json()
    assert caps["rti"]["available"] is True
    assert caps["rti"]["direct_submit"] is False
    assert caps["rti"]["portal_url"].startswith("https://")
    assert caps["rti"]["agui"]["available"] is True
    assert caps["rti"]["agui"]["agent_id"] == "rti_fill_agent"
    assert caps["rti"]["agui"]["fills_form"] is True
    assert caps["rti"]["agui"]["files_on_portal"] is False
    assert "EXTERNAL_RTI_PORTAL_HANDOFF" in client.get("/api/v1/privacy/policy").json()["purposes"]


def test_rti_agui_endpoint_requires_authentication(client):
    response = client.post("/api/v1/agui/rti", json={"thread_id": "anonymous", "run_id": "anonymous", "messages": []})
    assert response.status_code in (401, 403)


def test_rti_packet_and_keyless_agent_fill(client):
    from app.rti_agent import rti_graph

    citizen, case_id = disputed_case(client)
    packet = client.get(f"/api/v1/cases/{case_id}/rti/packet", headers=citizen)
    assert packet.status_code == 200
    body = packet.json()
    assert body["packet"]["case_id"] == case_id
    assert body["packet"]["description"] == "Streetlight dark for weeks"
    assert body["agui"]["agent_id"] == "rti_fill_agent"
    result = rti_graph.invoke({"case_packet": body["packet"], "messages": []}, {"configurable": {"thread_id": "rti-test"}})
    assert result["status"] == "filled"
    assert result["filed"] is False
    assert result["government_reference"] is None
    assert result["form"]["case_reference"] == case_id
    assert "Right to Information Act" in result["form"]["application_text"]
    assert result["form"]["information_sought"]
    assert result["agent_mode"] == "keyless"


def test_rti_portal_handoff_requires_consent_dispute_and_stays_unfiled(client):
    citizen, case_id = disputed_case(client)
    payload = {"confirm_open_portal": True, "understand_not_filed": True}
    headers = {**citizen, "Idempotency-Key": "rti-one"}
    assert client.post(f"/api/v1/cases/{case_id}/rti/handoff", headers=headers, json=payload).status_code == 403
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "EXTERNAL_RTI_PORTAL_HANDOFF", "granted": True, "policy_version": "v1"}).status_code == 201
    first = client.post(f"/api/v1/cases/{case_id}/rti/handoff", headers=headers, json=payload)
    assert first.status_code == 200
    body = first.json()
    assert body["filed"] is False
    assert body["government_reference"] is None
    assert body["direct_submit"] is False
    assert body["mode"] == "portal_handoff"
    assert body["portal_url"].startswith("https://")
    assert "Right to Information Act" in body["application_text"]
    assert case_id in body["application_text"]
    assert "Streetlight dark for weeks" in body["application_text"]
    replay = client.post(f"/api/v1/cases/{case_id}/rti/handoff", headers=headers, json=payload)
    assert replay.status_code == 200
    assert replay.json() == body
    assert client.post(f"/api/v1/cases/{case_id}/rti/handoff", headers={**citizen, "Idempotency-Key": "rti-one"}, json={"confirm_open_portal": True, "understand_not_filed": False}).status_code == 422
    timeline = client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json()
    handoffs = [item for item in timeline if item["kind"] == "rti.portal_handoff"]
    assert len(handoffs) == 1
    assert "did not file" in handoffs[0]["detail"]
    other = auth(client, "other@example.com")
    assert client.post(f"/api/v1/cases/{case_id}/rti/handoff", headers={**other, "Idempotency-Key": "rti-x"}, json=payload).status_code == 404
