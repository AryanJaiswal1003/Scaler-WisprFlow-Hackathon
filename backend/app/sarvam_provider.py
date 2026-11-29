"""Optional Sarvam text-to-speech, for phones that have no voice for Hindi or Kannada.

Enabled only when SARVAM_API_KEY is set. Contract: POST /text-to-speech with
`api-subscription-key`, JSON `text` + `language_code`; the response holds
base64 WAV clips in `audios` (docs.sarvam.ai, text-to-speech/convert).
"""
import base64
import binascii
import os

import httpx

SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
SPEECH_OUTPUT_LANGUAGES = {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}
MAX_TTS_CHARACTERS = 2500


class SarvamUnavailable(Exception):
    pass


def sarvam_tts_configured() -> bool:
    return bool(os.getenv("SARVAM_API_KEY", "").strip())


def synthesize_speech(text: str, language: str) -> bytes:
    """Return WAV bytes for `text` read in `language` ("en", "hi" or "kn")."""
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise SarvamUnavailable("Sarvam API key is not configured")
    body: dict[str, str | float] = {
        "text": text[:MAX_TTS_CHARACTERS],
        "language_code": SPEECH_OUTPUT_LANGUAGES[language],
        "model": os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip() or "bulbul:v3",
        # A little slower than normal speech is easier to follow.
        "pace": 0.9,
    }
    speaker = os.getenv("SARVAM_TTS_SPEAKER", "").strip()
    if speaker:
        body["speaker"] = speaker
    try:
        response = httpx.post(SARVAM_TTS_URL, headers={"api-subscription-key": api_key, "Content-Type": "application/json"}, json=body, timeout=30)
    except httpx.HTTPError as exc:
        raise SarvamUnavailable("Sarvam text-to-speech could not be reached") from exc
    if response.status_code != 200:
        raise SarvamUnavailable(f"Sarvam text-to-speech returned {response.status_code}")
    try:
        clips = response.json()["audios"]
        return b"".join(base64.b64decode(clip) for clip in clips)
    except (KeyError, TypeError, ValueError, binascii.Error) as exc:
        raise SarvamUnavailable("Sarvam text-to-speech returned an unexpected body") from exc
