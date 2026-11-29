import hashlib
import os
from dataclasses import dataclass
from typing import Sequence

import httpx


class EmbeddingUnavailable(Exception):
    pass


@dataclass(frozen=True)
class EmbeddingResult:
    vector: list[float]
    provider: str
    model: str


def content_hash(value: bytes | str) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def azure_openai_configured() -> bool:
    return all(os.getenv(name, "").strip() for name in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_EMBEDDING_DEPLOYMENT"))


def azure_vision_configured() -> bool:
    return all(os.getenv(name, "").strip() for name in ("AZURE_AI_VISION_ENDPOINT", "AZURE_AI_VISION_API_KEY"))


def azure_openai_deployment() -> str | None:
    value = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "").strip()
    return value or None


def azure_vision_model() -> str:
    return os.getenv("AZURE_AI_VISION_MODEL_VERSION", "latest").strip() or "latest"


def _endpoint(base: str, path: str) -> str:
    return f"{base.rstrip('/')}/{path.lstrip('/')}"


def _float_vector(value: object) -> list[float]:
    if not isinstance(value, list) or not value:
        raise EmbeddingUnavailable("Embedding response did not include a vector")
    vector: list[float] = []
    for item in value:
        if not isinstance(item, (int, float)):
            raise EmbeddingUnavailable("Embedding response included a non-numeric vector value")
        vector.append(float(item))
    return vector


def embed_text(text: str) -> EmbeddingResult:
    if not azure_openai_configured():
        raise EmbeddingUnavailable("Azure OpenAI embeddings are not configured")
    cleaned = text.strip()
    if not cleaned:
        raise EmbeddingUnavailable("Text embedding input is empty")
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
    deployment = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "").strip()
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01").strip() or "2024-02-01"
    try:
        response = httpx.post(
            _endpoint(endpoint, f"/openai/deployments/{deployment}/embeddings"),
            params={"api-version": api_version},
            headers={"api-key": os.getenv("AZURE_OPENAI_API_KEY", "").strip()},
            json={"input": cleaned},
            timeout=float(os.getenv("AZURE_OPENAI_TIMEOUT_SECONDS", "30")),
        )
        response.raise_for_status()
        payload = response.json()
        vector = _float_vector(payload["data"][0]["embedding"])
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise EmbeddingUnavailable("Azure OpenAI embedding request failed") from exc
    model = str(payload.get("model") or deployment)
    return EmbeddingResult(vector=vector, provider="azure_openai", model=model)


def embed_image(image: bytes, content_type: str | None) -> EmbeddingResult:
    if not azure_vision_configured():
        raise EmbeddingUnavailable("Azure AI Vision image embeddings are not configured")
    if not image:
        raise EmbeddingUnavailable("Image embedding input is empty")
    endpoint = os.getenv("AZURE_AI_VISION_ENDPOINT", "").strip()
    model = azure_vision_model()
    try:
        response = httpx.post(
            _endpoint(endpoint, "/computervision/retrieval:vectorizeImage"),
            params={"api-version": os.getenv("AZURE_AI_VISION_API_VERSION", "2023-02-01-preview").strip() or "2023-02-01-preview", "modelVersion": model},
            headers={"Ocp-Apim-Subscription-Key": os.getenv("AZURE_AI_VISION_API_KEY", "").strip(), "Content-Type": content_type or "application/octet-stream"},
            content=image,
            timeout=float(os.getenv("AZURE_AI_VISION_TIMEOUT_SECONDS", "30")),
        )
        response.raise_for_status()
        vector = _float_vector(response.json()["vector"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise EmbeddingUnavailable("Azure AI Vision embedding request failed") from exc
    return EmbeddingResult(vector=vector, provider="azure_ai_vision", model=model)


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("Vectors must have the same non-zero length")
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        raise ValueError("Vectors must not be zero vectors")
    return dot / (left_norm * right_norm)
