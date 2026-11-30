from uuid import uuid4
from test_api import auth, client

def test_simulated_transcripts_follow_conversation_without_audio(client, monkeypatch):
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.delenv("WISPR_FLOW_API_KEY", raising=False)
    capabilities = client.get("/api/v1/voice/capabilities").json()
    assert capabilities["live_voice"]["available"] is False
    assert capabilities["providers"]["livekit"]["available"] is False
    assert capabilities["providers"]["sarvam"]["available"] is False
    assert capabilities["providers"]["wispr_flow"]["available"] is False
    assert capabilities["continuous_streaming"]["available"] is False
    assert not client.get("/api/v1/voice/demo-scenarios").json()["audio_processed"]
    owner = auth(client, "voice-owner@example.com")
    other = auth(client, "voice-other@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    assert client.post("/api/v1/users/me/consents", headers=owner, json=consent).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    start = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": conversation_id})
    assert start.status_code == 201 and not start.json()["audio_processed"]
    session_id = start.json()["id"]
    assert client.get(f"/api/v1/voice/sessions/{session_id}", headers=other).status_code == 404
    def send(transcript, turn_id=None, is_final=True, headers=owner, revision=None):
        if revision is None:
            revision = client.get(f"/api/v1/conversations/{conversation_id}", headers=owner).json()["revision"]
        return client.post(f"/api/v1/voice/sessions/{session_id}/turns", headers=headers, json={"turn_id": turn_id or str(uuid4()), "transcript": transcript, "is_final": is_final, "expected_revision": revision})
    assert not send("pothole", is_final=False).json()["processed"]
    assert client.get(f"/api/v1/conversations/{conversation_id}", headers=owner).json()["state"]["pending"] == "category"
    turn_id = str(uuid4())
    assert send("pothole", turn_id=turn_id, revision=0).json()["state"]["pending"] == "description"
    assert send("pothole", turn_id=turn_id, revision=0).json()["state"]["pending"] == "description"
    assert send("water_leak", turn_id=turn_id, revision=0).status_code == 409
    assert send("pothole", turn_id=turn_id, revision=1).status_code == 409
    assert send("Pothole and leaking water pipeline").json()["state"]["pending"] == "location"
    final = send("Near the test market").json()
    assert final["mode"] == "simulation" and final["draft_id"] and not final["audio_processed"]
    assert len(final["state"]["routing"]) == 2
    assert client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "voice"}, json={"draft_id": final["draft_id"]}).status_code == 409
    assert client.delete(f"/api/v1/voice/sessions/{session_id}", headers=owner).status_code == 204
    assert client.get(f"/api/v1/voice/sessions/{session_id}", headers=owner).json()["status"] == "CLOSED"
    assert send("extra").status_code == 409

