"""Append deterministic, source-referenced resolution snapshots."""
import hashlib
import json
from sqlalchemy import select
from sqlalchemy.orm import Session
from .domain import assess
from .models import Case, Event, OfficialResponse, ResolutionAssessment, ResponseEvidence, Task, TaskEvidence

def reassess(db: Session, case: Case, original: OfficialResponse | None = None):
    # Callers serialize changes with a case-row lock and own the transaction.
    db.flush()
    if original is None:
        original = db.scalar(select(OfficialResponse).where(OfficialResponse.case_id == case.id).order_by(OfficialResponse.created_at.desc(), OfficialResponse.id.desc()).limit(1))
    if original is None: return None
    tasks = db.scalars(select(Task).where(Task.case_id == case.id).order_by(Task.id)).all()
    task_data = [{"id": t.id, "status": t.status, "assigned_to": t.assigned_to} for t in tasks]
    work_ids = list(db.scalars(select(Event.id).where(Event.case_id == case.id, Event.kind.in_(("task.action", "task.completed"))).order_by(Event.id)))
    evidence_ids = list(db.scalars(select(ResponseEvidence.evidence_id).where(ResponseEvidence.response_id == original.id).order_by(ResponseEvidence.evidence_id)))
    work_evidence_ids = list(db.scalars(select(TaskEvidence.id).join(Task, TaskEvidence.task_id == Task.id).where(Task.case_id == case.id).order_by(TaskEvidence.id)))
    feedback = "confirmed" if case.citizen_verification == "CONFIRMED" else "disputed" if case.citizen_verification == "DISPUTED" else None
    source = {"case_id": case.id, "response_id": original.id, "tasks": task_data, "work_event_ids": work_ids, "evidence_ids": evidence_ids, "work_evidence_ids": work_evidence_ids, "feedback": feedback, "administrative_outcome": original.administrative_outcome}
    source_hash = hashlib.sha256(json.dumps(source, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    last = db.scalar(select(ResolutionAssessment).where(ResolutionAssessment.case_id == case.id).order_by(ResolutionAssessment.version.desc()).limit(1))
    if last and last.source_hash == source_hash: return last
    result = assess(original.text, bool(evidence_ids), feedback=feedback, tasks=task_data, has_work_action=bool(work_ids), administrative_outcome=original.administrative_outcome)
    checks = {**result["checks"], "response_id": original.id, "work_event_ids": work_ids, "evidence_ids": evidence_ids, "work_evidence_ids": work_evidence_ids, "assigned_to": {item["id"]: item["assigned_to"] for item in task_data}}
    snapshot = ResolutionAssessment(case_id=case.id, response_id=original.id, outcome=result["outcome"], explanation=result["explanation"], checks=checks, version=(last.version + 1 if last else 1), source_hash=source_hash, rules_version="deterministic-v2")
    db.add(snapshot); db.flush()
    return snapshot
