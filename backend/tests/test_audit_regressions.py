"""Regression tests for defects reproduced by the 2026-11 backend audit."""

import io
import json
import re

import pytest
from PIL import Image
from sqlalchemy import select

from app.db import session
from app.main import app
from app.models import CaseOperation, Event, OutboxEvent
from fixture_data import map_point
from test_api import auth, client, login  # noqa: F401  (client is a fixture)


def png() -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (16, 16), "yellow").save(image, "PNG")
    return image.getvalue()


def db_session():
    dependency = app.dependency_overrides[session]()
    return dependency, next(dependency)


def open_case(client, citizen, key, description="Streetlight dark for many weeks"):
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "streetlight", "description": description, "location": "Test lane", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    created = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201
    return created.json()["id"]


def responded_case(client, citizen, key, description="Streetlight dark for many weeks"):
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id = open_case(client, citizen, key, description)
    for task in client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]:
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
        assert client.post(f"/api/v1/tasks/{task['id']}/actions", headers=officer, json={"action": "Inspected", "complete": True}).status_code == 200
    response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Repaired"})
    assert response.status_code == 200
    return case_id, response.json()["assessment"]["version"]


# 1. Idempotency keys are scoped to the case.

def test_dispute_key_reused_on_another_case_applies_to_that_case(client):
    citizen = auth(client, "idem-dispute@example.com")
    case_a, version_a = responded_case(client, citizen, "case-a")
    case_b, version_b = responded_case(client, citizen, "case-b")
    headers = {**citizen, "Idempotency-Key": "shared-key"}
    body = {"comment": "Still dark", "assessment_version": 1}
    assert version_a == version_b == 1
    assert client.post(f"/api/v1/cases/{case_a}/dispute", headers=headers, json=body).json()["status"] == "DISPUTED"
    second = client.post(f"/api/v1/cases/{case_b}/dispute", headers=headers, json=body)
    assert second.status_code == 200 and second.json()["status"] == "DISPUTED"
    assert client.get(f"/api/v1/cases/{case_b}", headers=citizen).json()["status"] == "DISPUTED"
    # Replays on the same case still return the stored result.
    assert client.post(f"/api/v1/cases/{case_b}/dispute", headers=headers, json=body).json() == second.json()
    dependency, db = db_session()
    try:
        rows = db.scalars(select(CaseOperation).where(CaseOperation.idempotency_key == "shared-key")).all()
        assert sorted(row.case_id for row in rows) == sorted([case_a, case_b])
    finally:
        dependency.close()


def test_confirmation_and_cancellation_keys_are_per_case(client):
    citizen = auth(client, "idem-confirm@example.com")
    case_a, _ = responded_case(client, citizen, "confirm-a")
    case_b, _ = responded_case(client, citizen, "confirm-b")
    headers = {**citizen, "Idempotency-Key": "confirm-key"}
    body = {"comment": "Looks fixed", "assessment_version": 1}
    assert client.post(f"/api/v1/cases/{case_a}/feedback", headers=headers, json=body).json()["status"] == "RESOLVED"
    assert client.post(f"/api/v1/cases/{case_b}/feedback", headers=headers, json=body).json()["status"] == "RESOLVED"
    assert client.get(f"/api/v1/cases/{case_b}", headers=citizen).json()["status"] == "RESOLVED"

    case_c = open_case(client, citizen, "cancel-c")
    case_d = open_case(client, citizen, "cancel-d")
    cancel = {**citizen, "Idempotency-Key": "cancel-key"}
    assert client.post(f"/api/v1/cases/{case_c}/cancellation", headers=cancel, json={"reason": "Duplicate"}).json()["status"] == "CANCELLED"
    assert client.post(f"/api/v1/cases/{case_d}/cancellation", headers=cancel, json={"reason": "Duplicate"}).json()["status"] == "CANCELLED"
    assert client.get(f"/api/v1/cases/{case_d}", headers=citizen).json()["status"] == "CANCELLED"


