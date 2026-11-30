"""Request-size limits and uniform JSON error bodies.

Every error response has the shape {"detail": <string or list>, "code"?: str}.
Validation errors list the failing location and message but never echo the
submitted input. Unhandled exceptions return a generic JSON 500 without stack
traces; the exception is still re-raised so the server logs it.
"""

from __future__ import annotations

import json
import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("nagarsuno.http")

JSON_BODY_MAX_BYTES = 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 1024 * 1024
INTERNAL_ERROR = {"detail": "Internal server error", "code": "internal_error"}
TOO_LARGE = {"detail": "Request body is too large", "code": "payload_too_large"}


class BodyTooLarge(StarletteHTTPException):
    """Raised from the wrapped ``receive``; an HTTPException so body parsers re-raise it unchanged."""

    def __init__(self):
        super().__init__(413, TOO_LARGE["detail"])


def _json_response(status: int, body: dict) -> tuple[dict, dict]:
    payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
    start = {"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]}
    return start, {"type": "http.response.body", "body": payload}


class RequestGuardMiddleware:
    """Pure ASGI middleware: caps request bodies and turns crashes into JSON 500s.

    Multipart requests (evidence and audio uploads) get ``multipart_max_bytes``;
    every other body gets ``json_max_bytes``. Both the declared Content-Length
    and the bytes actually received are checked, so chunked bodies are capped too.
    """

    def __init__(self, app, *, json_max_bytes: int, multipart_max_bytes: int):
        self.app = app
        self.json_max_bytes = json_max_bytes
        self.multipart_max_bytes = multipart_max_bytes

    def limit_for(self, scope) -> int:
        headers = dict(scope.get("headers") or [])
        content_type = headers.get(b"content-type", b"").decode("latin-1").lower()
        return self.multipart_max_bytes if content_type.startswith("multipart/form-data") else self.json_max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope)
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                too_large = int(declared) > limit
            except ValueError:
                too_large = False
            if too_large:
                await self._send_json(send, 413, TOO_LARGE)
                return

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge()
            return message

        started = False

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                await self._send_json(send, 413, TOO_LARGE)
        except Exception:
            if not started:
                await self._send_json(send, 500, INTERNAL_ERROR)
            raise

    @staticmethod
    async def _send_json(send, status: int, body: dict) -> None:
        start, payload = _json_response(status, body)
        await send(start)
        await send(payload)


def _safe_error(error: dict) -> dict:
    item = {"type": error.get("type"), "loc": list(error.get("loc") or ()), "msg": str(error.get("msg", ""))[:500]}
    return item


async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [_safe_error(error) for error in exc.errors()[:50]]
    return JSONResponse(status_code=422, content={"detail": errors, "code": "validation_error"})


async def body_too_large_handler(_request: Request, _exc: BodyTooLarge) -> JSONResponse:
    return JSONResponse(status_code=413, content=TOO_LARGE)


async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error", exc_info=(type(exc), exc, exc.__traceback__))
    return JSONResponse(status_code=500, content=INTERNAL_ERROR)
