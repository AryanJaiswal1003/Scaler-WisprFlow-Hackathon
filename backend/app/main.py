import os
import re
import asyncio
import threading
import secrets
import hashlib
import json
import time
from typing import Literal, get_args
from uuid import UUID
from langgraph.types import Command
from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .settings import demo_login_enabled, is_development
from .db import session, SessionLocal
from .domain import route
from .models import AccountDeletion, ApprovalWorkflow, AuthSession, Case, CitizenFeedback, ConsentRecord, Conversation, ConversationDeletion, ConversationMessage, ConversationTurn, Draft, EmbeddingRecord, Escalation, EscalationExport, Event, Evidence, EvidenceAssessment, Issue, IssueLink, LoginAttempt, MemoryRecord, RetiredRefreshToken, Notification, OfficialResponse, OutboxEvent, PhotoDescription, ProcessingJob, ResolutionAssessment, ResponseEvidence, StoredObject, Task, TaskEvidence, User, UserPreferences, VoiceSession, VoiceTurn
from .account_deletion import account_status, close_account
from .issue_links import case_for_issue, exact_reader, history_view, issue_view, nearby_candidates, recurrence_view, visible_issue
from .vision import EVIDENCE_MEDIA_TYPES, MAX_UPLOAD_BYTES, InvalidImage, assess_keyless, image_evidence, sanitize_citizen_evidence, sanitize_image
from .image_capture import apply_to_draft, read_capture, with_capture
from .intake import CATEGORIES, SUPPORTED_INTAKE_LANGUAGES, advance, infer_category, infer_location
from .intake_checkpoint import current_clarification, resume_clarification, start_clarification
from .approval_graph import build_graph
from .checkpoints import checkpoint_store
from .resolution_service import reassess
from .data_export import SECTIONS as EXPORT_SECTIONS, account as export_account, page as export_page
from .conversation_deletion import cleanup_job, record_failure
from .pdf_export import PDFRendererUnavailable, PDFTextIntegrityError, UnsupportedPDFText, render_dossier_pdf
from .object_store import StorageUnavailable
from .storage_service import activate_object, asset_descriptor, read_descriptor, schedule_deletion, stage_object, storage_mode
from .vision_provider import GeminiVision, VisionUnavailable, gemini_configured
from .deepgram_provider import DeepgramUnavailable, deepgram_configured, deepgram_model, transcribe_audio, voice_audio_max_bytes
from .wispr_flow_provider import WisprFlowUnavailable, is_wav, transcribe_audio as transcribe_wispr_audio, wispr_flow_configured
from .embeddings import azure_openai_configured, azure_openai_deployment, azure_vision_configured, azure_vision_model
from .semantic import related_with_semantics
from .foundry import judge_model as foundry_judge_model, same_report_ready, vision_model as foundry_vision_model
from .submission_provider import ExternalSubmissionUnavailable, external_submission_capabilities, external_submission_configured, submit_escalation_payload
from .routing import evaluate as evaluate_routing, published_agencies, published_rules
from .outbox import MESSAGES, enqueue_notice, notify_assignees, record_analysis_event, record_domain_event
from .case_lifecycle import apply_acknowledgement, apply_cancellation, apply_confirmation, apply_dispute, apply_response, apply_task_progress, apply_task_reopen, block_unfinished_dependents, remember_operation, stored_operation
from .rti import build_rti_application, build_rti_form, build_rti_packet, rti_capabilities
from .rti_agent import rti_graph
from .errors import CodedHTTPError, coded_http_error_handler
from .http_guards import JSON_BODY_MAX_BYTES, MULTIPART_OVERHEAD_BYTES, BodyTooLarge, RequestGuardMiddleware, body_too_large_handler, unhandled_error_handler, validation_error_handler
from .outbox import drain_notifications, enqueue_check_reminders
from .sarvam_provider import SPEECH_OUTPUT_LANGUAGES, SarvamUnavailable, sarvam_tts_configured, synthesize_speech
from fastapi.exceptions import RequestValidationError
from contextlib import asynccontextmanager
import logging
from .intake_context import attach_intake_context, conversation_state_resource, load_personal_memory
from fastapi.middleware.cors import CORSMiddleware
from ag_ui.core.types import RunAgentInput
from ag_ui.encoder import EventEncoder
from copilotkit import LangGraphAGUIAgent

INLINE_OUTBOX_INTERVAL_SECONDS = 3.0
logger = logging.getLogger("nagarsuno.api")

def inline_outbox_enabled() -> bool:
    return is_development() and os.getenv("NAGARSUNO_INLINE_OUTBOX", "").strip() == "1"

def drain_outbox_once() -> int:
    with SessionLocal() as db:
        enqueue_check_reminders(db)
        return drain_notifications(db)

async def inline_outbox_loop() -> None:
    # Development stand-in for the Celery beat/worker pair: turns outbox events into notifications.
    while True:
        try:
            await run_in_threadpool(drain_outbox_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Inline outbox drain failed")
        await asyncio.sleep(INLINE_OUTBOX_INTERVAL_SECONDS)

@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(inline_outbox_loop()) if inline_outbox_enabled() else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass

app = FastAPI(title="NagarSuno API", version="0.1.0", lifespan=lifespan)
app.add_exception_handler(CodedHTTPError, coded_http_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(BodyTooLarge, body_too_large_handler)
app.add_exception_handler(Exception, unhandled_error_handler)
# Added before CORS so CORS stays outermost and also decorates 413/500 JSON responses.
app.add_middleware(RequestGuardMiddleware, json_max_bytes=JSON_BODY_MAX_BYTES, multipart_max_bytes=max(MAX_UPLOAD_BYTES, voice_audio_max_bytes()) + MULTIPART_OVERHEAD_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("CORS_ALLOW_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8200,http://localhost:8200").split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer()
hasher = PasswordHasher()
secret = os.getenv("JWT_SECRET", "")
if not secret:
    if not is_development():
        raise RuntimeError("JWT_SECRET is required outside development")
    secret = secrets.token_urlsafe(48)
if not is_development() and (len(secret) < 32 or secret.startswith("development-only")):
    raise RuntimeError("JWT_SECRET must be a strong unique secret outside development")
dummy_hash = hasher.hash(secrets.token_urlsafe(32))

def reject_nul(value):
    if isinstance(value, str):
        if "\x00" in value: raise ValueError("Text must not contain NUL characters")
    elif isinstance(value, dict):
        for key, item in value.items():
            reject_nul(key); reject_nul(item)
    elif isinstance(value, (list, tuple)):
        for item in value: reject_nul(item)
    return value

class Input(BaseModel):
    """Base for request bodies: NUL characters are rejected (PostgreSQL text cannot store them)."""
    @model_validator(mode="before")
    @classmethod
    def no_nul_characters(cls, data):
        return reject_nul(data)

EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")

class Credentials(Input):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)

class Registration(Credentials):
    @field_validator("email")
    @classmethod
    def email_shape(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_SHAPE.match(value): raise ValueError("Enter a valid email address")
        return value

class RefreshInput(Input):
    refresh_token: str = Field(min_length=20, max_length=256)

class DraftInput(Input):
    category: str = Field(min_length=2, max_length=64)
    description: str = Field(min_length=10, max_length=5000)
    location: str = Field(min_length=3, max_length=500)

    @field_validator("category", "description", "location", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("category")
    @classmethod
    def known_category(cls, value: str) -> str:
        if value not in CATEGORIES: raise ValueError("Choose a category from the published catalogue")
        return value
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    location_source: str | None = None
    location_uncertainty_m: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)
    public_issue: bool = False

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.latitude is None) != (self.longitude is None): raise ValueError("Latitude and longitude must be supplied together")
        if self.latitude is None and (self.location_source is not None or self.location_uncertainty_m is not None): raise ValueError("Location provenance requires coordinates")
        if self.latitude is not None and self.location_source not in {"user_selected", "gps", "geocoder", "manual"}: raise ValueError("Choose a location source for coordinates")
        return self

class Submit(Input):
    draft_id: str
    # The citizen said this is the same problem as an earlier report they can see.
    same_as_issue_id: str | None = Field(default=None, min_length=36, max_length=36)

SAME_REPORT_STATEMENT = "The citizen said this is the same problem as an earlier report. The reports were not merged."

class Feedback(Input):
    comment: str = Field(min_length=1, max_length=5000)
    assessment_version: int = Field(ge=1, strict=True)

class ResponseInput(Input):
    text: str = Field(min_length=1, max_length=5000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    administrative_outcome: Literal["OPEN", "ADMINISTRATIVELY_CLOSED"] | None = None

class ReasonInput(Input):
    reason: str = Field(min_length=1, max_length=5000)

class AgencyCorrection(Input):
    agency: str = Field(min_length=1, max_length=255)
    reason: str = Field(min_length=1, max_length=2000)

class AssignmentInput(Input):
    officer_id: str

class ActionInput(Input):
    action: str = Field(min_length=1, max_length=5000)
    complete: bool = False

class TaskCompletion(Input):
    note: str = Field(min_length=1, max_length=5000)

class EscalationEdit(Input):
    content: str = Field(min_length=1, max_length=20000)
    version: int = Field(ge=1)

class EscalationApproval(Input):
    version: int = Field(ge=1)
    content_hash: str = Field(min_length=64, max_length=64, pattern="^[a-f0-9]{64}$")

class IssueLinkInput(Input):
    target_issue_id: str = Field(min_length=36, max_length=36)
    statement: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def require_statement(self):
        stripped = self.statement.strip()
        if not stripped: raise ValueError("Statement is required")
        self.statement = stripped
        return self

class EscalationSources(Input):
    version: int = Field(ge=1)
    issue_ids: list[str] = Field(default_factory=list, max_length=20)
    event_ids: list[str] = Field(default_factory=list, max_length=200)
    task_ids: list[str] = Field(default_factory=list, max_length=50)
    assessment_ids: list[str] = Field(default_factory=list, max_length=50)
    response_ids: list[str] = Field(default_factory=list, max_length=50)
    citizen_evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    task_evidence_ids: list[str] = Field(default_factory=list, max_length=50)

class ConversationStart(Input):
    language: str = "en"

class MessageInput(Input):
    content: str = Field(min_length=1, max_length=5000)
    expected_revision: int = Field(ge=0, strict=True)

class WorkflowDecision(Input):
    action: Literal["approve", "reject"]
    draft_version: int = Field(ge=1, strict=True)

class VoiceStart(Input):
    conversation_id: str
    mode: Literal["simulation", "deepgram", "wispr_flow"] = "simulation"

class VoiceSynthesisInput(Input):
    text: str = Field(min_length=1, max_length=2500)
    language: Literal["en", "hi", "kn"] = "en"

class SimulatedTurn(Input):
    turn_id: UUID
    transcript: str = Field(min_length=1, max_length=5000)
    is_final: bool = Field(default=True, strict=True)
    expected_revision: int = Field(ge=0, strict=True)

class VisionRequest(Input):
    provider: Literal["keyless", "gemini"] = "keyless"
    share_with_google: bool = False

class EvidenceReference(Input):
    source: Literal["citizen_evidence", "task_evidence"]
    id: str = Field(min_length=36, max_length=36)

class EvidenceCompareInput(Input):
    before: EvidenceReference
    after: EvidenceReference

ConsentPurpose = Literal["CONVERSATION_STORAGE", "MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING", "EXTERNAL_IMAGE_PROCESSING", "EXTERNAL_LANGUAGE_MODEL_PROCESSING", "OPTIONAL_PERSONAL_MEMORY", "RAW_AUDIO_RETENTION", "EVIDENCE_SHARING", "EXTERNAL_COMPLAINT_SUBMISSION", "EXTERNAL_ESCALATION_SUBMISSION", "EXTERNAL_RTI_PORTAL_HANDOFF"]

class RtiHandoffInput(Input):
    confirm_open_portal: Literal[True]
    understand_not_filed: Literal[True]

class ConsentInput(Input):
    purpose: ConsentPurpose
    granted: bool
    policy_version: Literal["v1"]

class PreferencesInput(Input):
    language: Literal["en", "hi", "kn", "ta", "te", "ml"] = "en"
    communication: Literal["text", "voice"] = "text"
    slow_speech: bool = False

MAX_EPOCH_SECONDS = 253402300799  # 9999-12-31T23:59:59Z

class MemoryInput(Input):
    key: Literal["preferred_locality", "accessibility_note"]
    value: str = Field(min_length=1, max_length=500)
    expires_at: int | None = Field(default=None, gt=0, le=MAX_EPOCH_SECONDS)

class MapPointInput(Input):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    location_source: Literal["user_selected", "gps", "geocoder", "manual"]
    location_uncertainty_m: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)

class DemoLogin(Input):
    persona: Literal["citizen", "officer"]
    group_id: str | None = Field(default=None, min_length=8, max_length=64)
STREAM_DURATION_SECONDS = 60
STREAM_POLL_SECONDS = 2

def identity(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(session)) -> User:
    try:
        payload = jwt.decode(credentials.credentials, secret, algorithms=["HS256"], options={"require": ["sub", "exp", "ver", "sid"]})
        user = db.get(User, payload["sub"])
        auth_session = db.get(AuthSession, payload["sid"])
        if not user or user.closed_at is not None or user.token_version != payload["ver"] or not auth_session or auth_session.user_id != user.id or auth_session.revoked or auth_session.expires_at <= int(time.time()): raise ValueError()
        return user
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "Invalid or expired session")

RTI_AGENT = LangGraphAGUIAgent(
    name="rti_fill_agent",
    description="Fills RTI application form fields from a NagarSuno case packet. Does not submit on the government portal.",
    graph=rti_graph,
)
# AG-UI thread ids are chosen by the client. Each one is bound to the first user who
# runs it; the in-memory checkpointer has the same process lifetime as this map.
RTI_THREAD_OWNERS: dict[str, str] = {}
RTI_THREAD_LOCK = threading.Lock()

def claim_rti_thread(thread_id: str, user_id: str, *, claim: bool) -> None:
    with RTI_THREAD_LOCK:
        owner = RTI_THREAD_OWNERS.setdefault(thread_id, user_id) if claim else RTI_THREAD_OWNERS.get(thread_id, user_id)
    if owner != user_id: raise HTTPException(404, "Thread not found")

def rti_agent_packet(state: dict, user: User, db: Session) -> dict:
    """Server-side case packet. Client-supplied packet fields other than case_id are ignored."""
    packet = state.get("case_packet") if isinstance(state.get("case_packet"), dict) else {}
    case_id = packet.get("case_id") or state.get("case_id")
    if not isinstance(case_id, str) or not case_id: raise HTTPException(422, "case_packet.case_id is required")
    return case_rti_packet_view(own_case(case_id, user, db), db)["packet"]

@app.post("/api/v1/agui/rti")
async def rti_agent_endpoint(input_data: RunAgentInput, request: Request, user: User = Depends(identity), db: Session = Depends(session)):
    claim_rti_thread(input_data.thread_id, user.id, claim=False)
    state = dict(input_data.state) if isinstance(input_data.state, dict) else {}
    state["case_packet"] = await run_in_threadpool(rti_agent_packet, state, user, db)
    # Bind the thread only once the caller has proven access to a case.
    claim_rti_thread(input_data.thread_id, user.id, claim=True)
    run_input = input_data.model_copy(update={"state": state})
    encoder = EventEncoder(accept=request.headers.get("accept"))
    agent = RTI_AGENT.clone()
    async def events():
        async for event in agent.run(run_input):
            yield encoder.encode(event)
    return StreamingResponse(events(), media_type=encoder.get_content_type())

@app.get("/api/v1/agui/rti/health")
def rti_agent_health():
    return {"status": "ok", "agent": {"name": RTI_AGENT.name}}

def access_token_expired(credentials: HTTPAuthorizationCredentials) -> bool:
    try:
        claims = jwt.decode(credentials.credentials, secret, algorithms=["HS256"], options={"verify_exp": False, "require": ["exp"]})
        return float(claims["exp"]) <= time.time()
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        return False

def readable_case(case_id: str, user: User, db: Session) -> Case:
    case = db.get(Case, case_id)
    if case and case.owner_id == user.id: return case
    if case and user.role == "admin": return case
    if case and user.role == "officer" and db.scalar(select(Task.id).where(Task.case_id == case_id, Task.assigned_to == user.id).limit(1)): return case
    if case and user.role == "officer" and user.is_demo and user.demo_group_id:
        owner = db.get(User, case.owner_id)
        if owner and owner.is_demo and owner.demo_group_id == user.demo_group_id:
            return case
    raise HTTPException(404, "Case not found")

def own_case(case_id: str, user: User, db: Session, lock: bool = False) -> Case:
    statement = select(Case).where(Case.id == case_id)
    if lock: statement = statement.with_for_update()
    case = db.scalar(statement)
    if not case or case.owner_id != user.id: raise HTTPException(404, "Case not found")
    return case

def officer(user: User):
    if user.role not in {"officer", "admin"}: raise HTTPException(403, "Officer role required")

def assigned_task(task_id: str, user: User, db: Session) -> Task:
    officer(user)
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    if user.role == "admin":
        return task
    if task.assigned_to == user.id:
        return task
    # Demo officers may act on unassigned tasks from the same demo group.
    if user.role == "officer" and user.is_demo and user.demo_group_id and task.assigned_to is None:
        case = db.get(Case, task.case_id)
        owner = db.get(User, case.owner_id) if case else None
        if case and owner and owner.is_demo and owner.demo_group_id == user.demo_group_id:
            return task
    raise HTTPException(404, "Task not found")
    return task

def assigned_case(case_id: str, user: User, db: Session, lock: bool = False) -> Case:
    officer(user)
    statement = select(Case).where(Case.id == case_id)
    if lock: statement = statement.with_for_update()
    case = db.scalar(statement)
    assigned = db.scalar(select(Task.id).where(Task.case_id == case_id, Task.assigned_to == user.id).limit(1))
    if not case or (user.role != "admin" and not assigned):
        if user.role == "officer" and user.is_demo and user.demo_group_id:
            owner = db.get(User, case.owner_id) if case else None
            if owner and owner.is_demo and owner.demo_group_id == user.demo_group_id:
                return case
        raise HTTPException(404, "Case not found")
    return case

def claim_demo_task(task: Task, user: User, db: Session) -> bool:
    """Allow demo officers to pick up unassigned tasks within their demo group."""
    if user.role != "officer" or not user.is_demo or not user.demo_group_id:
        return False
    if task.assigned_to is not None and task.assigned_to != user.id:
        return False
    case = db.get(Case, task.case_id)
    owner = db.get(User, case.owner_id) if case else None
    if not case or not owner or not owner.is_demo or owner.demo_group_id != user.demo_group_id:
        return False
    if task.assigned_to is None:
        task.assigned_to = user.id
        db.add(Event(case_id=task.case_id, actor_id=user.id, kind="task.claimed", detail="A demo officer claimed an unassigned demo task.", subject_id=task.id))
    return True

def draft_owned(draft_id: str, user: User, db: Session, lock: bool = False) -> Draft:
    statement = select(Draft).where(Draft.id == draft_id)
    if lock: statement = statement.with_for_update()
    draft = db.scalar(statement)
    if not draft or draft.owner_id != user.id: raise HTTPException(404, "Draft not found")
    return draft

def token(user: User, session_id: str):
    return jwt.encode({"sub": user.id, "sid": session_id, "ver": user.token_version, "exp": datetime.now(timezone.utc) + timedelta(minutes=15)}, secret, algorithm="HS256")

def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def escalation_hash(dossier: Escalation) -> str:
    if dossier.source_manifest is None:
        return digest(dossier.content)
    payload = {"content": dossier.content, "source_manifest": dossier.source_manifest}
    return digest(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False))

def session_response(user: User, auth_session: AuthSession, refresh_token: str):
    return {"access_token": token(user, auth_session.id), "refresh_token": refresh_token, "token_type": "bearer", "expires_in": 900, "role": user.role}

AUTH_ATTEMPTS_PER_MINUTE = 20
# Failed logins per account (any network address) before a cool-off. Bounds
# password guessing that rotates addresses; the cost is that someone who knows
# an email can make its owner wait 15 minutes.
LOGIN_FAILURES_PER_ACCOUNT = 10
LOGIN_ACCOUNT_WINDOW_SECONDS = 900
# A rotated refresh token presented again within this window is treated as two
# requests racing (double click, two in-flight calls), not as theft.
REFRESH_REUSE_GRACE_SECONDS = 30
REFRESH_TOKEN_SECONDS = 7 * 86400
# Upper bound on per-case history lists (timeline, citizen decisions).
CASE_HISTORY_LIMIT = 500

