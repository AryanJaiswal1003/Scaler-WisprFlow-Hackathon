"""Retryable cleanup of intake checkpoints after domain deletion."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .checkpoints import checkpoint_store
from .db import DATABASE_URL
from .models import ConversationDeletion


def cleanup_job(db: Session, job_id: str, owner_id: str | None = None) -> ConversationDeletion | None:
    statement = select(ConversationDeletion).where(ConversationDeletion.id == job_id)
    if owner_id is not None: statement = statement.where(ConversationDeletion.owner_id == owner_id)
    job = db.scalar(statement.with_for_update())
    if not job or job.status == "COMPLETED": return job
    # UUID validation prevents LIKE wildcard injection into the per-conversation prefix.
    prefix = f"intake:{UUID(job.conversation_id)}:%"
    with checkpoint_store() as saver:
        if not DATABASE_URL.startswith("postgresql"):
            saver.setup()
            rows = saver.conn.execute("SELECT thread_id FROM checkpoints WHERE thread_id LIKE ? UNION SELECT thread_id FROM writes WHERE thread_id LIKE ?", (prefix, prefix)).fetchall()
        else:
            rows = saver.conn.execute("SELECT thread_id FROM checkpoints WHERE thread_id LIKE %s UNION SELECT thread_id FROM checkpoint_writes WHERE thread_id LIKE %s UNION SELECT thread_id FROM checkpoint_blobs WHERE thread_id LIKE %s", (prefix, prefix, prefix)).fetchall()
        for row in rows:
            saver.delete_thread(row["thread_id"] if isinstance(row, dict) else row[0])
    job.status = "COMPLETED"
    job.attempt_count += 1
    job.completed_at = job.last_attempt_at = datetime.now(timezone.utc)
    job.last_error_code = None
    db.commit()
    return job


def record_failure(db: Session, job_id: str, owner_id: str | None = None):
    statement = select(ConversationDeletion).where(ConversationDeletion.id == job_id, ConversationDeletion.status == "PENDING")
    if owner_id is not None: statement = statement.where(ConversationDeletion.owner_id == owner_id)
    job = db.scalar(statement.with_for_update())
    if job:
        job.attempt_count += 1
        job.last_attempt_at = datetime.now(timezone.utc)
        job.last_error_code = "CHECKPOINT_CLEANUP_FAILED"
        db.commit()


def cleanup_pending(db: Session, limit: int = 20) -> dict:
    ids = list(db.scalars(select(ConversationDeletion.id).where(ConversationDeletion.status == "PENDING").order_by(ConversationDeletion.last_attempt_at.asc().nulls_first(), ConversationDeletion.created_at, ConversationDeletion.id).limit(limit)))
    completed = failed = 0
    for job_id in ids:
        try:
            cleanup_job(db, job_id)
            completed += 1
        except Exception:
            db.rollback()
            record_failure(db, job_id)
            failed += 1
    return {"completed": completed, "failed": failed}
