"""Transactional in-app notifications, driven by a periodic Celery task."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Case, Notification, OutboxEvent, Task, User

MESSAGES = {
    "case.created": "Your complaint was created in NagarSuno. It has not been sent to an authority.",
    "resolution.verification.requested": "An officer recorded a response. View the latest case status and assessment in NagarSuno.",
    "department.task.assigned": "A department task assignment changed in NagarSuno. It has not been sent to an authority.",
    "department.task.acknowledged": "An assigned officer acknowledged a department task in NagarSuno. It has not been sent to an authority.",
    "department.task.completed": "A department task was recorded complete in NagarSuno. This does not establish that the problem is physically resolved.",
    "department.task.unblocked": "A department task is no longer blocked by its prerequisite in NagarSuno. It has not been sent to an authority.",
    "resolution.disputed": "The citizen disputed the latest response in NagarSuno. Review the current assessment before acting.",
    "resolution.citizen_confirmed": "The citizen confirmed the latest response in NagarSuno. This is the citizen's report, not independent physical verification.",
    "escalation.drafted": "An escalation draft was created in NagarSuno. It has not been sent to an authority.",
    "escalation.approved": "An escalation draft was approved for export in NagarSuno. It has not been sent to an authority.",
    "escalation.exported": "An escalation export was prepared in NagarSuno. It has not been sent to an authority.",
    "escalation.submission_refused": "An escalation send was refused in NagarSuno. No authorised destination is configured and it has not been sent to an authority.",
    "escalation.submitted": "An escalation dossier was submitted through the configured external destination.",
    "case.cancelled": "The citizen cancelled this complaint in NagarSuno. It has not been sent to an authority.",
    "department.task.reopened": "A completed department task was reopened in NagarSuno. This does not establish that the problem is physically resolved.",
    "department.task.agency_corrected": "An officer corrected the suggested department on a task in NagarSuno. Jurisdiction is not verified and it has not been sent to an authority.",
    "resolution.check.reminder": "Reminder: the office says the work on your complaint is done. Please go and look, then tell us if it is fixed.",
    "issue.linked": "A citizen confirmed that their report refers to the same condition as another report in NagarSuno. The reports were not merged and nothing was sent to an authority.",
}

def record_domain_event(db: Session, event_type: str, aggregate_id: str, **fields) -> None:
    if event_type in MESSAGES:
        raise ValueError("notification events use enqueue_notice")
    if not isinstance(aggregate_id, str) or not aggregate_id:
        raise ValueError("aggregate required")
    db.add(OutboxEvent(event_type=event_type, aggregate_id=aggregate_id, payload={"schema_version": 1, **fields}))


def record_analysis_event(db: Session, evidence_id: str, assessment_id: str, result: dict) -> None:
    record_domain_event(db, "evidence.analysis", evidence_id, assessment_id=assessment_id, provider=result.get("provider"), mode=result.get("mode"))
    if result.get("provider_error"):
        record_domain_event(db, "provider.degraded", evidence_id, assessment_id=assessment_id, provider="gemini", code="GEMINI_UNAVAILABLE")
    elif result.get("provider") == "gemini" and db.scalar(select(OutboxEvent.id).where(OutboxEvent.aggregate_id == evidence_id, OutboxEvent.event_type == "provider.degraded").limit(1)):
        record_domain_event(db, "provider.recovered", evidence_id, assessment_id=assessment_id, provider="gemini")


def enqueue_notice(db: Session, event_type: str, case_id: str, recipient_id: str, **fields) -> None:
    if event_type not in MESSAGES:
        raise ValueError("unsupported notification event")
    if not isinstance(recipient_id, str) or not recipient_id:
        raise ValueError("recipient required")
    payload = {"schema_version": 1, "case_id": case_id, "recipient_id": recipient_id, **fields}
    db.add(OutboxEvent(event_type=event_type, aggregate_id=case_id, payload=payload))

def case_assignees(db: Session, case_id: str) -> list[str]:
    rows = db.scalars(select(Task.assigned_to).where(Task.case_id == case_id, Task.assigned_to.is_not(None)).order_by(Task.assigned_to, Task.id)).all()
    return list(dict.fromkeys(rows))

def notify_assignees(db: Session, event_type: str, case_id: str, **fields) -> int:
    recipients = case_assignees(db, case_id)
    for recipient_id in recipients:
        enqueue_notice(db, event_type, case_id, recipient_id, **fields)
    return len(recipients)

def drain_notifications(db: Session, limit: int = 50) -> int:
    if not 1 <= limit <= 100: raise ValueError("limit out of range")
    try:
        rows = db.scalars(select(OutboxEvent).where(OutboxEvent.published_at.is_(None), OutboxEvent.failed_at.is_(None), OutboxEvent.event_type.in_(tuple(MESSAGES))).order_by(OutboxEvent.created_at, OutboxEvent.id).limit(limit).with_for_update(skip_locked=True)).all()
        for event in rows:
            case = db.get(Case, event.aggregate_id)
            if not case:
                event.failed_at = datetime.now(timezone.utc)
                event.failure_code = "CASE_NOT_FOUND"
                continue
            payload = event.payload if isinstance(event.payload, dict) else {}
            recipient_id = payload.get("recipient_id", case.owner_id)
            if not isinstance(recipient_id, str) or not recipient_id or db.get(User, recipient_id) is None:
                event.failed_at = datetime.now(timezone.utc)
                event.failure_code = "RECIPIENT_NOT_FOUND"
                continue
            existing = db.scalar(select(Notification.id).where(Notification.outbox_event_id == event.id))
            if not existing:
                db.add(Notification(user_id=recipient_id, outbox_event_id=event.id, case_id=case.id, message=MESSAGES[event.event_type]))
            event.published_at = datetime.now(timezone.utc)
        db.commit()
        return len(rows)
    except Exception:
        db.rollback()
        raise


# One gentle nudge when "Is it fixed?" has waited this long, once per officer response.
CHECK_REMINDER_AFTER = timedelta(days=3)


def enqueue_check_reminders(db: Session, now: datetime | None = None, limit: int = 100) -> int:
    """Queue a single reminder for each case still waiting on the citizen's check."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - CHECK_REMINDER_AFTER
    waiting = db.scalars(select(Case).where(Case.status == "AWAITING_CITIZEN_VERIFICATION").order_by(Case.id).limit(limit)).all()
    queued = 0
    for case in waiting:
        asked = db.scalar(
            select(OutboxEvent.created_at)
            .where(OutboxEvent.aggregate_id == case.id, OutboxEvent.event_type == "resolution.verification.requested")
            .order_by(OutboxEvent.created_at.desc())
            .limit(1)
        )
        if asked is None or asked > cutoff:
            continue
        already = db.scalar(
            select(OutboxEvent.id)
            .where(OutboxEvent.aggregate_id == case.id, OutboxEvent.event_type == "resolution.check.reminder", OutboxEvent.created_at >= asked)
            .limit(1)
        )
        if already:
            continue
        enqueue_notice(db, "resolution.check.reminder", case.id, case.owner_id)
        queued += 1
    db.commit()
    return queued
