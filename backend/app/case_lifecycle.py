"""Single writer for case lifecycle columns.

An explicit officer declaration is stored when the client sends one.
When the client omits it, the stored outcome stays RESPONSE_RECORDED.
Complaint text and response text are never inspected here.
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Case, CaseOperation, Task

OPEN = "OPEN"
ADMINISTRATIVELY_CLOSED = "ADMINISTRATIVELY_CLOSED"
RECORDED = "RESPONSE_RECORDED"
DECLARATIONS = {OPEN, ADMINISTRATIVELY_CLOSED}


def closed(case: Case) -> bool:
    return case.status == "CANCELLED" or case.lifecycle_status == "CANCELLED"


def reject_if_cancelled(case: Case) -> None:
    if closed(case):
        raise HTTPException(409, "Case is closed")


def apply_response(case: Case, declaration: str | None) -> None:
    reject_if_cancelled(case)
    if case.status == "RESOLVED" or case.lifecycle_status == "CLOSED":
        raise HTTPException(409, "Case is closed")
    if declaration is None:
        case.administrative_outcome = RECORDED
    elif declaration not in DECLARATIONS:
        raise HTTPException(422, "Choose whether the case stays open or is administratively closed")
    else:
        case.administrative_outcome = declaration
    case.citizen_verification = "PENDING"
    case.status = "AWAITING_CITIZEN_VERIFICATION"


def apply_dispute(case: Case) -> None:
    reject_if_cancelled(case)
    if case.status not in {"AWAITING_CITIZEN_VERIFICATION", "RESOLVED"}:
        raise HTTPException(409, "No resolution awaiting verification")
    case.status = "DISPUTED"
    case.citizen_verification = "DISPUTED"
    if case.lifecycle_status == "CLOSED":
        case.lifecycle_status = "IN_PROGRESS"


def apply_confirmation(case: Case) -> None:
    reject_if_cancelled(case)
    if case.status != "AWAITING_CITIZEN_VERIFICATION":
        raise HTTPException(409, "No resolution awaiting verification")
    case.status = "RESOLVED"
    case.lifecycle_status = "CLOSED"
    case.citizen_verification = "CONFIRMED"


def apply_cancellation(case: Case, tasks: list[Task]) -> None:
    reject_if_cancelled(case)
    if case.status == "RESOLVED" or case.lifecycle_status == "CLOSED":
        raise HTTPException(409, "Case is closed")
    case.status = "CANCELLED"
    case.lifecycle_status = "CANCELLED"
    for task in tasks:
        if task.status != "COMPLETED":
            task.status = "CANCELLED"


def apply_acknowledgement(case: Case, task: Task) -> None:
    reject_if_cancelled(case)
    if case.lifecycle_status == "CLOSED" or case.status == "RESOLVED":
        raise HTTPException(409, "Case is closed")
    if task.assigned_to is None or task.status != "READY":
        raise HTTPException(409, "Task cannot be updated in its current state")
    task.status = "ACKNOWLEDGED"
    case.lifecycle_status = "IN_PROGRESS"


def apply_task_progress(case: Case, task: Task, complete: bool) -> None:
    reject_if_cancelled(case)
    if case.lifecycle_status == "CLOSED":
        raise HTTPException(409, "Case is closed")
    if task.status in {"BLOCKED_BY_DEPENDENCY", "COMPLETED", "CANCELLED"}:
        raise HTTPException(409, "Task cannot be updated in its current state")
    task.status = "COMPLETED" if complete else "IN_PROGRESS"
    case.lifecycle_status = "IN_PROGRESS"


def apply_task_reopen(case: Case, task: Task, predecessor_incomplete: bool) -> None:
    reject_if_cancelled(case)
    if task.status != "COMPLETED":
        raise HTTPException(409, "Task cannot be updated in its current state")
    task.status = "BLOCKED_BY_DEPENDENCY" if predecessor_incomplete else "READY"
    if case.lifecycle_status == "CLOSED":
        case.lifecycle_status = "IN_PROGRESS"
        case.status = "ASSIGNED"
        case.citizen_verification = "PENDING"


def block_unfinished_dependents(db: Session, task: Task) -> list[Task]:
    dependents = list(db.scalars(select(Task).where(Task.case_id == task.case_id, Task.depends_on == task.key, Task.status.in_(("READY", "IN_PROGRESS")))).all())
    for dependent in dependents:
        dependent.status = "BLOCKED_BY_DEPENDENCY"
    return dependents


def stored_operation(db: Session, case_id: str, actor_id: str, operation: str, key: str | None, request_hash: str):
    """Replay a stored result for this case. Keys are scoped per case, actor and operation."""
    if key is None:
        return None
    row = db.scalar(select(CaseOperation).where(CaseOperation.case_id == case_id, CaseOperation.actor_id == actor_id, CaseOperation.operation == operation, CaseOperation.idempotency_key == key))
    if row is None:
        return None
    if row.request_hash != request_hash:
        raise HTTPException(409, "Idempotency key reused with different input")
    return row.result


def remember_operation(db: Session, case_id: str, actor_id: str, operation: str, key: str | None, request_hash: str, result: dict) -> None:
    if key is None:
        return
    db.add(CaseOperation(case_id=case_id, actor_id=actor_id, operation=operation, idempotency_key=key, request_hash=request_hash, result=result))
