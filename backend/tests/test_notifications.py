import pytest
from sqlalchemy.orm import Session
from test_api import auth, client, login
from app.db import session
from app.main import app
from app.models import Notification, OutboxEvent
from app.outbox import drain_notifications

def test_notification_stream_sync_is_private_and_rechecks_sessions(client, monkeypatch):
    from contextlib import contextmanager
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    import app.main as main
    @contextmanager
    def session_factory():
        dependency = app.dependency_overrides[session]()
        try:
            yield next(dependency)
        finally:
            dependency.close()
    monkeypatch.setattr(main, "SessionLocal", session_factory)
    monkeypatch.setattr(main, "STREAM_DURATION_SECONDS", 0.05)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.01)
    owner = auth(client, "stream-owner@example.com")
    other = auth(client, "stream-other@example.com")
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=other["Authorization"].split()[1])
    other_id = client.get("/api/v1/users/me", headers=other).json()["id"]
    before = main.notification_stream_fingerprint(credentials, other_id)
    case_id = create_case(client, owner)
    assert drain() == 1
    assert main.notification_stream_fingerprint(credentials, other_id) == before
    assert client.get("/api/v1/events/stream").status_code in (401, 403)
    response = client.get("/api/v1/events/stream", headers=owner)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    assert "event: notifications.sync" in response.text
    assert case_id not in response.text and "Test street" not in response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert client.post("/api/v1/auth/logout", headers=other).status_code == 204
    with pytest.raises(HTTPException) as expired:
        main.notification_stream_fingerprint(credentials, other_id)
    assert expired.value.status_code == 401


def test_stream_sends_changes_then_closes_when_session_expires(client, monkeypatch):
    from fastapi import HTTPException
    import app.main as main
    user = auth(client, "stream-expiring@example.com")
    values = iter(("one", "two", None))
    def fingerprint(*args):
        value = next(values)
        if value is None: raise HTTPException(401, "Invalid or expired session")
        return value
    monkeypatch.setattr(main, "notification_stream_fingerprint", fingerprint)
    monkeypatch.setattr(main, "STREAM_DURATION_SECONDS", 1)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.01)
    stream = client.get("/api/v1/events/stream", headers=user)
    assert stream.text.count("event: notifications.sync") == 2
    assert stream.text.count("event: session.expired") == 1


def test_case_stream_allows_reconnect_after_access_token_expiry(client, monkeypatch):
    from fastapi import HTTPException
    import app.main as main
    owner = auth(client, "case-stream-token-expiry@example.com")
    case_id = create_case(client, owner)
    values = iter(([], None))
    def batch(*args):
        value = next(values)
        if value is None: raise HTTPException(401, "Invalid or expired session")
        return value
    monkeypatch.setattr(main, "case_stream_batch", batch)
    monkeypatch.setattr(main, "access_token_expired", lambda credentials: True)
    monkeypatch.setattr(main, "STREAM_DURATION_SECONDS", 1)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.01)
    stream = client.get(f"/api/v1/cases/{case_id}/events/stream", headers=owner)
    assert "session.expired" not in stream.text and "access.revoked" not in stream.text


def test_case_stream_replays_scoped_events_and_rechecks_assignment(client, monkeypatch):
    import json
    from contextlib import contextmanager
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    import app.main as main
    @contextmanager
    def session_factory():
        dependency = app.dependency_overrides[session]()
        try: yield next(dependency)
        finally: dependency.close()
    monkeypatch.setattr(main, "SessionLocal", session_factory)
    monkeypatch.setattr(main, "STREAM_DURATION_SECONDS", 0.05)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.01)
    owner = auth(client, "case-stream-owner@example.com")
    other = auth(client, "case-stream-other@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    replacement = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    replacement_id = client.get("/api/v1/users/me", headers=replacement).json()["id"]
    case_id = create_case(client, owner)
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    url = f"/api/v1/cases/{case_id}/events/stream"
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url).status_code in (401, 403)
    first = client.get(url, headers=officer)
    events = [json.loads(line[6:]) for line in first.text.splitlines() if line.startswith("data: ")]
    assert events and events[0]["type"] == "case.created"
    assert all(event["schema_version"] == 1 and event["case_id"] == case_id and event["created_at"] for event in events)
    assert "Test street" not in first.text and "Large pothole" not in first.text
    assert all(f'id: {event["id"]}' in first.text for event in events)
    replay = client.get(url, headers=officer)
    assert [line for line in first.text.splitlines() if line.startswith("id: ")] == [line for line in replay.text.splitlines() if line.startswith("id: ")]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": replacement_id}).status_code == 200
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=officer["Authorization"].split()[1])
    with pytest.raises(HTTPException) as denied:
        main.case_stream_batch(credentials, officer_id, case_id)
    assert denied.value.status_code == 404 and client.get(url, headers=officer).status_code == 404
    assert client.get(url, headers=replacement).status_code == 200


