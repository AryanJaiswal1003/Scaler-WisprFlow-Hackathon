from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Text, DateTime, ForeignKey, Integer, Boolean, UniqueConstraint, CheckConstraint, Index, LargeBinary, JSON, Float, BigInteger
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

def uid(): return str(uuid4())
def now(): return datetime.now(timezone.utc)

class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend.

    SQLite has no timezone storage and returns naive values; they are stored as
    UTC, so tzinfo=UTC is attached on load. API responses then serialize with
    an explicit +00:00 offset instead of a local-time-looking string.
    """
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="citizen")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    demo_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)

class RetiredRefreshToken(Base):
    """Hashes of refresh tokens that were already rotated away. Presenting one
    again means the token was copied, so the session it belonged to is revoked."""
    __tablename__ = "retired_refresh_tokens"
    refresh_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("auth_sessions.id"), index=True)
    retired_at: Mapped[int] = mapped_column(BigInteger, index=True)

class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    attempted_at: Mapped[int] = mapped_column(BigInteger, index=True)

class UserPreferences(Base):
    __tablename__ = "user_preferences"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    language: Mapped[str] = mapped_column(String(16), default="en")
    communication: Mapped[str] = mapped_column(String(16), default="text")
    accessibility: Mapped[dict] = mapped_column(JSON, default=dict)

class ConsentRecord(Base):
    __tablename__ = "consent_records"
    __table_args__ = (Index("ix_consent_records_user_purpose_created", "user_id", "purpose", "created_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(64), index=True)
    granted: Mapped[bool] = mapped_column(Boolean)
    policy_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class MemoryRecord(Base):
    __tablename__ = "memory_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    value: Mapped[str] = mapped_column(String(500))
    consent_id: Mapped[str] = mapped_column(ForeignKey("consent_records.id"))
    expires_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Draft(Base):
    __tablename__ = "complaint_drafts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, default=1)
    confirmed_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    location_uncertainty_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    public_issue: Mapped[bool] = mapped_column(Boolean, default=False)
    routing_preview: Mapped[dict | None] = mapped_column(JSON, nullable=True)

class ApprovalWorkflow(Base):
    __tablename__ = "approval_workflows"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey("complaint_drafts.id"), index=True)
    draft_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Issue(Base):
    __tablename__ = "infrastructure_issues"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    category: Mapped[str] = mapped_column(String(64))
    location: Mapped[str] = mapped_column(String(500))
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    location_uncertainty_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    public_issue: Mapped[bool] = mapped_column(Boolean, default=False)

class IssueLink(Base):
    __tablename__ = "issue_links"
    __table_args__ = (UniqueConstraint("left_issue_id", "right_issue_id", name="uq_issue_link_pair"), CheckConstraint("left_issue_id < right_issue_id", name="ck_issue_link_order"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    left_issue_id: Mapped[str] = mapped_column(ForeignKey("infrastructure_issues.id"), index=True)
    right_issue_id: Mapped[str] = mapped_column(ForeignKey("infrastructure_issues.id"), index=True)
    confirmed_from_issue_id: Mapped[str] = mapped_column(ForeignKey("infrastructure_issues.id"))
    confirmed_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    statement: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Case(Base):
    __tablename__ = "citizen_cases"
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key"), UniqueConstraint("draft_id"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey("complaint_drafts.id"))
    issue_id: Mapped[str] = mapped_column(ForeignKey("infrastructure_issues.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(50), default="ASSIGNED")
    lifecycle_status: Mapped[str] = mapped_column(String(32), default="ASSIGNED", server_default="ASSIGNED")
    administrative_outcome: Mapped[str] = mapped_column(String(32), default="OPEN", server_default="OPEN")
    citizen_verification: Mapped[str] = mapped_column(String(32), default="NOT_REQUESTED", server_default="NOT_REQUESTED")
    routing_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Task(Base):
    __tablename__ = "department_tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    agency: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(500))
    depends_on: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(50))
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)

class Event(Base):
    __tablename__ = "case_events"
    __table_args__ = (Index("ix_case_events_case_id_kind", "case_id", "kind"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    aggregate_id: Mapped[str] = mapped_column(String(36), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    failed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    outbox_event_id: Mapped[str] = mapped_column(ForeignKey("outbox_events.id"), unique=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    message: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

class OfficialResponse(Base):
    __tablename__ = "official_responses"
    __table_args__ = (Index("uq_official_response_case_actor_key", "case_id", "created_by", "idempotency_key", unique=True),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    administrative_outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    has_evidence: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class CaseOperation(Base):
    __tablename__ = "case_operations"
    __table_args__ = (UniqueConstraint("case_id", "actor_id", "operation", "idempotency_key", name="uq_case_operation_case_actor_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    operation: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class StoredObject(Base):
    __tablename__ = "stored_objects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    object_key: Mapped[str] = mapped_column(String(512), unique=True)
    namespace: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(24), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

class TaskEvidence(Base):
    __tablename__ = "task_evidence"
    __table_args__ = (UniqueConstraint("storage_object_id", name="uq_task_evidence_stored_object"), CheckConstraint("(data IS NOT NULL AND storage_object_id IS NULL) OR (data IS NULL AND storage_object_id IS NOT NULL)", name="ck_task_evidence_one_storage"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey("department_tasks.id"), index=True)
    uploader_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    storage_object_id: Mapped[str | None] = mapped_column(ForeignKey("stored_objects.id"), nullable=True)
    media_type: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(1000))
    resolution_assessment_id: Mapped[str | None] = mapped_column(ForeignKey("resolution_assessments.id", name="fk_task_evidence_resolution_assessment"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class ResponseEvidence(Base):
    __tablename__ = "response_evidence"
    response_id: Mapped[str] = mapped_column(ForeignKey("official_responses.id"), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("task_evidence.id"), primary_key=True)

class ResolutionAssessment(Base):
    __tablename__ = "resolution_assessments"
    __table_args__ = (UniqueConstraint("case_id", "version", name="uq_resolution_case_version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    response_id: Mapped[str] = mapped_column(ForeignKey("official_responses.id"))
    outcome: Mapped[str] = mapped_column(String(64))
    explanation: Mapped[str] = mapped_column(Text)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rules_version: Mapped[str] = mapped_column(String(32), default="deterministic-v1")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class CitizenFeedback(Base):
    __tablename__ = "citizen_feedback"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("resolution_assessments.id"))
    citizen_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(16))
    comment: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Escalation(Base):
    __tablename__ = "escalation_dossiers"
    __table_args__ = (Index("uq_escalation_case_creation_key", "case_id", "creation_key", unique=True),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("citizen_cases.id"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    content: Mapped[str] = mapped_column(Text)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    creation_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_manifest: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class EscalationExport(Base):
    __tablename__ = "escalation_exports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    escalation_id: Mapped[str] = mapped_column(ForeignKey("escalation_dossiers.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    format: Mapped[str] = mapped_column(String(16), default="text", server_default="text")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Evidence(Base):
    __tablename__ = "evidence_assets"
    __table_args__ = (UniqueConstraint("storage_object_id", name="uq_evidence_assets_stored_object"), CheckConstraint("(data IS NOT NULL AND storage_object_id IS NULL) OR (data IS NULL AND storage_object_id IS NOT NULL)", name="ck_evidence_assets_one_storage"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    draft_id: Mapped[str] = mapped_column(ForeignKey("complaint_drafts.id"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    storage_object_id: Mapped[str | None] = mapped_column(ForeignKey("stored_objects.id"), nullable=True)
    media_type: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    capture: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class EvidenceAssessment(Base):
    __tablename__ = "evidence_assessments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence_assets.id", ondelete="CASCADE"), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class EmbeddingRecord(Base):
    __tablename__ = "embedding_records"
    __table_args__ = (UniqueConstraint("source_type", "source_id", "modality", "provider", "model", "content_hash", name="uq_embedding_source_provider_hash"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    source_id: Mapped[str] = mapped_column(String(36), index=True)
    modality: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128))
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    vector: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class PhotoDescription(Base):
    """A vision model's short description of a citizen's photo, used to match reports of the same spot.

    Written only with the photo owner's EXTERNAL_IMAGE_PROCESSING consent; removed with the photo.
    """
    __tablename__ = "photo_descriptions"
    __table_args__ = (UniqueConstraint("evidence_id", "model", "content_hash", name="uq_photo_description_evidence_model_hash"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence_assets.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key", name="uq_job_owner_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    target_id: Mapped[str] = mapped_column(String(36), index=True)
    job_type: Mapped[str] = mapped_column(String(32), default="image_analysis")
    provider: Mapped[str] = mapped_column(String(32))
    consent_id: Mapped[str | None] = mapped_column(ForeignKey("consent_records.id"), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    completed_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    result_reference: Mapped[str | None] = mapped_column(String(36), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    language: Mapped[str] = mapped_column(String(16), default="en")
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    draft_id: Mapped[str | None] = mapped_column(ForeignKey("complaint_drafts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class ConversationDeletion(Base):
    __tablename__ = "conversation_deletions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(String(36), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

class AccountDeletion(Base):
    __tablename__ = "account_deletions"
    __table_args__ = (UniqueConstraint("user_id", name="uq_account_deletions_user_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="COMPLETED", index=True)
    retained: Mapped[dict] = mapped_column(JSON, default=dict)
    removed: Mapped[dict] = mapped_column(JSON, default=dict)
    backups_erased: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    __table_args__ = (UniqueConstraint("conversation_id", "idempotency_key", name="uq_conversation_turn_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class VoiceSession(Base):
    __tablename__ = "voice_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    mode: Mapped[str] = mapped_column(String(32), default="simulation")
    status: Mapped[str] = mapped_column(String(32), default="CONNECTED")
    expires_at: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)

class VoiceTurn(Base):
    __tablename__ = "voice_turns"
    __table_args__ = (UniqueConstraint("session_id", "turn_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    session_id: Mapped[str] = mapped_column(ForeignKey("voice_sessions.id"), index=True)
    turn_id: Mapped[str] = mapped_column(String(36))
    transcript_hash: Mapped[str] = mapped_column(String(64))
    expected_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