def test_rti_handoff_key_is_per_case(client):
    citizen = auth(client, "idem-rti@example.com")
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "EXTERNAL_RTI_PORTAL_HANDOFF", "granted": True, "policy_version": "v1"}).status_code == 201
    cases = []
    for key in ("rti-a", "rti-b"):
        case_id, version = responded_case(client, citizen, key, description=f"Streetlight dark near {key} block")
        assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "Still dark", "assessment_version": version}).status_code == 200
        cases.append(case_id)
    payload = {"confirm_open_portal": True, "understand_not_filed": True}
    headers = {**citizen, "Idempotency-Key": "rti-shared"}
    first = client.post(f"/api/v1/cases/{cases[0]}/rti/handoff", headers=headers, json=payload).json()
    second = client.post(f"/api/v1/cases/{cases[1]}/rti/handoff", headers=headers, json=payload).json()
    assert first["case_id"] == cases[0] and second["case_id"] == cases[1]
    assert "rti-b" in second["application_text"]
    handoffs = [item for item in client.get(f"/api/v1/cases/{cases[1]}/timeline", headers=citizen).json() if item["kind"] == "rti.portal_handoff"]
    assert len(handoffs) == 1


# 2. AG-UI RTI threads are owner-scoped and the packet comes from the database.

def agui_body(thread_id: str, packet: dict) -> dict:
    return {"threadId": thread_id, "runId": f"run-{thread_id}-{len(packet)}", "state": {"case_packet": packet}, "messages": [], "tools": [], "context": [], "forwardedProps": {}}


def disputed(client, citizen, key, description):
    case_id, version = responded_case(client, citizen, key, description=description)
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "Still dark", "assessment_version": version}).status_code == 200
    return case_id


def test_agui_thread_cannot_be_resumed_by_another_user(client):
    owner = auth(client, "agui-owner@example.com")
    intruder = auth(client, "agui-intruder@example.com")
    case_id = disputed(client, owner, "agui-owner-case", "Owner private streetlight report")
    first = client.post("/api/v1/agui/rti", headers=owner, json=agui_body("thread-owner", {"case_id": case_id}))
    assert first.status_code == 200
    assert "Owner private streetlight report" in first.text
    stolen = client.post("/api/v1/agui/rti", headers=intruder, json=agui_body("thread-owner", {}))
    assert stolen.status_code == 404
    assert "Owner private streetlight report" not in stolen.text
    # The intruder also cannot name the owner's case directly.
    direct = client.post("/api/v1/agui/rti", headers=intruder, json=agui_body("thread-intruder", {"case_id": case_id}))
    assert direct.status_code == 404
    # The owner can continue their own thread.
    assert client.post("/api/v1/agui/rti", headers=owner, json=agui_body("thread-owner", {"case_id": case_id})).status_code == 200


def test_agui_ignores_client_supplied_packet_content(client):
    owner = auth(client, "agui-forge@example.com")
    case_id = disputed(client, owner, "agui-forge-case", "Genuine stored complaint text")
    forged = {"case_id": case_id, "description": "FORGED-DESCRIPTION", "category": "FORGED-CATEGORY"}
    response = client.post("/api/v1/agui/rti", headers=owner, json=agui_body("thread-forge", forged))
    assert response.status_code == 200
    assert "FORGED" not in response.text
    assert "Genuine stored complaint text" in response.text
    missing = client.post("/api/v1/agui/rti", headers=owner, json=agui_body("thread-missing", {"description": "No case id"}))
    assert missing.status_code == 422


# 3. Blank or unknown complaint fields and NUL bytes are rejected.

@pytest.mark.parametrize("override", [
    {"description": " " * 20},
    {"location": "     "},
    {"category": "   "},
    {"category": "nonexistent_category"},
    {"category": "x" * 64},
    {"description": "nul\u0000byte in the description"},
    {"location": "Market\u0000road"},
])
def test_draft_rejects_blank_unknown_and_nul_fields(client, override):
    citizen = auth(client, "draft-validation@example.com")
    body = {"category": "pothole", "description": "A long enough description", "location": "Market road", **map_point(), **override}
    response = client.post("/api/v1/complaint-drafts", headers=citizen, json=body)
    assert response.status_code == 422


