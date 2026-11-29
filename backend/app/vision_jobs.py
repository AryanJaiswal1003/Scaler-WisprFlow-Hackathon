"""Replay-safe database-backed image jobs. Never auto-repeat an uncertain external call."""
import time
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session
from .models import ConsentRecord, Evidence, EvidenceAssessment, ProcessingJob
from .vision import assess_keyless
from .image_capture import with_capture
from .vision_provider import GeminiVision, VisionUnavailable
from .object_store import StorageUnavailable
from .storage_service import asset_descriptor, read_descriptor
from .outbox import record_analysis_event, record_domain_event

def current_consent(db: Session, owner_id: str):
    return db.scalar(select(ConsentRecord).where(ConsentRecord.user_id == owner_id, ConsentRecord.purpose == "EXTERNAL_IMAGE_PROCESSING").order_by(ConsentRecord.created_at.desc(), ConsentRecord.id.desc()).limit(1))

def expire_uncertain_jobs(db: Session, now: int | None = None) -> int:
    now = int(time.time()) if now is None else now
    result = db.execute(update(ProcessingJob).where(ProcessingJob.job_type == "image_analysis", ProcessingJob.status == "RUNNING", ProcessingJob.started_at < now - 120).values(status="UNKNOWN", error_code="WORKER_INTERRUPTED", completed_at=now))
    db.commit()
    return result.rowcount

def process_next_image_job(db: Session) -> str | None:
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.job_type == "image_analysis", ProcessingJob.status == "QUEUED").order_by(ProcessingJob.created_at, ProcessingJob.id).limit(1).with_for_update(skip_locked=True))
    if not job: return None
    job.status = "RUNNING"; job.started_at = int(time.time()); job.attempt_count += 1
    job_id = job.id
    db.commit()  # Claim before any provider call; never automatically repeat a RUNNING job.
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).execution_options(populate_existing=True))
    if not job or job.status != "RUNNING":
        db.rollback()
        return job_id
    evidence = db.get(Evidence, job.target_id)
    consent = current_consent(db, job.owner_id) if job.provider == "gemini" else None
    if not evidence or evidence.owner_id != job.owner_id or (job.provider == "gemini" and (not consent or not consent.granted or consent.id != job.consent_id)):
        job.status = "CANCELLED"; job.error_code = "EVIDENCE_OR_CONSENT_UNAVAILABLE"; job.completed_at = int(time.time()); db.commit()
        return job_id
    media_type, width, height, provider, owner_id, consent_id = evidence.media_type, evidence.width, evidence.height, job.provider, job.owner_id, job.consent_id
    try:
        descriptor = asset_descriptor(db, evidence) if provider == "gemini" else None
    except StorageUnavailable:
        job.status = "CANCELLED"; job.error_code = "EVIDENCE_STORAGE_UNAVAILABLE"; job.completed_at = int(time.time()); db.commit()
        return job_id
    db.commit()  # Release transaction before network I/O.
    if provider == "gemini":
        try:
            image = read_descriptor(descriptor)
        except StorageUnavailable:
            job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update().execution_options(populate_existing=True))
            if job and job.status == "RUNNING":
                job.status = "CANCELLED"; job.error_code = "EVIDENCE_STORAGE_UNAVAILABLE"; job.completed_at = int(time.time()); db.commit()
            else: db.rollback()
            return job_id
        evidence = db.scalar(select(Evidence).where(Evidence.id == job.target_id).execution_options(populate_existing=True))
        consent = current_consent(db, owner_id)
        if not evidence or evidence.owner_id != owner_id or not consent or not consent.granted or consent.id != consent_id:
            job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update().execution_options(populate_existing=True))
            if job and job.status == "RUNNING":
                job.status = "CANCELLED"; job.error_code = "EVIDENCE_OR_CONSENT_CHANGED"; job.completed_at = int(time.time()); db.commit()
            else: db.rollback()
            return job_id
        db.rollback()
        try:
            result = GeminiVision().analyze(image, media_type)
        except VisionUnavailable:
            job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update().execution_options(populate_existing=True))
            if job and job.status == "RUNNING":
                job.status = "UNKNOWN"; job.error_code = "GEMINI_UNAVAILABLE"; job.completed_at = int(time.time())
                record_domain_event(db, "provider.degraded", job.target_id, provider="gemini", code="GEMINI_UNAVAILABLE")
                db.commit()
            else:
                db.rollback()
            return job_id
    else:
        result = assess_keyless(width, height)
    # Refresh after the call: cancellation/recovery, consent or evidence can change while it runs.
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update().execution_options(populate_existing=True))
    if not job or job.status != "RUNNING":
        db.rollback()
        return job_id
    evidence = db.scalar(select(Evidence).where(Evidence.id == job.target_id).execution_options(populate_existing=True))
    consent = current_consent(db, owner_id) if provider == "gemini" else None
    if not evidence or evidence.owner_id != owner_id or (provider == "gemini" and (not consent or not consent.granted or consent.id != consent_id)):
        job.status = "CANCELLED"; job.error_code = "EVIDENCE_OR_CONSENT_CHANGED"
    else:
        result = with_capture(result, evidence.capture)
        assessment = EvidenceAssessment(evidence_id=evidence.id, result=result)
        db.add(assessment); db.flush()
        record_analysis_event(db, evidence.id, assessment.id, result)
        job.result_reference = assessment.id; job.status = "SUCCEEDED"
    job.completed_at = int(time.time()); db.commit()
    return job_id
