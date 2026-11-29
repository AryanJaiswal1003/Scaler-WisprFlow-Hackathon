"""Allow-listed optional personal memory for intake state.

Only keys stored through the memory API are loaded, and only when
OPTIONAL_PERSONAL_MEMORY consent is currently granted. Values are never
inferred from complaint text.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import ConsentRecord, MemoryRecord

# Keep aligned with MemoryInput.key in main.py; test_contracts/intake assert both.
ALLOWED_MEMORY_KEYS = frozenset({"preferred_locality", "accessibility_note"})


def optional_memory_granted(user_id: str, db: Session) -> bool:
    record = db.scalar(
        select(ConsentRecord)
        .where(ConsentRecord.user_id == user_id, ConsentRecord.purpose == "OPTIONAL_PERSONAL_MEMORY")
        .order_by(ConsentRecord.created_at.desc(), ConsentRecord.id.desc())
        .limit(1)
    )
    return bool(record and record.granted)


def load_personal_memory(user_id: str, db: Session) -> dict[str, str]:
    if not optional_memory_granted(user_id, db):
        return {}
    now = int(time.time())
    rows = db.scalars(
        select(MemoryRecord)
        .where(
            MemoryRecord.user_id == user_id,
            MemoryRecord.key.in_(tuple(ALLOWED_MEMORY_KEYS)),
            or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > now),
        )
        .order_by(MemoryRecord.created_at.desc(), MemoryRecord.id.desc())
    ).all()
    loaded: dict[str, str] = {}
    for row in rows:
        if row.key in ALLOWED_MEMORY_KEYS and row.key not in loaded and isinstance(row.value, str) and row.value.strip():
            loaded[row.key] = row.value.strip()
    return loaded


def attach_intake_context(state: dict[str, Any], user_id: str, db: Session) -> dict[str, Any]:
    memory = load_personal_memory(user_id, db)
    enriched = dict(state)
    if memory:
        enriched["personal_memory"] = memory
        if enriched.get("pending") == "location" and not enriched.get("location") and memory.get("preferred_locality"):
            enriched["suggested_location"] = memory["preferred_locality"]
    else:
        enriched.pop("personal_memory", None)
        enriched.pop("suggested_location", None)
    return enriched


def conversation_state_resource(conversation, *, case_id: str | None, memory: dict[str, str]) -> dict[str, Any]:
    state = conversation.state if isinstance(conversation.state, dict) else {}
    pending = state.get("pending")
    draft_id = conversation.draft_id
    if state.get("status") == "CANCELLED":
        interruption = "cancelled"
        permitted = []
    elif draft_id and case_id:
        interruption = "intake_complete"
        permitted = ["view_case"]
    elif draft_id:
        interruption = "intake_complete"
        permitted = ["edit_draft"]
    elif pending in {"category", "description", "location"}:
        interruption = "awaiting_input"
        permitted = ["answer"]
        if pending == "location" and memory.get("preferred_locality"):
            permitted.append("use_suggested_location")
    elif pending == "review":
        interruption = "awaiting_review"
        permitted = ["confirm_draft", "edit_draft"]
    else:
        interruption = "unknown"
        permitted = []
    payload = {
        "schema_version": 1,
        "conversation_id": conversation.id,
        "revision": state.get("_workflow_revision", 0),
        "pending": pending,
        "question": state.get("question"),
        "interruption": interruption,
        "permitted_actions": permitted,
        "draft_id": draft_id,
        "case_id": case_id,
        "personal_memory": memory,
    }
    if pending == "location" and not state.get("location") and memory.get("preferred_locality"):
        payload["suggested_location"] = memory["preferred_locality"]
    return payload
