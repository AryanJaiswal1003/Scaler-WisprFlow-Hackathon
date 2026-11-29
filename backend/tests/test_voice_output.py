"""Voice-first output: notices carry their type (so the app can say them in the
person's language), and Sarvam reads text aloud when a phone has no voice for it."""

import base64

import httpx
import pytest

from app import sarvam_provider
from app.db import session
from app.main import app
from app.outbox import drain_notifications
from test_api import auth, client  # noqa: F401  (client is a fixture)
from test_cases_overview import new_case


def consent(client, user, purpose):
    assert client.post("/api/v1/users/me/consents", headers=user, json={"purpose": purpose, "granted": True, "policy_version": "v1"}).status_code == 201


def test_notifications_name_their_kind(client):
    citizen = auth(client, "kind@example.com")
    new_case(client, citizen, "kind-case")
    drain_notifications(next(app.dependency_overrides[session]()))
    notes = client.get("/api/v1/notifications", headers=citizen).json()
    assert notes and notes[0]["kind"] == "case.created"


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def test_speech_output_is_unavailable_without_a_key(client, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    user = auth(client, "tts-none@example.com")
    assert client.get("/api/v1/system/capabilities").json()["voice"]["speech_output"]["available"] is False
    assert client.post("/api/v1/voice/synthesize", headers=user, json={"text": "नमस्ते", "language": "hi"}).status_code == 503


def test_sarvam_reads_kannada_aloud_with_consent(client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-sarvam-key")
    sent = {}
    wav = b"RIFF0000WAVEfmt "

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json)
        return FakeResponse(200, {"request_id": "r1", "audios": [base64.b64encode(wav).decode()]})

    monkeypatch.setattr(sarvam_provider.httpx, "post", fake_post)
    caps = client.get("/api/v1/system/capabilities").json()["voice"]["speech_output"]
    assert caps == {"available": True, "provider": "sarvam", "languages": ["en", "hi", "kn"], "requires_consent": ["EXTERNAL_SPEECH_PROCESSING"]}

    user = auth(client, "tts-kn@example.com")
    # The text can include the citizen's own words, so it is not sent out without consent.
    assert client.post("/api/v1/voice/synthesize", headers=user, json={"text": "ಧನ್ಯವಾದ", "language": "kn"}).status_code == 403
    consent(client, user, "EXTERNAL_SPEECH_PROCESSING")
    response = client.post("/api/v1/voice/synthesize", headers=user, json={"text": "ಧನ್ಯವಾದ", "language": "kn"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == wav
    assert sent["url"] == "https://api.sarvam.ai/text-to-speech"
    assert sent["headers"]["api-subscription-key"] == "test-sarvam-key"
    assert sent["json"]["text"] == "ಧನ್ಯವಾದ"
    assert sent["json"]["language_code"] == "kn-IN"


@pytest.mark.parametrize("failure", ["status", "network"])
def test_provider_failure_is_a_plain_503(client, monkeypatch, failure):
    monkeypatch.setenv("SARVAM_API_KEY", "test-sarvam-key")

    def broken(url, headers, json, timeout):
        if failure == "network":
            raise httpx.ConnectError("down")
        return FakeResponse(429, {"error": {"message": "rate limited"}})

    monkeypatch.setattr(sarvam_provider.httpx, "post", broken)
    user = auth(client, f"tts-{failure}@example.com")
    consent(client, user, "EXTERNAL_SPEECH_PROCESSING")
    response = client.post("/api/v1/voice/synthesize", headers=user, json={"text": "hello", "language": "en"})
    assert response.status_code == 503
    assert "test-sarvam-key" not in response.text
