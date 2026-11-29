"""Close an account while retaining submitted complaints.

Conversation message bodies are removed. Checkpoint cleanup reuses the
existing conversation-deletion jobs. Cases, issues, officer work, consent
history, and backups are not erased.
"""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .models import (
    AccountDeletion,
    ApprovalWorkflow,
    AuthSession,
    Case,
    Conversation,
    ConversationDeletion,
    ConversationMessage,
    ConversationTurn,
    MemoryRecord,
    Notification,
    User,
    UserPreferences,
    VoiceSession,
    VoiceTurn,
    uid,
)


RETAINED = {
    "submitted_complaints": True,
    "case_timeline_and_tasks": True,
    "consent_history": True,
    "backups_and_replicas": True,
}

REMOVED = {
    "login_sessions": True,
    "preferences": True,
    "optional_personal_memory": True,
    "conversation_messages": True,
    "in_app_notifications": True,
    "sign_in_email": True,
}


def account_status(job: AccountDeletion) -> dict:
    return {
        "job_id": job.id,
        "status": job.status,
        "account_closed": True,
        "retained": job.retained,
        "removed_from_active_database": job.removed,
        "backups_erased": job.backups_erased,
        "completed_at": job.completed_at,
        "limitations": [
            "Submitted complaints, department tasks, resolution checks, and consent history remain in the application database.",
            "Backups, replicas, object-store versions, and previously shared copies are not erased.",
            "Checkpoint cleanup for removed conversations may still be pending.",
        ],
    }


def close_account(db: Session, user: User) -> AccountDeletion:
    existing = db.scalar(select(AccountDeletion).where(AccountDeletion.user_id == user.id))
    if existing:
        return existing
    if user.closed_at is not None:
        raise HTTPException(409, "Account is already closed")
    case_draft_ids = set(db.scalars(select(Case.draft_id).where(Case.owner_id == user.id)).all())
    conversations = list(db.scalars(select(Conversation).where(Conversation.owner_id == user.id)).all())
    for conversation in conversations:
        voice_ids = select(VoiceSession.id).where(VoiceSession.conversation_id == conversation.id)
        db.execute(delete(VoiceTurn).where(VoiceTurn.session_id.in_(voice_ids)))
        db.execute(delete(VoiceSession).where(VoiceSession.conversation_id == conversation.id))
        db.execute(delete(ConversationTurn).where(ConversationTurn.conversation_id == conversation.id))
        db.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id == conversation.id))
        previous = db.scalar(select(ConversationDeletion).where(ConversationDeletion.conversation_id == conversation.id, ConversationDeletion.owner_id == user.id))
        if previous is None:
            db.add(ConversationDeletion(owner_id=user.id, conversation_id=conversation.id, status="PENDING"))
        db.delete(conversation)
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.execute(delete(MemoryRecord).where(MemoryRecord.user_id == user.id))
    db.execute(delete(UserPreferences).where(UserPreferences.user_id == user.id))
    approval_query = select(ApprovalWorkflow).where(ApprovalWorkflow.owner_id == user.id)
    for workflow in db.scalars(approval_query).all():
        if workflow.draft_id in case_draft_ids:
            continue
        db.delete(workflow)
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(revoked=True))
    closed_at = datetime.now(timezone.utc)
    user.closed_at = closed_at
    user.email = f"deleted-{user.id}@nagarsuno.invalid"
    user.password_hash = f"closed:{uid()}"
    user.token_version = (user.token_version or 0) + 1
    job = AccountDeletion(
        user_id=user.id,
        status="COMPLETED",
        retained=dict(RETAINED),
        removed=dict(REMOVED),
        backups_erased=False,
        completed_at=closed_at,
    )
    db.add(job)
    db.flush()
    return job
