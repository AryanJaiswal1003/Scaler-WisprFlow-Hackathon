"""Configured external escalation submission adapter.

No destination is assumed. The adapter is live only when an explicit endpoint is
provided in the runtime environment.
"""
import os
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from .settings import is_development


class ExternalSubmissionUnavailable(Exception):
    pass


@dataclass(frozen=True)
class SubmissionResult:
    provider: str
    reference: str


def external_submission_url() -> str:
    return os.getenv("NAGARSUNO_ESCALATION_SUBMISSION_URL", "").strip()


def external_submission_configured() -> bool:
    url = external_submission_url()
    if not url:
        return False
    parsed = urlparse(url)
    if parsed.scheme == "https":
        return bool(parsed.netloc)
    return is_development() and parsed.scheme == "http" and bool(parsed.netloc)


def external_submission_capabilities() -> dict:
    configured = external_submission_configured()
    return {
        "available": configured,
        "provider": "configured_http_endpoint" if configured else None,
        "requires_consent": ["EXTERNAL_ESCALATION_SUBMISSION"],
        "reason": None if configured else "No authorised external submission destination is configured",
    }


def submit_escalation_payload(payload: dict) -> SubmissionResult:
    if not external_submission_configured():
        raise ExternalSubmissionUnavailable("No authorised external submission destination is configured")
    headers = {"Content-Type": "application/json", "Idempotency-Key": str(payload["content_hash"])}
    token = os.getenv("NAGARSUNO_ESCALATION_SUBMISSION_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=float(os.getenv("NAGARSUNO_ESCALATION_SUBMISSION_TIMEOUT_SECONDS", "30")), follow_redirects=False, trust_env=False) as client:
            response = client.post(external_submission_url(), json=payload, headers=headers)
            response.raise_for_status()
            body = response.json()
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise ExternalSubmissionUnavailable("External submission provider failed") from exc
    reference = body.get("reference") if isinstance(body, dict) else None
    if not isinstance(reference, str) or not reference.strip() or len(reference.strip()) > 128:
        raise ExternalSubmissionUnavailable("External submission provider did not return a valid reference")
    return SubmissionResult(provider="configured_http_endpoint", reference=reference.strip())
