"""Bounded, owner-scoped views of citizen data; not a complete account archive."""
import time
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, load_only

from .models import AccountDeletion, AuthSession, Case, CaseOperation, CitizenFeedback, ConsentRecord, Conversation, ConversationDeletion, ConversationMessage, ConversationTurn, Draft, EmbeddingRecord, Escalation, EscalationExport, Evidence, EvidenceAssessment, Event, Issue, IssueLink, MemoryRecord, Notification, OfficialResponse, PhotoDescription, ProcessingJob, ResolutionAssessment, StoredObject, Task, TaskEvidence, User, UserPreferences, VoiceSession, VoiceTurn

SECTIONS = ("auth_sessions", "consents", "memories", "drafts", "conversations", "messages", "conversation_turns", "conversation_deletions", "voice_sessions", "voice_turns", "cases", "case_operations", "tasks", "case_events", "official_responses", "resolution_assessments", "feedback", "escalations", "escalation_exports", "evidence", "task_evidence", "stored_objects", "evidence_assessments", "embedding_records", "jobs", "notifications", "issue_links", "account_deletions")


def account(user: User, db: Session) -> dict:
    prefs = db.get(UserPreferences, user.id)
    return {"id": user.id, "email": user.email, "role": user.role, "preferences": None if not prefs else {"language": prefs.language, "communication": prefs.communication, "accessibility": prefs.accessibility}}