def _auth_source_hash(purpose: str, request: Request) -> str:
    source = request.client.host if request.client else "unknown"
    return digest(f"{secret}:{purpose}:{source}")

def check_auth_limit(db: Session, purpose: str, request: Request, now: int) -> None:
    """Rejects with 429 once this client address has used its per-minute budget."""
    source_hash = _auth_source_hash(purpose, request)
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < now - 86400))
    attempts = db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.source_hash == source_hash, LoginAttempt.attempted_at > now - 60))
    if attempts >= AUTH_ATTEMPTS_PER_MINUTE:
        db.commit()
        raise HTTPException(429, f"Too many {purpose} attempts; try again later", headers={"Retry-After": "60"})

def record_auth_attempt(db: Session, purpose: str, request: Request, now: int) -> None:
    db.add(LoginAttempt(source_hash=_auth_source_hash(purpose, request), attempted_at=now))
    db.commit()

def _account_hash(email: str) -> str:
    return digest(f"{secret}:login-account:{email}")

def check_account_limit(db: Session, email: str, now: int) -> None:
    failures = db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.source_hash == _account_hash(email), LoginAttempt.attempted_at > now - LOGIN_ACCOUNT_WINDOW_SECONDS))
    if failures >= LOGIN_FAILURES_PER_ACCOUNT:
        db.commit()
        raise HTTPException(429, "Too many failed sign-in attempts for this account; try again later", headers={"Retry-After": str(LOGIN_ACCOUNT_WINDOW_SECONDS)})

def rate_limit_auth_attempt(db: Session, purpose: str, request: Request, now: int) -> None:
    """Counts every attempt (used for registration)."""
    check_auth_limit(db, purpose, request, now)
    record_auth_attempt(db, purpose, request, now)

@app.get("/health/live")
def live(): return {"status": "ok"}

@app.get("/health/ready")
def ready(db: Session = Depends(session)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}

@app.get("/api/v1/health/providers")
def providers():
    voice_live = deepgram_configured() or wispr_flow_configured()
    mode = "deepgram" if deepgram_configured() else "wispr_flow" if wispr_flow_configured() else "text fallback"
    routing = published_rules()
    return {"voice": {"available": voice_live, "mode": mode, "live_verified": False}, "vision": {"keyless_available": True, "gemini_configured": gemini_configured(), "live_verified": False}, "routing": {"mode": routing["mode"], "ruleset_id": routing["ruleset_id"], "jurisdiction_verified": routing["jurisdiction_verified"]}, "external_submission": external_submission_capabilities()}

def configured_env(*names: str) -> bool:
    return all(os.getenv(name, "").strip() for name in names)

@app.get("/api/v1/voice/capabilities")
def voice_capabilities():
    deepgram_live = deepgram_configured()
    wispr_live = wispr_flow_configured()
    voice_live = deepgram_live or wispr_live
    live_provider = "deepgram" if deepgram_live else "wispr_flow" if wispr_live else None
    livekit_config_present = configured_env("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    sarvam_config_present = configured_env("SARVAM_API_KEY")
    return {
        "speech_output": {
            "available": sarvam_config_present,
            "provider": "sarvam" if sarvam_config_present else None,
            "languages": sorted(SPEECH_OUTPUT_LANGUAGES),
            "requires_consent": ["EXTERNAL_SPEECH_PROCESSING"],
        },
        "simulation": {"available": True, "audio_processed": False, "language": "en"},
        "text": {"available": True},
        "live_voice": {
            "available": voice_live,
            "provider": live_provider,
            "model": deepgram_model() if deepgram_live else "wispr_flow_client_api" if wispr_live else None,
            "audio_processed": voice_live,
            "max_audio_bytes": voice_audio_max_bytes(),
            "requires_consent": [
                "CONVERSATION_STORAGE",
                "MICROPHONE_PROCESSING",
                "EXTERNAL_SPEECH_PROCESSING",
            ],
            "reason": None if voice_live else "No speech provider configured",
        },
        "providers": {
            "deepgram": {
                "available": deepgram_live,
                "configured": deepgram_live,
                "mode": "http_audio_turns",
                "model": deepgram_model() if deepgram_live else None,
            },
            "wispr_flow": {
                "available": wispr_live,
                "configured": wispr_live,
                "mode": "http_audio_turns",
                "model": "wispr_flow_client_api" if wispr_live else None,
                "reason": None if wispr_live else "Wispr Flow API key is not configured.",
            },
            "livekit": {
                "available": False,
                "configured": livekit_config_present,
                "mode": None,
                "reason": "LiveKit provider is not integrated in this build." if livekit_config_present else "LiveKit credentials are not configured.",
            },
            "sarvam": {
                "available": sarvam_config_present,
                "configured": sarvam_config_present,
                "mode": "text_to_speech" if sarvam_config_present else None,
                "reason": None if sarvam_config_present else "Sarvam credentials are not configured.",
            },
        },
        "continuous_streaming": {
            "available": False,
            "reason": "Continuous streaming transcripts are not integrated; Deepgram audio turns are request/response.",
        },
        "local_voice": {"available": False},
    }

def semantic_capabilities():
    text_available = azure_openai_configured()
    image_available = azure_vision_configured()
    if same_report_ready():
        same_report = {"available": True, "provider": "azure_foundry", "vision_model": foundry_vision_model(), "judge_model": foundry_judge_model(), "requires_consent": ["EXTERNAL_IMAGE_PROCESSING", "EXTERNAL_LANGUAGE_MODEL_PROCESSING"]}
    else:
        same_report = {"available": image_available, "provider": "azure_ai_vision" if image_available else None, "vision_model": azure_vision_model() if image_available else None, "judge_model": None, "requires_consent": ["EXTERNAL_IMAGE_PROCESSING"]}
    return {
        "same_report": same_report,
        "provider": "azure",
        "text": {
            "available": text_available,
            "provider": "azure_openai" if text_available else None,
            "model": azure_openai_deployment() if text_available else None,
            "requires_consent": ["EXTERNAL_LANGUAGE_MODEL_PROCESSING"],
            "reason": None if text_available else "Azure OpenAI embeddings are not configured",
        },
        "image": {
            "available": image_available,
            "provider": "azure_ai_vision" if image_available else None,
            "model": azure_vision_model() if image_available else None,
            "requires_consent": ["EXTERNAL_IMAGE_PROCESSING"],
            "reason": None if image_available else "Azure AI Vision image embeddings are not configured",
        },
        "auto_merge": False,
        "explicit_confirmation_required": True,
    }

@app.get("/api/v1/voice/demo-scenarios")
def voice_demo_scenarios():
    return {"mode": "simulation", "audio_processed": False, "scenarios": [{"id": "pothole-and-leak", "label": "Pothole and suspected water leak", "turns": ["pothole", "There is a pothole and a suspected leaking water pipeline.", "Near the demonstration market in Bengaluru"]}]}

@app.post("/api/v1/voice/transcribe")
def transcribe_voice(provider: Literal["deepgram", "wispr_flow"] | None = Form(default=None), language: Literal["en", "hi", "kn"] | None = Form(default=None), audio: UploadFile = File(...), user: User = Depends(identity), db: Session = Depends(session)):
    audio_bytes = audio.file.read(voice_audio_max_bytes() + 1)
    if not audio_bytes: raise HTTPException(422, "Audio is required")
    if len(audio_bytes) > voice_audio_max_bytes(): raise HTTPException(413, "Audio is too large")
    selected_provider = provider or default_voice_provider()
    if selected_provider == "deepgram" and not deepgram_configured(): raise HTTPException(503, "Deepgram voice is not configured")
    if selected_provider == "wispr_flow" and not wispr_flow_configured(): raise HTTPException(503, "Wispr Flow voice is not configured")
    if selected_provider not in {"deepgram", "wispr_flow"}: raise HTTPException(503, "No speech provider configured")
    require_consent(user.id, "MICROPHONE_PROCESSING", db)
    require_consent(user.id, "EXTERNAL_SPEECH_PROCESSING", db)
    if language is None:
        prefs = db.get(UserPreferences, user.id)
        language = prefs.language if prefs else None
    db.close()
    try:
        transcript_text, speech = transcribe_provider_audio(selected_provider, audio_bytes, audio.content_type, user, language=language)
    except (DeepgramUnavailable, WisprFlowUnavailable) as exc:
        raise HTTPException(503, "Voice transcription is temporarily unavailable") from exc
    return {"mode": selected_provider, "audio_processed": True, "transcript": transcript_text, "speech": speech, "raw_audio_retained": False}

@app.post("/api/v1/voice/synthesize")
def synthesize_voice(body: VoiceSynthesisInput, user: User = Depends(identity), db: Session = Depends(session)):
    if not sarvam_tts_configured(): raise HTTPException(503, "Voice synthesis is not configured")
    # The text can be the citizen's own words (the read-back), so it needs external-speech consent.
    require_consent(user.id, "EXTERNAL_SPEECH_PROCESSING", db)
    db.close()
    try:
        audio = synthesize_speech(body.text, body.language)
    except SarvamUnavailable as exc:
        raise HTTPException(503, "Voice synthesis is temporarily unavailable") from exc
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})

@app.get("/api/v1/privacy/policy")
def privacy_policy():
    configured_storage = os.getenv("NAGARSUNO_EVIDENCE_STORAGE", "database").strip().lower()
    storage_note = {"database": "New images are stored in the application database.", "s3": "New images are sent to the configured S3-compatible object-storage service."}.get(configured_storage, "Image storage is misconfigured; new uploads are unavailable.")
    speech_note = "Configured speech-to-text providers can receive microphone audio only when microphone and external-speech consent are both granted; raw audio is not retained by NagarSuno." if deepgram_configured() or wispr_flow_configured() else "External speech providers are not currently enabled."
    semantic_note = "Azure embeddings can compare report text and eligible images only when Azure is configured and the relevant external-processing consent is current; matching produces candidates, not automatic merges."
    return {"version": "v1", "purposes": list(get_args(ConsentPurpose)), "memory_keys": list(get_args(MemoryInput.model_fields["key"].annotation)), "conversation_storage": "Conversation messages and entered draft fields are stored in the application database so you can resume. Withdrawing consent stops new messages; it does not automatically delete existing conversations or complaints.", "optional_personal_memory": "Optional saved locality or accessibility notes are stored separately. Withdrawing consent deletes these optional memory records from the active database, but does not delete complaints or backups.", "data_access": "Authenticated data-export views cover selected account and case records; they are not a complete archive or a point-in-time snapshot. Closing an account removes sessions, preferences, optional memory, and conversation messages from the active database. Submitted complaints, consent history, and backups are retained.", "external_processing": "An optional Gemini vision provider can send a sanitized image to Google only when configured and when external-image consent and a per-request sharing confirmation are both given. RTI portal handoff opens an official government website after explicit consent and confirmation; NagarSuno does not authenticate to that portal, does not submit the application, and does not invent a government registration number. " + speech_note + " " + semantic_note + " Government submission and escalation providers are not currently enabled. A request already sent cannot be recalled by revoking consent.", "evidence": f"Image uploads require separate explicit storage consent. {storage_note} Existing images may remain in their original storage backend. The prototype does not automatically redact people or identifying information."}

@app.get("/api/v1/system/capabilities")
def system_capabilities():
    from .intake import CATEGORIES
    from .map_defaults import map_capabilities
    submission = external_submission_capabilities()
    routing = published_rules()
    return {"schema_version": 1, "intake": {"languages": list(SUPPORTED_INTAKE_LANGUAGES), "categories": sorted(CATEGORIES), "location_sources": ["user_selected", "gps", "geocoder", "manual"], "preference_languages": list(get_args(PreferencesInput.model_fields["language"].annotation)), "communication": list(get_args(PreferencesInput.model_fields["communication"].annotation))}, "evidence": {"media_types": list(EVIDENCE_MEDIA_TYPES), "max_bytes": MAX_UPLOAD_BYTES}, "voice": voice_capabilities(), "vision": {"keyless_available": True, "gemini_configured": gemini_configured(), "live_verified": False}, "semantic_matching": semantic_capabilities(), "routing": {"mode": routing["mode"], "ruleset_id": routing["ruleset_id"], "rules_version": routing["rules_version"], "jurisdiction": routing["jurisdiction"], "jurisdiction_verified": routing["jurisdiction_verified"], "rules_published": True, "source_count": len(routing["sources"]), "limitations": routing["limitations"]}, "events": {"transport": "notification_poll", "sse": True, "sse_scope": "notifications_and_case_activity", "notification_types": sorted(MESSAGES)}, "jobs": {"active": ["QUEUED", "RUNNING"], "terminal": ["SUCCEEDED", "CANCELLED", "UNKNOWN"]}, "maps": map_capabilities(), "rti": rti_capabilities(), "submission": submission, "external_submission": submission["available"], "auth": {"demo_login": demo_login_enabled(), "access_token_seconds": 900, "refresh_transport": "response_body"}}

@app.post("/api/v1/auth/demo")
def demo_login(body: DemoLogin, db: Session = Depends(session)):
    if not demo_login_enabled(): raise HTTPException(404, "Not found")
    # Always mint a fresh isolated demo identity so multiple evaluators cannot
    # see each other's test records through a shared demo account.
    group_id = (body.group_id or "").strip() or secrets.token_hex(16)
    user = User(
        email=f"demo-{body.persona}-{secrets.token_hex(10)}@nagarsuno.local",
        role=body.persona,
        password_hash=hasher.hash(secrets.token_urlsafe(32)),
        is_demo=True,
        demo_group_id=group_id,
    )
    db.add(user)
    db.flush()
    refresh_token = secrets.token_urlsafe(48)
    auth_session = AuthSession(user_id=user.id, refresh_hash=digest(refresh_token), expires_at=int(time.time()) + 7 * 86400, revoked=False)
    db.add(auth_session); db.commit()
    return session_response(user, auth_session, refresh_token)

@app.post("/api/v1/auth/register", status_code=201)
def register(body: Registration, request: Request, db: Session = Depends(session)):
    rate_limit_auth_attempt(db, "register", request, int(time.time()))
    user = User(email=body.email.strip().lower(), password_hash=hasher.hash(body.password), role="citizen")
    db.add(user)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Account already exists")
    return {"id": user.id, "role": user.role}

@app.post("/api/v1/auth/login")
def login(body: Credentials, request: Request, db: Session = Depends(session)):
    now = int(time.time())
    # Checked before the password so guessing stays bounded; only failures
    # are counted, so people sharing one network address can still sign in.
    email = body.email.strip().lower()
    check_auth_limit(db, "login", request, now)
    check_account_limit(db, email, now)
    user = db.scalar(select(User).where(User.email == email))
    try:
        valid = hasher.verify(user.password_hash if user and user.closed_at is None else dummy_hash, body.password)
        if not user or user.closed_at is not None or not valid: raise ValueError()
    except (VerifyMismatchError, InvalidHashError, ValueError):
        db.rollback()
        db.add(LoginAttempt(source_hash=_account_hash(email), attempted_at=now))
        record_auth_attempt(db, "login", request, now)
        raise HTTPException(401, "Invalid credentials")
    refresh_token = secrets.token_urlsafe(48)
    auth_session = AuthSession(user_id=user.id, refresh_hash=digest(refresh_token), expires_at=now + 7 * 86400, revoked=False)
    db.add(auth_session); db.commit()
    return session_response(user, auth_session, refresh_token)

@app.post("/api/v1/auth/refresh")
def refresh(body: RefreshInput, request: Request, db: Session = Depends(session)):
    # A valid refresh token is a 48-byte secret, so rotating it is never
    # throttled (whole villages can share one carrier-NAT address). Only
    # invalid tokens count toward, and are rejected by, the per-address limit.
    now = int(time.time())
    old_hash = digest(body.refresh_token)
    replacement = secrets.token_urlsafe(48)
    statement = update(AuthSession).where(AuthSession.refresh_hash == old_hash, AuthSession.revoked.is_(False), AuthSession.expires_at > int(time.time())).values(refresh_hash=digest(replacement)).returning(AuthSession.id, AuthSession.user_id)
    row = db.execute(statement).first()
    if not row:
        db.rollback()
        retired = db.get(RetiredRefreshToken, old_hash)
        if retired is not None and now - retired.retired_at >= REFRESH_REUSE_GRACE_SECONDS:
            # A token that was already rotated away came back: someone holds a
            # copy. Revoke the session so neither copy keeps working (BE-14).
            db.execute(update(AuthSession).where(AuthSession.id == retired.session_id).values(revoked=True))
            db.commit()
        check_auth_limit(db, "refresh", request, now)
        record_auth_attempt(db, "refresh", request, now)
        raise HTTPException(401, "Invalid or expired refresh token")
    user = db.get(User, row.user_id)
    auth_session = db.get(AuthSession, row.id)
    if not user or user.closed_at is not None or not auth_session:
        db.rollback()
        raise HTTPException(401, "Invalid or expired refresh token")
    db.add(RetiredRefreshToken(refresh_hash=old_hash, session_id=row.id, retired_at=now))
    db.execute(delete(RetiredRefreshToken).where(RetiredRefreshToken.retired_at < now - REFRESH_TOKEN_SECONDS))
    db.commit()
    return session_response(user, auth_session, replacement)

@app.post("/api/v1/auth/logout", status_code=204)
def logout(user: User = Depends(identity), credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(session)):
    payload = jwt.decode(credentials.credentials, secret, algorithms=["HS256"])
    auth_session = db.get(AuthSession, payload["sid"])
    auth_session.revoked = True
    db.commit()

@app.get("/api/v1/auth/sessions")
def list_auth_sessions(user: User = Depends(identity), credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(session)):
    payload = jwt.decode(credentials.credentials, secret, algorithms=["HS256"])
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == user.id).order_by(AuthSession.expires_at.desc(), AuthSession.id)).all()
    return [{"id": row.id, "current": row.id == payload["sid"], "expires_at": row.expires_at, "revoked": row.revoked} for row in rows]

@app.delete("/api/v1/auth/sessions/others", status_code=204)
def revoke_other_sessions(user: User = Depends(identity), credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(session)):
    payload = jwt.decode(credentials.credentials, secret, algorithms=["HS256"])
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != payload["sid"], AuthSession.revoked.is_(False)).values(revoked=True))
    db.commit()

@app.get("/api/v1/users/me")
def me(user: User = Depends(identity)):
    return {"id": user.id, "email": user.email, "role": user.role, "is_demo": user.is_demo, "demo_group_id": user.demo_group_id}

@app.delete("/api/v1/users/me", status_code=202)
def delete_account(user: User = Depends(identity), db: Session = Depends(session)):
    locked = db.scalar(select(User).where(User.id == user.id).with_for_update())
    if locked is None:
        raise HTTPException(404, "Account not found")
    job = close_account(db, locked)
    db.commit()
    return account_status(job)

@app.get("/api/v1/users/me/data-export")
def data_export_index(response: Response, user: User = Depends(identity), db: Session = Depends(session)):
    response.headers["Cache-Control"] = "private, no-store"
    return {"schema_version": 1, "account": export_account(user, db), "sections": list(EXPORT_SECTIONS), "complete_archive": False, "limitations": ["Sections are paginated live views, not a consistent point-in-time snapshot.", "Citizen image bytes require the authenticated content URL in the evidence section. Work-photograph bytes require the authenticated content URL returned with those records.", "Session tokens, password hashes, background infrastructure, checkpoint data, backups, historical deleted data, and some operational metadata are not included.", "Expired optional memories are excluded. This export does not delete data."]}

@app.get("/api/v1/users/me/data-export/{section}")
def data_export_section(section: str, response: Response, cursor: UUID | None = None, limit: int = Query(default=50, ge=1, le=100), user: User = Depends(identity), db: Session = Depends(session)):
    if section not in EXPORT_SECTIONS: raise HTTPException(404, "Export section not found")
    response.headers["Cache-Control"] = "private, no-store"
    return export_page(section, user.id, db, limit, str(cursor) if cursor else None)

@app.get("/api/v1/notifications")
def list_notifications(user: User = Depends(identity), db: Session = Depends(session)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(100)).all()
    kinds = dict(db.execute(select(OutboxEvent.id, OutboxEvent.event_type).where(OutboxEvent.id.in_([n.outbox_event_id for n in rows]))).all()) if rows else {}
    # `kind` lets the app say the notice in the person's language; `message` stays the stored English text.
    return [{"id": n.id, "case_id": n.case_id, "kind": kinds.get(n.outbox_event_id), "message": n.message, "created_at": n.created_at, "read_at": n.read_at} for n in rows]

