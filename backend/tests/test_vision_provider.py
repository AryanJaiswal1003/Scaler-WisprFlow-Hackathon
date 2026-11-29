import io
import json
import httpx
from PIL import Image
from test_api import auth, client
from app import vision_provider
from fixture_data import draft_json, map_point

def test_external_vision_requires_consent_and_confirmation_and_validates_output(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    owner = auth(client, "vision-owner@example.com")
    other = auth(client, "vision-other@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "A damaged area in the road", "location": "Test location", **map_point()}).json()
    buf = io.BytesIO(); Image.new("RGB", (20, 20), "gray").save(buf, "PNG")
    evidence_id = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("test.png", buf.getvalue(), "image/png")}).json()["id"]
    calls = []
    provider_state = {"broken": False}
    def handle(request):
        calls.append(request)
        assert request.headers["x-goog-api-key"] == "fixture-secret"
        payload = json.loads(request.content)
        assert payload["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"
        if provider_state["broken"]: return httpx.Response(503)
        result = {"observations": ["A depression may be visible."], "candidate_categories": ["pothole"], "clarification_questions": ["Is this a road?"]}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}}]})
    real_client = httpx.Client
    monkeypatch.setattr(vision_provider.httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs))
    url = f"/api/v1/evidence/{evidence_id}/analyze"
    assert client.post(url, headers=owner, json={"provider": "gemini"}).status_code == 403
    assert client.post(url, headers=owner, json={"provider": "gemini", "share_with_google": True}).status_code == 403
    assert client.post(url, headers=other, json={"provider": "gemini", "share_with_google": True}).status_code == 404
    assert not calls
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}).status_code == 201
    result = client.post(url, headers=owner, json={"provider": "gemini", "share_with_google": True})
    assert result.status_code == 200 and len(calls) == 1
    assert result.json()["mode"] == "live" and result.json()["candidate_categories"][0]["confidence"] is None
    assert "fixture-secret" not in result.text
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=owner).json()["provider"] == "gemini"
    provider_state["broken"] = True
    unavailable = client.post(url, headers=owner, json={"provider": "gemini", "share_with_google": True})
    assert unavailable.status_code == 503
    assert "no classification was produced" in unavailable.json()["detail"]
    assert client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=owner).json()["provider"] == "gemini"
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": False, "policy_version": "v1"})
    assert client.post(url, headers=owner, json={"provider": "gemini", "share_with_google": True}).status_code == 403
    assert len(calls) == 2

def test_invalid_provider_output_uses_honest_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "fixture-model")
    def handle(request):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"observations": [], "candidate_categories": ["invented"], "clarification_questions": []}'}]}}]})
    real_client = httpx.Client
    monkeypatch.setattr(vision_provider.httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs))
    import pytest
    with pytest.raises(vision_provider.VisionUnavailable):
        vision_provider.GeminiVision().analyze(b"image", "image/png")