def page(section: str, user_id: str, db: Session, limit: int, cursor: str | None) -> dict:
    own_cases = select(Case.id).where(Case.owner_id == user_id)
    own_issues = select(Case.issue_id).where(Case.owner_id == user_id)
    own_conversations = select(Conversation.id).where(Conversation.owner_id == user_id)
    own_evidence = select(Evidence.id).where(Evidence.owner_id == user_id)
    own_tasks = select(Task.id).where(Task.case_id.in_(own_cases))
    own_voice_sessions = select(VoiceSession.id).where(VoiceSession.owner_id == user_id)
    own_escalations = select(Escalation.id).where(Escalation.owner_id == user_id)
    specs = {
        "auth_sessions": (AuthSession, AuthSession.user_id == user_id, ("id", "expires_at", "revoked")),
        "consents": (ConsentRecord, ConsentRecord.user_id == user_id, ("id", "purpose", "granted", "policy_version", "created_at")),
        "memories": (MemoryRecord, (MemoryRecord.user_id == user_id) & or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > int(time.time())), ("id", "key", "value", "expires_at", "created_at")),
        "drafts": (Draft, Draft.owner_id == user_id, ("id", "category", "description", "location", "version", "confirmed_version", "latitude", "longitude", "location_source", "location_uncertainty_m", "public_issue", "routing_preview")),
        "conversations": (Conversation, Conversation.owner_id == user_id, ("id", "language", "state", "draft_id", "created_at")),
        "messages": (ConversationMessage, ConversationMessage.conversation_id.in_(own_conversations), ("id", "conversation_id", "role", "content", "created_at")),
        "conversation_turns": (ConversationTurn, ConversationTurn.conversation_id.in_(own_conversations), ("id", "conversation_id", "result", "created_at")),
        "conversation_deletions": (ConversationDeletion, ConversationDeletion.owner_id == user_id, ("id", "conversation_id", "status", "attempt_count", "last_attempt_at", "last_error_code", "created_at", "completed_at")),
        "voice_sessions": (VoiceSession, VoiceSession.owner_id == user_id, ("id", "conversation_id", "mode", "status", "expires_at", "created_at")),
        "voice_turns": (VoiceTurn, VoiceTurn.session_id.in_(own_voice_sessions), ("id", "session_id", "turn_id", "expected_revision", "result", "created_at")),
        "cases": (Case, Case.owner_id == user_id, ("id", "draft_id", "issue_id", "description", "status", "lifecycle_status", "administrative_outcome", "citizen_verification", "routing_snapshot", "created_at")),
        "case_operations": (CaseOperation, or_(CaseOperation.actor_id == user_id, CaseOperation.case_id.in_(own_cases)), ("id", "case_id", "actor_id", "operation", "result", "created_at")),
        "tasks": (Task, Task.case_id.in_(own_cases), ("id", "case_id", "key", "agency", "action", "depends_on", "status")),
        "case_events": (Event, Event.case_id.in_(own_cases), ("id", "case_id", "kind", "detail", "subject_id", "created_at")),
        "official_responses": (OfficialResponse, OfficialResponse.case_id.in_(own_cases), ("id", "case_id", "text", "has_evidence", "created_at")),
        "resolution_assessments": (ResolutionAssessment, ResolutionAssessment.case_id.in_(own_cases), ("id", "case_id", "response_id", "version", "outcome", "explanation", "checks", "source_hash", "rules_version", "created_at")),
        "feedback": (CitizenFeedback, (CitizenFeedback.case_id.in_(own_cases)) & (CitizenFeedback.citizen_id == user_id), ("id", "case_id", "assessment_id", "decision", "comment", "created_at")),
        "escalations": (Escalation, (Escalation.case_id.in_(own_cases)) & (Escalation.owner_id == user_id), ("id", "case_id", "content", "source_manifest", "version", "approved", "approved_version", "approved_hash", "created_at")),
        "escalation_exports": (EscalationExport, EscalationExport.escalation_id.in_(own_escalations), ("id", "escalation_id", "actor_id", "version", "content_hash", "format", "created_at")),
        "evidence": (Evidence, Evidence.owner_id == user_id, ("id", "draft_id", "media_type", "sha256", "width", "height", "capture", "created_at")),
        "task_evidence": (TaskEvidence, TaskEvidence.task_id.in_(own_tasks), ("id", "task_id", "media_type", "sha256", "width", "height", "description", "resolution_assessment_id", "created_at")),
        "stored_objects": (StoredObject, StoredObject.owner_id == user_id, ("id", "namespace", "sha256", "state", "created_at", "last_attempt_at", "deleted_at")),
        "evidence_assessments": (EvidenceAssessment, EvidenceAssessment.evidence_id.in_(own_evidence), ("id", "evidence_id", "result", "created_at")),
        "embedding_records": (EmbeddingRecord, EmbeddingRecord.owner_id == user_id, ("id", "source_type", "source_id", "modality", "provider", "model", "content_hash", "vector", "created_at")),
        "photo_descriptions": (PhotoDescription, PhotoDescription.owner_id == user_id, ("id", "evidence_id", "provider", "model", "content_hash", "description", "created_at")),
        "jobs": (ProcessingJob, ProcessingJob.owner_id == user_id, ("id", "target_id", "job_type", "provider", "status", "attempt_count", "started_at", "completed_at", "result_reference", "error_code", "created_at")),
        "notifications": (Notification, Notification.user_id == user_id, ("id", "case_id", "message", "created_at", "read_at")),
        "issue_links": (IssueLink, or_(IssueLink.left_issue_id.in_(own_issues), IssueLink.right_issue_id.in_(own_issues)), ("id", "left_issue_id", "right_issue_id", "confirmed_from_issue_id", "statement", "created_at")),
        "account_deletions": (AccountDeletion, AccountDeletion.user_id == user_id, ("id", "status", "retained", "removed", "backups_erased", "created_at", "completed_at")),
    }
    model, restriction, fields = specs[section]
    statement = select(model).options(load_only(*(getattr(model, field) for field in fields))).where(restriction)
    if cursor: statement = statement.where(model.id > cursor)
    rows = list(db.scalars(statement.order_by(model.id).limit(limit + 1)))
    has_more = len(rows) > limit
    items = []
    for row in rows[:limit]:
        item = {field: getattr(row, field) for field in fields}
        if section == "conversations": item["state"] = {k: v for k, v in row.state.items() if not k.startswith("_workflow_")}
        if section == "evidence": item["content_url"] = f"/api/v1/evidence/{row.id}/content"
        if section == "task_evidence": item["content_url"] = f"/api/v1/task-evidence/{row.id}/content"
        if section == "cases":
            issue = db.get(Issue, row.issue_id)
            item["issue"] = None if not issue else {field: getattr(issue, field) for field in ("id", "category", "location", "latitude", "longitude", "location_source", "location_uncertainty_m", "public_issue")}
        if section == "issue_links":
            item["statement"] = row.statement if row.confirmed_by == user_id else None
            item["merged"] = False
            for field in ("left_issue_id", "right_issue_id", "confirmed_from_issue_id"):
                linked = db.get(Issue, getattr(row, field))
                owner = db.scalar(select(Case.owner_id).where(Case.issue_id == getattr(row, field)))
                if not linked or (not linked.public_issue and owner != user_id): item[field] = None
        if section == "embedding_records":
            vector = item.pop("vector", [])
            item["vector_dimensions"] = len(vector) if isinstance(vector, list) else None
        items.append(item)
    return {"section": section, "items": items, "next_cursor": items[-1]["id"] if has_more else None}