def test_draft_fields_are_stripped(client):
    citizen = auth(client, "draft-strip@example.com")
    body = {"category": "  pothole ", "description": "   A long enough description   ", "location": "  Market road ", **map_point()}
    created = client.post("/api/v1/complaint-drafts", headers=citizen, json=body)
    assert created.status_code == 201
    draft = client.get(f"/api/v1/complaint-drafts/{created.json()['id']}", headers=citizen).json()
    assert (draft["category"], draft["description"], draft["location"]) == ("pothole", "A long enough description", "Market road")


def test_nul_bytes_rejected_in_other_text_inputs(client):
    citizen = auth(client, "nul-other@example.com")
    case_id = open_case(client, citizen, "nul-case")
    assert client.post(f"/api/v1/cases/{case_id}/cancellation", headers=citizen, json={"reason": "bad\u0000reason"}).status_code == 422


# 4. Upload handlers run in the threadpool (plain def endpoints).

def test_upload_handlers_are_sync_endpoints():
    import inspect
    import app.main as main
    assert not inspect.iscoroutinefunction(main.upload_evidence)
    assert not inspect.iscoroutinefunction(main.upload_task_evidence)


def test_evidence_upload_still_works(client):
    citizen = auth(client, "upload-sync@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "A long enough description", "location": "Market road", **map_point()}).json()
    uploaded = client.post("/api/v1/evidence", headers=citizen, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("a.png", png(), "image/png")})
    assert uploaded.status_code == 201 and uploaded.json()["width"] == 16


# 5. Body size limits, no input echo, uniform error JSON.

def test_oversized_json_body_is_rejected_with_413(client):
    citizen = auth(client, "big-body@example.com")
    body = {"category": "pothole", "description": "A long enough description", "location": "Market road", "junk": "z" * (2 * 1024 * 1024)}
    response = client.post("/api/v1/complaint-drafts", headers=citizen, json=body)
    assert response.status_code == 413
    assert response.json()["detail"] and response.json()["code"] == "payload_too_large"


def test_oversized_body_without_content_length_is_rejected(client):
    citizen = auth(client, "big-stream@example.com")
    def chunks():
        yield b'{"junk": "'
        for _ in range(3):
            yield b"z" * (1024 * 1024)
        yield b'"}'
    response = client.post("/api/v1/complaint-drafts", headers={**citizen, "Content-Type": "application/json"}, content=chunks())
    assert response.status_code == 413


def test_multipart_upload_limit_is_larger_than_json_limit(client):
    citizen = auth(client, "big-upload@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "A long enough description", "location": "Market road", **map_point()}).json()
    # 2 MB of non-image bytes: allowed through the size gate, rejected by image validation.
    response = client.post("/api/v1/evidence", headers=citizen, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("a.png", b"x" * (2 * 1024 * 1024), "image/png")})
    assert response.status_code == 422
    huge = client.post("/api/v1/evidence", headers=citizen, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("a.png", b"x" * (40 * 1024 * 1024), "image/png")})
    assert huge.status_code == 413


def test_validation_errors_do_not_echo_input(client):
    citizen = auth(client, "echo@example.com")
    secret = "SECRET-" + "q" * 6000
    response = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": secret, "location": "Market road"})
    assert response.status_code == 422
    assert "SECRET-" not in response.text
    detail = response.json()["detail"]
    assert isinstance(detail, list) and all("input" not in item for item in detail)
    assert response.json()["code"] == "validation_error"


