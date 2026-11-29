"""Deterministic civic rules. Demo rules are not official jurisdiction data."""
from .routing import evaluate

def route(category: str, description: str) -> list[dict]:
    return evaluate(category, description)["tasks"]

def assess(response: str, has_evidence: bool, feedback: str | None = None, tasks: list[dict] | None = None, has_work_action: bool = False, administrative_outcome: str | None = None) -> dict:
    incomplete = [task["id"] for task in (tasks or []) if task["status"] != "COMPLETED"]
    blocked = [task["id"] for task in (tasks or []) if task["status"] == "BLOCKED_BY_DEPENDENCY"]
    if feedback == "confirmed":
        outcome = "CITIZEN_CONFIRMED"
    elif feedback == "disputed":
        outcome = "CITIZEN_DISPUTES"
    elif incomplete:
        outcome = "INCOMPLETE_RESPONSIBILITIES"
    elif not has_evidence:
        outcome = "INSUFFICIENT_EVIDENCE"
    else:
        outcome = "CITIZEN_VERIFICATION_PENDING"
    explanation = "An officer attached an image; its relevance and repair completion have not been verified." if has_evidence else "No supporting work evidence is attached to this response."
    checks = {"incomplete_task_ids": incomplete, "blocked_task_ids": blocked, "work_action_recorded": has_work_action, "evidence_attached": has_evidence, "physical_resolution_established": False, "administrative_outcome": administrative_outcome}
    citizen_note = " The citizen reports that the issue is resolved; independent physical verification is not established." if feedback == "confirmed" else " The citizen disputes the reported resolution." if feedback == "disputed" else " Citizen verification is required."
    if administrative_outcome == "ADMINISTRATIVELY_CLOSED":
        declaration_note = " The officer declared an administrative closure."
    elif administrative_outcome == "OPEN":
        declaration_note = " The officer declared the case administratively open."
    else:
        declaration_note = ""
    return {"outcome": outcome, "official_response": response, "evidence_present": has_evidence, "checks": checks,
            "explanation": explanation + " Administrative closure does not establish physical resolution." + declaration_note + citizen_note}
