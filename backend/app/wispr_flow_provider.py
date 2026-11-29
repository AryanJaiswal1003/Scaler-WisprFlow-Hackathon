import base64
import os
from dataclasses import dataclass

import httpx


class WisprFlowUnavailable(Exception):
    pass


@dataclass(frozen=True)
class WisprFlowTranscript:
    transcript: str
    request_id: str | None
    detected_language: str | None
    total_time_ms: int | None
    model: str


def wispr_flow_configured() -> bool:
    return bool(os.getenv("WISPR_FLOW_API_KEY", "").strip())


def wispr_flow_base_url() -> str:
    return os.getenv("WISPR_FLOW_BASE_URL", "https://platform-api.wisprflow.ai/api/v1/dash").rstrip("/")


def wispr_flow_timeout_seconds() -> float:
    return float(os.getenv("WISPR_FLOW_TIMEOUT_SECONDS", "30"))


def wispr_flow_token_duration_seconds() -> int:
    return int(os.getenv("WISPR_FLOW_TOKEN_DURATION_SECONDS", "600"))


def wispr_flow_languages() -> list[str] | None:
    value = os.getenv("WISPR_FLOW_LANGUAGES", "en").strip()
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


SPEAKER_LANGUAGES = {"en", "hi", "kn"}


def expected_languages(language: str | None) -> list[str] | None:
    """The languages to tell Wispr Flow to expect for one recording.

    The report's own language comes first; Hindi and Kannada speakers often mix
    in English words, so English is allowed too. Without a known language the
    WISPR_FLOW_LANGUAGES setting applies.
    """
    if language in SPEAKER_LANGUAGES:
        return ["en"] if language == "en" else [language, "en"]
    return wispr_flow_languages()


def is_wav(audio: bytes) -> bool:
    """Wispr Flow accepts only WAV audio (16 kHz, base64 encoded)."""
    return len(audio) >= 12 and audio[:4] == b"RIFF" and audio[8:12] == b"WAVE"


def bearer(value: str) -> str:
    value = value.strip()
    return value if value.lower().startswith("bearer ") else f"Bearer {value}"


def generate_client_token(client_id: str) -> str:
    api_key = os.getenv("WISPR_FLOW_API_KEY", "").strip()
    if not api_key:
        raise WisprFlowUnavailable("Wispr Flow API key is not configured")
    try:
        response = httpx.post(
            f"{wispr_flow_base_url()}/generate_access_token",
            headers={"Authorization": bearer(api_key)},
            json={
                "client_id": client_id,
                "duration_secs": wispr_flow_token_duration_seconds(),
                "metadata": {"app": "NagarSuno"},
            },
            timeout=wispr_flow_timeout_seconds(),
        )
        response.raise_for_status()
        token = response.json().get("access_token")
    except (httpx.HTTPError, TypeError, ValueError) as exc:
        raise WisprFlowUnavailable("Wispr Flow token generation failed") from exc
    if not isinstance(token, str) or not token.strip():
        raise WisprFlowUnavailable("Wispr Flow token response did not include an access token")
    return token.strip()


def transcribe_audio(audio: bytes, *, user_id: str, conversation_id: str | None = None, language: str | None = None) -> WisprFlowTranscript:
    client_id = f"nagarsuno:{user_id}"
    token = generate_client_token(client_id)
    context: dict[str, object] = {
        "app": {"name": "NagarSuno", "type": "ai"},
        "dictionary_context": ["NagarSuno"],
        "user_identifier": user_id,
    }
    if conversation_id:
        context["conversation"] = {"id": conversation_id, "participants": ["citizen", "NagarSuno"], "messages": []}
    payload: dict[str, object] = {
        "audio": base64.b64encode(audio).decode("ascii"),
        "context": context,
    }
    languages = expected_languages(language)
    if languages:
        payload["language"] = languages
    try:
        response = httpx.post(
            f"{wispr_flow_base_url()}/client_api",
            headers={"Authorization": bearer(token)},
            json=payload,
            timeout=wispr_flow_timeout_seconds(),
        )
        response.raise_for_status()
        data = response.json()
        transcript = str(data.get("text") or "").strip()
    except (httpx.HTTPError, TypeError, ValueError) as exc:
        raise WisprFlowUnavailable("Wispr Flow transcription failed") from exc
    if not transcript:
        raise WisprFlowUnavailable("Wispr Flow returned an empty transcript")
    request_id = data.get("id")
    detected_language = data.get("detected_language")
    total_time = data.get("total_time")
    return WisprFlowTranscript(
        transcript=transcript,
        request_id=request_id if isinstance(request_id, str) else None,
        detected_language=detected_language if isinstance(detected_language, str) else None,
        total_time_ms=total_time if isinstance(total_time, int) else None,
        model="wispr_flow_client_api",
    )