def test_case_stream_ends_if_access_is_lost_during_connection(client, monkeypatch):
    from fastapi import HTTPException
    import app.main as main
    owner = auth(client, "case-stream-revoked@example.com")
    case_id = create_case(client, owner)
    values = iter(([{"schema_version": 1, "id": "synthetic-id", "type": "case.created", "case_id": case_id, "subject_id": None, "created_at": "2026-01-01T00:00:00"}], None))
    def batch(*args):
        value = next(values)
        if value is None: raise HTTPException(404, "Case not found")
        return value
    monkeypatch.setattr(main, "case_stream_batch", batch)
    monkeypatch.setattr(main, "STREAM_DURATION_SECONDS", 1)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.01)
    stream = client.get(f"/api/v1/cases/{case_id}/events/stream", headers=owner)
    assert "event: case.activity" in stream.text and "event: access.revoked" in stream.text


def test_streams_ignore_access_tokens_in_query_strings(client, monkeypatch):
    from contextlib import contextmanager
    import app.main as main
    @contextmanager
    def session_factory():
        dependency = app.dependency_overrides[session]()
        try: yield next(dependency)
        finally: dependency.close()
    monkeypatch.setattr(main, "SessionLocal", session_factory)
    monkeypatch.setattr(main, "STREAM_DURATION_SECONDS", 0.05)
    monkeypatch.setattr(main, "STREAM_POLL_SECONDS", 0.01)
    owner = auth(client, "stream-query-token-owner@example.com")
    token = owner["Authorization"].split()[1]
    case_id = create_case(client, owner)

    assert client.get(f"/api/v1/events/stream?access_token={token}").status_code in (401, 403)
    assert client.get(f"/api/v1/cases/{case_id}/events/stream?access_token={token}").status_code in (401, 403)
    assert client.get("/api/v1/events/stream", headers=owner).status_code == 200
    assert client.get(f"/api/v1/cases/{case_id}/events/stream", headers=owner).status_code == 200

def create_case(client, owner):
    from fixture_data import map_point
    body = {"category": "pothole", "description": "Large pothole near the road", "location": "Test street", **map_point()}
    draft_id = client.post("/api/v1/complaint-drafts", headers=owner, json=body).json()["id"]
    client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=owner)
    return client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "notification"}, json={"draft_id": draft_id}).json()["id"]

def drain():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try: return drain_notifications(db)
    finally: dependency.close()

def test_notification_consumer_is_idempotent_and_owner_scoped(client):
    owner = auth(client, "notify-owner@example.com")
    other = auth(client, "notify-other@example.com")
    owner_id = client.get("/api/v1/users/me", headers=owner).json()["id"]
    case_id = create_case(client, owner)
    assert client.get("/api/v1/notifications", headers=owner).json() == []
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        event = db.query(OutboxEvent).filter_by(aggregate_id=case_id, event_type="case.created").one()
        assert event.payload["recipient_id"] == owner_id
    finally:
        dependency.close()
    assert drain() == 1 and drain() == 0
    notifications = client.get("/api/v1/notifications", headers=owner).json()
    assert len(notifications) == 1 and notifications[0]["case_id"] == case_id
    assert "not been sent" in notifications[0]["message"]
    assert client.get("/api/v1/notifications", headers=other).json() == []
    notification_id = notifications[0]["id"]
    assert client.post(f"/api/v1/notifications/{notification_id}/read", headers=other).status_code == 404
    first = client.post(f"/api/v1/notifications/{notification_id}/read", headers=owner).json()["read_at"]
    assert client.post(f"/api/v1/notifications/{notification_id}/read", headers=owner).json()["read_at"] == first

def test_notification_rollback_allows_retry_and_preserves_bad_events(client, monkeypatch):
    owner = auth(client, "notify-retry@example.com")
    create_case(client, owner)
    original = Session.commit
    def failed_commit(db):
        if any(isinstance(item, Notification) for item in db.new): raise RuntimeError("simulated failure")
        return original(db)
    monkeypatch.setattr(Session, "commit", failed_commit)
    with pytest.raises(RuntimeError): drain()
    assert client.get("/api/v1/notifications", headers=owner).json() == []
    monkeypatch.setattr(Session, "commit", original)
    assert drain() == 1 and drain() == 0
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        bad = OutboxEvent(event_type="case.created", aggregate_id="missing", payload={})
        db.add(bad); db.commit(); bad_id = bad.id
    dependency.close()
    assert drain() == 1 and drain() == 0
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        bad = db.get(OutboxEvent, bad_id)
        assert bad.failure_code == "CASE_NOT_FOUND" and bad.failed_at and not bad.published_at
    dependency.close()