def test_deepgram_audio_turn_uses_real_voice_provider_contract(client, monkeypatch):
    from app.deepgram_provider import DeepgramTranscript
    import app.main as main

    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-key")
    monkeypatch.setenv("DEEPGRAM_MODEL", "nova-3")
    calls = []
    def fake_transcribe(audio, content_type, language=None):
        calls.append((audio, content_type))
        return DeepgramTranscript(transcript="pothole", confidence=0.98, request_id="dg-request", model="nova-3")
    monkeypatch.setattr(main, "transcribe_audio", fake_transcribe)

    owner = auth(client, "deepgram-owner@example.com")
    policy = "v1"
    for purpose in ("CONVERSATION_STORAGE", "MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"):
        assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": purpose, "granted": True, "policy_version": policy}).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    start = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": conversation_id, "mode": "deepgram"})
    assert start.status_code == 201 and start.json()["audio_processed"] is True
    assert client.get("/api/v1/voice/capabilities").json()["live_voice"]["provider"] == "deepgram"
    providers = client.get("/api/v1/voice/capabilities").json()["providers"]
    assert providers["deepgram"]["available"] is True
    assert providers["wispr_flow"]["available"] is False
    assert providers["livekit"]["available"] is False
    assert providers["sarvam"]["available"] is False
    session_id = start.json()["id"]
    dictated = client.post(f"/api/v1/voice/sessions/{session_id}/transcriptions", headers=owner, files={"audio": ("dictation.wav", b"dictation audio", "audio/wav")})
    assert dictated.status_code == 200
    assert dictated.json()["transcript"] == "pothole"
    assert client.get(f"/api/v1/conversations/{conversation_id}", headers=owner).json()["state"]["pending"] == "category"
    turn_id = str(uuid4())
    files = {"audio": ("turn.wav", b"synthetic audio", "audio/wav")}
    data = {"turn_id": turn_id, "expected_revision": "0"}
    first = client.post(f"/api/v1/voice/sessions/{session_id}/audio-turns", headers=owner, files=files, data=data)
    assert first.status_code == 200
    body = first.json()
    assert body["mode"] == "deepgram" and body["audio_processed"] is True
    assert body["transcript"] == "pothole"
    assert body["speech"] == {"provider": "deepgram", "model": "nova-3", "confidence": 0.98, "request_id": "dg-request"}
    assert body["state"]["pending"] == "description"
    assert calls == [(b"dictation audio", "audio/wav"), (b"synthetic audio", "audio/wav")]
    replay = client.post(f"/api/v1/voice/sessions/{session_id}/audio-turns", headers=owner, files={"audio": ("turn.wav", b"synthetic audio", "audio/wav")}, data=data)
    assert replay.json() == body and len(calls) == 2
    changed = client.post(f"/api/v1/voice/sessions/{session_id}/audio-turns", headers=owner, files={"audio": ("turn.wav", b"other audio", "audio/wav")}, data=data)
    assert changed.status_code == 409

def test_wispr_flow_audio_turn_uses_real_voice_provider_contract(client, monkeypatch):
    from app.wispr_flow_provider import WisprFlowTranscript
    import app.main as main

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.setenv("WISPR_FLOW_API_KEY", "test-flow-key")
    calls = []
    def fake_transcribe(audio, *, user_id, conversation_id=None, language=None):
        calls.append((audio, user_id, conversation_id, language))
        return WisprFlowTranscript(transcript="pothole", request_id="flow-request", detected_language="en", total_time_ms=432, model="wispr_flow_client_api")
    monkeypatch.setattr(main, "transcribe_wispr_audio", fake_transcribe)

    owner = auth(client, "wispr-owner@example.com")
    for purpose in ("CONVERSATION_STORAGE", "MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"):
        assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": purpose, "granted": True, "policy_version": "v1"}).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    start = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": conversation_id, "mode": "wispr_flow"})
    assert start.status_code == 201 and start.json()["audio_processed"] is True
    assert client.get("/api/v1/voice/capabilities").json()["live_voice"]["provider"] == "wispr_flow"
    assert client.get("/api/v1/voice/capabilities").json()["providers"]["wispr_flow"]["available"] is True
    session_id = start.json()["id"]
    dictated = client.post(f"/api/v1/voice/sessions/{session_id}/transcriptions", headers=owner, files={"audio": ("dictation.wav", WAV_HEADER + b"dictation audio", "audio/wav")})
    assert dictated.status_code == 200
    assert dictated.json()["speech"] == {"provider": "wispr_flow", "model": "wispr_flow_client_api", "request_id": "flow-request", "detected_language": "en", "total_time_ms": 432}

    turn_id = str(uuid4())
    data = {"turn_id": turn_id, "expected_revision": "0"}
    first = client.post(f"/api/v1/voice/sessions/{session_id}/audio-turns", headers=owner, files={"audio": ("turn.wav", WAV_HEADER + b"synthetic audio", "audio/wav")}, data=data)
    assert first.status_code == 200
    body = first.json()
    assert body["mode"] == "wispr_flow" and body["audio_processed"] is True
    assert body["transcript"] == "pothole"
    assert body["speech"]["provider"] == "wispr_flow"
    assert body["state"]["pending"] == "description"
    assert [call[0] for call in calls] == [WAV_HEADER + b"dictation audio", WAV_HEADER + b"synthetic audio"]
    assert [call[2] for call in calls] == [conversation_id, conversation_id]
    assert [call[3] for call in calls] == ["en", "en"]
    assert all(call[1] for call in calls)
    replay = client.post(f"/api/v1/voice/sessions/{session_id}/audio-turns", headers=owner, files={"audio": ("turn.wav", WAV_HEADER + b"synthetic audio", "audio/wav")}, data=data)
    assert replay.json() == body and len(calls) == 2

