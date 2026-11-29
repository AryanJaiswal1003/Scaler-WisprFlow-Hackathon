"""Read models for stored issues, and links a person has explicitly confirmed.

A nearby candidate is not a link. Confirming a link does not merge the reports.
"""
from fastapi import HTTPException
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session
from .geo import distance_m
from .models import Case, Event, Issue, IssueLink, Task, User

LINK_LIMITATIONS = [
    "A link exists only after a person confirms it.",
    "Confirming a link does not merge the reports or change their locations.",
    "No link is not a finding that the condition is new.",
    "Nothing has been sent to an authority.",
]
NEARBY_LIMITATIONS = [
    "No automatic merge or recurrence determination.",
    "Only your own and explicitly public reports are considered.",
    "Public report locations are rounded to a coarse grid; nearby reports may be missed.",
    "Reported distance does not account for location uncertainty.",
]


def case_for_issue(issue_id: str, db: Session) -> Case | None:
    return db.scalar(select(Case).where(Case.issue_id == issue_id))


def exact_reader(issue_id: str, user: User, db: Session) -> Case | None:
    case = case_for_issue(issue_id, db)
    if not case: return None
    if case.owner_id == user.id or user.role == "admin": return case
    if user.role == "officer" and db.scalar(select(Task.id).where(Task.case_id == case.id, Task.assigned_to == user.id).limit(1)): return case
    return None


def visible_issue(issue_id: str, user: User, db: Session) -> Issue:
    issue = db.get(Issue, issue_id)
    if not issue or not (issue.public_issue or exact_reader(issue_id, user, db)):
        raise HTTPException(404, "Issue not found")
    return issue


def issue_view(issue: Issue, user: User, db: Session) -> dict:
    case = exact_reader(issue.id, user, db)
    if case:
        return {"id": issue.id, "category": issue.category, "location": issue.location, "latitude": issue.latitude, "longitude": issue.longitude, "location_source": issue.location_source, "location_uncertainty_m": issue.location_uncertainty_m, "location_precision": "reported", "public_issue": issue.public_issue, "case_id": case.id, "merged": False}
    return {"id": issue.id, "category": issue.category, "location": None, "latitude": round(issue.latitude, 2) if issue.latitude is not None else None, "longitude": round(issue.longitude, 2) if issue.longitude is not None else None, "location_source": None, "location_uncertainty_m": max(issue.location_uncertainty_m or 0, 1000), "location_precision": "coarse_grid", "public_issue": True, "case_id": None, "merged": False}


def other_issue_id(link: IssueLink, issue_id: str) -> str:
    return link.right_issue_id if link.left_issue_id == issue_id else link.left_issue_id


def link_view(link: IssueLink, anchor_id: str, user: User, db: Session) -> dict | None:
    other_id = other_issue_id(link, anchor_id)
    other = db.get(Issue, other_id)
    if not other: return None
    owns_anchor = exact_reader(anchor_id, user, db) is not None
    sees_other = bool(other.public_issue or exact_reader(other_id, user, db))
    if not owns_anchor and not (sees_other and db.get(Issue, anchor_id).public_issue): return None
    confirmed_case = exact_reader(link.confirmed_from_issue_id, user, db)
    show_statement = confirmed_case is not None or link.confirmed_by == user.id
    return {"id": link.id, "other_issue_id": other_id if sees_other else None, "other_issue_public": other.public_issue, "statement": link.statement if show_statement else None, "confirmed_by_caller": link.confirmed_by == user.id, "merged": False, "created_at": link.created_at}


def links_for(issue_id: str, db: Session) -> list[IssueLink]:
    return list(db.scalars(select(IssueLink).where(or_(IssueLink.left_issue_id == issue_id, IssueLink.right_issue_id == issue_id)).order_by(IssueLink.id)))


def recurrence_view(issue_id: str, user: User, db: Session) -> dict:
    visible_issue(issue_id, user, db)
    confirmed = [view for link in links_for(issue_id, db) if (view := link_view(link, issue_id, user, db))]
    return {"issue_id": issue_id, "confirmed_links": confirmed, "merged": False, "limitations": LINK_LIMITATIONS}


def history_view(issue_id: str, user: User, db: Session) -> dict:
    case = exact_reader(issue_id, user, db)
    if not case: raise HTTPException(404, "Issue not found")
    events = db.scalars(select(Event).where(Event.case_id == case.id).order_by(Event.created_at, Event.id)).all()
    return {"issue_id": issue_id, "case_id": case.id, "events": [{"id": event.id, "kind": event.kind, "detail": event.detail, "subject_id": event.subject_id, "created_at": event.created_at} for event in events], "limitations": ["This is the stored record for a case the caller can read.", "It does not determine whether another report is the same condition."]}


def nearby_candidates(db: Session, user: User, latitude: float, longitude: float, radius_m: int, category: str | None = None) -> dict:
    own_issue = select(Case.issue_id).where(Case.owner_id == user.id)
    lat_delta = radius_m / 110_000 + 0.001
    candidate_query = select(Issue, Case.owner_id).join(Case, Case.issue_id == Issue.id).where(or_(Issue.public_issue.is_(True), Issue.id.in_(own_issue)), Issue.latitude.is_not(None), Issue.longitude.is_not(None))
    if db.bind.dialect.name == "postgresql":
        spatial_filter = text("ST_DWithin((ST_SetSRID(ST_MakePoint(infrastructure_issues.longitude, infrastructure_issues.latitude), 4326))::geography, (ST_SetSRID(ST_MakePoint(:query_lon, :query_lat), 4326))::geography, :search_radius, false)")
        candidate_query = candidate_query.where(spatial_filter).params(query_lon=longitude, query_lat=latitude, search_radius=radius_m + 800)
    else:
        candidate_query = candidate_query.where(Issue.latitude >= latitude - lat_delta - 0.0051, Issue.latitude <= latitude + lat_delta + 0.0051)
    candidates = db.execute(candidate_query.limit(1001)).all()
    truncated = len(candidates) > 1000
    results = []
    for issue, owner_id in candidates[:1000]:
        private_to_user = owner_id == user.id
        candidate_lat = issue.latitude if private_to_user else round(issue.latitude, 2)
        candidate_lon = issue.longitude if private_to_user else round(issue.longitude, 2)
        distance = distance_m(latitude, longitude, candidate_lat, candidate_lon)
        if distance > radius_m: continue
        same_category = category is not None and issue.category == category
        relationship = "nearby_same_category_candidate" if same_category else "nearby_related_candidate" if category is not None else "nearby_candidate"
        explanation = "Nearby with the same category; relationship is not established." if same_category else "Nearby with a different category; relationship is not established." if category is not None else "Nearby report; relationship is not established."
        band = 100 if private_to_user else 500
        results.append({"issue_id": issue.id, "category": issue.category, "relationship": relationship, "distance_band_m": int(distance // band) * band, "explanation": explanation, "location_uncertainty_m": issue.location_uncertainty_m if private_to_user else max(issue.location_uncertainty_m or 0, 1000), "location_precision": "reported" if private_to_user else "coarse_grid"})
    results.sort(key=lambda item: item["distance_band_m"])
    return {"candidates": results[:50], "truncated": truncated or len(results) > 50, "limitations": NEARBY_LIMITATIONS}
