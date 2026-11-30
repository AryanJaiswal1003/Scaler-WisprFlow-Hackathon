import os
from dataclasses import dataclass

import httpx


class DeepgramUnavailable(Exception):
    pass


@dataclass(frozen=True)
class DeepgramTranscript:
    transcript: str
    confidence: float | None
    request_id: str | None
    model: str


def deepgram_configured() -> bool:
    return bool(os.getenv("DEEPGRAM_API_KEY", "").strip())


def deepgram_model() -> str:
    return os.getenv("DEEPGRAM_MODEL", "nova-3").strip() or "nova-3"


def deepgram_language() -> str | None:
    value = os.getenv("DEEPGRAM_LANGUAGE", "").strip()
    return value or None


# Deepgram language codes for the report languages. nova-3 returned an empty transcript for
# Hindi and Kannada speech when no language was given.
REPORT_LANGUAGES = {"en": "en-IN", "hi": "hi", "kn": "kn"}


def deepgram_bool_option(name: str) -> bool | None:
    value = os.getenv(name)
    if value is None:
        return None
    return value.strip().lower() == "true"


def voice_audio_max_bytes() -> int:
    return int(os.getenv("VOICE_AUDIO_MAX_BYTES", str(10 * 1024 * 1024)))


def transcribe_audio(audio: bytes, content_type: str | None, language: str | None = None) -> DeepgramTranscript:
    api_key = os.getenv("DEEPGRAM_API_KEY", "").strip()
    if not api_key:
        raise DeepgramUnavailable("Deepgram API key is not configured")

    params: dict[str, str | bool] = {"model": deepgram_model()}
    # The report's language first; DEEPGRAM_LANGUAGE only when it is unknown.
    spoken = REPORT_LANGUAGES.get(language or "") or deepgram_language()
    if spoken:
        params["language"] = spoken
    smart_format = deepgram_bool_option("DEEPGRAM_SMART_FORMAT")
    if smart_format is not None:
        params["smart_format"] = smart_format
    punctuate = deepgram_bool_option("DEEPGRAM_PUNCTUATE")
    if punctuate is not None:
        params["punctuate"] = punctuate
    headers = {
        "Authorization": f"Token {api_key}",
        "Content-Type": content_type or "application/octet-stream",
    }
    try:
        response = httpx.post(
            "https://api.deepgram.com/v1/listen",
            params=params,
            content=audio,
            headers=headers,
            timeout=float(os.getenv("DEEPGRAM_TIMEOUT_SECONDS", "30")),
        )
        response.raise_for_status()
        payload = response.json()
        channel = payload["results"]["channels"][0]
        alternative = channel["alternatives"][0]
        transcript = str(alternative.get("transcript") or "").strip()
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise DeepgramUnavailable("Deepgram transcription failed") from exc

    if not transcript:
        raise DeepgramUnavailable("Deepgram returned an empty transcript")

    confidence = alternative.get("confidence")
    if not isinstance(confidence, (int, float)):
        confidence = None
    metadata = payload.get("metadata") if isinstance(payload, dict) else {}
    request_id = metadata.get("request_id") if isinstance(metadata, dict) else None
    return DeepgramTranscript(
        transcript=transcript,
        confidence=float(confidence) if confidence is not None else None,
        request_id=request_id if isinstance(request_id, str) else None,
        model=deepgram_model(),
    )
