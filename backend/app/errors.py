"""Stable machine-readable error codes.

HTTP responses keep `detail` as a human sentence. When a coded failure is
raised, the body also includes `code` so clients can branch without parsing
sentences. Resource fields such as job `error_code` use the same registry.
"""

from fastapi import Request
from fastapi.responses import JSONResponse

HTTP_ERROR_CODES = {
    "SUBMISSION_REFUSED": {
        "http_status": 409,
        "detail": "Escalation cannot be sent. No authorised destination is configured.",
    },
    # Raised by app.http_guards for every route.
    "validation_error": {"http_status": 422, "detail": "List of {type, loc, msg}; submitted input is never echoed."},
    "payload_too_large": {"http_status": 413, "detail": "Request body is too large"},
    "internal_error": {"http_status": 500, "detail": "Internal server error"},
}

RESOURCE_ERROR_CODES = {
    "USER_CANCELLED": {"surface": "processing_job.error_code"},
    "WORKER_INTERRUPTED": {"surface": "processing_job.error_code"},
    "EVIDENCE_OR_CONSENT_UNAVAILABLE": {"surface": "processing_job.error_code"},
    "EVIDENCE_STORAGE_UNAVAILABLE": {"surface": "processing_job.error_code"},
    "EVIDENCE_OR_CONSENT_CHANGED": {"surface": "processing_job.error_code"},
    "CHECKPOINT_CLEANUP_FAILED": {"surface": "conversation_deletion.last_error_code"},
    "CASE_NOT_FOUND": {"surface": "outbox_event.failure_code"},
    "RECIPIENT_NOT_FOUND": {"surface": "outbox_event.failure_code"},
    "GEMINI_UNAVAILABLE": {"surface": "outbox_event.payload.code"},
}


class CodedHTTPError(Exception):
    def __init__(self, code: str, detail: str | None = None, status_code: int | None = None):
        if code not in HTTP_ERROR_CODES:
            raise ValueError(f"unknown http error code: {code}")
        meta = HTTP_ERROR_CODES[code]
        self.code = code
        self.detail = detail if detail is not None else meta["detail"]
        self.status_code = status_code if status_code is not None else meta["http_status"]


async def coded_http_error_handler(_request: Request, exc: CodedHTTPError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "code": exc.code})


def error_code_contract() -> dict:
    return {
        "schema_version": 1,
        "http_error_body": {
            "detail": "string, or a list of {type, loc, msg} objects for validation_error",
            "code": "optional string present on coded failures",
        },
        "http_codes": {
            code: {"http_status": meta["http_status"], "detail": meta["detail"]}
            for code, meta in sorted(HTTP_ERROR_CODES.items())
        },
        "resource_codes": {
            code: {"surface": meta["surface"]}
            for code, meta in sorted(RESOURCE_ERROR_CODES.items())
        },
    }