def notification_stream_fingerprint(credentials: HTTPAuthorizationCredentials, user_id: str) -> str:
    # A new short-lived session per poll avoids holding database connections while idle.
    with SessionLocal() as db:
        user = identity(credentials, db)
        if user.id != user_id: raise HTTPException(401, "Invalid or expired session")
        rows = db.execute(select(Notification.id, Notification.read_at).where(Notification.user_id == user_id).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(100)).all()
        return digest(json.dumps([(row.id, row.read_at.isoformat() if row.read_at else None) for row in rows], separators=(",", ":")))

@app.get("/api/v1/events/stream")
def notification_stream(credentials: HTTPAuthorizationCredentials = Depends(bearer), user: User = Depends(identity), db: Session = Depends(session)):
    user_id = user.id
    db.rollback()
    async def events():
        deadline = time.monotonic() + STREAM_DURATION_SECONDS
        previous = None
        while time.monotonic() < deadline:
            try:
                fingerprint = await run_in_threadpool(notification_stream_fingerprint, credentials, user_id)
            except HTTPException as exc:
                if exc.status_code == 401 and access_token_expired(credentials): return
                yield 'event: session.expired\ndata: {"schema_version":1}\n\n'
                return
            if fingerprint != previous:
                # Invalidation only: the authenticated list endpoint is authoritative.
                yield 'event: notifications.sync\ndata: {"schema_version":1}\n\n'
                previous = fingerprint
            else:
                yield ': keep-alive\n\n'
            await asyncio.sleep(STREAM_POLL_SECONDS)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"})

@app.post("/api/v1/notifications/{notification_id}/read")
def read_notification(notification_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    notification = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id).with_for_update())
    if not notification: raise HTTPException(404, "Notification not found")
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    return {"id": notification.id, "read_at": notification.read_at}

def latest_consent(user_id: str, purpose: str, db: Session) -> ConsentRecord | None:
    return db.scalar(select(ConsentRecord).where(ConsentRecord.user_id == user_id, ConsentRecord.purpose == purpose).order_by(ConsentRecord.created_at.desc(), ConsentRecord.id.desc()).limit(1))

def require_consent(user_id: str, purpose: str, db: Session) -> ConsentRecord:
    record = latest_consent(user_id, purpose, db)
    if not record or not record.granted: raise HTTPException(403, f"Consent required: {purpose}")
    return record

@app.get("/api/v1/users/me/consents")
def get_consents(user: User = Depends(identity), db: Session = Depends(session)):
    records = db.scalars(select(ConsentRecord).where(ConsentRecord.user_id == user.id).order_by(ConsentRecord.created_at.desc(), ConsentRecord.id.desc()).limit(200)).all()
    return [{"id": r.id, "purpose": r.purpose, "granted": r.granted, "policy_version": r.policy_version, "created_at": r.created_at} for r in records]

@app.post("/api/v1/users/me/consents", status_code=201)
def record_consent(body: ConsentInput, user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    record = ConsentRecord(user_id=user.id, purpose=body.purpose, granted=body.granted, policy_version=body.policy_version)
    db.add(record)
    if body.purpose == "OPTIONAL_PERSONAL_MEMORY" and not body.granted:
        db.execute(delete(MemoryRecord).where(MemoryRecord.user_id == user.id))
    db.commit()
    return {"id": record.id, "purpose": record.purpose, "granted": record.granted, "policy_version": record.policy_version}

@app.get("/api/v1/users/me/preferences")
def get_preferences(user: User = Depends(identity), db: Session = Depends(session)):
    prefs = db.get(UserPreferences, user.id)
    return {"language": prefs.language if prefs else "en", "communication": prefs.communication if prefs else "text", "slow_speech": prefs.accessibility.get("slow_speech", False) if prefs else False, "supported_intake_languages": list(SUPPORTED_INTAKE_LANGUAGES)}

@app.put("/api/v1/users/me/preferences")
def put_preferences(body: PreferencesInput, user: User = Depends(identity), db: Session = Depends(session)):
    prefs = db.get(UserPreferences, user.id)
    if not prefs:
        prefs = UserPreferences(user_id=user.id)
        db.add(prefs)
    prefs.language = body.language; prefs.communication = body.communication; prefs.accessibility = {"slow_speech": body.slow_speech}
    db.commit()
    return get_preferences(user, db)

@app.get("/api/v1/memory/records")
def get_memories(user: User = Depends(identity), db: Session = Depends(session)):
    require_consent(user.id, "OPTIONAL_PERSONAL_MEMORY", db)
    records = db.scalars(select(MemoryRecord).where(MemoryRecord.user_id == user.id, or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > int(time.time()))).order_by(MemoryRecord.created_at.desc()).limit(100)).all()
    return [{"id": r.id, "key": r.key, "value": r.value, "expires_at": r.expires_at} for r in records]