def test_generic_voice_transcribe_is_consent_gated_and_does_not_mutate_intake(client, monkeypatch):
    from sqlalchemy import func, select
    from app.db import session
    from app.deepgram_provider import DeepgramTranscript
    from app.main import app
    from app.models import Conversation
    import app.main as main

    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-key")
    monkeypatch.delenv("VOICE_TRANSCRIPTION_PROVIDER", raising=False)
    calls = []
    def fake_transcribe(audio, content_type, language=None):
        calls.append((audio, content_type))
        return DeepgramTranscript(transcript="pothole", confidence=0.91, request_id="generic-dg", model="nova-3")
    monkeypatch.setattr(main, "transcribe_audio", fake_transcribe)

    owner = auth(client, "generic-transcribe@example.com")
    denied = client.post("/api/v1/voice/transcribe", headers=owner, files={"audio": ("clip.wav", b"audio", "audio/wav")})
    assert denied.status_code == 403
    for purpose in ("MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"):
        assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": purpose, "granted": True, "policy_version": "v1"}).status_code == 201
    ok = client.post("/api/v1/voice/transcribe", headers=owner, files={"audio": ("clip.wav", b"audio", "audio/wav")})
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"mode": "deepgram", "audio_processed": True, "transcript": "pothole", "speech": {"provider": "deepgram", "model": "nova-3", "confidence": 0.91, "request_id": "generic-dg"}, "raw_audio_retained": False}
    assert calls == [(b"audio", "audio/wav")]
    for db in app.dependency_overrides[session]():
        assert db.scalar(select(func.count()).select_from(Conversation)) == 0

def test_voice_synthesis_refuses_without_claiming_tts(client):
    owner = auth(client, "synthesis-owner@example.com")
    refused = client.post("/api/v1/voice/synthesize", headers=owner, json={"text": "Synthetic message"})
    assert refused.status_code == 503
    assert refused.json()["detail"] == "Voice synthesis is not configured"

def test_wispr_flow_provider_uses_client_auth_rest_contract(monkeypatch):
    import app.wispr_flow_provider as provider

    monkeypatch.setenv("WISPR_FLOW_API_KEY", "fl-test")
    monkeypatch.setenv("WISPR_FLOW_BASE_URL", "https://flow.example/api/v1/dash")
    monkeypatch.setenv("WISPR_FLOW_TOKEN_DURATION_SECONDS", "60")
    monkeypatch.setenv("WISPR_FLOW_LANGUAGES", "en,hi")
    calls = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self.payload

    def fake_post(url, *, headers, json, timeout):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        if url.endswith("/generate_access_token"):
            return FakeResponse({"access_token": "client-token", "expires_in": 60})
        return FakeResponse({"id": "flow-request", "text": "Testing pothole", "detected_language": "en", "total_time": 321})

    monkeypatch.setattr(provider.httpx, "post", fake_post)

    transcript = provider.transcribe_audio(b"abc", user_id="user-1", conversation_id="conversation-1")

    assert transcript.transcript == "Testing pothole"
    assert transcript.request_id == "flow-request"
    assert calls[0]["url"] == "https://flow.example/api/v1/dash/generate_access_token"
    assert calls[0]["headers"] == {"Authorization": "Bearer fl-test"}
    assert calls[0]["json"] == {"client_id": "nagarsuno:user-1", "duration_secs": 60, "metadata": {"app": "NagarSuno"}}
    assert calls[1]["url"] == "https://flow.example/api/v1/dash/client_api"
    assert calls[1]["headers"] == {"Authorization": "Bearer client-token"}
    assert calls[1]["json"]["audio"] == "YWJj"
    assert calls[1]["json"]["language"] == ["en", "hi"]
    assert calls[1]["json"]["context"]["conversation"]["id"] == "conversation-1"