def test_celery_task_invokes_consumer_without_live_broker(client, monkeypatch):
    from contextlib import contextmanager
    from app import worker
    owner = auth(client, "notify-worker@example.com")
    create_case(client, owner)
    @contextmanager
    def session_factory():
        dependency = app.dependency_overrides[session]()
        db = next(dependency)
        try: yield db
        finally: dependency.close()
    monkeypatch.setattr(worker, "SessionLocal", session_factory)
    result = worker.drain_task.apply(throw=True)
    assert result.result == 1
    assert len(client.get("/api/v1/notifications", headers=owner).json()) == 1

def test_officer_response_notification_is_transactional_and_private(client, monkeypatch):
    from app.models import Case, OfficialResponse
    owner = auth(client, "notify-resolution-owner@example.com")
    other = auth(client, "notify-resolution-other@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    owner_id = client.get("/api/v1/users/me", headers=owner).json()["id"]
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id = create_case(client, owner)
    assert drain() == 1
    task = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()["tasks"][0]
    assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert drain() == 2
    assert len(client.get("/api/v1/notifications", headers=owner).json()) == 2
    assert len(client.get("/api/v1/notifications", headers=officer).json()) == 1
    original_commit = Session.commit
    def fail_response_commit(db):
        if any(isinstance(item, OutboxEvent) and item.event_type == "resolution.verification.requested" for item in db.new):
            raise RuntimeError("synthetic outbox transaction failure")
        return original_commit(db)
    monkeypatch.setattr(Session, "commit", fail_response_commit)
    response_headers = {**officer, "Idempotency-Key": "failed-then-retried"}
    with pytest.raises(RuntimeError):
        client.post(f"/api/v1/cases/{case_id}/official-responses", headers=response_headers, json={"text": "Synthetic officer response"})
    monkeypatch.setattr(Session, "commit", original_commit)
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        assert db.query(OfficialResponse).filter_by(case_id=case_id).count() == 0
        assert db.get(Case, case_id).status == "ASSIGNED"
        assert db.query(OutboxEvent).filter_by(aggregate_id=case_id, event_type="resolution.verification.requested").count() == 0
    finally: dependency.close()
    response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=response_headers, json={"text": "Synthetic officer response"})
    assert response.status_code == 200
    assert len(client.get("/api/v1/notifications", headers=owner).json()) == 2
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        event = db.query(OutboxEvent).filter_by(aggregate_id=case_id, event_type="resolution.verification.requested").one()
        assert event.payload["recipient_id"] == owner_id
        assert event.payload["response_id"] == response.json()["response_id"]
        assert event.payload["assessment_version"] == response.json()["assessment"]["version"]
    finally:
        dependency.close()
    assert drain() == 1 and drain() == 0
    notifications = client.get("/api/v1/notifications", headers=owner).json()
    assert len(notifications) == 3
    assert sum("officer recorded a response" in n["message"] for n in notifications) == 1
    assert client.get("/api/v1/notifications", headers=other).json() == []
    assert all("officer recorded a response" not in item["message"] for item in client.get("/api/v1/notifications", headers=officer).json())

def test_officer_response_key_replays_original_result_and_rechecks_permission(client):
    from app.models import OfficialResponse, ResolutionAssessment
    owner = auth(client, "response-replay-owner@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    replacement = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    replacement_id = client.get("/api/v1/users/me", headers=replacement).json()["id"]
    case_id = create_case(client, owner)
    task = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()["tasks"][0]
    client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id})
    url = f"/api/v1/cases/{case_id}/official-responses"
    keyed = {**officer, "Idempotency-Key": "response-key"}
    body = {"text": "Synthetic response", "evidence_ids": []}
    first = client.post(url, headers=keyed, json=body)
    assert first.status_code == 200
    assert client.post(url, headers=keyed, json=body).json() == first.json()
    assert client.post(url, headers=keyed, json={"text": "Different response"}).status_code == 409
    version = first.json()["assessment"]["version"]
    assert client.post(f"/api/v1/cases/{case_id}/feedback", headers=owner, json={"comment": "Citizen confirmed", "assessment_version": version}).status_code == 200
    assert client.post(url, headers=keyed, json=body).json() == first.json()
    assert client.post(url, headers={**officer, "Idempotency-Key": "new-key"}, json=body).status_code == 409
    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        assert db.query(OfficialResponse).filter_by(case_id=case_id).count() == 1
        assert db.query(OutboxEvent).filter_by(aggregate_id=case_id, event_type="resolution.verification.requested").count() == 1
        assert db.query(ResolutionAssessment).filter_by(case_id=case_id).count() == 2
    finally: dependency.close()
    assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": replacement_id}).status_code == 200
    assert client.post(url, headers=keyed, json=body).status_code == 404