def test_unhandled_errors_return_json_500(client, monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main
    def boom(*args, **kwargs):
        raise RuntimeError("synthetic internal failure with private detail")
    monkeypatch.setattr(main, "published_agencies", boom)
    citizen = auth(client, "boom@example.com")
    quiet = TestClient(app, raise_server_exceptions=False)
    response = quiet.get("/api/v1/agencies", headers=citizen)
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error", "code": "internal_error"}
    assert "private detail" not in response.text and "Traceback" not in response.text


def test_http_errors_keep_detail_shape(client):
    response = client.get("/api/v1/cases/missing", headers=auth(client, "shape@example.com"))
    assert response.status_code == 404 and response.json() == {"detail": "Case not found"}


# 6. Identifiers are flushed before they are referenced.

def test_issue_link_event_and_notice_reference_the_link(client):
    owner = auth(client, "link-owner@example.com")
    other = auth(client, "link-other@example.com")
    def public_case(headers, key):
        draft = client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "pothole", "description": "Public pothole report here", "location": "Market road", "public_issue": True, **map_point()}).json()
        client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=headers)
        case_id = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"]}).json()["id"]
        return case_id, client.get(f"/api/v1/cases/{case_id}", headers=headers).json()["issue"]["id"]
    source_case, source_issue = public_case(owner, "link-a")
    _target_case, target_issue = public_case(other, "link-b")
    linked = client.post(f"/api/v1/issues/{source_issue}/links", headers=owner, json={"target_issue_id": target_issue, "statement": "Same pothole"})
    assert linked.status_code == 201
    link_id = linked.json()["id"]
    dependency, db = db_session()
    try:
        event = db.scalar(select(Event).where(Event.case_id == source_case, Event.kind == "issue.linked"))
        assert event.subject_id == link_id
        notice = db.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "issue.linked"))
        assert notice.payload["link_id"] == link_id
    finally:
        dependency.close()


def test_escalation_notice_references_the_dossier(client):
    citizen = auth(client, "escalate-flush@example.com")
    case_id, version = responded_case(client, citizen, "escalate-flush")
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "Still dark", "assessment_version": version}).status_code == 200
    dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers={**citizen, "Idempotency-Key": "esc"}).json()
    dependency, db = db_session()
    try:
        notices = db.scalars(select(OutboxEvent).where(OutboxEvent.event_type == "escalation.drafted", OutboxEvent.aggregate_id == case_id)).all()
        assert notices and all(item.payload["dossier_id"] == dossier["id"] for item in notices)
    finally:
        dependency.close()


# 7. Email shape on registration.

@pytest.mark.parametrize("email", ["   ", "not-an-email", "a@b", "two@@example.com", "space in@example.com"])
def test_register_rejects_invalid_email(client, email):
    response = client.post("/api/v1/auth/register", json={"email": email, "password": "test-password"})
    assert response.status_code == 422


def test_register_strips_and_lowercases_email(client):
    assert client.post("/api/v1/auth/register", json={"email": "  Mixed.Case@Example.com ", "password": "test-password"}).status_code == 201
    assert client.post("/api/v1/auth/login", json={"email": "mixed.case@example.com", "password": "test-password"}).status_code == 200


# 8. Memory expiry is bounded.

def test_memory_expiry_far_future_is_rejected(client):
    citizen = auth(client, "memory-bound@example.com")
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "OPTIONAL_PERSONAL_MEMORY", "granted": True, "policy_version": "v1"}).status_code == 201
    response = client.post("/api/v1/memory/records", headers=citizen, json={"key": "preferred_locality", "value": "x", "expires_at": 10**30})
    assert response.status_code == 422


# 9. Datetimes serialize as UTC with an offset.

OFFSET = re.compile(r"(\+00:00|Z)$")


def test_api_datetimes_carry_utc_offset(client):
    citizen = auth(client, "tz@example.com")
    case_id = open_case(client, citizen, "tz-case")
    timeline = client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json()
    assert timeline and all(OFFSET.search(item["created_at"]) for item in timeline)
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    consents = client.get("/api/v1/users/me/consents", headers=citizen).json()
    assert all(OFFSET.search(item["created_at"]) for item in consents)