@app.post("/api/v1/memory/records", status_code=201)
def create_memory(body: MemoryInput, user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    consent = require_consent(user.id, "OPTIONAL_PERSONAL_MEMORY", db)
    if body.expires_at is not None and body.expires_at <= int(time.time()): raise HTTPException(422, "Expiry must be in the future")
    record = MemoryRecord(user_id=user.id, key=body.key, value=body.value.strip(), expires_at=body.expires_at, consent_id=consent.id)
    if not record.value: raise HTTPException(422, "Memory cannot be blank")
    db.add(record); db.commit()
    return {"id": record.id, "key": record.key, "value": record.value, "expires_at": record.expires_at}

@app.delete("/api/v1/memory/records/{memory_id}", status_code=204)
def delete_memory(memory_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    record = db.get(MemoryRecord, memory_id)
    if not record or record.user_id != user.id: raise HTTPException(404, "Memory not found")
    db.delete(record); db.commit()

@app.delete("/api/v1/memory/optional", status_code=204)
def delete_optional_memory(user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    db.execute(delete(MemoryRecord).where(MemoryRecord.user_id == user.id)); db.commit()

def own_conversation(conversation_id: str, user: User, db: Session, lock: bool = False) -> Conversation:
    statement = select(Conversation).where(Conversation.id == conversation_id, Conversation.owner_id == user.id)
    if lock: statement = statement.with_for_update()
    conversation = db.scalar(statement)
    if not conversation: raise HTTPException(404, "Conversation not found")
    return conversation

def conversation_cancelled(conversation: Conversation) -> bool:
    state = conversation.state if isinstance(conversation.state, dict) else {}
    return state.get("status") == "CANCELLED"

def require_active_conversation(conversation: Conversation) -> None:
    if conversation_cancelled(conversation):
        raise HTTPException(409, "Conversation was cancelled")

@app.post("/api/v1/conversations", status_code=201)
def create_conversation(body: ConversationStart, user: User = Depends(identity), db: Session = Depends(session)):
    if body.language not in SUPPORTED_INTAKE_LANGUAGES: raise HTTPException(422, "Unsupported intake language")
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    state = advance({"language": body.language})
    c = Conversation(owner_id=user.id, language=body.language, state=state)
    db.add(c); db.flush()
    state = {**state, **start_clarification(c.id, state)}
    c.state = state
    db.add(ConversationMessage(conversation_id=c.id, role="assistant", content=state["question"]))
    db.commit()
    return {"id": c.id, "mode": "text", "language": c.language, "state": attach_intake_context(state, user.id, db), "revision": state["_workflow_revision"], "clarification": current_clarification(state)}

@app.get("/api/v1/conversations")
def list_conversations(user: User = Depends(identity), db: Session = Depends(session)):
    rows = db.scalars(select(Conversation).where(Conversation.owner_id == user.id).order_by(Conversation.created_at.desc()).limit(50)).all()
    draft_ids = [row.draft_id for row in rows if row.draft_id]
    case_by_draft = {case.draft_id: case.id for case in db.scalars(select(Case).where(Case.draft_id.in_(draft_ids))).all()} if draft_ids else {}
    return [{"id": row.id, "language": row.language, "draft_id": row.draft_id, "case_id": case_by_draft.get(row.draft_id), "revision": row.state.get("_workflow_revision", 0), "pending": row.state.get("pending"), "question": row.state.get("question"), "status": row.state.get("status", "ACTIVE")} for row in rows]

@app.get("/api/v1/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    c = own_conversation(conversation_id, user, db)
    messages = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == c.id).order_by(ConversationMessage.created_at, ConversationMessage.id)).all()
    case_id = db.scalar(select(Case.id).where(Case.draft_id == c.draft_id)) if c.draft_id else None
    return {"id": c.id, "mode": "text", "language": c.language, "state": attach_intake_context(c.state, user.id, db), "revision": c.state.get("_workflow_revision", 0), "draft_id": c.draft_id, "case_id": case_id, "clarification": current_clarification(c.state), "messages": [{"role": m.role, "content": m.content} for m in messages]}

@app.get("/api/v1/conversations/{conversation_id}/state")
def get_conversation_state(conversation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    c = own_conversation(conversation_id, user, db)
    case_id = db.scalar(select(Case.id).where(Case.draft_id == c.draft_id)) if c.draft_id else None
    return conversation_state_resource(c, case_id=case_id, memory=load_personal_memory(user.id, db))

@app.post("/api/v1/conversations/{conversation_id}/cancel")
def cancel_conversation(conversation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    conversation = own_conversation(conversation_id, user, db, lock=True)
    if conversation.draft_id:
        raise HTTPException(409, "Intake is complete; edit or cancel the complaint draft instead")
    state = dict(conversation.state) if isinstance(conversation.state, dict) else {}
    if state.get("status") != "CANCELLED":
        revision = state.get("_workflow_revision", 0) + 1
        state.update({"status": "CANCELLED", "pending": "cancelled", "question": "This report intake was cancelled.", "_workflow_revision": revision, "cancelled_at": datetime.now(timezone.utc).isoformat()})
        conversation.state = state
        db.execute(update(VoiceSession).where(VoiceSession.conversation_id == conversation.id, VoiceSession.status == "CONNECTED").values(status="CLOSED"))
        db.add(ConversationMessage(conversation_id=conversation.id, role="assistant", content=state["question"]))
        record_domain_event(db, "conversation.cancelled", conversation.id, revision=revision)
        db.commit()
    return {"id": conversation.id, "mode": "text", "state": attach_intake_context(conversation.state, user.id, db), "revision": conversation.state.get("_workflow_revision", 0), "cancelled": True}

@app.delete("/api/v1/conversations/{conversation_id}", status_code=202)
def delete_conversation(conversation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    previous = db.scalar(select(ConversationDeletion).where(ConversationDeletion.conversation_id == conversation_id, ConversationDeletion.owner_id == user.id))
    if previous: return {"job_id": previous.id, "status": previous.status, "conversation_deleted": True}
    c = own_conversation(conversation_id, user, db, lock=True)
    voice_ids = select(VoiceSession.id).where(VoiceSession.conversation_id == c.id)
    db.execute(delete(VoiceTurn).where(VoiceTurn.session_id.in_(voice_ids)))
    db.execute(delete(VoiceSession).where(VoiceSession.conversation_id == c.id))
    db.execute(delete(ConversationTurn).where(ConversationTurn.conversation_id == c.id))
    db.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id == c.id))
    job = ConversationDeletion(owner_id=user.id, conversation_id=c.id, status="PENDING")
    db.add(job); db.delete(c); db.commit()
    return {"job_id": job.id, "status": job.status, "conversation_deleted": True}

@app.get("/api/v1/conversation-deletions/{job_id}")
def conversation_deletion_status(job_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    job = db.scalar(select(ConversationDeletion).where(ConversationDeletion.id == job_id, ConversationDeletion.owner_id == user.id))
    if not job: raise HTTPException(404, "Deletion job not found")
    return {"job_id": job.id, "status": job.status, "conversation_deleted": True, "completed_at": job.completed_at, "attempt_count": job.attempt_count, "last_error_code": job.last_error_code}

@app.post("/api/v1/conversation-deletions/{job_id}/retry")
def retry_conversation_deletion(job_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    try:
        job = cleanup_job(db, job_id, owner_id=user.id)
    except Exception as exc:
        db.rollback()
        try:
            record_failure(db, job_id, owner_id=user.id)
        except Exception:
            db.rollback()
        raise HTTPException(503, "Checkpoint cleanup is temporarily unavailable") from exc
    if not job: raise HTTPException(404, "Deletion job not found")
    return {"job_id": job.id, "status": job.status, "conversation_deleted": True, "completed_at": job.completed_at, "attempt_count": job.attempt_count, "last_error_code": job.last_error_code}

def with_live_intake_context(result: dict, user: User, db: Session) -> dict:
    output = dict(result)
    if isinstance(output.get("state"), dict):
        output["state"] = attach_intake_context(output["state"], user.id, db)
    return output

@app.post("/api/v1/conversations/{conversation_id}/messages")
def conversation_message(conversation_id: str, body: MessageInput, idempotency_key: str = Header(min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    c = own_conversation(conversation_id, user, db, lock=True)
    request_hash = digest(f"{body.expected_revision}:{body.content}")
    existing = db.scalar(select(ConversationTurn).where(ConversationTurn.conversation_id == c.id, ConversationTurn.idempotency_key == idempotency_key))
    if existing:
        if existing.request_hash != request_hash: raise HTTPException(409, "Idempotency key reused with different input")
        return with_live_intake_context(existing.result, user, db)
    require_active_conversation(c)
    if c.state.get("_workflow_revision", 0) != body.expected_revision:
        raise HTTPException(409, "Conversation changed; reload before answering")
    result = advance_conversation(c, body.content, user, db)
    db.add(ConversationTurn(conversation_id=c.id, idempotency_key=idempotency_key, request_hash=request_hash, result=result))
    db.commit()
    return with_live_intake_context(result, user, db)

def advance_conversation(c: Conversation, content: str, user: User, db: Session) -> dict:
    require_active_conversation(c)
    if c.draft_id: raise HTTPException(409, "Intake is complete; edit the complaint draft instead")
    previous = dict(c.state)
    pending = previous.get("pending")
    if pending not in {"category", "description", "location"}: raise HTTPException(409, "Conversation is not accepting input")
    value = content.strip()
    if not value: raise HTTPException(422, "Message cannot be blank")
    if pending == "location" and len(value) > 500: raise HTTPException(422, "Location is too long")
    if pending == "category":
        code = value.lower().replace(" ", "_")[:64]
        if code in CATEGORIES:
            previous["category"] = code
            previous.pop("category_inferred", None)
        else:
            # A free-text first message is kept: infer the category when the keyword table
            # matches, and keep a long enough sentence as the description either way.
            inferred = infer_category(value)
            if inferred:
                previous["category"] = inferred
                previous["category_inferred"] = True
            else:
                previous["category"] = code
            if len(value) >= 10 and not previous.get("description"):
                previous["description"] = value
            heard = infer_location(value)
            if heard and not previous.get("location"):
                previous["heard_location"] = heard
    else:
        previous[pending] = value
        if pending == "location":
            previous.pop("heard_location", None)
        elif not previous.get("location") and (heard := infer_location(value)):
            previous["heard_location"] = heard
    state = advance(previous)
    state.update(resume_clarification(c.id, dict(c.state), state))
    c.state = state
    db.add(ConversationMessage(conversation_id=c.id, role="user", content=content))
    db.add(ConversationMessage(conversation_id=c.id, role="assistant", content=state["question"]))
    if state["pending"] == "review":
        d = Draft(owner_id=user.id, category=state["category"], description=state["description"], location=state["location"], routing_preview=evaluate_routing(state["category"], state["description"]))
        db.add(d); db.flush(); c.draft_id = d.id
    record_domain_event(db, "conversation.turn", c.id, revision=state["_workflow_revision"], pending=state.get("pending"), draft_id=c.draft_id)
    return {"id": c.id, "mode": "text", "state": c.state, "revision": c.state["_workflow_revision"], "draft_id": c.draft_id}

@app.get("/api/v1/conversations/{conversation_id}/events")
def conversation_events(conversation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    conversation = own_conversation(conversation_id, user, db)
    rows = db.scalars(select(OutboxEvent).where(OutboxEvent.aggregate_id == conversation.id, OutboxEvent.event_type.in_(("conversation.turn", "conversation.cancelled"))).order_by(OutboxEvent.created_at, OutboxEvent.id)).all()
    return [{"id": row.id, "event_type": row.event_type, "payload": row.payload, "created_at": row.created_at} for row in rows]

@app.post("/api/v1/voice/sessions", status_code=201)
def start_voice_session(body: VoiceStart, user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    if body.mode in {"deepgram", "wispr_flow"}:
        if body.mode == "deepgram" and not deepgram_configured(): raise HTTPException(503, "Deepgram voice is not configured")
        if body.mode == "wispr_flow" and not wispr_flow_configured(): raise HTTPException(503, "Wispr Flow voice is not configured")
        require_consent(user.id, "MICROPHONE_PROCESSING", db)
        require_consent(user.id, "EXTERNAL_SPEECH_PROCESSING", db)
    c = own_conversation(body.conversation_id, user, db, lock=True)
    require_active_conversation(c)
    if c.draft_id: raise HTTPException(409, "Intake is complete")
    voice = VoiceSession(owner_id=user.id, conversation_id=c.id, mode=body.mode, status="CONNECTED", expires_at=int(time.time()) + 1800)
    db.add(voice); db.commit()
    return {"id": voice.id, "conversation_id": c.id, "mode": voice.mode, "status": voice.status, "expires_at": voice.expires_at, "audio_processed": voice.mode in {"deepgram", "wispr_flow"}}

def own_voice_session(session_id: str, user: User, db: Session, lock: bool = False) -> VoiceSession:
    query = select(VoiceSession).where(VoiceSession.id == session_id, VoiceSession.owner_id == user.id)
    if lock: query = query.with_for_update()
    voice = db.scalar(query)
    if not voice: raise HTTPException(404, "Voice session not found")
    return voice

def transcribe_provider_audio(provider: str, audio: bytes, content_type: str | None, user: User, conversation_id: str | None = None, language: str | None = None) -> tuple[str, dict]:
    if provider == "deepgram":
        transcript = transcribe_audio(audio, content_type, language=language)
        return transcript.transcript, {"provider": "deepgram", "model": transcript.model, "confidence": transcript.confidence, "request_id": transcript.request_id}
    if provider == "wispr_flow":
        if not is_wav(audio): raise HTTPException(415, "Wispr Flow needs WAV audio")
        transcript = transcribe_wispr_audio(audio, user_id=user.id, conversation_id=conversation_id, language=language)
        return transcript.transcript, {"provider": "wispr_flow", "model": transcript.model, "request_id": transcript.request_id, "detected_language": transcript.detected_language, "total_time_ms": transcript.total_time_ms}
    raise HTTPException(409, "This voice session does not process audio")

def default_voice_provider() -> str | None:
    requested = os.getenv("VOICE_TRANSCRIPTION_PROVIDER", "").strip()
    if requested:
        return requested
    if deepgram_configured():
        return "deepgram"
    if wispr_flow_configured():
        return "wispr_flow"
    return None

@app.get("/api/v1/voice/sessions/{session_id}")
def get_voice_session(session_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    voice = own_voice_session(session_id, user, db)
    status = "EXPIRED" if voice.status == "CONNECTED" and voice.expires_at <= int(time.time()) else voice.status
    return {"id": voice.id, "conversation_id": voice.conversation_id, "mode": voice.mode, "status": status, "expires_at": voice.expires_at, "audio_processed": voice.mode in {"deepgram", "wispr_flow"}}

@app.post("/api/v1/voice/sessions/{session_id}/turns")
def simulated_turn(session_id: str, body: SimulatedTurn, user: User = Depends(identity), db: Session = Depends(session)):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    voice = own_voice_session(session_id, user, db, lock=True)
    if voice.mode != "simulation": raise HTTPException(409, "This voice session expects audio turns")
    if voice.status != "CONNECTED" or voice.expires_at <= int(time.time()): raise HTTPException(409, "Voice session is closed or expired")
    if not body.is_final:
        return {"mode": "simulation", "is_final": False, "processed": False, "audio_processed": False}
    turn_id = str(body.turn_id)
    transcript_hash = digest(body.transcript)
    existing = db.scalar(select(VoiceTurn).where(VoiceTurn.session_id == voice.id, VoiceTurn.turn_id == turn_id))
    if existing:
        if existing.transcript_hash != transcript_hash or (existing.expected_revision is not None and existing.expected_revision != body.expected_revision):
            raise HTTPException(409, "Turn identifier reused with different input")
        return with_live_intake_context(existing.result, user, db)
    conversation = own_conversation(voice.conversation_id, user, db, lock=True)
    require_active_conversation(conversation)
    if conversation.state.get("_workflow_revision", 0) != body.expected_revision:
        raise HTTPException(409, "Conversation changed; reload before answering")
    result = advance_conversation(conversation, body.transcript, user, db)
    result.update({"mode": "simulation", "turn_id": turn_id, "is_final": True, "processed": True, "audio_processed": False})
    db.add(VoiceTurn(session_id=voice.id, turn_id=turn_id, transcript_hash=transcript_hash, expected_revision=body.expected_revision, result=result))
    db.commit()
    return with_live_intake_context(result, user, db)

@app.post("/api/v1/voice/sessions/{session_id}/audio-turns")
def provider_audio_turn(session_id: str, turn_id: UUID = Form(...), expected_revision: int = Form(..., ge=0), audio: UploadFile = File(...), user: User = Depends(identity), db: Session = Depends(session)):
    audio_bytes = audio.file.read(voice_audio_max_bytes() + 1)
    if not audio_bytes: raise HTTPException(422, "Audio is required")
    if len(audio_bytes) > voice_audio_max_bytes(): raise HTTPException(413, "Audio is too large")
    turn_key = str(turn_id)

    db.scalar(select(User).where(User.id == user.id).with_for_update())
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    require_consent(user.id, "MICROPHONE_PROCESSING", db)
    require_consent(user.id, "EXTERNAL_SPEECH_PROCESSING", db)
    voice = own_voice_session(session_id, user, db, lock=True)
    if voice.mode not in {"deepgram", "wispr_flow"}: raise HTTPException(409, "This voice session does not process audio")
    request_hash = digest(f"{voice.mode}-audio:{hashlib.sha256(audio_bytes).hexdigest()}:{audio.content_type or ''}")
    if voice.status != "CONNECTED" or voice.expires_at <= int(time.time()): raise HTTPException(409, "Voice session is closed or expired")
    provider_mode = voice.mode
    conversation_id = voice.conversation_id
    conversation = own_conversation(voice.conversation_id, user, db, lock=True)
    require_active_conversation(conversation)
    existing = db.scalar(select(VoiceTurn).where(VoiceTurn.session_id == voice.id, VoiceTurn.turn_id == turn_key))
    if existing:
        if existing.transcript_hash != request_hash or (existing.expected_revision is not None and existing.expected_revision != expected_revision):
            raise HTTPException(409, "Turn identifier reused with different input")
        return with_live_intake_context(existing.result, user, db)
    if conversation.state.get("_workflow_revision", 0) != expected_revision:
        raise HTTPException(409, "Conversation changed; reload before answering")
    spoken_language = conversation.language

    db.rollback()
    try:
        transcript_text, speech = transcribe_provider_audio(provider_mode, audio_bytes, audio.content_type, user, conversation_id, language=spoken_language)
    except (DeepgramUnavailable, WisprFlowUnavailable) as exc:
        raise HTTPException(503, "Voice transcription is temporarily unavailable") from exc

    db.scalar(select(User).where(User.id == user.id).with_for_update())
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    require_consent(user.id, "MICROPHONE_PROCESSING", db)
    require_consent(user.id, "EXTERNAL_SPEECH_PROCESSING", db)
    voice = own_voice_session(session_id, user, db, lock=True)
    if voice.mode not in {"deepgram", "wispr_flow"}: raise HTTPException(409, "This voice session does not process audio")
    if voice.status != "CONNECTED" or voice.expires_at <= int(time.time()): raise HTTPException(409, "Voice session is closed or expired")
    conversation = own_conversation(voice.conversation_id, user, db, lock=True)
    require_active_conversation(conversation)
    existing = db.scalar(select(VoiceTurn).where(VoiceTurn.session_id == voice.id, VoiceTurn.turn_id == turn_key))
    if existing:
        if existing.transcript_hash != request_hash or (existing.expected_revision is not None and existing.expected_revision != expected_revision):
            raise HTTPException(409, "Turn identifier reused with different input")
        return with_live_intake_context(existing.result, user, db)
    if conversation.state.get("_workflow_revision", 0) != expected_revision:
        raise HTTPException(409, "Conversation changed; reload before answering")
    result = advance_conversation(conversation, transcript_text, user, db)
    result.update({"mode": voice.mode, "turn_id": turn_key, "is_final": True, "processed": True, "audio_processed": True, "transcript": transcript_text, "speech": speech})
    db.add(VoiceTurn(session_id=voice.id, turn_id=turn_key, transcript_hash=request_hash, expected_revision=expected_revision, result=result))
    db.commit()
    return with_live_intake_context(result, user, db)

@app.post("/api/v1/voice/sessions/{session_id}/transcriptions")
def provider_transcription(session_id: str, audio: UploadFile = File(...), user: User = Depends(identity), db: Session = Depends(session)):
    audio_bytes = audio.file.read(voice_audio_max_bytes() + 1)
    if not audio_bytes: raise HTTPException(422, "Audio is required")
    if len(audio_bytes) > voice_audio_max_bytes(): raise HTTPException(413, "Audio is too large")
    require_consent(user.id, "CONVERSATION_STORAGE", db)
    require_consent(user.id, "MICROPHONE_PROCESSING", db)
    require_consent(user.id, "EXTERNAL_SPEECH_PROCESSING", db)
    voice = own_voice_session(session_id, user, db)
    if voice.mode not in {"deepgram", "wispr_flow"}: raise HTTPException(409, "This voice session does not process audio")
    if voice.status != "CONNECTED" or voice.expires_at <= int(time.time()): raise HTTPException(409, "Voice session is closed or expired")
    conversation_id = voice.conversation_id
    provider_mode = voice.mode
    conversation = own_conversation(conversation_id, user, db)
    require_active_conversation(conversation)
    spoken_language = conversation.language
    db.close()
    try:
        transcript_text, speech = transcribe_provider_audio(provider_mode, audio_bytes, audio.content_type, user, conversation_id, language=spoken_language)
    except (DeepgramUnavailable, WisprFlowUnavailable) as exc:
        raise HTTPException(503, "Voice transcription is temporarily unavailable") from exc
    return {"mode": provider_mode, "audio_processed": True, "transcript": transcript_text, "speech": speech}

@app.delete("/api/v1/voice/sessions/{session_id}", status_code=204)
def close_voice_session(session_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    voice = own_voice_session(session_id, user, db, lock=True)
    voice.status = "CLOSED"; db.commit()

@app.post("/api/v1/complaint-drafts", status_code=201)
def create_draft(body: DraftInput, user: User = Depends(identity), db: Session = Depends(session)):
    routing_preview = evaluate_routing(body.category, body.description)
    d = Draft(owner_id=user.id, routing_preview=routing_preview, **body.model_dump())
    db.add(d); db.commit()
    return {"id": d.id, "version": d.version, "routing": routing_preview["tasks"], "routing_mode": routing_preview["mode"], "routing_preview": routing_preview}

@app.get("/api/v1/complaint-drafts/{draft_id}")
def get_draft(draft_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    d = draft_owned(draft_id, user, db)
    evidence = db.scalars(select(Evidence).where(Evidence.draft_id == d.id)).all()
    return {"id": d.id, "category": d.category, "description": d.description, "location": d.location, "latitude": d.latitude, "longitude": d.longitude, "location_source": d.location_source, "location_uncertainty_m": d.location_uncertainty_m, "public_issue": d.public_issue, "version": d.version, "confirmed_version": d.confirmed_version, "routing_preview": d.routing_preview, "evidence_ids": [e.id for e in evidence]}

@app.post("/api/v1/routing/evaluate")
def routing_evaluate(body: DraftInput, user: User = Depends(identity)):
    return evaluate_routing(body.category, body.description)

@app.get("/api/v1/routing/rules")
def routing_rules(user: User = Depends(identity)):
    return published_rules()

@app.get("/api/v1/agencies")
def agencies(user: User = Depends(identity)):
    return published_agencies()

def require_current_routing(d: Draft):
    current = evaluate_routing(d.category, d.description)
    if not d.routing_preview or d.routing_preview.get("rules_hash") != current["rules_hash"]:
        raise HTTPException(409, "Routing rules changed or preview is missing; edit and review the draft again")

def require_map_point(d: Draft):
    if d.latitude is None or d.longitude is None or d.location_source not in {"user_selected", "gps", "geocoder", "manual"}:
        raise HTTPException(422, "A map point with latitude, longitude and location source is required before confirmation")

@app.get("/api/v1/issues/geojson")
def public_issue_geojson(limit: int = Query(50, ge=1, le=100), cursor: UUID | None = None, user: User = Depends(identity), db: Session = Depends(session)):
    query = select(Issue).where(Issue.public_issue.is_(True), Issue.latitude.is_not(None), Issue.longitude.is_not(None))
    if cursor is not None:
        query = query.where(Issue.id > str(cursor))
    issues = list(db.scalars(query.order_by(Issue.id).limit(limit + 1)))
    features = [{"type": "Feature", "id": issue.id, "geometry": {"type": "Point", "coordinates": [round(issue.longitude, 2), round(issue.latitude, 2)]}, "properties": {"category": issue.category, "location_precision": "coarse_grid", "location_uncertainty_m": max(issue.location_uncertainty_m or 0, 1000)}} for issue in issues[:limit]]
    return {"type": "FeatureCollection", "features": features, "next_cursor": issues[limit - 1].id if len(issues) > limit else None, "limitations": ["Only explicitly public reports are included.", "Coordinates are rounded to a 0.01 degree grid and may not identify the actual site.", "Pages are live views, not a consistent snapshot."]}

@app.get("/api/v1/complaint-drafts/{draft_id}/related-issues")
def related_issues(draft_id: str, radius_m: int = 300, user: User = Depends(identity), db: Session = Depends(session)):
    draft = draft_owned(draft_id, user, db)
    if not 1 <= radius_m <= 5000: raise HTTPException(422, "Radius must be between 1 and 5000 metres")
    if draft.latitude is None: raise HTTPException(422, "Draft coordinates are required")
    text_allowed = latest_consent(user.id, "EXTERNAL_LANGUAGE_MODEL_PROCESSING", db)
    image_allowed = latest_consent(user.id, "EXTERNAL_IMAGE_PROCESSING", db)
    return related_with_semantics(db, user, draft, radius_m, text_allowed=bool(text_allowed and text_allowed.granted), image_allowed=bool(image_allowed and image_allowed.granted))

@app.get("/api/v1/issues/nearby")
def issues_nearby(latitude: float = Query(ge=-90, le=90), longitude: float = Query(ge=-180, le=180), radius_m: int = Query(300, ge=1, le=5000), user: User = Depends(identity), db: Session = Depends(session)):
    return nearby_candidates(db, user, latitude, longitude, radius_m)

@app.get("/api/v1/issues/{issue_id}")
def get_issue(issue_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return issue_view(visible_issue(issue_id, user, db), user, db)

@app.get("/api/v1/issues/{issue_id}/history")
def issue_history(issue_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return history_view(issue_id, user, db)

@app.get("/api/v1/issues/{issue_id}/recurrence")
def issue_recurrence(issue_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return recurrence_view(issue_id, user, db)

@app.post("/api/v1/issues/{issue_id}/links", status_code=201)
def confirm_issue_link(issue_id: str, body: IssueLinkInput, user: User = Depends(identity), db: Session = Depends(session)):
    if body.target_issue_id == issue_id: raise HTTPException(422, "An issue cannot be linked to itself")
    source_case = db.scalar(select(Case).where(Case.issue_id == issue_id, Case.owner_id == user.id))
    if not source_case or not db.get(Issue, issue_id): raise HTTPException(404, "Issue not found")
    target = db.get(Issue, body.target_issue_id)
    if not target or not (target.public_issue or exact_reader(target.id, user, db)): raise HTTPException(404, "Issue not found")
    left, right = sorted((issue_id, target.id))
    locked = list(db.scalars(select(Case).where(Case.issue_id.in_((left, right))).order_by(Case.issue_id).with_for_update()))
    if len(locked) != 2: raise HTTPException(404, "Issue not found")
    if db.scalar(select(IssueLink.id).where(IssueLink.left_issue_id == left, IssueLink.right_issue_id == right)): raise HTTPException(409, "Link already recorded")
    link = IssueLink(left_issue_id=left, right_issue_id=right, confirmed_from_issue_id=issue_id, confirmed_by=user.id, statement=body.statement)
    db.add(link)
    try:
        db.flush()  # assign link.id before the event and notice reference it
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Link already recorded")
    db.add(Event(case_id=source_case.id, actor_id=user.id, kind="issue.linked", detail="The citizen confirmed a link to another report. The reports were not merged.", subject_id=link.id))
    other = next(item for item in locked if item.issue_id != issue_id)
    if other.owner_id != user.id: enqueue_notice(db, "issue.linked", other.id, other.owner_id, link_id=link.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Link already recorded")
    return {"id": link.id, "issue_id": issue_id, "target_issue_id": target.id, "statement": link.statement, "merged": False, "sent": False}

def own_evidence(evidence_id: str, user: User, db: Session) -> Evidence:
    evidence = db.get(Evidence, evidence_id)
    if not evidence or evidence.owner_id != user.id: raise HTTPException(404, "Evidence not found")
    return evidence

def visible_evidence(evidence_id: str, user: User, db: Session) -> Evidence:
    evidence = db.get(Evidence, evidence_id)
    if not evidence: raise HTTPException(404, "Evidence not found")
    if evidence.owner_id == user.id: return evidence
    case = db.scalar(select(Case).where(Case.draft_id == evidence.draft_id))
    if not case: raise HTTPException(404, "Evidence not found")
    readable_case(case.id, user, db)
    return evidence

EVIDENCE_COMPARE_LIMITATIONS = [
    "This compares stored metadata only; no pixel matching or visual repair verification is performed.",
    "Physical resolution is not established by this comparison.",
    "A shared case does not prove the photographs show the same surface, angle, or time sequence.",
    "Nothing is sent to an authority.",
]

def evidence_reference_view(reference: EvidenceReference, user: User, db: Session) -> dict:
    if reference.source == "citizen_evidence":
        evidence = visible_evidence(reference.id, user, db)
        case_id = db.scalar(select(Case.id).where(Case.draft_id == evidence.draft_id))
        return {
            "source": reference.source,
            "id": evidence.id,
            "case_id": case_id,
            "draft_id": evidence.draft_id,
            "task_id": None,
            "media_type": evidence.media_type,
            "width": evidence.width,
            "height": evidence.height,
            "sha256": evidence.sha256,
            "capture": evidence.capture,
            "created_at": evidence.created_at,
            "resolution_assessment_id": None,
            "resolution_version": None,
        }
    evidence = db.get(TaskEvidence, reference.id)
    if not evidence: raise HTTPException(404, "Evidence not found")
    task = db.get(Task, evidence.task_id)
    if not task: raise HTTPException(404, "Evidence not found")
    case_visible(task.case_id, user, db)
    snapshot = db.get(ResolutionAssessment, evidence.resolution_assessment_id) if evidence.resolution_assessment_id else None
    return {
        "source": reference.source,
        "id": evidence.id,
        "case_id": task.case_id,
        "draft_id": None,
        "task_id": task.id,
        "media_type": evidence.media_type,
        "width": evidence.width,
        "height": evidence.height,
        "sha256": evidence.sha256,
        "capture": None,
        "created_at": evidence.created_at,
        "resolution_assessment_id": None if snapshot is None else snapshot.id,
        "resolution_version": None if snapshot is None else snapshot.version,
    }

@app.post("/api/v1/evidence", status_code=201)
def upload_evidence(draft_id: str = Form(), consent: bool = Form(), file: UploadFile = File(), user: User = Depends(identity), db: Session = Depends(session)):
    # Plain def: FastAPI runs this in the threadpool, so DB, PIL and S3 work stays off the event loop.
    if not consent: raise HTTPException(422, "Evidence storage consent is required")
    draft_owned(draft_id, user, db)
    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    capture = read_capture(raw)
    try:
        data, media_type, width, height, digest = sanitize_citizen_evidence(raw, file.content_type)
    except InvalidImage as exc:
        raise HTTPException(422, str(exc)) from exc
    object_id = None
    try:
        if storage_mode() == "s3": object_id = stage_object(db, user.id, data, media_type, digest)
    except StorageUnavailable as exc:
        raise HTTPException(503, "Evidence storage is unavailable") from exc
    d = draft_owned(draft_id, user, db, lock=True)
    db.refresh(d)
    if db.scalar(select(Case.id).where(Case.draft_id == d.id)): raise HTTPException(409, "Draft already submitted")
    if object_id:
        try: activate_object(db, object_id, user.id)
        except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage is unavailable") from exc
    evidence = Evidence(draft_id=d.id, owner_id=user.id, data=None if object_id else data, storage_object_id=object_id, media_type=media_type, sha256=digest, width=width, height=height, capture=capture or None)
    db.add(evidence)
    apply_to_draft(d, capture)
    d.version += 1; d.confirmed_version = None
    db.commit()
    return {"id": evidence.id, "media_type": media_type, "width": width, "height": height, "sha256": digest, "draft_version": d.version, "capture": evidence.capture}

@app.get("/api/v1/evidence/{evidence_id}")
def get_evidence(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    e = visible_evidence(evidence_id, user, db)
    return {"id": e.id, "draft_id": e.draft_id, "media_type": e.media_type, "width": e.width, "height": e.height, "sha256": e.sha256, "capture": e.capture}

@app.post("/api/v1/evidence/compare")
def compare_evidence(body: EvidenceCompareInput, user: User = Depends(identity), db: Session = Depends(session)):
    before = evidence_reference_view(body.before, user, db)
    after = evidence_reference_view(body.after, user, db)
    same_case = before["case_id"] is not None and before["case_id"] == after["case_id"]
    return {
        "schema_version": 1,
        "before": before,
        "after": after,
        "same_case": same_case,
        "same_file": before["sha256"] == after["sha256"],
        "metadata_only": True,
        "image_pair": image_evidence(before["media_type"]) and image_evidence(after["media_type"]),
        "physical_resolution_established": False,
        "external_submission": False,
        "limitations": EVIDENCE_COMPARE_LIMITATIONS,
    }

@app.get("/api/v1/evidence/{evidence_id}/content")
def evidence_content(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return evidence_bytes_response(evidence_id, user, db, attachment=False)

@app.get("/api/v1/evidence/{evidence_id}/download")
def evidence_download(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return evidence_bytes_response(evidence_id, user, db, attachment=True)

def evidence_bytes_response(evidence_id: str, user: User, db: Session, *, attachment: bool) -> Response:
    e = visible_evidence(evidence_id, user, db)
    media_type, checksum = e.media_type, e.sha256
    try:
        descriptor = asset_descriptor(db, e)
        db.rollback()
        content = read_descriptor(descriptor)
    except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage is unavailable") from exc
    refreshed = visible_evidence(evidence_id, user, db)
    if refreshed.sha256 != checksum: raise HTTPException(409, "Evidence changed during retrieval")
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if attachment:
        extension = {"image/jpeg": "jpg", "image/png": "png", "application/pdf": "pdf", "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm"}.get(media_type, "bin")
        headers["Content-Disposition"] = f'attachment; filename="nagarsuno-evidence-{evidence_id}.{extension}"'
    return Response(content=content, media_type=media_type, headers=headers)

@app.post("/api/v1/evidence/{evidence_id}/analyze")
def analyze_evidence(evidence_id: str, body: VisionRequest | None = None, user: User = Depends(identity), db: Session = Depends(session)):
    e = own_evidence(evidence_id, user, db)
    if not image_evidence(e.media_type): raise HTTPException(409, "Only image evidence can be analyzed")
    request = body or VisionRequest()
    if request.provider == "gemini":
        if not request.share_with_google: raise HTTPException(403, "Explicit confirmation to share this image with Google is required")
        consent = require_consent(user.id, "EXTERNAL_IMAGE_PROCESSING", db)
        consent_id = consent.id
        if not gemini_configured(): raise HTTPException(503, "Gemini vision is not configured")
        media_type, width, height = e.media_type, e.width, e.height
        try:
            descriptor = asset_descriptor(db, e)
            db.rollback()
            image = read_descriptor(descriptor)
        except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage is unavailable") from exc
        current = require_consent(user.id, "EXTERNAL_IMAGE_PROCESSING", db)
        if current.id != consent_id: raise HTTPException(409, "Consent changed during analysis; result was not saved")
        own_evidence(evidence_id, user, db)
        db.rollback()  # Do not hold a database transaction during the provider request.
        try:
            result = GeminiVision().analyze(image, media_type)
        except VisionUnavailable:
            record_domain_event(db, "provider.degraded", evidence_id, provider="gemini", code="GEMINI_UNAVAILABLE")
            db.commit()
            raise HTTPException(503, "Gemini vision is unavailable; no classification was produced")
        current = require_consent(user.id, "EXTERNAL_IMAGE_PROCESSING", db)
        if current.id != consent_id: raise HTTPException(409, "Consent changed during analysis; result was not saved")
        e = own_evidence(evidence_id, user, db)
    else:
        result = assess_keyless(e.width, e.height)
    result = with_capture(result, e.capture)
    assessment = EvidenceAssessment(evidence_id=e.id, result=result)
    db.add(assessment); db.flush()
    record_analysis_event(db, e.id, assessment.id, result)
    db.commit()
    return {"id": assessment.id, **result}

@app.get("/api/v1/evidence/{evidence_id}/events")
def evidence_events(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    visible_evidence(evidence_id, user, db)
    rows = db.scalars(select(OutboxEvent).where(OutboxEvent.aggregate_id == evidence_id, OutboxEvent.event_type.in_(("evidence.analysis", "provider.degraded", "provider.recovered"))).order_by(OutboxEvent.created_at, OutboxEvent.id)).all()
    return [{"id": row.id, "event_type": row.event_type, "payload": row.payload, "created_at": row.created_at} for row in rows]

def job_response(job: ProcessingJob) -> dict:
    return {"id": job.id, "target_id": job.target_id, "job_type": job.job_type, "provider": job.provider, "status": job.status, "attempt_count": job.attempt_count, "started_at": job.started_at, "completed_at": job.completed_at, "result_reference": job.result_reference, "error_code": job.error_code}

def job_events_response(job: ProcessingJob) -> dict:
    events = [{
        "type": "job.queued",
        "status": "QUEUED",
        "created_at": job.created_at.isoformat(),
        "attempt_count": 0,
    }]
    if job.started_at is not None:
        events.append({
            "type": "job.started",
            "status": "RUNNING",
            "created_at": datetime.fromtimestamp(job.started_at, timezone.utc).isoformat(),
            "attempt_count": job.attempt_count,
        })
    if job.completed_at is not None:
        events.append({
            "type": f"job.{job.status.lower()}",
            "status": job.status,
            "created_at": datetime.fromtimestamp(job.completed_at, timezone.utc).isoformat(),
            "attempt_count": job.attempt_count,
            "result_reference": job.result_reference,
            "error_code": job.error_code,
        })
    return {"schema_version": 1, "job_id": job.id, "events": events, "ordered": True, "live_stream": False}

@app.post("/api/v1/evidence/{evidence_id}/analysis-jobs", status_code=202)
def create_image_job(evidence_id: str, body: VisionRequest, idempotency_key: str = Header(min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    evidence = own_evidence(evidence_id, user, db)
    if not image_evidence(evidence.media_type): raise HTTPException(409, "Only image evidence can be analyzed")
    request_hash = digest(f"image-analysis:v1:{evidence_id}:{body.provider}")
    existing = db.scalar(select(ProcessingJob).where(ProcessingJob.owner_id == user.id, ProcessingJob.idempotency_key == idempotency_key))
    if existing:
        if existing.request_hash != request_hash: raise HTTPException(409, "Idempotency key used for a different job")
        return job_response(existing)
    consent_id = None
    if body.provider == "gemini":
        if not body.share_with_google: raise HTTPException(403, "Explicit confirmation to share this image with Google is required")
        consent_id = require_consent(user.id, "EXTERNAL_IMAGE_PROCESSING", db).id
        if not gemini_configured(): raise HTTPException(503, "Gemini vision is not configured")
    job = ProcessingJob(owner_id=user.id, target_id=evidence_id, job_type="image_analysis", provider=body.provider, consent_id=consent_id, idempotency_key=idempotency_key, request_hash=request_hash, status="QUEUED", attempt_count=0)
    db.add(job)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(ProcessingJob).where(ProcessingJob.owner_id == user.id, ProcessingJob.idempotency_key == idempotency_key))
        if not existing: raise
        if existing.request_hash != request_hash: raise HTTPException(409, "Idempotency key used for a different job")
        return job_response(existing)
    return job_response(job)

@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.owner_id == user.id))
    if not job: raise HTTPException(404, "Job not found")
    return job_response(job)

@app.get("/api/v1/jobs/{job_id}/events")
def job_events(job_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.owner_id == user.id))
    if not job: raise HTTPException(404, "Job not found")
    return job_events_response(job)

@app.post("/api/v1/jobs/{job_id}/cancel")
def cancel_job(job_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.owner_id == user.id).with_for_update())
    if not job: raise HTTPException(404, "Job not found")
    if job.status == "CANCELLED": return job_response(job)
    if job.status != "QUEUED": raise HTTPException(409, "Only a queued job can be cancelled; an in-flight request cannot be recalled")
    job.status = "CANCELLED"; job.completed_at = int(time.time()); job.error_code = "USER_CANCELLED"
    db.commit()
    return job_response(job)

@app.get("/api/v1/evidence/{evidence_id}/assessment")
def evidence_assessment(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    visible_evidence(evidence_id, user, db)
    assessment = db.scalar(select(EvidenceAssessment).where(EvidenceAssessment.evidence_id == evidence_id).order_by(EvidenceAssessment.created_at.desc()).limit(1))
    if not assessment: raise HTTPException(404, "Assessment not found")
    return {"id": assessment.id, **assessment.result}

@app.get("/api/v1/evidence/{evidence_id}/assessments")
def list_evidence_assessments(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    visible_evidence(evidence_id, user, db)
    rows = db.scalars(select(EvidenceAssessment).where(EvidenceAssessment.evidence_id == evidence_id).order_by(EvidenceAssessment.created_at, EvidenceAssessment.id)).all()
    return [{"id": row.id, "created_at": row.created_at, **row.result} for row in rows]

@app.get("/api/v1/evidence/{evidence_id}/assessments/{assessment_id}")
def get_evidence_assessment(evidence_id: str, assessment_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    visible_evidence(evidence_id, user, db)
    assessment = db.scalar(select(EvidenceAssessment).where(EvidenceAssessment.id == assessment_id, EvidenceAssessment.evidence_id == evidence_id))
    if not assessment: raise HTTPException(404, "Assessment not found")
    return {"id": assessment.id, **assessment.result}

@app.delete("/api/v1/evidence/{evidence_id}", status_code=204)
def delete_evidence(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    e = own_evidence(evidence_id, user, db)
    draft = draft_owned(e.draft_id, user, db, lock=True)
    case = db.scalar(select(Case).where(Case.draft_id == draft.id))
    object_id = e.storage_object_id
    if object_id:
        try: schedule_deletion(db, object_id, user.id)
        except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage cleanup could not be scheduled") from exc
    for assessment in db.scalars(select(EvidenceAssessment).where(EvidenceAssessment.evidence_id == e.id)).all(): db.delete(assessment)
    # A removed photo must not keep matching other reports.
    db.execute(delete(PhotoDescription).where(PhotoDescription.evidence_id == e.id))
    db.execute(delete(EmbeddingRecord).where(EmbeddingRecord.source_type == "evidence", EmbeddingRecord.source_id == e.id))
    db.delete(e)
    if case:
        db.add(Event(case_id=case.id, actor_id=user.id, kind="evidence.deleted", detail="Citizen removed an evidence asset."))
    else:
        draft.version += 1; draft.confirmed_version = None
    db.commit()
    if object_id: return Response(status_code=204, headers={"X-Storage-Cleanup": "pending", "X-Storage-Deletion-Id": object_id})

@app.get("/api/v1/storage-deletions/{object_id}")
def storage_deletion_status(object_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    record = db.scalar(select(StoredObject).where(StoredObject.id == object_id, StoredObject.owner_id == user.id))
    if not record or record.state not in {"DELETE_PENDING", "VERIFY_PENDING", "DELETED"}: raise HTTPException(404, "Storage deletion not found")
    return {"id": record.id, "status": "COMPLETED" if record.state == "DELETED" else "PENDING", "last_attempt_at": record.last_attempt_at, "deleted_at": record.deleted_at, "limitations": ["Object-store versions, backups, replicas and previously shared copies are not removed by this operation."]}

@app.patch("/api/v1/complaint-drafts/{draft_id}")
def edit_draft(draft_id: str, body: DraftInput, user: User = Depends(identity), db: Session = Depends(session)):
    d = draft_owned(draft_id, user, db, lock=True)
    if db.scalar(select(Case.id).where(Case.draft_id == d.id)): raise HTTPException(409, "Draft already submitted")
    for key, value in body.model_dump().items(): setattr(d, key, value)
    d.routing_preview = evaluate_routing(d.category, d.description)
    d.version += 1; d.confirmed_version = None
    record_domain_event(db, "draft.updated", d.id, version=d.version)
    db.commit()
    return {"id": d.id, "version": d.version, "routing_preview": d.routing_preview}

@app.post("/api/v1/complaint-drafts/{draft_id}/confirm")
def confirm(draft_id: str, version: int, user: User = Depends(identity), db: Session = Depends(session)):
    d = draft_owned(draft_id, user, db, lock=True)
    if db.scalar(select(Case.id).where(Case.draft_id == d.id)): raise HTTPException(409, "Draft already submitted")
    if version != d.version: raise HTTPException(409, "Draft changed; review again")
    require_map_point(d)
    require_current_routing(d)
    d.confirmed_version = version
    record_domain_event(db, "draft.confirmed", d.id, version=version)
    db.commit()
    return {"id": d.id, "confirmed_version": version}

@app.get("/api/v1/complaint-drafts/{draft_id}/events")
def draft_events(draft_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    draft = draft_owned(draft_id, user, db)
    rows = db.scalars(select(OutboxEvent).where(OutboxEvent.aggregate_id == draft.id, OutboxEvent.event_type.in_(("draft.updated", "draft.confirmed"))).order_by(OutboxEvent.created_at, OutboxEvent.id)).all()
    return [{"id": row.id, "event_type": row.event_type, "payload": row.payload, "created_at": row.created_at} for row in rows]

@app.post("/api/v1/complaint-drafts/{draft_id}/approval-workflows", status_code=201)
def start_approval_workflow(draft_id: str, version: int, user: User = Depends(identity), db: Session = Depends(session)):
    d = draft_owned(draft_id, user, db, lock=True)
    if d.version != version: raise HTTPException(409, "Draft changed; review again")
    require_map_point(d)
    require_current_routing(d)
    if db.scalar(select(Case.id).where(Case.draft_id == d.id)): raise HTTPException(409, "Draft already submitted")
    workflow = ApprovalWorkflow(owner_id=user.id, draft_id=d.id, draft_version=d.version)
    db.add(workflow); db.flush()
    config = {"configurable": {"thread_id": workflow.id}, "recursion_limit": 8}
    with checkpoint_store() as saver:
        result = build_graph(saver).invoke({"draft_id": d.id, "draft_version": d.version}, config)
    db.commit()
    return {"workflow_id": workflow.id, "status": workflow.status, "interruption": result["__interrupt__"][0].value}

@app.get("/api/v1/approval-workflows/{workflow_id}")
def get_approval_workflow(workflow_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    workflow = db.scalar(select(ApprovalWorkflow).where(ApprovalWorkflow.id == workflow_id, ApprovalWorkflow.owner_id == user.id))
    if not workflow: raise HTTPException(404, "Workflow not found")
    d = draft_owned(workflow.draft_id, user, db)
    return {"workflow_id": workflow.id, "draft_id": d.id, "draft_version": workflow.draft_version, "current_draft_version": d.version, "status": workflow.status, "stale": d.version != workflow.draft_version, "allowed_actions": ["approve", "reject"] if workflow.status == "PENDING" and d.version == workflow.draft_version else []}

@app.post("/api/v1/approval-workflows/{workflow_id}/resume")
def resume_approval_workflow(workflow_id: str, body: WorkflowDecision, user: User = Depends(identity), db: Session = Depends(session)):
    workflow = db.scalar(select(ApprovalWorkflow).where(ApprovalWorkflow.id == workflow_id, ApprovalWorkflow.owner_id == user.id).with_for_update())
    if not workflow: raise HTTPException(404, "Workflow not found")
    d = draft_owned(workflow.draft_id, user, db, lock=True)
    if body.draft_version != workflow.draft_version or d.version != workflow.draft_version: raise HTTPException(409, "Draft changed; start a new approval")
    require_current_routing(d)
    if db.scalar(select(Case.id).where(Case.draft_id == d.id)): raise HTTPException(409, "Draft already submitted")
    if workflow.status != "PENDING":
        if workflow.status != body.action.upper(): raise HTTPException(409, "Workflow already completed with a different decision")
        if body.action == "approve" and d.confirmed_version != d.version: raise HTTPException(409, "Approval is no longer current")
        return {"workflow_id": workflow.id, "status": workflow.status, "draft_id": d.id, "draft_version": d.version}
    config = {"configurable": {"thread_id": workflow.id}, "recursion_limit": 8}
    with checkpoint_store() as saver:
        graph = build_graph(saver)
        snapshot = graph.get_state(config)
        if not snapshot.values: raise HTTPException(409, "Checkpoint not found")
        if snapshot.next:
            result = graph.invoke(Command(resume={"action": body.action, "draft_version": body.draft_version}), config)
        else:
            result = snapshot.values
        if result.get("decision") != body.action: raise HTTPException(409, "Checkpoint decision does not match this request")
    d.confirmed_version = d.version if body.action == "approve" else None
    workflow.status = body.action.upper()
    db.commit()
    return {"workflow_id": workflow.id, "status": workflow.status, "draft_id": d.id, "draft_version": d.version}

@app.post("/api/v1/cases", status_code=201)
def submit(body: Submit, idempotency_key: str = Header(min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    existing = db.scalar(select(Case).where(Case.owner_id == user.id, Case.idempotency_key == idempotency_key))
    if existing:
        if existing.draft_id != body.draft_id: raise HTTPException(409, "Idempotency key used for another draft")
        return {"id": existing.id, "status": existing.status, "external_submission": False}
    d = draft_owned(body.draft_id, user, db, lock=True)
    # A concurrent submission may have committed while this request waited for the draft lock.
    existing = db.scalar(select(Case).where(Case.owner_id == user.id, Case.idempotency_key == idempotency_key))
    if existing:
        if existing.draft_id != body.draft_id: raise HTTPException(409, "Idempotency key used for another draft")
        return {"id": existing.id, "status": existing.status, "external_submission": False}
    if d.confirmed_version != d.version: raise HTTPException(409, "Current draft requires confirmation")
    require_map_point(d)
    require_current_routing(d)
    if db.scalar(select(Case.id).where(Case.draft_id == d.id)): raise HTTPException(409, "Draft already submitted")
    same_as_case = None
    if body.same_as_issue_id:
        target = db.get(Issue, body.same_as_issue_id)
        same_as_case = case_for_issue(body.same_as_issue_id, db) if target else None
        if not target or not same_as_case or not (target.public_issue or exact_reader(target.id, user, db)): raise HTTPException(404, "Issue not found")
    try:
        issue = Issue(category=d.category, location=d.location, latitude=d.latitude, longitude=d.longitude, location_source=d.location_source, location_uncertainty_m=d.location_uncertainty_m, public_issue=d.public_issue)
        db.add(issue); db.flush()
        case = Case(owner_id=user.id, draft_id=d.id, issue_id=issue.id, idempotency_key=idempotency_key, description=d.description, routing_snapshot=d.routing_preview)
        db.add(case); db.flush()
        for item in d.routing_preview["tasks"]:
            db.add(Task(case_id=case.id, **item, status="BLOCKED_BY_DEPENDENCY" if item["depends_on"] else "READY"))
        db.add(Event(case_id=case.id, actor_id=user.id, kind="case.created", detail="Created internally; not sent to an authority."))
        enqueue_notice(db, "case.created", case.id, user.id)
        if same_as_case:
            left, right = sorted((issue.id, same_as_case.issue_id))
            link = IssueLink(left_issue_id=left, right_issue_id=right, confirmed_from_issue_id=issue.id, confirmed_by=user.id, statement=SAME_REPORT_STATEMENT)
            db.add(link); db.flush()
            db.add(Event(case_id=case.id, actor_id=user.id, kind="issue.linked", detail="The citizen said this is the same problem as an earlier report. The reports were not merged.", subject_id=link.id))
            if same_as_case.owner_id != user.id: enqueue_notice(db, "issue.linked", same_as_case.id, same_as_case.owner_id, link_id=link.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(Case).where(Case.owner_id == user.id, Case.idempotency_key == idempotency_key))
        if existing:
            if existing.draft_id != body.draft_id: raise HTTPException(409, "Idempotency key used for another draft")
            return {"id": existing.id, "status": existing.status, "external_submission": False}
        if db.scalar(select(Case.id).where(Case.draft_id == body.draft_id)):
            raise HTTPException(409, "Draft already submitted")
        raise
    return {"id": case.id, "status": case.status, "external_submission": False}

@app.get("/api/v1/cases")
def cases(user: User = Depends(identity), db: Session = Depends(session)):
    rows = db.scalars(select(Case).where(Case.owner_id == user.id).order_by(Case.created_at.desc()).limit(100)).all()
    issues = {issue.id: issue for issue in db.scalars(select(Issue).where(Issue.id.in_([row.issue_id for row in rows]))).all()} if rows else {}
    return [{"id": row.id, "status": row.status, "description": row.description, "category": issues[row.issue_id].category if row.issue_id in issues else None, "location": issues[row.issue_id].location if row.issue_id in issues else None, "latitude": issues[row.issue_id].latitude if row.issue_id in issues else None, "longitude": issues[row.issue_id].longitude if row.issue_id in issues else None} for row in rows]

@app.get("/api/v1/cases/overview")
def cases_overview(limit: int = Query(default=50, ge=1, le=100), user: User = Depends(identity), db: Session = Depends(session)):
    """Home-page summary in a fixed number of set-based queries, independent of the case count."""
    rows = list(db.scalars(visible_cases_query(user).order_by(Case.created_at.desc(), Case.id.desc()).limit(limit)).all())
    if not rows:
        return []
    case_ids = [row.id for row in rows]
    issues = {issue.id: issue for issue in db.scalars(select(Issue).where(Issue.id.in_({row.issue_id for row in rows}))).all()}
    tasks_by_case: dict[str, list[Task]] = {case_id: [] for case_id in case_ids}
    for task in db.scalars(select(Task).where(Task.case_id.in_(case_ids))).all():
        tasks_by_case[task.case_id].append(task)
    latest_version = select(ResolutionAssessment.case_id, func.max(ResolutionAssessment.version).label("version")).where(ResolutionAssessment.case_id.in_(case_ids)).group_by(ResolutionAssessment.case_id).subquery()
    assessments = {item.case_id: item for item in db.scalars(select(ResolutionAssessment).join(latest_version, (ResolutionAssessment.case_id == latest_version.c.case_id) & (ResolutionAssessment.version == latest_version.c.version))).all()}
    dossiers: dict[str, Escalation] = {}
    for dossier in db.scalars(select(Escalation).where(Escalation.case_id.in_(case_ids)).order_by(Escalation.created_at.desc(), Escalation.id.desc())).all():
        dossiers.setdefault(dossier.case_id, dossier)
    exports = set()
    if dossiers:
        exports = {(row.escalation_id, row.version, row.content_hash) for row in db.execute(select(EscalationExport.escalation_id, EscalationExport.version, EscalationExport.content_hash).where(EscalationExport.escalation_id.in_([d.id for d in dossiers.values()]))).all()}
    submitted: set[tuple[str, str | None]] = set()
    refused: set[str] = set()
    updated_at: dict[str, datetime] = {}
    for row in db.execute(select(Event.case_id, Event.kind, Event.subject_id).where(Event.case_id.in_(case_ids), Event.kind.in_(("escalation.submitted", "escalation.submission_refused")))).all():
        if row.kind == "escalation.submitted": submitted.add((row.case_id, row.subject_id))
        else: refused.add(row.case_id)
    for case_id, latest in db.execute(select(Event.case_id, func.max(Event.created_at)).where(Event.case_id.in_(case_ids)).group_by(Event.case_id)).all():
        if latest is not None:
            updated_at[case_id] = latest if latest.tzinfo is not None else latest.replace(tzinfo=timezone.utc)
    decisions: dict[str, dict] = {}
    for feedback, version in db.execute(select(CitizenFeedback, ResolutionAssessment.version).join(ResolutionAssessment, CitizenFeedback.assessment_id == ResolutionAssessment.id).where(CitizenFeedback.case_id.in_(case_ids)).order_by(CitizenFeedback.created_at.desc(), CitizenFeedback.id.desc())).all():
        decisions.setdefault(feedback.case_id, {"decision": feedback.decision, "comment": feedback.comment, "assessment_version": version, "created_at": feedback.created_at})
    output = []
    for c in rows:
        issue = issues.get(c.issue_id)
        dossier = dossiers.get(c.id)
        dimensions = dimensions_from(c, assessments.get(c.id), dossier, exported=bool(dossier and (dossier.id, dossier.version, escalation_hash(dossier)) in exports), submitted=bool(dossier and (c.id, dossier.id) in submitted), refused=c.id in refused)
        tasks = ordered_case_tasks(c, tasks_by_case[c.id])
        candidates = (c.routing_snapshot or {}).get("candidates") or []
        agencies = list(dict.fromkeys(item["agency"] for item in candidates if isinstance(item, dict) and isinstance(item.get("agency"), str)))
        latest = max(filter(None, (c.created_at, updated_at.get(c.id))))
        output.append({
            "id": c.id, "description": c.description, "category": issue.category if issue else None, "location": issue.location if issue else None,
            "status": c.status, "created_at": c.created_at, "updated_at": latest,
            "latitude": issue.latitude if issue else None, "longitude": issue.longitude if issue else None,
            "dimensions": dimensions,
            "open_tasks": [{"id": t.id, "key": t.key, "action": t.action, "agency": t.agency, "status": t.status, "depends_on": t.depends_on} for t in tasks if t.status not in OPEN_TASK_EXCLUDED],
            "agencies": agencies,
            "latest_decision": decisions.get(c.id),
            "next_step": next_step(c, dimensions, tasks),
        })
    return output

def case_dimensions(c: Case, db: Session) -> dict:
    assessment = db.scalar(select(ResolutionAssessment).where(ResolutionAssessment.case_id == c.id).order_by(ResolutionAssessment.version.desc()).limit(1))
    dossier = db.scalar(select(Escalation).where(Escalation.case_id == c.id).order_by(Escalation.created_at.desc(), Escalation.id.desc()).limit(1))
    exported = submitted = refused = False
    if dossier:
        exported = bool(db.scalar(select(EscalationExport.id).where(EscalationExport.escalation_id == dossier.id, EscalationExport.version == dossier.version, EscalationExport.content_hash == escalation_hash(dossier)).limit(1)))
        submitted = bool(db.scalar(select(Event.id).where(Event.case_id == c.id, Event.kind == "escalation.submitted", Event.subject_id == dossier.id).limit(1)))
        refused = bool(db.scalar(select(Event.id).where(Event.case_id == c.id, Event.kind == "escalation.submission_refused").limit(1)))
    return dimensions_from(c, assessment, dossier, exported=exported, submitted=submitted, refused=refused)

def dimensions_from(c: Case, assessment: ResolutionAssessment | None, dossier: Escalation | None, *, exported: bool, submitted: bool, refused: bool) -> dict:
    """Pure dimension derivation shared by case detail (per case) and the overview (set-based)."""
    evidence = "NOT_ASSESSED" if assessment is None else "PARTIAL" if assessment.checks.get("evidence_attached") else "MISSING"
    escalation = "NOT_STARTED"
    if dossier:
        escalation = "APPROVED" if dossier.approved and dossier.approved_version == dossier.version and dossier.approved_hash == escalation_hash(dossier) else "DRAFTED"
        if escalation == "APPROVED" and exported:
            escalation = "EXPORT_PREPARED"
        if submitted:
            escalation = "SUBMITTED"
        if escalation != "SUBMITTED" and refused:
            escalation = "SUBMISSION_REFUSED"
    cited = None
    manifest = dossier.source_manifest if dossier is not None else None
    cited_ids = manifest.get("assessment_ids") if isinstance(manifest, dict) else None
    if assessment is not None and isinstance(cited_ids, list):
        cited = assessment.id in cited_ids
    return {"lifecycle": c.lifecycle_status, "administrative_outcome": c.administrative_outcome, "evidence_assessment": evidence, "citizen_verification": c.citizen_verification, "escalation": escalation, "physical_resolution_established": False, "latest_check_cited": cited}

def visible_cases_query(user: User):
    """Citizen: own cases. Officer: own cases and cases with a task assigned to them. Admin: all."""
    if user.role == "admin":
        return select(Case)
    if user.role == "officer":
        return select(Case).where(or_(Case.owner_id == user.id, Case.id.in_(select(Task.case_id).where(Task.assigned_to == user.id))))
    return select(Case).where(Case.owner_id == user.id)

OPEN_TASK_EXCLUDED = ("COMPLETED", "CANCELLED")
WORK_STARTED = ("ACKNOWLEDGED", "IN_PROGRESS", "COMPLETED")

def next_step(c: Case, dimensions: dict, tasks: list[Task]) -> str:
    """Plain-language bucket shown to citizens; derived only from stored status fields."""
    if c.status == "CANCELLED" or c.lifecycle_status == "CANCELLED":
        return "CLOSED"
    if c.status == "RESOLVED" or c.lifecycle_status == "CLOSED":
        return "RESOLVED" if c.citizen_verification == "CONFIRMED" else "CLOSED"
    if c.status in {"DISPUTED", "ESCALATION_DRAFTED"} or dimensions["escalation"] != "NOT_STARTED":
        return "ESCALATED"
    if c.status == "AWAITING_CITIZEN_VERIFICATION":
        return "CHECK_THE_WORK"
    if c.lifecycle_status == "IN_PROGRESS" or any(task.assigned_to and task.status in WORK_STARTED for task in tasks):
        return "WORK_IN_PROGRESS"
    return "WAITING_FOR_OFFICER"

ANALYTICS_LIMITATIONS = [
    "Analytics are computed from stored NagarSuno rows the caller can already read.",
    "They are live views, not a consistent point-in-time snapshot.",
    "No neglect score, jurisdiction finding, recurrence inference, or physical-resolution finding is produced.",
]

def analytics_case_ids(user: User, db: Session) -> list[str]:
    if user.role == "admin":
        statement = select(Case.id)
    elif user.role == "officer":
        statement = select(Case.id).join(Task, Task.case_id == Case.id).where(Task.assigned_to == user.id).distinct()
    else:
        statement = select(Case.id).where(Case.owner_id == user.id)
    return list(db.scalars(statement.order_by(Case.id)))

def analytics_scope(user: User, case_ids: list[str]) -> dict:
    visibility = "all_cases" if user.role == "admin" else "assigned_cases" if user.role == "officer" else "owned_cases"
    return {"role": user.role, "visibility": visibility, "case_count": len(case_ids)}

def counted(rows) -> list[dict]:
    return [{"value": value, "count": count} for value, count in rows]

@app.get("/api/v1/analytics/overview")
def analytics_overview(user: User = Depends(identity), db: Session = Depends(session)):
    case_ids = analytics_case_ids(user, db)
    cases_count = len(case_ids)
    tasks_count = db.scalar(select(func.count()).select_from(Task).where(Task.case_id.in_(case_ids))) if case_ids else 0
    evidence_count = db.scalar(select(func.count()).select_from(Evidence).join(Case, Case.draft_id == Evidence.draft_id).where(Case.id.in_(case_ids))) if case_ids else 0
    work_evidence_count = db.scalar(select(func.count()).select_from(TaskEvidence).join(Task, TaskEvidence.task_id == Task.id).where(Task.case_id.in_(case_ids))) if case_ids else 0
    escalation_count = db.scalar(select(func.count()).select_from(Escalation).where(Escalation.case_id.in_(case_ids))) if case_ids else 0
    issue_link_count = db.scalar(select(func.count()).select_from(IssueLink).join(Case, Case.issue_id == IssueLink.confirmed_from_issue_id).where(Case.id.in_(case_ids))) if case_ids else 0
    return {"scope": analytics_scope(user, case_ids), "counts": {"cases": cases_count, "tasks": tasks_count or 0, "citizen_evidence": evidence_count or 0, "work_evidence": work_evidence_count or 0, "escalation_dossiers": escalation_count or 0, "confirmed_issue_links": issue_link_count or 0}, "limitations": ANALYTICS_LIMITATIONS}

@app.get("/api/v1/analytics/categories")
def analytics_categories(user: User = Depends(identity), db: Session = Depends(session)):
    case_ids = analytics_case_ids(user, db)
    rows = db.execute(select(Issue.category, func.count()).join(Case, Case.issue_id == Issue.id).where(Case.id.in_(case_ids)).group_by(Issue.category).order_by(Issue.category)).all() if case_ids else []
    return {"scope": analytics_scope(user, case_ids), "categories": counted(rows), "limitations": ANALYTICS_LIMITATIONS}

@app.get("/api/v1/analytics/dependencies")
def analytics_dependencies(user: User = Depends(identity), db: Session = Depends(session)):
    case_ids = analytics_case_ids(user, db)
    status_rows = db.execute(select(Task.status, func.count()).where(Task.case_id.in_(case_ids)).group_by(Task.status).order_by(Task.status)).all() if case_ids else []
    prerequisite_count = db.scalar(select(func.count()).select_from(Task).where(Task.case_id.in_(case_ids), Task.depends_on.is_not(None))) if case_ids else 0
    blocked_count = db.scalar(select(func.count()).select_from(Task).where(Task.case_id.in_(case_ids), Task.status == "BLOCKED_BY_DEPENDENCY")) if case_ids else 0
    routing = published_rules()
    return {"scope": analytics_scope(user, case_ids), "tasks_by_status": counted(status_rows), "dependency_edges": prerequisite_count or 0, "blocked_tasks": blocked_count or 0, "routing_mode": routing["mode"], "simulated": routing["mode"] == "simulated", "jurisdiction_verified": routing["jurisdiction_verified"], "limitations": ANALYTICS_LIMITATIONS}

@app.get("/api/v1/analytics/recurrence")
def analytics_recurrence(user: User = Depends(identity), db: Session = Depends(session)):
    case_ids = analytics_case_ids(user, db)
    issue_ids = list(db.scalars(select(Case.issue_id).where(Case.id.in_(case_ids)))) if case_ids else []
    rows = db.execute(select(Issue.category, func.count(IssueLink.id)).join(IssueLink, or_(IssueLink.left_issue_id == Issue.id, IssueLink.right_issue_id == Issue.id)).where(Issue.id.in_(issue_ids)).group_by(Issue.category).order_by(Issue.category)).all() if issue_ids else []
    return {"scope": analytics_scope(user, case_ids), "confirmed_links": counted(rows), "inferred_recurrence": False, "merged": False, "limitations": ANALYTICS_LIMITATIONS}

@app.get("/api/v1/analytics/neglect")
def analytics_neglect(user: User = Depends(identity), db: Session = Depends(session)):
    case_ids = analytics_case_ids(user, db)
    open_cases = db.scalars(select(Case).where(Case.id.in_(case_ids), Case.lifecycle_status.not_in(("CLOSED", "CANCELLED")))).all() if case_ids else []
    now_utc = datetime.now(timezone.utc)
    oldest_days = None
    if open_cases:
        created_values = [row.created_at if row.created_at.tzinfo is not None else row.created_at.replace(tzinfo=timezone.utc) for row in open_cases]
        oldest_days = max(max((now_utc - created_at).days, 0) for created_at in created_values)
    unassigned_tasks = db.scalar(select(func.count()).select_from(Task).where(Task.case_id.in_(case_ids), Task.assigned_to.is_(None))) if case_ids else 0
    awaiting_citizen = db.scalar(select(func.count()).select_from(Case).where(Case.id.in_(case_ids), Case.citizen_verification == "PENDING")) if case_ids else 0
    return {"scope": analytics_scope(user, case_ids), "score_available": False, "score": None, "stored_indicators": {"open_cases": len(open_cases), "oldest_open_case_age_days": oldest_days, "unassigned_tasks": unassigned_tasks or 0, "awaiting_citizen_verification": awaiting_citizen or 0}, "limitations": ANALYTICS_LIMITATIONS}

def ordered_case_tasks(case: Case, tasks: list[Task]) -> list[Task]:
    order = {item.get("key"): index for index, item in enumerate((case.routing_snapshot or {}).get("tasks") or []) if item.get("key")}
    return sorted(tasks, key=lambda task: (order.get(task.key, len(order)), task.id))

@app.get("/api/v1/cases/{case_id}")
def case_detail(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    c = readable_case(case_id, user, db)
    tasks = ordered_case_tasks(c, list(db.scalars(select(Task).where(Task.case_id == c.id)).all()))
    issue = db.get(Issue, c.issue_id)
    work = db.scalars(select(TaskEvidence).join(Task, TaskEvidence.task_id == Task.id).where(Task.case_id == c.id)).all()
    own_evidence_ids = [item.id for item in db.scalars(select(Evidence).where(Evidence.draft_id == c.draft_id)).all()]
    external_submission = bool(db.scalar(select(Event.id).where(Event.case_id == c.id, Event.kind == "escalation.submitted").limit(1)))
    return {"id": c.id, "status": c.status, "dimensions": case_dimensions(c, db), "description": c.description, "external_submission": external_submission, "draft_id": c.draft_id if c.owner_id == user.id else None, "evidence_ids": own_evidence_ids, "work_evidence": [{"id": item.id, "task_id": item.task_id, "description": item.description, "media_type": item.media_type, "width": item.width, "height": item.height} for item in work], "routing_snapshot": c.routing_snapshot, "issue": None if not issue else {"id": issue.id, "category": issue.category, "location": issue.location, "latitude": issue.latitude, "longitude": issue.longitude, "location_source": issue.location_source, "location_uncertainty_m": issue.location_uncertainty_m, "public_issue": issue.public_issue}, "tasks": [{"id": t.id, "key": t.key, "agency": t.agency, "action": t.action, "status": t.status, "depends_on": t.depends_on, "assigned_to": t.assigned_to} for t in tasks]}

@app.post("/api/v1/cases/{case_id}/map-point")
def attach_case_map_point(case_id: str, body: MapPointInput, user: User = Depends(identity), db: Session = Depends(session)):
    case = own_case(case_id, user, db, lock=True)
    issue = db.get(Issue, case.issue_id)
    if issue is None:
        raise HTTPException(404, "Issue not found")
    if issue.latitude is not None or issue.longitude is not None:
        raise HTTPException(409, "This complaint already has a map point")
    issue.latitude = body.latitude
    issue.longitude = body.longitude
    issue.location_source = body.location_source
    issue.location_uncertainty_m = body.location_uncertainty_m
    if case.draft_id:
        draft = db.get(Draft, case.draft_id)
        if draft is not None and draft.latitude is None and draft.longitude is None:
            draft.latitude = body.latitude
            draft.longitude = body.longitude
            draft.location_source = body.location_source
            draft.location_uncertainty_m = body.location_uncertainty_m
    db.add(Event(case_id=case.id, actor_id=user.id, kind="issue.map_point_added", detail="A map point was added to this complaint."))
    db.commit()
    return {
        "case_id": case.id,
        "issue_id": issue.id,
        "latitude": issue.latitude,
        "longitude": issue.longitude,
        "location_source": issue.location_source,
        "location_uncertainty_m": issue.location_uncertainty_m,
    }

@app.get("/api/v1/cases/{case_id}/dependencies")
def case_dependencies(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    case = readable_case(case_id, user, db)
    tasks = ordered_case_tasks(case, list(db.scalars(select(Task).where(Task.case_id == case.id)).all()))
    by_key = {task.key: task for task in tasks}
    routing_snapshot = case.routing_snapshot or {}
    routing_mode = routing_snapshot.get("mode", "unknown")
    return {"case_id": case.id, "routing_mode": routing_mode, "simulated": routing_mode == "simulated", "jurisdiction_verified": bool(routing_snapshot.get("jurisdiction_verified")), "tasks": [{"id": task.id, "key": task.key, "agency": task.agency, "action": task.action, "status": task.status, "depends_on": task.depends_on, "prerequisite_task_id": by_key[task.depends_on].id if task.depends_on in by_key else None, "blocked": task.status == "BLOCKED_BY_DEPENDENCY"} for task in tasks]}

@app.get("/api/v1/cases/{case_id}/timeline")
def timeline(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    readable_case(case_id, user, db)
    # Newest CASE_HISTORY_LIMIT events, returned oldest first (BE-13).
    rows = db.scalars(select(Event).where(Event.case_id == case_id).order_by(Event.created_at.desc(), Event.id.desc()).limit(CASE_HISTORY_LIMIT)).all()
    return [{"id": e.id, "kind": e.kind, "detail": e.detail, "subject_id": e.subject_id, "created_at": e.created_at} for e in reversed(rows)]

def case_stream_batch(credentials: HTTPAuthorizationCredentials, user_id: str, case_id: str) -> list[dict]:
    with SessionLocal() as db:
        user = identity(credentials, db)
        if user.id != user_id: raise HTTPException(401, "Invalid or expired session")
        readable_case(case_id, user, db)
        rows = db.scalars(select(Event).where(Event.case_id == case_id).order_by(Event.created_at.desc(), Event.id.desc()).limit(100)).all()
        return [{"schema_version": 1, "id": row.id, "type": row.kind, "case_id": row.case_id, "subject_id": row.subject_id, "created_at": row.created_at.isoformat()} for row in reversed(rows)]

@app.get("/api/v1/cases/{case_id}/events/stream")
def case_event_stream(case_id: str, credentials: HTTPAuthorizationCredentials = Depends(bearer), user: User = Depends(identity), db: Session = Depends(session)):
    readable_case(case_id, user, db)
    user_id = user.id
    db.close()
    async def events():
        deadline = time.monotonic() + STREAM_DURATION_SECONDS
        seen = set()
        while time.monotonic() < deadline:
            try:
                batch = await run_in_threadpool(case_stream_batch, credentials, user_id, case_id)
            except HTTPException as exc:
                if exc.status_code == 401 and access_token_expired(credentials): return
                name = "session.expired" if exc.status_code == 401 else "access.revoked"
                yield f'event: {name}\ndata: {{"schema_version":1}}\n\n'
                return
            new = [item for item in batch if item["id"] not in seen]
            for item in new:
                seen.add(item["id"])
                yield f'id: {item["id"]}\nevent: case.activity\ndata: {json.dumps(item, separators=(",", ":"))}\n\n'
            if not new: yield ': keep-alive\n\n'
            await asyncio.sleep(STREAM_POLL_SECONDS)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"})

def reviewed_assessment(c: Case, body: Feedback, db: Session, allowed: set[str]) -> ResolutionAssessment:
    if c.status == "CANCELLED" or c.lifecycle_status == "CANCELLED": raise HTTPException(409, "Case is closed")
    if c.status not in allowed: raise HTTPException(409, "No resolution awaiting verification")
    if not body.comment.strip(): raise HTTPException(422, "Comment cannot be blank")
    assessment = db.scalar(select(ResolutionAssessment).where(ResolutionAssessment.case_id == c.id).order_by(ResolutionAssessment.version.desc()).limit(1))
    if not assessment or assessment.version != body.assessment_version:
        raise HTTPException(409, "Assessment changed; review the latest resolution")
    return assessment

@app.get("/api/v1/cases/{case_id}/feedback")
def feedback_history(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    readable_case(case_id, user, db)
    rows = db.execute(select(CitizenFeedback, ResolutionAssessment.version).join(ResolutionAssessment, CitizenFeedback.assessment_id == ResolutionAssessment.id).where(CitizenFeedback.case_id == case_id).order_by(CitizenFeedback.created_at.desc(), CitizenFeedback.id.desc()).limit(CASE_HISTORY_LIMIT)).all()[::-1]
    return [{"id": feedback.id, "assessment_id": feedback.assessment_id, "assessment_version": version, "decision": feedback.decision, "comment": feedback.comment, "created_at": feedback.created_at} for feedback, version in rows]

@app.post("/api/v1/cases/{case_id}/dispute")
def dispute(case_id: str, body: Feedback, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    c = own_case(case_id, user, db, lock=True)
    request_hash = digest(json.dumps({"case_id": c.id, "comment": body.comment, "assessment_version": body.assessment_version}, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, c.id, user.id, "case.dispute", idempotency_key, request_hash)
    if replay is not None: return replay
    assessment = reviewed_assessment(c, body, db, {"AWAITING_CITIZEN_VERIFICATION", "RESOLVED"})
    db.add(CitizenFeedback(case_id=c.id, assessment_id=assessment.id, citizen_id=user.id, decision="DISPUTED", comment=body.comment))
    apply_dispute(c)
    db.add(Event(case_id=c.id, actor_id=user.id, kind="citizen.disputed", detail=body.comment))
    reassess(db, c)
    notify_assignees(db, "resolution.disputed", c.id, assessment_version=assessment.version)
    output = {"status": c.status}
    remember_operation(db, c.id, user.id, "case.dispute", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/cases/{case_id}/cancellation")
def cancel_case(case_id: str, body: ReasonInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    c = own_case(case_id, user, db, lock=True)
    if not body.reason.strip(): raise HTTPException(422, "Reason cannot be blank")
    request_hash = digest(json.dumps({"case_id": c.id, "reason": body.reason}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, c.id, user.id, "case.cancellation", idempotency_key, request_hash)
    if replay is not None: return replay
    tasks = list(db.scalars(select(Task).where(Task.case_id == c.id)).all())
    apply_cancellation(c, tasks)
    db.add(Event(case_id=c.id, actor_id=user.id, kind="case.cancelled", detail=body.reason))
    notify_assignees(db, "case.cancelled", c.id)
    reassess(db, c)
    output = {"status": c.status, "lifecycle": c.lifecycle_status}
    remember_operation(db, c.id, user.id, "case.cancellation", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/cases/{case_id}/official-responses")
def response(case_id: str, body: ResponseInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    c = assigned_case(case_id, user, db, lock=True)
    evidence_ids = set(body.evidence_ids)
    if len(evidence_ids) != len(body.evidence_ids): raise HTTPException(422, "Duplicate evidence references")
    request_hash = digest(json.dumps({"text": body.text, "evidence_ids": sorted(evidence_ids), "administrative_outcome": body.administrative_outcome}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    if idempotency_key is not None:
        existing = db.scalar(select(OfficialResponse).where(OfficialResponse.case_id == c.id, OfficialResponse.created_by == user.id, OfficialResponse.idempotency_key == idempotency_key))
        if existing:
            if existing.request_hash != request_hash: raise HTTPException(409, "Idempotency key reused with different input")
            return existing.result_snapshot
    evidence = db.scalars(select(TaskEvidence).join(Task, TaskEvidence.task_id == Task.id).where(Task.case_id == c.id, TaskEvidence.id.in_(evidence_ids))).all() if evidence_ids else []
    if len(evidence) != len(evidence_ids): raise HTTPException(404, "Evidence not found for this case")
    apply_response(c, body.administrative_outcome)
    original = OfficialResponse(case_id=c.id, text=body.text, administrative_outcome=c.administrative_outcome, has_evidence=bool(evidence), created_by=user.id, idempotency_key=idempotency_key, request_hash=request_hash if idempotency_key is not None else None)
    db.add(original); db.flush()
    for item in evidence: db.add(ResponseEvidence(response_id=original.id, evidence_id=item.id))
    db.add(Event(case_id=c.id, actor_id=user.id, kind="official.response", detail=body.text))
    snapshot = reassess(db, c, original)
    result = {"outcome": snapshot.outcome, "explanation": snapshot.explanation, "checks": snapshot.checks, "evidence_present": bool(evidence), "official_response": original.text, "version": snapshot.version}
    db.add(Event(case_id=c.id, actor_id=user.id, kind="resolution.assessed", detail=result["explanation"]))
    enqueue_notice(db, "resolution.verification.requested", c.id, c.owner_id, response_id=original.id, assessment_version=snapshot.version)
    output = {"response_id": original.id, "assessment": result, "status": c.status}
    if idempotency_key is not None: original.result_snapshot = output
    db.commit()
    return output

@app.post("/api/v1/tasks/{task_id}/evidence", status_code=201)
def upload_task_evidence(task_id: str, description: str = Form(min_length=1, max_length=1000), file: UploadFile = File(), user: User = Depends(identity), db: Session = Depends(session)):
    # Plain def: runs in the threadpool (see upload_evidence).
    assigned_task(task_id, user, db)
    if "\x00" in description: raise HTTPException(422, "Text must not contain NUL characters")
    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    try: data, media_type, width, height, digest_value = sanitize_image(raw)
    except InvalidImage as exc: raise HTTPException(422, str(exc)) from exc
    if not description.strip(): raise HTTPException(422, "Description cannot be blank")
    object_id = None
    try:
        if storage_mode() == "s3": object_id = stage_object(db, user.id, data, media_type, digest_value)
    except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage is unavailable") from exc
    # Recheck after reading the upload; access may have changed while receiving it.
    db.expire_all()
    task = assigned_task(task_id, user, db)
    case = assigned_case(task.case_id, user, db, lock=True)
    db.refresh(task)
    if user.role != "admin" and task.assigned_to != user.id and not claim_demo_task(task, user, db):
        raise HTTPException(404, "Task not found")
    if case.lifecycle_status in {"CLOSED", "CANCELLED"}: raise HTTPException(409, "Case is closed")
    if object_id:
        try: activate_object(db, object_id, user.id)
        except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage is unavailable") from exc
    evidence = TaskEvidence(task_id=task.id, uploader_id=user.id, data=None if object_id else data, storage_object_id=object_id, media_type=media_type, sha256=digest_value, width=width, height=height, description=description.strip())
    db.add(evidence); db.flush()
    db.add(Event(case_id=task.case_id, actor_id=user.id, kind="task.evidence_added", detail=f"Evidence {evidence.id}: {evidence.description}", subject_id=evidence.id))
    snapshot = reassess(db, case)
    evidence.resolution_assessment_id = None if snapshot is None else snapshot.id
    db.commit()
    return {"id": evidence.id, "task_id": task.id, "media_type": media_type, "sha256": digest_value, "description": evidence.description, "width": width, "height": height, "resolution_assessment_id": evidence.resolution_assessment_id, "resolution_version": None if snapshot is None else snapshot.version}

def case_visible(case_id: str, user: User, db: Session):
    case = db.get(Case, case_id)
    if case and case.owner_id == user.id: return case
    return assigned_case(case_id, user, db)

@app.get("/api/v1/task-evidence/{evidence_id}")
def get_task_evidence(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    evidence = db.get(TaskEvidence, evidence_id)
    if not evidence: raise HTTPException(404, "Evidence not found")
    task = db.get(Task, evidence.task_id)
    try: case_visible(task.case_id, user, db)
    except HTTPException: raise HTTPException(404, "Evidence not found")
    snapshot = db.get(ResolutionAssessment, evidence.resolution_assessment_id) if evidence.resolution_assessment_id else None
    return {"id": evidence.id, "task_id": task.id, "description": evidence.description, "media_type": evidence.media_type, "sha256": evidence.sha256, "width": evidence.width, "height": evidence.height, "resolution_assessment_id": None if snapshot is None else snapshot.id, "resolution_version": None if snapshot is None else snapshot.version}

@app.get("/api/v1/task-evidence/{evidence_id}/content")
def task_evidence_content(evidence_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    get_task_evidence(evidence_id, user, db)
    evidence = db.get(TaskEvidence, evidence_id)
    media_type, checksum = evidence.media_type, evidence.sha256
    try:
        descriptor = asset_descriptor(db, evidence)
        db.rollback()
        content = read_descriptor(descriptor)
    except StorageUnavailable as exc: raise HTTPException(503, "Evidence storage is unavailable") from exc
    get_task_evidence(evidence_id, user, db)
    if db.get(TaskEvidence, evidence_id).sha256 != checksum: raise HTTPException(409, "Evidence changed during retrieval")
    return Response(content=content, media_type=media_type, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/api/v1/officer/directory")
def officer_directory(user: User = Depends(identity), db: Session = Depends(session)):
    if user.role != "admin": raise HTTPException(403, "Administrator role required")
    return [{"id": row.id, "email": row.email, "role": row.role} for row in db.scalars(select(User).where(User.role == "officer").order_by(User.email)).all()]

def visible_task(task_id: str, user: User, db: Session) -> Task:
    task = db.get(Task, task_id)
    if not task: raise HTTPException(404, "Task not found")
    if user.role == "admin" or task.assigned_to == user.id: return task
    case = db.get(Case, task.case_id)
    if case and case.owner_id == user.id: return task
    if user.role == "officer" and user.is_demo and user.demo_group_id and task.assigned_to is None and case:
        owner = db.get(User, case.owner_id)
        if owner and owner.is_demo and owner.demo_group_id == user.demo_group_id:
            return task
    raise HTTPException(404, "Task not found")

def task_view(task: Task) -> dict:
    return {"id": task.id, "case_id": task.case_id, "key": task.key, "agency": task.agency, "action": task.action, "status": task.status, "depends_on": task.depends_on, "assigned_to": task.assigned_to, "blocked": task.status == "BLOCKED_BY_DEPENDENCY"}

@app.get("/api/v1/tasks/{task_id}")
def get_task(task_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return task_view(visible_task(task_id, user, db))

@app.get("/api/v1/officer/cases")
def officer_cases(user: User = Depends(identity), db: Session = Depends(session)):
    officer(user)
    if user.role == "admin":
        rows = db.scalars(select(Case).order_by(Case.created_at.desc()).limit(100)).all()
    else:
        assigned = select(Task.case_id).where(Task.assigned_to == user.id)
        if user.is_demo and user.demo_group_id:
            demo_unassigned = (
                select(Task.case_id)
                .join(Case, Case.id == Task.case_id)
                .join(User, User.id == Case.owner_id)
                .where(Task.assigned_to.is_(None), User.is_demo.is_(True), User.demo_group_id == user.demo_group_id)
            )
            rows = db.scalars(
                select(Case)
                .where(Case.id.in_(assigned.union(demo_unassigned)))
                .order_by(Case.created_at.desc())
                .limit(100)
            ).all()
        else:
            rows = db.scalars(select(Case).where(Case.id.in_(assigned)).order_by(Case.created_at.desc()).limit(100)).all()
    return [{"id": row.id, "status": row.status, "lifecycle": row.lifecycle_status, "external_submission": False} for row in rows]

@app.get("/api/v1/officer/tasks")
def officer_tasks(user: User = Depends(identity), db: Session = Depends(session)):
    officer(user)
    # Open work first, newest complaints first, stable within a case (BE-13).
    query = select(Task).join(Case, Case.id == Task.case_id).order_by(Task.status.in_(OPEN_TASK_EXCLUDED), Case.created_at.desc(), Task.case_id, Task.key)
    if user.role != "admin":
        if user.is_demo and user.demo_group_id:
            query = (
                query.join(User, User.id == Case.owner_id)
                .where(
                    or_(
                        Task.assigned_to == user.id,
                        (Task.assigned_to.is_(None)) & (User.is_demo.is_(True)) & (User.demo_group_id == user.demo_group_id),
                    )
                )
            )
        else:
            query = query.where(Task.assigned_to == user.id)
    return [{"id": t.id, "case_id": t.case_id, "agency": t.agency, "action": t.action, "status": t.status} for t in db.scalars(query.limit(100))]

@app.post("/api/v1/tasks/{task_id}/assign")
def assign_task(task_id: str, body: AssignmentInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    if user.role != "admin": raise HTTPException(403, "Administrator role required")
    task = db.get(Task, task_id); target = db.get(User, body.officer_id)
    if not task or not target or target.role != "officer": raise HTTPException(404, "Task or officer not found")
    case = db.scalar(select(Case).where(Case.id == task.case_id).with_for_update())
    db.refresh(task)
    if case.status == "CANCELLED" or case.lifecycle_status == "CANCELLED": raise HTTPException(409, "Case is closed")
    request_hash = digest(json.dumps({"task_id": task.id, "officer_id": target.id}, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, case.id, user.id, "task.assign", idempotency_key, request_hash)
    if replay is not None: return replay
    if task.assigned_to == target.id: raise HTTPException(409, "Officer is unchanged")
    previous = task.assigned_to
    task.assigned_to = target.id
    db.add(Event(case_id=task.case_id, actor_id=user.id, kind="task.assigned", detail="An administrator assigned this task to an officer.", subject_id=task.id))
    recipients = [target.id]
    if previous: recipients.append(previous)
    if case.owner_id != target.id: recipients.append(case.owner_id)
    for recipient_id in dict.fromkeys(recipients):
        enqueue_notice(db, "department.task.assigned", task.case_id, recipient_id, task_id=task.id)
    reassess(db, case)
    output = {"id": task.id, "assigned_to": target.id, "previous_assigned_to": previous, "status": task.status, "external_submission": False}
    remember_operation(db, case.id, user.id, "task.assign", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/tasks/{task_id}/acknowledge")
def acknowledge_task(task_id: str, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    task = assigned_task(task_id, user, db)
    case = assigned_case(task.case_id, user, db, lock=True)
    db.refresh(task)
    if user.role != "admin" and task.assigned_to != user.id and not claim_demo_task(task, user, db):
        raise HTTPException(404, "Task not found")
    request_hash = digest(json.dumps({"task_id": task.id}, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, case.id, user.id, "task.acknowledge", idempotency_key, request_hash)
    if replay is not None: return replay
    apply_acknowledgement(case, task)
    db.add(Event(case_id=case.id, actor_id=user.id, kind="task.acknowledged", detail="The assigned officer acknowledged this task.", subject_id=task.id))
    enqueue_notice(db, "department.task.acknowledged", case.id, case.owner_id, task_id=task.id)
    output = task_view(task)
    remember_operation(db, case.id, user.id, "task.acknowledge", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/tasks/{task_id}/actions")
def task_action(task_id: str, body: ActionInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    task = assigned_task(task_id, user, db)
    case = assigned_case(task.case_id, user, db, lock=True)
    db.refresh(task)
    if user.role != "admin" and task.assigned_to != user.id and not claim_demo_task(task, user, db):
        raise HTTPException(404, "Task not found")
    request_hash = digest(json.dumps({"task_id": task.id, "action": body.action, "complete": body.complete}, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, case.id, user.id, "task.action", idempotency_key, request_hash)
    if replay is not None: return replay
    apply_task_progress(case, task, body.complete)
    db.add(Event(case_id=task.case_id, actor_id=user.id, kind="task.action", detail=f"{task.action}: {body.action}", subject_id=task.id))
    if body.complete:
        dependents = db.scalars(select(Task).where(Task.case_id == task.case_id, Task.depends_on == task.key, Task.status == "BLOCKED_BY_DEPENDENCY")).all()
        for dependent in dependents: dependent.status = "READY"
    reassess(db, case)
    if body.complete:
        enqueue_notice(db, "department.task.completed", case.id, case.owner_id, task_id=task.id)
        seen = set()
        for dependent in dependents:
            for recipient_id in dict.fromkeys([case.owner_id, dependent.assigned_to] if dependent.assigned_to else [case.owner_id]):
                key = (recipient_id, dependent.id)
                if key in seen: continue
                seen.add(key)
                enqueue_notice(db, "department.task.unblocked", case.id, recipient_id, task_id=dependent.id)
    output = {"id": task.id, "status": task.status}
    remember_operation(db, case.id, user.id, "task.action", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/tasks/{task_id}/complete")
def complete_task(task_id: str, body: TaskCompletion, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    task = assigned_task(task_id, user, db)
    case = assigned_case(task.case_id, user, db, lock=True)
    db.refresh(task)
    if user.role != "admin" and task.assigned_to != user.id and not claim_demo_task(task, user, db):
        raise HTTPException(404, "Task not found")
    note = body.note.strip()
    if not note: raise HTTPException(422, "Note cannot be blank")
    request_hash = digest(json.dumps({"task_id": task.id, "note": note}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, case.id, user.id, "task.complete", idempotency_key, request_hash)
    if replay is not None: return replay
    apply_task_progress(case, task, True)
    db.add(Event(case_id=case.id, actor_id=user.id, kind="task.completed", detail=note, subject_id=task.id))
    dependents = db.scalars(select(Task).where(Task.case_id == task.case_id, Task.depends_on == task.key, Task.status == "BLOCKED_BY_DEPENDENCY")).all()
    for dependent in dependents: dependent.status = "READY"
    reassess(db, case)
    enqueue_notice(db, "department.task.completed", case.id, case.owner_id, task_id=task.id)
    seen = set()
    for dependent in dependents:
        for recipient_id in dict.fromkeys([case.owner_id, dependent.assigned_to] if dependent.assigned_to else [case.owner_id]):
            key = (recipient_id, dependent.id)
            if key in seen: continue
            seen.add(key)
            enqueue_notice(db, "department.task.unblocked", case.id, recipient_id, task_id=dependent.id)
    output = {"id": task.id, "status": task.status, "unblocked_task_ids": [item.id for item in dependents], "external_submission": False}
    remember_operation(db, case.id, user.id, "task.complete", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/tasks/{task_id}/agency")
def correct_task_agency(task_id: str, body: AgencyCorrection, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    task = assigned_task(task_id, user, db)
    case = assigned_case(task.case_id, user, db, lock=True)
    db.refresh(task)
    if user.role != "admin" and task.assigned_to != user.id and not claim_demo_task(task, user, db):
        raise HTTPException(404, "Task not found")
    agency = body.agency.strip()
    reason = body.reason.strip()
    if not agency or not reason: raise HTTPException(422, "Agency and reason are required")
    request_hash = digest(json.dumps({"task_id": task.id, "agency": agency, "reason": reason}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, case.id, user.id, "task.agency_correction", idempotency_key, request_hash)
    if replay is not None: return replay
    if case.status == "CANCELLED" or case.lifecycle_status == "CANCELLED" or task.status == "CANCELLED":
        raise HTTPException(409, "Case is closed")
    if task.agency == agency: raise HTTPException(409, "Agency is unchanged")
    previous = task.agency
    task.agency = agency
    snapshot = dict(case.routing_snapshot or {})
    corrections = list(snapshot.get("corrections") or [])
    corrections.append({"task_id": task.id, "task_key": task.key, "previous_agency": previous, "agency": agency, "reason": reason, "actor_id": user.id, "rules_hash": snapshot.get("rules_hash"), "jurisdiction_verified": False, "mode": "officer_correction"})
    snapshot["corrections"] = corrections
    snapshot["jurisdiction_verified"] = False
    case.routing_snapshot = snapshot
    db.add(Event(case_id=case.id, actor_id=user.id, kind="task.agency_corrected", detail=reason, subject_id=task.id))
    enqueue_notice(db, "department.task.agency_corrected", case.id, case.owner_id, task_id=task.id)
    output = {"id": task.id, "agency": task.agency, "previous_agency": previous, "jurisdiction_verified": False}
    remember_operation(db, case.id, user.id, "task.agency_correction", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/tasks/{task_id}/reopen")
def reopen_task(task_id: str, body: ReasonInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    task = assigned_task(task_id, user, db)
    case = assigned_case(task.case_id, user, db, lock=True)
    db.refresh(task)
    if user.role != "admin" and task.assigned_to != user.id and not claim_demo_task(task, user, db):
        raise HTTPException(404, "Task not found")
    if not body.reason.strip(): raise HTTPException(422, "Reason cannot be blank")
    request_hash = digest(json.dumps({"task_id": task.id, "reason": body.reason}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, case.id, user.id, "task.reopen", idempotency_key, request_hash)
    if replay is not None: return replay
    predecessor_incomplete = False
    if task.depends_on:
        predecessor = db.scalar(select(Task).where(Task.case_id == case.id, Task.key == task.depends_on))
        predecessor_incomplete = predecessor is None or predecessor.status != "COMPLETED"
    apply_task_reopen(case, task, predecessor_incomplete)
    blocked = block_unfinished_dependents(db, task)
    db.add(Event(case_id=case.id, actor_id=user.id, kind="task.reopened", detail=body.reason, subject_id=task.id))
    enqueue_notice(db, "department.task.reopened", case.id, case.owner_id, task_id=task.id)
    output = {"id": task.id, "status": task.status, "reblocked_task_ids": [item.id for item in blocked]}
    remember_operation(db, case.id, user.id, "task.reopen", idempotency_key, request_hash, output)
    reassess(db, case)
    db.commit()
    return output

@app.get("/api/v1/cases/{case_id}/resolution")
def resolution(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    case = readable_case(case_id, user, db)
    assessment = db.scalar(select(ResolutionAssessment).where(ResolutionAssessment.case_id == case_id).order_by(ResolutionAssessment.version.desc()).limit(1))
    if not assessment: raise HTTPException(404, "No resolution assessment")
    original = db.get(OfficialResponse, assessment.response_id)
    evidence_ids = db.scalars(select(ResponseEvidence.evidence_id).where(ResponseEvidence.response_id == original.id)).all()
    return {"outcome": assessment.outcome, "original_assessment": assessment.outcome, "version": assessment.version, "source_hash": assessment.source_hash, "rules_version": assessment.rules_version, "explanation": assessment.explanation, "official_response": original.text, "evidence_ids": evidence_ids, "checks_at_assessment": assessment.checks, "dimensions": case_dimensions(case, db)}

@app.get("/api/v1/cases/{case_id}/resolution/history")
def resolution_history(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    readable_case(case_id, user, db)
    rows = db.scalars(select(ResolutionAssessment).where(ResolutionAssessment.case_id == case_id).order_by(ResolutionAssessment.version)).all()
    response_ids = {row.response_id for row in rows if row.response_id}
    texts = {item.id: item.text for item in db.scalars(select(OfficialResponse).where(OfficialResponse.id.in_(response_ids))).all()} if response_ids else {}
    return [{"id": r.id, "version": r.version, "response_id": r.response_id, "official_response": texts.get(r.response_id), "outcome": r.outcome, "explanation": r.explanation, "checks": r.checks, "source_hash": r.source_hash, "rules_version": r.rules_version, "created_at": r.created_at} for r in rows]

@app.post("/api/v1/cases/{case_id}/feedback")
def confirm_resolution(case_id: str, body: Feedback, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    c = own_case(case_id, user, db, lock=True)
    request_hash = digest(json.dumps({"case_id": c.id, "comment": body.comment, "assessment_version": body.assessment_version}, sort_keys=True, separators=(",", ":")))
    replay = stored_operation(db, c.id, user.id, "case.confirmation", idempotency_key, request_hash)
    if replay is not None: return replay
    assessment = reviewed_assessment(c, body, db, {"AWAITING_CITIZEN_VERIFICATION"})
    db.add(CitizenFeedback(case_id=c.id, assessment_id=assessment.id, citizen_id=user.id, decision="CONFIRMED", comment=body.comment))
    apply_confirmation(c)
    db.add(Event(case_id=c.id, actor_id=user.id, kind="citizen.confirmed", detail=body.comment))
    reassess(db, c)
    notify_assignees(db, "resolution.citizen_confirmed", c.id, assessment_version=assessment.version)
    output = {"status": c.status}
    remember_operation(db, c.id, user.id, "case.confirmation", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.post("/api/v1/cases/{case_id}/escalations", status_code=201)
def escalation(case_id: str, idempotency_key: str = Header(min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    c = own_case(case_id, user, db, lock=True)
    existing = db.scalar(select(Escalation).where(Escalation.case_id == c.id, Escalation.creation_key == idempotency_key))
    if existing:
        return {"id": existing.id, "content": existing.content, "source_manifest": existing.source_manifest, "version": existing.version, "content_hash": escalation_hash(existing), "approved": bool(existing.approved and existing.approved_version == existing.version and existing.approved_hash == escalation_hash(existing)), "sent": False}
    if c.status != "DISPUTED": raise HTTPException(409, "Escalation requires a disputed case")
    events = db.scalars(select(Event).where(Event.case_id == c.id).order_by(Event.created_at, Event.id)).all()
    issue = db.get(Issue, c.issue_id)
    tasks = db.scalars(select(Task).where(Task.case_id == c.id)).all()
    assessments = db.scalars(select(ResolutionAssessment).where(ResolutionAssessment.case_id == c.id).order_by(ResolutionAssessment.created_at)).all()
    task_evidence = db.scalars(select(TaskEvidence).join(Task, TaskEvidence.task_id == Task.id).where(Task.case_id == c.id)).all()
    citizen_evidence = db.scalars(select(Evidence).where(Evidence.draft_id == c.draft_id)).all()
    routing_mode = (c.routing_snapshot or {}).get("mode", "unknown")
    content = f"Case: {c.id}\nIssue: {issue.category}\nLocation: {issue.location}\nComplaint: {c.description}\n\nRecorded history:\n" + "\n".join(f"{e.created_at.isoformat()} | event {e.id} | {e.kind} | {e.detail}" for e in events)
    content += f"\n\nDepartment tasks ({routing_mode} routing, review required):\n" + "\n".join(f"task {t.id} | {t.agency} | {t.action} | {t.status} | depends on: {t.depends_on or 'none'}" for t in tasks)
    content += "\n\nAssessments:\n" + ("\n".join(f"assessment {a.id} | response {a.response_id} | {a.outcome} | {a.explanation}" for a in assessments) or "No assessment recorded.")
    content += "\n\nEvidence references:\n" + ("\n".join([f"citizen evidence {e.id}" for e in citizen_evidence] + [f"task evidence {e.id} | task {e.task_id} | {e.description}" for e in task_evidence]) or "No evidence recorded.")
    content += "\n\nNo official destination or procedure is verified. This draft has not been sent."
    manifest = {"schema_version": 1, "case_id": c.id, "issue_ids": [issue.id], "event_ids": sorted(e.id for e in events), "task_ids": sorted(t.id for t in tasks), "assessment_ids": sorted(a.id for a in assessments), "response_ids": sorted({a.response_id for a in assessments}), "citizen_evidence_ids": sorted(e.id for e in citizen_evidence), "task_evidence_ids": sorted(e.id for e in task_evidence)}
    dossier = Escalation(case_id=c.id, owner_id=user.id, content=content, creation_key=idempotency_key, source_manifest=manifest)
    db.add(dossier); db.flush()  # assign dossier.id before the outbox payload references it
    c.status = "ESCALATION_DRAFTED"
    db.add(Event(case_id=c.id, actor_id=user.id, kind="escalation.drafted", detail="Draft created; not sent to any authority."))
    notify_assignees(db, "escalation.drafted", c.id, dossier_id=dossier.id)
    db.commit()
    return {"id": dossier.id, "content": dossier.content, "source_manifest": dossier.source_manifest, "version": dossier.version, "content_hash": escalation_hash(dossier), "approved": False, "sent": False}

def owned_escalation(escalation_id: str, user: User, db: Session, lock: bool = False) -> Escalation:
    query = select(Escalation).where(Escalation.id == escalation_id)
    if lock: query = query.with_for_update()
    dossier = db.scalar(query)
    if not dossier or dossier.owner_id != user.id: raise HTTPException(404, "Escalation not found")
    return dossier

@app.get("/api/v1/cases/{case_id}/escalations")
def case_escalations(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    case = own_case(case_id, user, db)
    rows = db.scalars(select(Escalation).where(Escalation.case_id == case.id, Escalation.owner_id == user.id).order_by(Escalation.created_at.desc())).all()
    sent_ids = set(db.scalars(select(Event.subject_id).where(Event.case_id == case.id, Event.kind == "escalation.submitted", Event.subject_id.is_not(None))).all())
    return [{"id": row.id, "version": row.version, "content_hash": escalation_hash(row), "approved": row.approved and row.approved_version == row.version and row.approved_hash == escalation_hash(row), "sent": row.id in sent_ids} for row in rows]

@app.get("/api/v1/escalations/{escalation_id}")
def get_escalation(escalation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    d = owned_escalation(escalation_id, user, db)
    sent = bool(db.scalar(select(Event.id).where(Event.case_id == d.case_id, Event.kind == "escalation.submitted", Event.subject_id == d.id).limit(1)))
    return {"id": d.id, "content": d.content, "source_manifest": d.source_manifest, "version": d.version, "content_hash": escalation_hash(d), "approved": d.approved and d.approved_version == d.version and d.approved_hash == escalation_hash(d), "sent": sent}

def prepare_escalation_export(escalation_id: str, user: User, db: Session, export_format: str, expected: tuple[int, str] | None = None) -> dict:
    d = owned_escalation(escalation_id, user, db, lock=True)
    content_hash = escalation_hash(d)
    if not d.approved or d.approved_version != d.version or d.approved_hash != content_hash: raise HTTPException(409, "Approve the current draft before exporting")
    if expected is not None and expected != (d.version, content_hash): raise HTTPException(409, "Dossier changed while preparing the export")
    submitted = db.scalar(select(Event).where(Event.case_id == d.case_id, Event.kind == "escalation.submitted", Event.subject_id == d.id).order_by(Event.created_at.desc(), Event.id.desc()).limit(1))
    output = {"schema_version": 1, "dossier_id": d.id, "version": d.version, "content_hash": content_hash, "content": d.content, "source_manifest": d.source_manifest, "external_submission": submitted is not None, "government_reference": submitted.detail if submitted else None}
    db.add(EscalationExport(escalation_id=d.id, actor_id=user.id, version=d.version, content_hash=content_hash, format=export_format))
    db.add(Event(case_id=d.case_id, actor_id=user.id, kind="escalation.export_prepared", detail=f"{export_format.upper()} export prepared for dossier {d.id}, version {d.version}; not sent to an authority."))
    db.scalar(select(Case).where(Case.id == d.case_id).with_for_update())
    notify_assignees(db, "escalation.exported", d.case_id, dossier_id=d.id, export_format=export_format)
    db.commit()
    return output

@app.post("/api/v1/escalations/{escalation_id}/export", response_class=PlainTextResponse)
def export_escalation(escalation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    output = prepare_escalation_export(escalation_id, user, db, "text")
    return PlainTextResponse(output["content"], headers={"Cache-Control": "private, no-store"})

@app.post("/api/v1/escalations/{escalation_id}/export.json")
def export_escalation_json(escalation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return JSONResponse(prepare_escalation_export(escalation_id, user, db, "json"), headers={"Cache-Control": "private, no-store"})

@app.post("/api/v1/escalations/{escalation_id}/export.pdf")
def export_escalation_pdf(escalation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    d = owned_escalation(escalation_id, user, db)
    content_hash = escalation_hash(d)
    if not d.approved or d.approved_version != d.version or d.approved_hash != content_hash: raise HTTPException(409, "Approve the current draft before exporting")
    snapshot = (d.content, d.id, d.version, content_hash)
    db.rollback()
    try:
        pdf = render_dossier_pdf(*snapshot)
    except (UnsupportedPDFText, PDFTextIntegrityError) as exc:
        raise HTTPException(422, f"Cannot safely render this dossier as PDF: {exc}") from exc
    except PDFRendererUnavailable as exc:
        raise HTTPException(503, "PDF rendering is unavailable") from exc
    prepare_escalation_export(escalation_id, user, db, "pdf", expected=(snapshot[2], snapshot[3]))
    return Response(content=pdf, media_type="application/pdf", headers={"Cache-Control": "private, no-store", "Content-Disposition": 'attachment; filename="nagarsuno-escalation.pdf"'})

def cited_ids(values: list[str]) -> list[str]:
    if len(values) != len(set(values)): raise HTTPException(422, "Duplicate source references")
    return sorted(values)

def require_case_sources(case: Case, requested: dict[str, list[str]], db: Session) -> None:
    available = {
        "issue_ids": {case.issue_id},
        "event_ids": set(db.scalars(select(Event.id).where(Event.case_id == case.id)).all()),
        "task_ids": set(db.scalars(select(Task.id).where(Task.case_id == case.id)).all()),
        "assessment_ids": set(db.scalars(select(ResolutionAssessment.id).where(ResolutionAssessment.case_id == case.id)).all()),
        "response_ids": set(db.scalars(select(OfficialResponse.id).where(OfficialResponse.case_id == case.id)).all()),
        "citizen_evidence_ids": set(db.scalars(select(Evidence.id).where(Evidence.draft_id == case.draft_id)).all()),
        "task_evidence_ids": set(db.scalars(select(TaskEvidence.id).join(Task, TaskEvidence.task_id == Task.id).where(Task.case_id == case.id)).all()),
    }
    for key, values in requested.items():
        if not set(values) <= available[key]: raise HTTPException(404, "Source not found for this case")

@app.put("/api/v1/escalations/{escalation_id}/sources")
def set_escalation_sources(escalation_id: str, body: EscalationSources, user: User = Depends(identity), db: Session = Depends(session)):
    dossier = owned_escalation(escalation_id, user, db, lock=True)
    case = db.scalar(select(Case).where(Case.id == dossier.case_id).with_for_update())
    if dossier.version != body.version: raise HTTPException(409, "Dossier changed; reload before editing")
    requested = {key: cited_ids(getattr(body, key)) for key in ("issue_ids", "event_ids", "task_ids", "assessment_ids", "response_ids", "citizen_evidence_ids", "task_evidence_ids")}
    require_case_sources(case, requested, db)
    manifest = {"schema_version": 1, "case_id": case.id, **requested}
    result = db.execute(update(Escalation).where(Escalation.id == dossier.id, Escalation.owner_id == user.id, Escalation.version == body.version).values(source_manifest=manifest, version=Escalation.version + 1, approved=False, approved_version=None, approved_hash=None).returning(Escalation.version, Escalation.content))
    row = result.first()
    if row is None:
        db.rollback(); raise HTTPException(409, "Dossier changed; reload before editing")
    db.add(Event(case_id=case.id, actor_id=user.id, kind="escalation.sources_cited", detail="The citizen selected case records to cite. The dossier was not sent."))
    db.commit()
    content_hash = digest(json.dumps({"content": row.content, "source_manifest": manifest}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return {"id": dossier.id, "content": row.content, "source_manifest": manifest, "version": row.version, "content_hash": content_hash, "approved": False, "sent": False}

@app.post("/api/v1/escalations/{escalation_id}/submit")
def submit_escalation(escalation_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    dossier = owned_escalation(escalation_id, user, db, lock=True)
    case = db.scalar(select(Case).where(Case.id == dossier.case_id).with_for_update())
    submitted = db.scalar(select(Event).where(Event.case_id == dossier.case_id, Event.kind == "escalation.submitted", Event.subject_id == dossier.id).order_by(Event.created_at.desc(), Event.id.desc()).limit(1))
    if submitted:
        return {"id": dossier.id, "sent": True, "reference": submitted.detail}
    if not external_submission_configured():
        db.add(Event(case_id=dossier.case_id, actor_id=user.id, kind="escalation.submission_refused", detail="No authorised destination is configured. The dossier was not sent."))
        notify_assignees(db, "escalation.submission_refused", dossier.case_id, dossier_id=dossier.id)
        db.commit()
        raise CodedHTTPError("SUBMISSION_REFUSED")
    require_consent(user.id, "EXTERNAL_ESCALATION_SUBMISSION", db)
    content_hash = escalation_hash(dossier)
    if not (dossier.approved and dossier.approved_version == dossier.version and dossier.approved_hash == content_hash):
        raise HTTPException(409, "Approve the current dossier before sending it")
    payload = {"schema_version": 1, "case_id": case.id, "dossier_id": dossier.id, "version": dossier.version, "content_hash": content_hash, "content": dossier.content, "source_manifest": dossier.source_manifest}
    try:
        result = submit_escalation_payload(payload)
    except ExternalSubmissionUnavailable as exc:
        raise HTTPException(503, "External submission provider is temporarily unavailable") from exc
    detail = f"{result.provider}:{result.reference}"
    db.add(Event(case_id=dossier.case_id, actor_id=user.id, kind="escalation.submitted", detail=detail, subject_id=dossier.id))
    notify_assignees(db, "escalation.submitted", dossier.case_id, dossier_id=dossier.id, reference=result.reference)
    db.commit()
    return {"id": dossier.id, "sent": True, "reference": result.reference}

def case_rti_sources(case: Case, db: Session):
    issue = db.get(Issue, case.issue_id)
    events = db.scalars(select(Event).where(Event.case_id == case.id).order_by(Event.created_at, Event.id)).all()
    tasks = db.scalars(select(Task).where(Task.case_id == case.id)).all()
    assessments = db.scalars(select(ResolutionAssessment).where(ResolutionAssessment.case_id == case.id).order_by(ResolutionAssessment.created_at)).all()
    return issue, events, tasks, assessments

@app.get("/api/v1/cases/{case_id}/rti/packet")
def rti_case_packet(case_id: str, user: User = Depends(identity), db: Session = Depends(session)):
    return case_rti_packet_view(own_case(case_id, user, db), db)

def case_rti_packet_view(case: Case, db: Session) -> dict:
    if case.status not in {"DISPUTED", "ESCALATION_DRAFTED"}:
        raise HTTPException(409, "RTI packet is available after a disputed response")
    issue, events, tasks, assessments = case_rti_sources(case, db)
    packet = build_rti_packet(
        case_id=case.id,
        description=case.description,
        category=None if issue is None else issue.category,
        location=None if issue is None else issue.location,
        latitude=None if issue is None else issue.latitude,
        longitude=None if issue is None else issue.longitude,
        events=[(row.created_at.isoformat(), row.kind, row.detail) for row in events],
        tasks=[(row.agency, row.action, row.status) for row in tasks],
        assessments=[(row.outcome, row.explanation) for row in assessments],
    )
    caps = rti_capabilities()
    packet.update(build_rti_form(packet=packet, portal_label=caps["portal_label"], portal_url=caps["portal_url"]))
    return {"packet": packet, "portal_url": caps["portal_url"], "portal_label": caps["portal_label"], "agui": caps["agui"]}

@app.post("/api/v1/cases/{case_id}/rti/handoff")
def rti_portal_handoff(case_id: str, body: RtiHandoffInput, idempotency_key: str = Header(min_length=1, max_length=128), user: User = Depends(identity), db: Session = Depends(session)):
    case = own_case(case_id, user, db, lock=True)
    require_consent(user.id, "EXTERNAL_RTI_PORTAL_HANDOFF", db)
    if case.status not in {"DISPUTED", "ESCALATION_DRAFTED"}:
        raise HTTPException(409, "RTI portal handoff is available after a disputed response")
    request_hash = digest(json.dumps({"case_id": case.id, "confirm_open_portal": body.confirm_open_portal, "understand_not_filed": body.understand_not_filed}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    cached = stored_operation(db, case.id, user.id, "rti.portal_handoff", idempotency_key, request_hash)
    if cached is not None:
        return cached
    caps = rti_capabilities()
    issue, events, tasks, assessments = case_rti_sources(case, db)
    application = build_rti_application(
        case_id=case.id,
        description=case.description,
        category=None if issue is None else issue.category,
        location=None if issue is None else issue.location,
        latitude=None if issue is None else issue.latitude,
        longitude=None if issue is None else issue.longitude,
        events=[(row.created_at.isoformat(), row.kind, row.detail) for row in events],
        tasks=[(row.agency, row.action, row.status) for row in tasks],
        assessments=[(row.outcome, row.explanation) for row in assessments],
        portal_label=caps["portal_label"],
    )
    output = {
        "schema_version": 1,
        "case_id": case.id,
        "portal_url": caps["portal_url"],
        "portal_label": caps["portal_label"],
        "jurisdiction": caps["jurisdiction"],
        "application_text": application,
        "filed": False,
        "government_reference": None,
        "mode": "portal_handoff",
        "direct_submit": False,
        "limitations": caps["limitations"],
    }
    db.add(Event(case_id=case.id, actor_id=user.id, kind="rti.portal_handoff", detail=f"Official portal handoff prepared for {caps['portal_label']}. NagarSuno opened the website path for the citizen; it did not file the RTI and created no government registration number."))
    remember_operation(db, case.id, user.id, "rti.portal_handoff", idempotency_key, request_hash, output)
    db.commit()
    return output

@app.patch("/api/v1/escalations/{escalation_id}")
def edit_escalation(escalation_id: str, body: EscalationEdit, user: User = Depends(identity), db: Session = Depends(session)):
    owned_escalation(escalation_id, user, db)
    result = db.execute(update(Escalation).where(Escalation.id == escalation_id, Escalation.owner_id == user.id, Escalation.version == body.version).values(content=body.content, source_manifest=None, version=Escalation.version + 1, approved=False, approved_version=None, approved_hash=None).returning(Escalation.version))
    row = result.first()
    if not row:
        db.rollback(); raise HTTPException(409, "Dossier changed; reload before editing")
    db.commit()
    return {"id": escalation_id, "content": body.content, "source_manifest": None, "version": row.version, "content_hash": digest(body.content), "approved": False, "sent": False}

@app.post("/api/v1/escalations/{escalation_id}/approve")
def approve_escalation(escalation_id: str, body: EscalationApproval, user: User = Depends(identity), db: Session = Depends(session)):
    d = owned_escalation(escalation_id, user, db)
    if d.version != body.version or escalation_hash(d) != body.content_hash: raise HTTPException(409, "Dossier changed; review the current version")
    result = db.execute(update(Escalation).where(Escalation.id == escalation_id, Escalation.owner_id == user.id, Escalation.version == body.version, Escalation.content == d.content).values(approved=True, approved_version=body.version, approved_hash=body.content_hash).returning(Escalation.id))
    if result.first() is None:
        db.rollback(); raise HTTPException(409, "Dossier changed; review the current version")
    db.add(Event(case_id=d.case_id, actor_id=user.id, kind="escalation.approved", detail="Draft approved for export; not sent."))
    db.scalar(select(Case).where(Case.id == d.case_id).with_for_update())
    notify_assignees(db, "escalation.approved", d.case_id, dossier_id=d.id)
    db.commit()
    return {"id": escalation_id, "version": body.version, "content_hash": body.content_hash, "approved": True, "sent": False}
