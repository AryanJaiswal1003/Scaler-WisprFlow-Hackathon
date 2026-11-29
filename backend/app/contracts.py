"""Generate handover contract artifacts from the running application schema."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import error_code_contract
from .outbox import MESSAGES

DOMAIN_EVENTS = {
    "conversation.cancelled": {"aggregate": "conversation", "schema_version": 1},
    "conversation.turn": {"aggregate": "conversation", "schema_version": 1},
    "draft.updated": {"aggregate": "draft", "schema_version": 1},
    "draft.confirmed": {"aggregate": "draft", "schema_version": 1},
    "evidence.analysis": {"aggregate": "evidence", "schema_version": 1},
    "provider.degraded": {"aggregate": "evidence", "schema_version": 1},
    "provider.recovered": {"aggregate": "evidence", "schema_version": 1},
}


def repo_contracts_dir(start: Path | None = None) -> Path:
    here = start or Path(__file__).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "BACKEND_SPEC.md").exists() or (candidate / "PROGRESS.md").exists():
            return candidate / "contracts"
    raise RuntimeError("repository root not found")


def events_contract() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "notification_events": {
            event_type: {"message": message, "payload": {"schema_version": 1, "case_id": "string", "recipient_id": "string"}}
            for event_type, message in sorted(MESSAGES.items())
        },
        "domain_events": {
            event_type: meta for event_type, meta in sorted(DOMAIN_EVENTS.items())
        },
        "transport": {
            "outbox": True,
            "notifications": "poll_and_sse",
            "sse_scope": "notifications_and_case_activity",
            "ordered_log": False,
        },
    }


def capability_schema(capabilities: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "description": "Live shape of GET /api/v1/system/capabilities. Clients should prefer the live endpoint over a static copy.",
        "endpoint": "/api/v1/system/capabilities",
        "example": capabilities,
    }


def dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_contracts(*, openapi: dict[str, Any], capabilities: dict[str, Any]) -> dict[str, Any]:
    return {
        "openapi.json": openapi,
        "events.json": events_contract(),
        "error_codes.json": error_code_contract(),
        "capability_schema.json": capability_schema(capabilities),
    }


def write_contracts(target: Path, artifacts: dict[str, Any]) -> list[Path]:
    written: list[Path] = []
    for name, payload in artifacts.items():
        path = target / name
        dump_json(path, payload)
        written.append(path)
    return written


def assert_contracts_match(target: Path, artifacts: dict[str, Any]) -> None:
    missing = [name for name in artifacts if not (target / name).exists()]
    if missing:
        raise AssertionError(f"missing contract files: {missing}")
    for name, payload in artifacts.items():
        on_disk = load_json(target / name)
        if on_disk != payload:
            raise AssertionError(f"contract drift in {name}")
