import io
from datetime import datetime, timedelta, timezone
from PIL import Image
from test_api import auth, client
from app.db import session
from app.main import app
from app.models import Notification, OutboxEvent
from app.outbox import drain_notifications
from app.vision_provider import VisionUnavailable


def drain():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try:
        return drain_notifications(db)
    finally:
        dependency.close()


def test_catalogue_events_stay_out_of_notifications_and_omit_complaint_text(client, monkeypatch):
    owner = auth(client, "catalogue-owner@example.com")
    other = auth(client, "catalogue-other@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    assert client.post("/api/v1/users/me/consents", headers=owner, json=consent).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    secret = "Synthetic private description"
    def say(key, content, revision):
        return client.post(f"/api/v1/conversations/{conversation_id}/messages", headers={**owner, "Idempotency-Key": key}, json={"content": content, "expected_revision": revision})
    assert say("category", "pothole", 0).status_code == 200
    assert say("description", secret, 1).status_code == 200
    finished = say("location", "Near test market", 2)
    assert finished.status_code == 200 and finished.json()["draft_id"]
    assert say("location", "Near test market", 2).json() == finished.json()
    events = client.get(f"/api/v1/conversations/{conversation_id}/events", headers=owner).json()
    assert [item["payload"]["revision"] for item in events] == [1, 2, 3]
    assert events[-1]["payload"]["pending"] == "review" and events[-1]["payload"]["draft_id"] == finished.json()["draft_id"]
    assert secret not in str(events)
    assert client.get(f"/api/v1/conversations/{conversation_id}/events", headers=other).status_code == 404
    draft_id = finished.json()["draft_id"]
    from fixture_data import map_point
    edited = {"category": "pothole", "description": secret, "location": "Near test market", **map_point()}
    assert client.patch(f"/api/v1/complaint-drafts/{draft_id}", headers=owner, json=edited).status_code == 200
    assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=2", headers=owner).status_code == 200
    draft_events = client.get(f"/api/v1/complaint-drafts/{draft_id}/events", headers=owner).json()
    assert [item["event_type"] for item in draft_events] == ["draft.updated", "draft.confirmed"]
    assert secret not in str(draft_events) and draft_events[-1]["payload"]["version"] == 2
    assert client.get(f"/api/v1/complaint-drafts/{draft_id}/events", headers=other).status_code == 404
    image = io.BytesIO()
    Image.new("RGB", (24, 16), "white").save(image, "PNG")
    evidence_id = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft_id, "consent": "true"}, files={"file": ("photo.png", image.getvalue(), "image/png")}).json()["id"]
    assert client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner, json={"provider": "keyless"}).status_code == 200
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}).status_code == 201
    class Unavailable:
        def analyze(self, image, media_type):
            raise VisionUnavailable()
    class Recovered:
        def analyze(self, image, media_type):
            return {"provider": "gemini", "model": "fixture-model", "mode": "live", "observations": [secret], "candidate_categories": [], "clarification_questions": [], "requires_clarification": True, "classification_available": True, "limitations": []}
    monkeypatch.setattr("app.main.GeminiVision", Unavailable)
    assert client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner, json={"provider": "gemini", "share_with_google": True}).status_code == 503
    monkeypatch.setattr("app.main.GeminiVision", Recovered)
    assert client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner, json={"provider": "gemini", "share_with_google": True}).status_code == 200

    # Stabilize ordering on platforms with coarse timestamp resolution by forcing
    # distinct created_at values for the evidence event stream.
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try:
        rows = db.query(OutboxEvent).filter(
            OutboxEvent.aggregate_id == evidence_id,
            OutboxEvent.event_type.in_(("evidence.analysis", "provider.degraded", "provider.recovered")),
        ).all()
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        expected = [
            ("evidence.analysis", "keyless"),
            ("provider.degraded", None),
            ("evidence.analysis", "gemini"),
            ("provider.recovered", None),
        ]
        for index, (event_type, provider) in enumerate(expected):
            if provider is None:
                row = next(item for item in rows if item.event_type == event_type)
            else:
                row = next(item for item in rows if item.event_type == event_type and (item.payload or {}).get("provider") == provider)
            row.created_at = base + timedelta(seconds=index)
        db.commit()
    finally:
        dependency.close()

    analysis = client.get(f"/api/v1/evidence/{evidence_id}/events", headers=owner).json()
    kinds = [item["event_type"] for item in analysis]
    assert kinds == ["evidence.analysis", "provider.degraded", "evidence.analysis", "provider.recovered"]
    assert secret not in str(analysis)
    assert client.get(f"/api/v1/evidence/{evidence_id}/events", headers=other).status_code == 404
    assert drain() == 0
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try:
        assert db.query(Notification).count() == 0
        stored = db.query(OutboxEvent).filter(OutboxEvent.event_type.in_(("conversation.turn", "draft.updated", "draft.confirmed", "evidence.analysis", "provider.degraded", "provider.recovered"))).all()
        assert stored and all(item.published_at is None for item in stored)
        assert all(secret not in str(item.payload) for item in stored)
    finally:
        dependency.close()
