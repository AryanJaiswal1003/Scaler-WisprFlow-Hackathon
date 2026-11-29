"""Durable object registration and retryable cleanup for private evidence."""
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .models import StoredObject
from .object_store import StorageUnavailable, configured_store


def storage_mode() -> str:
    mode = os.getenv("NAGARSUNO_EVIDENCE_STORAGE", "database").strip().lower()
    if mode not in {"database", "s3"}: raise StorageUnavailable("Evidence storage mode is invalid")
    return mode


def stage_object(db: Session, owner_id: str, data: bytes, media_type: str, sha256: str) -> str:
    store = configured_store()
    object_id = str(uuid4())
    key = f"evidence/{owner_id}/{object_id}"
    record = StoredObject(id=object_id, owner_id=owner_id, object_key=key, namespace=store.namespace, sha256=sha256, state="PENDING")
    db.add(record)
    db.commit()  # Keep a cleanup record even if the upload result is uncertain.
    store.put(key, data, media_type, sha256)
    store.get(key, sha256)  # Confirm the stored bytes before activation.
    return object_id


def activate_object(db: Session, object_id: str, owner_id: str) -> StoredObject:
    record = db.scalar(select(StoredObject).where(StoredObject.id == object_id, StoredObject.owner_id == owner_id).with_for_update())
    if not record or record.state != "PENDING": raise StorageUnavailable("Object upload is no longer available")
    record.state = "ACTIVE"
    return record


def asset_descriptor(db: Session, asset) -> tuple:
    if asset.data is not None:
        return ("database", bytes(asset.data))
    record = db.get(StoredObject, asset.storage_object_id) if asset.storage_object_id else None
    owner_id = getattr(asset, "owner_id", None) or getattr(asset, "uploader_id", None)
    if not record or record.owner_id != owner_id or record.state != "ACTIVE" or record.sha256 != asset.sha256:
        raise StorageUnavailable("Evidence object is unavailable")
    return ("s3", record.object_key, record.namespace, record.sha256)


def read_descriptor(descriptor: tuple) -> bytes:
    if descriptor[0] == "database": return descriptor[1]
    return configured_store(descriptor[2]).get(descriptor[1], descriptor[3])


def schedule_deletion(db: Session, object_id: str, owner_id: str) -> None:
    record = db.scalar(select(StoredObject).where(StoredObject.id == object_id, StoredObject.owner_id == owner_id).with_for_update())
    if not record or record.state != "ACTIVE": raise StorageUnavailable("Evidence object cannot be scheduled for deletion")
    record.state = "DELETE_PENDING"


def cleanup_one(db: Session, object_id: str, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    record = db.scalar(select(StoredObject).where(StoredObject.id == object_id).with_for_update(skip_locked=True))
    if not record: return False
    if record.state == "PENDING":
        created = record.created_at.replace(tzinfo=timezone.utc) if record.created_at.tzinfo is None else record.created_at
        if created > now - timedelta(hours=1): return False
    elif record.state == "VERIFY_PENDING":
        last = record.last_attempt_at.replace(tzinfo=timezone.utc) if record.last_attempt_at and record.last_attempt_at.tzinfo is None else record.last_attempt_at
        if not last or last > now - timedelta(minutes=15): return False
    elif record.state != "DELETE_PENDING":
        return False
    # Serialize cleanup against activation. The tracked row remains on failure.
    store = configured_store(record.namespace)
    store.delete(record.object_key)
    record.state = "DELETED" if record.state == "VERIFY_PENDING" else "VERIFY_PENDING"
    record.last_attempt_at = now
    if record.state == "DELETED": record.deleted_at = now
    db.commit()
    return True


def cleanup_objects(db: Session, limit: int = 20) -> dict:
    now = datetime.now(timezone.utc)
    ids = list(db.scalars(select(StoredObject.id).where(or_(
        (StoredObject.state == "PENDING") & (StoredObject.created_at <= now - timedelta(hours=1)),
        StoredObject.state == "DELETE_PENDING",
        (StoredObject.state == "VERIFY_PENDING") & (StoredObject.last_attempt_at <= now - timedelta(minutes=15)),
    )).order_by(StoredObject.last_attempt_at.asc().nulls_first(), StoredObject.created_at).limit(limit)))
    completed = failed = 0
    for object_id in ids:
        try:
            if cleanup_one(db, object_id, now): completed += 1
        except Exception:
            db.rollback()
            db.execute(update(StoredObject).where(StoredObject.id == object_id, StoredObject.state.in_(("PENDING", "DELETE_PENDING", "VERIFY_PENDING"))).values(last_attempt_at=now))
            db.commit()
            failed += 1
    return {"processed": completed, "failed": failed}
