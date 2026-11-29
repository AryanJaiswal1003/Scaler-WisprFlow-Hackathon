"""Celery wakes a database-backed outbox consumer; Redis is not the source of truth."""
import os
from celery import Celery
from .db import SessionLocal
from .outbox import drain_notifications, enqueue_check_reminders
from .vision_jobs import expire_uncertain_jobs, process_next_image_job
from .memory_cleanup import purge_expired_memories
from .conversation_deletion import cleanup_pending
from .storage_service import cleanup_objects

celery_app = Celery("nagarsuno", broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"))
celery_app.conf.update(
    task_serializer="json", accept_content=["json"], result_serializer="json",
    task_ignore_result=True, task_acks_late=True, worker_prefetch_multiplier=1,
    broker_transport_options={"visibility_timeout": 3600},
    beat_schedule={"drain-in-app-notifications": {"task": "nagarsuno.drain_notifications", "schedule": 10.0}, "check-reminders": {"task": "nagarsuno.check_reminders", "schedule": 3600.0}, "process-image-jobs": {"task": "nagarsuno.process_image_jobs", "schedule": 10.0}, "purge-expired-memories": {"task": "nagarsuno.purge_expired_memories", "schedule": 3600.0}, "cleanup-conversation-checkpoints": {"task": "nagarsuno.cleanup_conversation_checkpoints", "schedule": 60.0}, "cleanup-evidence-objects": {"task": "nagarsuno.cleanup_evidence_objects", "schedule": 60.0}},
)

@celery_app.task(name="nagarsuno.cleanup_evidence_objects", bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def cleanup_evidence_objects_task(self):
    with SessionLocal() as db:
        return cleanup_objects(db)

@celery_app.task(name="nagarsuno.cleanup_conversation_checkpoints", bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def cleanup_conversation_checkpoints_task(self):
    with SessionLocal() as db:
        return cleanup_pending(db)

@celery_app.task(name="nagarsuno.purge_expired_memories", bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def purge_expired_memories_task(self):
    with SessionLocal() as db:
        return purge_expired_memories(db)

@celery_app.task(name="nagarsuno.drain_notifications", bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def drain_task(self):
    with SessionLocal() as db:
        return drain_notifications(db)

@celery_app.task(name="nagarsuno.check_reminders", bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def check_reminders_task(self):
    with SessionLocal() as db:
        return enqueue_check_reminders(db)

@celery_app.task(name="nagarsuno.process_image_jobs", bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def process_image_jobs(self):
    with SessionLocal() as db:
        expire_uncertain_jobs(db)
        return process_next_image_job(db)
