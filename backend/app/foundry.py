"""Azure AI Foundry models, through the OpenAI-compatible chat-completions API.

Two deployments on one Foundry resource:
- FOUNDRY_VISION_MODEL (e.g. gpt-4.1-mini) reads a photo and writes a short description.
- FOUNDRY_CHAT_MODEL (e.g. DeepSeek-V4-Pro, text only) decides whether a new report
  describes the same physical problem as one of a few earlier reports nearby.

Enabled only when FOUNDRY_CHAT_ENDPOINT and FOUNDRY_CHAT_API_KEY are set.
"""
import base64
import json
import os

import httpx

DESCRIBE_INSTRUCTIONS = (
    "You describe photos of civic problems (potholes, garbage, broken streetlights, leaks) so that "
    "two photos of the same spot, taken from different angles, can be matched later. In two or three "
    "short sentences describe the problem itself (size, shape, material, water, debris) and fixed things "
    "around it that would be visible from another angle: walls, shops, signboards, poles, trees, kerbs, "
    "colours. Do not describe people, faces or number plates, and do not copy names or phone numbers "
    "from signs. Plain English, no lists."
)
JUDGE_INSTRUCTIONS = (
    "You decide whether a new civic complaint is about the same physical problem at the same spot as one "
    "of several earlier reports made close by. Each report has a kind and either photo descriptions or the "
    "words people wrote. Different potholes on one road are different problems: answer with a number only "
    "when the fixed surroundings (walls, signs, shelters, doors, poles, colours) and the problem itself "
    "agree; if the surroundings differ, it is not the same. Reply with JSON only: "
    '{"same_as": <the n of the matching earlier report, or null>, "confidence": <number from 0 to 1>}.'
)


class FoundryUnavailable(Exception):
    pass


def _setting(name: str) -> str:
    return os.getenv(name, "").strip()


def foundry_configured() -> bool:
    return bool(_setting("FOUNDRY_CHAT_ENDPOINT") and _setting("FOUNDRY_CHAT_API_KEY"))


def vision_model() -> str | None:
    return _setting("FOUNDRY_VISION_MODEL") or None


def judge_model() -> str | None:
    return _setting("FOUNDRY_CHAT_MODEL") or None


def same_report_ready() -> bool:
    """Both models are configured, so photos can be described and reports compared."""
    return foundry_configured() and bool(vision_model()) and bool(judge_model())


def _chat(model: str, messages: list[dict], *, max_tokens: int, json_reply: bool = False) -> str:
    if not foundry_configured():
        raise FoundryUnavailable("Azure AI Foundry is not configured")
    body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": 0}
    if json_reply:
        body["response_format"] = {"type": "json_object"}
    try:
        response = httpx.post(
            f"{_setting('FOUNDRY_CHAT_ENDPOINT').rstrip('/')}/chat/completions",
            headers={"api-key": _setting("FOUNDRY_CHAT_API_KEY"), "Content-Type": "application/json"},
            json=body,
            timeout=float(os.getenv("FOUNDRY_TIMEOUT_SECONDS", "30")),
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise FoundryUnavailable("Azure AI Foundry request failed") from exc
    if not isinstance(content, str) or not content.strip():
        raise FoundryUnavailable("Azure AI Foundry returned an empty reply")
    return content.strip()


def describe_photo(image: bytes, media_type: str | None) -> str:
    """A short, people-free description of the problem and its fixed surroundings."""
    model = vision_model()
    if not model:
        raise FoundryUnavailable("No Azure AI Foundry vision model is configured")
    data_url = f"data:{media_type or 'image/jpeg'};base64,{base64.b64encode(image).decode('ascii')}"
    return _chat(model, [
        {"role": "system", "content": DESCRIBE_INSTRUCTIONS},
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this photo."},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]},
    ], max_tokens=180)


def pick_same(new: dict, earlier: list[dict]) -> tuple[int | None, float]:
    """Which earlier report (by its `n`) is the same problem as `new`, and how sure the model is."""
    model = judge_model()
    if not model:
        raise FoundryUnavailable("No Azure AI Foundry text model is configured")
    reply = _chat(model, [
        {"role": "system", "content": JUDGE_INSTRUCTIONS},
        {"role": "user", "content": json.dumps({"new": new, "earlier": earlier}, ensure_ascii=False)},
    ], max_tokens=200, json_reply=True)
    try:
        verdict = json.loads(reply)
        same_as = verdict.get("same_as")
        confidence = float(verdict.get("confidence") or 0)
    except (ValueError, TypeError, AttributeError) as exc:
        raise FoundryUnavailable("Azure AI Foundry returned an unreadable verdict") from exc
    offered = {item["n"] for item in earlier}
    if not isinstance(same_as, int) or isinstance(same_as, bool) or same_as not in offered:
        return None, max(0.0, min(confidence, 1.0)) if same_as is None else 0.0
    return same_as, max(0.0, min(confidence, 1.0))
