"""Remove expired optional memories from the active application database."""
import time

from sqlalchemy import delete
from sqlalchemy.orm import Session

from .models import MemoryRecord


def purge_expired_memories(db: Session, *, now: int | None = None) -> int:
    cutoff = int(time.time()) if now is None else now
    result = db.execute(delete(MemoryRecord).where(
        MemoryRecord.expires_at.is_not(None), MemoryRecord.expires_at <= cutoff
    ))
    db.commit()
    return result.rowcount