def test_deepgram_session_requires_external_speech_consent(client, monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-key")
    owner = auth(client, "deepgram-consent@example.com")
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    assert client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": conversation_id, "mode": "deepgram"}).status_code == 403

def test_voice_session_respects_consent_and_ownership(client):
    owner = auth(client, "voice-consent@example.com")
    other = auth(client, "voice-stranger@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    client.post("/api/v1/users/me/consents", headers=other, json=consent)
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    assert client.post("/api/v1/voice/sessions", headers=other, json={"conversation_id": conversation_id}).status_code == 404
    session_id = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": conversation_id}).json()["id"]
    client.post("/api/v1/users/me/consents", headers=owner, json={**consent, "granted": False})
    result = client.post(f"/api/v1/voice/sessions/{session_id}/turns", headers=owner, json={"turn_id": str(uuid4()), "transcript": "pothole", "expected_revision": 0})
    assert result.status_code == 403

def test_voice_and_text_share_revision_and_keep_replay_safe(client):
    owner = auth(client, "mixed-channels@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    client.post("/api/v1/users/me/consents", headers=owner, json=consent)
    cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    sid = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": cid}).json()["id"]
    voice_url = f"/api/v1/voice/sessions/{sid}/turns"
    text_url = f"/api/v1/conversations/{cid}/messages"
    first = {"turn_id": str(uuid4()), "transcript": "pothole", "expected_revision": 0}
    original = client.post(voice_url, headers=owner, json=first)
    assert original.status_code == 200 and original.json()["revision"] == 1
    assert client.post(text_url, headers={**owner, "Idempotency-Key": "stale"}, json={"content": "old response", "expected_revision": 0}).status_code == 409
    assert client.post(text_url, headers={**owner, "Idempotency-Key": "description"}, json={"content": "Pothole on synthetic road", "expected_revision": 1}).json()["revision"] == 2
    assert client.post(voice_url, headers=owner, json={"turn_id": str(uuid4()), "transcript": "outdated location", "expected_revision": 1}).status_code == 409
    assert client.post(voice_url, headers=owner, json=first).json() == original.json()
    assert client.post(voice_url, headers=owner, json={"turn_id": str(uuid4()), "transcript": "Near synthetic market"}).status_code == 422
    final = client.post(voice_url, headers=owner, json={"turn_id": str(uuid4()), "transcript": "Near synthetic market", "expected_revision": 2})
    assert final.status_code == 200 and final.json()["draft_id"]
    assert len(client.get(f"/api/v1/conversations/{cid}", headers=owner).json()["messages"]) == 7

def test_legacy_voice_turn_replay_uses_recorded_transcript(client):
    from sqlalchemy import select
    from app.db import session
    from app.main import app
    from app.models import VoiceTurn
    owner = auth(client, "legacy-voice@example.com")
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    sid = client.post("/api/v1/voice/sessions", headers=owner, json={"conversation_id": cid}).json()["id"]
    url = f"/api/v1/voice/sessions/{sid}/turns"
    body = {"turn_id": str(uuid4()), "transcript": "pothole", "expected_revision": 0}
    first = client.post(url, headers=owner, json=body)
    for db in app.dependency_overrides[session]():
        db.scalar(select(VoiceTurn).where(VoiceTurn.session_id == sid)).expected_revision = None
        db.commit()
    assert client.post(url, headers=owner, json={**body, "expected_revision": 1}).json() == first.json()
    assert client.post(url, headers=owner, json={**body, "transcript": "garbage"}).status_code == 409

WAV_HEADER = b"RIFF\x24\x00\x00\x00WAVEfmt "

def test_wispr_flow_is_told_the_speaker_language(monkeypatch):
    import app.wispr_flow_provider as provider

    monkeypatch.setenv("WISPR_FLOW_API_KEY", "fl-test")
    monkeypatch.setenv("WISPR_FLOW_LANGUAGES", "en")
    sent = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self.payload

    def fake_post(url, *, headers, json, timeout):
        if url.endswith("/generate_access_token"):
            return FakeResponse({"access_token": "client-token"})
        sent.append(json["language"])
        return FakeResponse({"id": "r", "text": "कचरा"})

    monkeypatch.setattr(provider.httpx, "post", fake_post)
    for language in ("hi", "kn", "en", None):
        provider.transcribe_audio(WAV_HEADER, user_id="u", language=language)
    # Hindi and Kannada speakers often mix in English words.
    assert sent == [["hi", "en"], ["kn", "en"], ["en"], ["en"]]

def test_wispr_flow_rejects_audio_that_is_not_wav(monkeypatch):
    import app.wispr_flow_provider as provider

    assert provider.is_wav(WAV_HEADER + b"data")
    assert not provider.is_wav(b"\x1aE\xdf\xa3webm")
    assert not provider.is_wav(b"")

def test_transcribe_passes_language_and_refuses_non_wav_for_wispr(client, monkeypatch):
    from app.wispr_flow_provider import WisprFlowTranscript
    import app.main as main

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.delenv("VOICE_TRANSCRIPTION_PROVIDER", raising=False)
    monkeypatch.setenv("WISPR_FLOW_API_KEY", "test-flow-key")
    languages = []
    def fake_transcribe(audio, *, user_id, conversation_id=None, language=None):
        languages.append(language)
        return WisprFlowTranscript(transcript="गड्ढा", request_id="r", detected_language="hi", total_time_ms=10, model="wispr_flow_client_api")
    monkeypatch.setattr(main, "transcribe_wispr_audio", fake_transcribe)

    owner = auth(client, "wispr-language@example.com")
    for purpose in ("MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"):
        assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": purpose, "granted": True, "policy_version": "v1"}).status_code == 201
    heard = client.post("/api/v1/voice/transcribe", headers=owner, files={"audio": ("dictation.wav", WAV_HEADER + b"pcm", "audio/wav")}, data={"language": "hi"})
    assert heard.status_code == 200 and heard.json()["transcript"] == "गड्ढा"
    assert languages == ["hi"]
    webm = client.post("/api/v1/voice/transcribe", headers=owner, files={"audio": ("dictation.webm", b"\x1aE\xdf\xa3webm", "audio/webm")}, data={"language": "hi"})
    assert webm.status_code == 415
    assert languages == ["hi"]

def test_deepgram_is_told_the_report_language(monkeypatch):
    """Without a language, Deepgram nova-3 returned an empty transcript for Hindi and Kannada speech."""
    import app.deepgram_provider as provider

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test")
    monkeypatch.delenv("DEEPGRAM_LANGUAGE", raising=False)
    sent = []

    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"metadata": {"request_id": "r"}, "results": {"channels": [{"alternatives": [{"transcript": "ठीक", "confidence": 0.9}]}]}}

    def fake_post(url, *, params, content, headers, timeout):
        sent.append(params.get("language"))
        return FakeResponse()

    monkeypatch.setattr(provider.httpx, "post", fake_post)
    for language in ("hi", "kn", "en", None):
        provider.transcribe_audio(WAV_HEADER, "audio/wav", language=language)
    assert sent == ["hi", "kn", "en-IN", None]
    monkeypatch.setenv("DEEPGRAM_LANGUAGE", "multi")
    provider.transcribe_audio(WAV_HEADER, "audio/wav")
    provider.transcribe_audio(WAV_HEADER, "audio/wav", language="kn")
    # The setting applies only when the report's language is unknown.
    assert sent[-2:] == ["multi", "kn"]

def test_transcribe_passes_the_report_language_to_deepgram(client, monkeypatch):
    from app.deepgram_provider import DeepgramTranscript
    import app.main as main

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test")
    monkeypatch.delenv("VOICE_TRANSCRIPTION_PROVIDER", raising=False)
    languages = []
    def fake_transcribe(audio, content_type, language=None):
        languages.append(language)
        return DeepgramTranscript(transcript="ಗುಂಡಿ", confidence=0.9, request_id="r", model="nova-3")
    monkeypatch.setattr(main, "transcribe_audio", fake_transcribe)
    owner = auth(client, "deepgram-language@example.com")
    for purpose in ("MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"):
        assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": purpose, "granted": True, "policy_version": "v1"}).status_code == 201
    heard = client.post("/api/v1/voice/transcribe", headers=owner, files={"audio": ("dictation.wav", WAV_HEADER + b"pcm", "audio/wav")}, data={"language": "kn"})
    assert heard.status_code == 200 and heard.json()["transcript"] == "ಗುಂಡಿ"
    assert languages == ["kn"]
