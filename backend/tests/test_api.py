import pytest
import io
from uuid import uuid4
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import session
from app.main import app, hasher
from app.models import Base, LoginAttempt, User
from fixture_data import map_point

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add_all([User(email="admin@example.com", password_hash=hasher.hash("test-password"), role="admin"), User(email="officer@example.com", password_hash=hasher.hash("test-password"), role="officer"), User(email="other-officer@example.com", password_hash=hasher.hash("test-password"), role="officer")])
        db.commit()
    def override():
        with factory() as db: yield db
    app.dependency_overrides[session] = override
    with TestClient(app) as c: yield c
    app.dependency_overrides.clear()
    engine.dispose()

def auth(client, email):
    body = {"email": email, "password": "test-password"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    return {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json=body).json()["access_token"]}

def test_approval_idempotency_isolation_and_dependency(client):
    a = auth(client, "a@example.com"); b = auth(client, "b@example.com")
    body = {"category": "pothole", "description": "A pothole and leaking water pipeline", "location": "Bengaluru test location", **map_point()}
    draft = client.post("/api/v1/complaint-drafts", json=body, headers=a).json()
    submit_headers = {**a, "Idempotency-Key": "once"}
    assert client.post("/api/v1/cases", json={"draft_id": draft["id"]}, headers=submit_headers).status_code == 409
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=a).status_code == 200
    assert client.patch(f"/api/v1/complaint-drafts/{draft['id']}", json=body, headers=a).status_code == 200
    assert client.post("/api/v1/cases", json={"draft_id": draft["id"]}, headers=submit_headers).status_code == 409
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=2", headers=a).status_code == 200
    first = client.post("/api/v1/cases", json={"draft_id": draft["id"]}, headers=submit_headers)
    assert first.status_code == 201
    case_id = first.json()["id"]
    assert client.post("/api/v1/cases", json={"draft_id": draft["id"]}, headers=submit_headers).json()["id"] == case_id
    from app.models import OutboxEvent
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        assert db.query(OutboxEvent).filter_by(aggregate_id=case_id).count() == 1
    dependency.close()
    assert client.get(f"/api/v1/cases/{case_id}", headers=b).status_code == 404
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=a).json()["tasks"]
    assert len(tasks) == 2 and tasks[1]["status"] == "BLOCKED_BY_DEPENDENCY"
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=b, json={"text": "closed"}).status_code == 403
    assert client.post("/api/v1/cases", json={"draft_id": draft["id"]}, headers={**a, "Idempotency-Key": "different"}).status_code == 409
    another = client.post("/api/v1/complaint-drafts", json=body, headers=a).json()
    assert client.post("/api/v1/cases", json={"draft_id": another["id"]}, headers=submit_headers).status_code == 409

def test_submission_rolls_back_if_case_flush_fails(client, monkeypatch):
    from sqlalchemy.orm import Session
    from sqlalchemy.exc import IntegrityError
    from app.models import Case, Issue, OutboxEvent
    user = auth(client, "rollback@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=user, json={"category": "pothole", "description": "Damaged road near the school", "location": "Test street", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=user)
    original_flush = Session.flush
    def broken_flush(db, *args, **kwargs):
        if any(isinstance(item, Case) for item in db.new):
            raise IntegrityError("insert case", {}, Exception("synthetic database failure"))
        return original_flush(db, *args, **kwargs)
    monkeypatch.setattr(Session, "flush", broken_flush)
    with pytest.raises(IntegrityError):
        client.post("/api/v1/cases", headers={**user, "Idempotency-Key": "failure"}, json={"draft_id": draft["id"]})
    monkeypatch.setattr(Session, "flush", original_flush)
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        assert db.query(Issue).count() == 0
        assert db.query(Case).count() == 0
        assert db.query(OutboxEvent).filter(OutboxEvent.event_type == "case.created").count() == 0
    dependency.close()
    original_commit = Session.commit
    def broken_commit(db):
        if any(isinstance(item, OutboxEvent) and item.event_type == "case.created" for item in db.new):
            raise IntegrityError("insert outbox", {}, Exception("synthetic database failure"))
        return original_commit(db)
    monkeypatch.setattr(Session, "commit", broken_commit)
    with pytest.raises(IntegrityError):
        client.post("/api/v1/cases", headers={**user, "Idempotency-Key": "failure"}, json={"draft_id": draft["id"]})
    monkeypatch.setattr(Session, "commit", original_commit)
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        assert db.query(Issue).count() == 0 and db.query(Case).count() == 0
        assert db.query(OutboxEvent).filter(OutboxEvent.event_type == "case.created").count() == 0
    dependency.close()
    assert client.post("/api/v1/cases", headers={**user, "Idempotency-Key": "failure"}, json={"draft_id": draft["id"]}).status_code == 201

def test_logout_revokes_token(client):
    headers = auth(client, "c@example.com")
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401

def login(client, email):
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "test-password"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}

def test_assigned_officer_resolution_dispute_and_escalation(client, monkeypatch):
    citizen = auth(client, "citizen@example.com")
    admin = login(client, "admin@example.com")
    assigned = login(client, "officer@example.com")
    other = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=assigned).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Pothole and leaking water pipeline", "location": "Test ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    case = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "case"}, json={"draft_id": draft["id"]}).json()
    case_id = case["id"]
    initial = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert initial == {"lifecycle": "ASSIGNED", "administrative_outcome": "OPEN", "evidence_assessment": "NOT_ASSESSED", "citizen_verification": "NOT_REQUESTED", "escalation": "NOT_STARTED", "physical_resolution_established": False, "latest_check_cited": None}
    tasks = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]
    water, road = tasks
    for task in tasks:
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{road['id']}/actions", headers=assigned, json={"action": "Attempt", "complete": True}).status_code == 409
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=other, json={"action": "Unauthorized"}).status_code == 404
    assert client.post(f"/api/v1/tasks/{water['id']}/actions", headers=assigned, json={"action": "Inspected leak", "complete": True}).status_code == 200
    recorded = [item for item in client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json() if item["kind"] == "task.action"]
    assert recorded[-1]["subject_id"] == water["id"]
    assert client.post(f"/api/v1/tasks/{road['id']}/actions", headers=assigned, json={"action": "Road inspected"}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=other, json={"text": "Closed"}).status_code == 404
    result = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=assigned, json={"text": "Attended to and closed"}).json()
    assert result["assessment"]["outcome"] == "INCOMPLETE_RESPONSIBILITIES"
    pending = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert pending["lifecycle"] == "IN_PROGRESS" and pending["administrative_outcome"] == "RESPONSE_RECORDED"
    assert pending["citizen_verification"] == "PENDING" and pending["evidence_assessment"] == "MISSING"
    assert road["id"] in result["assessment"]["checks"]["incomplete_task_ids"]
    assert client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()["official_response"] == "Attended to and closed"
    image = io.BytesIO(); Image.new("RGB", (20, 20), "blue").save(image, "PNG")
    def upload(headers):
        return client.post(f"/api/v1/tasks/{road['id']}/evidence", headers=headers, data={"description": "Photo following inspection"}, files={"file": ("photo.png", image.getvalue(), "image/png")})
    assert upload(other).status_code == 404
    import app.main as main
    original_reassess = main.reassess
    def failed_reassessment(*args):
        raise RuntimeError("synthetic reassessment failure")
    monkeypatch.setattr(main, "reassess", failed_reassessment)
    with pytest.raises(RuntimeError, match="synthetic reassessment failure"):
        upload(assigned)
    monkeypatch.setattr(main, "reassess", original_reassess)
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["work_evidence"] == []
    assert client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()["version"] == result["assessment"]["version"]
    evidence = upload(assigned)
    assert evidence.status_code == 201
    evidence_id = evidence.json()["id"]
    after_upload = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert after_upload["version"] == result["assessment"]["version"] + 1
    assert after_upload["rules_version"] == "deterministic-v2"
    assert after_upload["checks_at_assessment"]["work_evidence_ids"] == [evidence_id]
    assert after_upload["checks_at_assessment"]["evidence_ids"] == []
    evidence_events = [item for item in client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json() if item["kind"] == "task.evidence_added"]
    assert evidence_events[-1]["subject_id"] == evidence_id
    assert client.post(f"/api/v1/cases/{case_id}/feedback", headers=citizen, json={"comment": "Reviewed earlier version", "assessment_version": result["assessment"]["version"]}).status_code == 409
    previous = client.get(f"/api/v1/cases/{case_id}/resolution/history", headers=citizen).json()
    assert previous[0]["version"] == result["assessment"]["version"] and previous[0]["checks"]["work_evidence_ids"] == []
    assert evidence.json()["width"] > 0 and evidence.json()["height"] > 0
    meta = client.get(f"/api/v1/task-evidence/{evidence_id}", headers=citizen).json()
    assert meta["width"] == evidence.json()["width"] and meta["height"] == evidence.json()["height"]
    shown = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["work_evidence"]
    assert shown[0]["id"] == evidence_id and shown[0]["width"] == evidence.json()["width"] and shown[0]["height"] == evidence.json()["height"]
    assert client.get(f"/api/v1/task-evidence/{evidence_id}/content", headers=other).status_code == 404
    assert client.get(f"/api/v1/task-evidence/{evidence_id}/content", headers=citizen).status_code == 200
    exported = client.get("/api/v1/users/me/data-export/task_evidence", headers=citizen).json()["items"]
    match = next(item for item in exported if item["id"] == evidence_id)
    assert match["description"] == "Photo following inspection" and match["task_id"] == road["id"]
    assert match["width"] == evidence.json()["width"] and match["height"] == evidence.json()["height"] and "data" not in match
    assert client.get(match["content_url"], headers=citizen).status_code == 200
    assert client.get(match["content_url"], headers=other).status_code == 404
    assert all(item["id"] != evidence_id for item in client.get("/api/v1/users/me/data-export/task_evidence", headers=other).json()["items"])
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=assigned, json={"text": "Inspection photo attached", "evidence_ids": ["invalid"]}).status_code == 404
    with_photo = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=assigned, json={"text": "Inspection photo attached", "evidence_ids": [evidence_id]}).json()
    assert with_photo["assessment"]["outcome"] == "INCOMPLETE_RESPONSIBILITIES"
    assert with_photo["assessment"]["checks"]["physical_resolution_established"] is False
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["evidence_assessment"] == "PARTIAL"
    assert "not been verified" in with_photo["assessment"]["explanation"]
    assert client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()["evidence_ids"] == [evidence_id]
    original_version = with_photo["assessment"]["version"]
    assert client.post(f"/api/v1/tasks/{road['id']}/actions", headers=assigned, json={"action": "Road work reported complete", "complete": True}).status_code == 200
    updated = client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()
    assert updated["version"] == original_version + 1
    assert updated["outcome"] == "CITIZEN_VERIFICATION_PENDING"
    assert updated["checks_at_assessment"]["physical_resolution_established"] is False
    history = client.get(f"/api/v1/cases/{case_id}/resolution/history", headers=citizen).json()
    assert history[original_version - 1]["outcome"] == "INCOMPLETE_RESPONSIBILITIES"
    assert history[-1]["outcome"] == "CITIZEN_VERIFICATION_PENDING"
    assert history[0]["official_response"] == "Attended to and closed"
    assert history[-1]["official_response"] == "Inspection photo attached"
    assert client.get(f"/api/v1/cases/{case_id}/resolution/history", headers=other).status_code == 404
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "Pothole remains", "assessment_version": original_version}).status_code == 409
    assert client.post(f"/api/v1/cases/{case_id}/feedback", headers=citizen, json={"comment": "Resolved", "assessment_version": original_version}).status_code == 409
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=other, json={"comment": "Pothole remains", "assessment_version": updated["version"]}).status_code == 404
    assert client.post(f"/api/v1/cases/{case_id}/dispute", headers=citizen, json={"comment": "Pothole remains", "assessment_version": updated["version"]}).json()["status"] == "DISPUTED"
    feedback = client.get(f"/api/v1/cases/{case_id}/feedback", headers=citizen).json()
    assert len(feedback) == 1 and feedback[0]["assessment_version"] == updated["version"] and feedback[0]["decision"] == "DISPUTED"
    dimensions = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert dimensions["citizen_verification"] == "DISPUTED" and dimensions["administrative_outcome"] == "RESPONSE_RECORDED"
    assert dimensions["latest_check_cited"] is None
    history = client.get(f"/api/v1/cases/{case_id}/resolution/history", headers=citizen).json()
    assert history[-1]["version"] == original_version + 2 and history[-1]["outcome"] == "CITIZEN_DISPUTES"
    dossier_headers = {**citizen, "Idempotency-Key": "escalation-one"}
    dossier = client.post(f"/api/v1/cases/{case_id}/escalations", headers=dossier_headers).json()
    assert client.post(f"/api/v1/cases/{case_id}/escalations", headers=dossier_headers).json() == dossier
    assert client.post(f"/api/v1/cases/{case_id}/escalations", headers={**citizen, "Idempotency-Key": "other-key"}).status_code == 409
    assert "Pothole remains" in dossier["content"] and evidence_id in dossier["content"] and road["id"] in dossier["content"] and "assessment " in dossier["content"] and not dossier["sent"]
    assert dossier["source_manifest"]["case_id"] == case_id
    assert road["id"] in dossier["source_manifest"]["task_ids"] and evidence_id in dossier["source_manifest"]["task_evidence_ids"]
    dossier_id = dossier["id"]
    drafted = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert drafted["escalation"] == "DRAFTED" and drafted["latest_check_cited"] is True
    assert client.get(f"/api/v1/escalations/{dossier_id}", headers=other).status_code == 404
    # BE-11: preparing an export writes an audit record, so it is never a GET.
    for suffix in ("", ".json", ".pdf"): assert client.get(f"/api/v1/escalations/{dossier_id}/export{suffix}", headers=citizen).status_code == 405
    assert client.post(f"/api/v1/escalations/{dossier_id}/export", headers=citizen).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.json", headers=citizen).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.json", headers=other).status_code == 404
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=citizen).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=other).status_code == 404
    approval = {"version": dossier["version"], "content_hash": dossier["content_hash"]}
    assert client.post(f"/api/v1/escalations/{dossier_id}/approve", headers=citizen, json=approval).json()["approved"]
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "APPROVED"
    from app.models import Escalation
    for db in app.dependency_overrides[session]():
        record = db.get(Escalation, dossier_id)
        record.source_manifest = {**record.source_manifest, "event_ids": []}
        db.commit()
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.json", headers=citizen).status_code == 409
    for db in app.dependency_overrides[session]():
        db.get(Escalation, dossier_id).source_manifest = dossier["source_manifest"]
        db.commit()
    json_export = client.post(f"/api/v1/escalations/{dossier_id}/export.json", headers=citizen)
    assert json_export.status_code == 200 and json_export.headers["cache-control"] == "private, no-store"
    assert json_export.json()["source_manifest"] == dossier["source_manifest"]
    assert json_export.json()["content_hash"] == dossier["content_hash"] and not json_export.json()["external_submission"]
    import app.main as main
    monkeypatch.setattr(main, "render_dossier_pdf", lambda *args: b"%PDF-synthetic")
    pdf = client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=citizen)
    assert pdf.status_code == 200 and pdf.content == b"%PDF-synthetic" and pdf.headers["content-type"] == "application/pdf"
    assert "Pothole remains" in client.post(f"/api/v1/escalations/{dossier_id}/export", headers=citizen).text
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "EXPORT_PREPARED"
    changed = client.patch(f"/api/v1/escalations/{dossier_id}", headers=citizen, json={"content": "Redacted follow-up", "version": dossier["version"]}).json()
    assert not changed["approved"] and changed["version"] == 2
    assert changed["source_manifest"] is None
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "DRAFTED"
    replayed = client.post(f"/api/v1/cases/{case_id}/escalations", headers=dossier_headers).json()
    assert replayed["id"] == dossier_id and replayed["content"] == "Redacted follow-up" and replayed["version"] == 2
    assert client.post(f"/api/v1/escalations/{dossier_id}/approve", headers=citizen, json=approval).status_code == 409
    assert client.patch(f"/api/v1/escalations/{dossier_id}", headers=citizen, json={"content": "Stale overwrite", "version": dossier["version"]}).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/export", headers=citizen).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.json", headers=citizen).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=citizen).status_code == 409
    assert client.post(f"/api/v1/escalations/{dossier_id}/approve", headers=citizen, json={"version": changed["version"], "content_hash": changed["content_hash"]}).status_code == 200
    def failed_render(*args):
        raise main.PDFTextIntegrityError("synthetic text mismatch")
    monkeypatch.setattr(main, "render_dossier_pdf", failed_render)
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=citizen).status_code == 422
    def missing_renderer(*args):
        raise main.PDFRendererUnavailable("synthetic missing renderer")
    monkeypatch.setattr(main, "render_dossier_pdf", missing_renderer)
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=citizen).status_code == 503
    assert client.post(f"/api/v1/escalations/{dossier_id}/export", headers=citizen).text == "Redacted follow-up"
    redacted = client.post(f"/api/v1/escalations/{dossier_id}/export.json", headers=citizen).json()
    assert redacted["source_manifest"] is None and redacted["content"] == "Redacted follow-up"
    assert client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]["escalation"] == "EXPORT_PREPARED"
    from app.models import EscalationExport
    for db in app.dependency_overrides[session]():
        exports = db.query(EscalationExport).filter_by(escalation_id=dossier_id).order_by(EscalationExport.version, EscalationExport.format).all()
        assert [(item.version, item.content_hash, item.format) for item in exports] == [(dossier["version"], dossier["content_hash"], "json"), (dossier["version"], dossier["content_hash"], "pdf"), (dossier["version"], dossier["content_hash"], "text"), (changed["version"], changed["content_hash"], "json"), (changed["version"], changed["content_hash"], "text")]
    def changed_during_render(*args):
        for db in app.dependency_overrides[session]():
            item = db.get(Escalation, dossier_id)
            item.content = "Changed during rendering"
            item.version += 1
            item.approved = False
            db.commit()
        return b"%PDF-stale"
    monkeypatch.setattr(main, "render_dossier_pdf", changed_during_render)
    assert client.post(f"/api/v1/escalations/{dossier_id}/export.pdf", headers=citizen).status_code == 409
    for db in app.dependency_overrides[session]():
        assert db.query(EscalationExport).filter_by(escalation_id=dossier_id, format="pdf").count() == 1
    assert client.get(f"/api/v1/cases/{case_id}/resolution", headers=citizen).json()["outcome"] == "CITIZEN_DISPUTES"

def test_officer_upload_rechecks_assignment_after_processing(client, monkeypatch):
    import app.main as main
    from sqlalchemy import select
    from app.models import Task, TaskEvidence
    citizen = auth(client, "upload-reassignment@example.com")
    admin = login(client, "admin@example.com")
    old_officer = login(client, "officer@example.com")
    new_officer = login(client, "other-officer@example.com")
    old_id = client.get("/api/v1/users/me", headers=old_officer).json()["id"]
    new_id = client.get("/api/v1/users/me", headers=new_officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Synthetic pothole on test road", "location": "Test ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    cid = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "upload-reassignment"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{cid}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": old_id}).status_code == 200
    original = main.sanitize_image
    def reassign_during_processing(raw):
        result = original(raw)
        for db in app.dependency_overrides[session]():
            db.get(Task, task_id).assigned_to = new_id
            db.commit()
        return result
    monkeypatch.setattr(main, "sanitize_image", reassign_during_processing)
    image = io.BytesIO(); Image.new("RGB", (20, 20), "blue").save(image, "PNG")
    result = client.post(f"/api/v1/tasks/{task_id}/evidence", headers=old_officer, data={"description": "Synthetic photo"}, files={"file": ("photo.png", image.getvalue(), "image/png")})
    assert result.status_code == 404
    for db in app.dependency_overrides[session]():
        assert not db.scalars(select(TaskEvidence).where(TaskEvidence.task_id == task_id)).all()

def test_citizen_confirmation_is_separate_from_independent_physical_verification(client):
    citizen = auth(client, "confirmed-dimensions@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Large hole in the test street", "location": "Test ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    cid = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "confirmation"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{cid}", headers=citizen).json()["tasks"][0]["id"]
    client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id})
    assert client.post(f"/api/v1/cases/{cid}/official-responses", headers=officer, json={"text": "Reported closed"}).status_code == 200
    reviewed = client.get(f"/api/v1/cases/{cid}/resolution", headers=citizen).json()
    assert client.post(f"/api/v1/cases/{cid}/feedback", headers=citizen, json={"comment": "I believe it is fixed", "assessment_version": reviewed["version"]}).status_code == 200
    feedback = client.get(f"/api/v1/cases/{cid}/feedback", headers=citizen).json()
    assert len(feedback) == 1 and feedback[0]["assessment_version"] == reviewed["version"] and feedback[0]["decision"] == "CONFIRMED"
    dimensions = client.get(f"/api/v1/cases/{cid}/resolution", headers=citizen).json()["dimensions"]
    assert dimensions["lifecycle"] == "CLOSED" and dimensions["citizen_verification"] == "CONFIRMED"
    assert dimensions["administrative_outcome"] == "RESPONSE_RECORDED" and dimensions["evidence_assessment"] == "MISSING"
    assert dimensions["physical_resolution_established"] is False
    assert client.post(f"/api/v1/tasks/{task_id}/actions", headers=officer, json={"action": "late action"}).status_code == 409
    image = io.BytesIO(); Image.new("RGB", (20, 20), "blue").save(image, "PNG")
    late_upload = client.post(f"/api/v1/tasks/{task_id}/evidence", headers=officer, data={"description": "Late photograph"}, files={"file": ("photo.png", image.getvalue(), "image/png")})
    assert late_upload.status_code == 409
    assert client.get(f"/api/v1/cases/{cid}/resolution", headers=citizen).json()["version"] == reviewed["version"] + 1

def test_evidence_consent_validation_privacy_and_approval(client):
    owner = auth(client, "owner@example.com")
    other = auth(client, "other@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Large damaged area of the road", "location": "Test location", **map_point()}).json()
    draft_id = draft["id"]
    client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=owner)
    image = Image.new("RGB", (20, 20), "red")
    exif = Image.Exif(); exif[270] = "private metadata"
    buf = io.BytesIO(); image.save(buf, "JPEG", exif=exif)
    image_bytes = buf.getvalue()
    def upload(data, consent="true", headers=owner):
        return client.post("/api/v1/evidence", headers=headers, data={"draft_id": draft_id, "consent": consent}, files={"file": ("photo.jpg", data, "image/jpeg")})
    assert upload(image_bytes, "false").status_code == 422
    assert upload(b"not an image").status_code == 422
    assert upload(image_bytes, headers=other).status_code == 404
    result = upload(image_bytes)
    assert result.status_code == 201
    evidence_id = result.json()["id"]
    assert result.json()["draft_version"] == 2
    assert client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "evidence"}, json={"draft_id": draft_id}).status_code == 409
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=other).status_code == 404
    content = client.get(f"/api/v1/evidence/{evidence_id}/content", headers=owner)
    assert content.headers["cache-control"] == "private, no-store"
    with Image.open(io.BytesIO(content.content)) as sanitized:
        assert not sanitized.getexif()
    assessment = client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner).json()
    assert not assessment["classification_available"] and assessment["candidate_categories"] == []
    assert client.delete(f"/api/v1/evidence/{evidence_id}", headers=other).status_code == 404
    assert client.delete(f"/api/v1/evidence/{evidence_id}", headers=owner).status_code == 204
    assert client.get(f"/api/v1/evidence/{evidence_id}", headers=owner).status_code == 404
    assert client.get(f"/api/v1/complaint-drafts/{draft_id}", headers=owner).json()["version"] == 3

def test_citizen_can_upload_document_evidence_without_image_analysis(client):
    owner = auth(client, "document-owner@example.com")
    other = auth(client, "document-other@example.com")
    caps = client.get("/api/v1/system/capabilities", headers=owner).json()["evidence"]["media_types"]
    assert "application/pdf" in caps and "video/mp4" in caps
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Road collapse report with a PDF estimate", "location": "Test location", **map_point()}).json()
    pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
    uploaded = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("estimate.pdf", pdf, "application/pdf")})
    assert uploaded.status_code == 201
    evidence_id = uploaded.json()["id"]
    assert uploaded.json()["media_type"] == "application/pdf" and uploaded.json()["width"] == 0 and uploaded.json()["height"] == 0
    meta = client.get(f"/api/v1/evidence/{evidence_id}", headers=owner).json()
    assert meta["media_type"] == "application/pdf" and meta["capture"] is None
    content = client.get(f"/api/v1/evidence/{evidence_id}/content", headers=owner)
    assert content.status_code == 200 and content.content == pdf and content.headers["x-content-type-options"] == "nosniff"
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=other).status_code == 404
    assert client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner).status_code == 409
    assert client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**owner, "Idempotency-Key": "pdf-analysis"}, json={"provider": "keyless"}).status_code == 409

def test_assigned_officer_can_read_case_evidence(client):
    owner = auth(client, "photo-owner@example.com")
    stranger = auth(client, "photo-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    other_officer = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Large damaged area of the road", "location": "Test location", **map_point()}).json()
    image = io.BytesIO(); Image.new("RGB", (24, 16), "green").save(image, "JPEG")
    uploaded = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("photo.jpg", image.getvalue(), "image/jpeg")})
    assert uploaded.status_code == 201
    evidence_id = uploaded.json()["id"]
    client.post(f"/api/v1/evidence/{evidence_id}/analyze", headers=owner)
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={uploaded.json()['draft_version']}", headers=owner)
    case = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "photo-case"}, json={"draft_id": draft["id"]}).json()
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=officer).status_code == 404
    assert client.get(f"/api/v1/cases/{case['id']}", headers=officer).json().get("evidence_ids") in (None, [])
    task_id = client.get(f"/api/v1/cases/{case['id']}", headers=admin).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert evidence_id in client.get(f"/api/v1/cases/{case['id']}", headers=officer).json()["evidence_ids"]
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=officer).status_code == 200
    assessment = client.get(f"/api/v1/evidence/{evidence_id}/assessment", headers=officer).json()
    assert assessment["classification_available"] is False
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=other_officer).status_code == 404
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=stranger).status_code == 404
    assert client.delete(f"/api/v1/evidence/{evidence_id}", headers=officer).status_code == 404

def test_demo_seed_is_explicit_and_does_not_reset_existing_credentials(monkeypatch):
    from app import seed_demo
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(seed_demo, "SessionLocal", factory)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_PASSWORD", "original-test-password")
    with pytest.raises(SystemExit): seed_demo.main()
    monkeypatch.setenv("APP_ENV", "development")
    seed_demo.main()
    with factory() as db:
        before = db.query(User).filter_by(email="demo-admin@nagarsuno.local").one().password_hash
    monkeypatch.setenv("DEMO_PASSWORD", "different-test-password")
    seed_demo.main()
    with factory() as db:
        assert db.query(User).count() == 3
        assert db.query(User).filter_by(email="demo-admin@nagarsuno.local").one().password_hash == before
    engine.dispose()

def test_persisted_conversation_collects_and_creates_reviewable_draft(client):
    user = auth(client, "intake@example.com")
    other = auth(client, "intruder@example.com")
    assert client.post("/api/v1/conversations", headers=user, json={}).status_code == 403
    assert client.post("/api/v1/users/me/consents", headers=user, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    start = client.post("/api/v1/conversations", headers=user, json={})
    assert start.status_code == 201
    cid = start.json()["id"]
    assert start.json()["state"]["pending"] == "category"
    assert client.get(f"/api/v1/conversations/{cid}", headers=other).status_code == 404
    def send(text):
        revision = client.get(f"/api/v1/conversations/{cid}", headers=user).json()["revision"]
        return client.post(f"/api/v1/conversations/{cid}/messages", headers={**user, "Idempotency-Key": str(uuid4())}, json={"content": text, "expected_revision": revision})
    assert send("unknown").json()["state"]["pending"] == "category"
    assert send("pothole").json()["state"]["pending"] == "description"
    assert send("A pothole with a leaking water pipeline").json()["state"]["pending"] == "location"
    complete = send("Near the bus stop").json()
    assert complete["state"]["pending"] == "review"
    assert len(complete["state"]["routing"]) == 2
    draft_id = complete["draft_id"]
    open_row = client.get("/api/v1/conversations", headers=user).json()[0]
    assert open_row["id"] == cid and open_row["draft_id"] == draft_id and open_row["case_id"] is None
    restored = client.get(f"/api/v1/conversations/{cid}", headers=user).json()
    assert restored["draft_id"] == draft_id and restored["case_id"] is None and len(restored["messages"]) == 9
    assert client.post("/api/v1/cases", headers={**user, "Idempotency-Key": "intake"}, json={"draft_id": draft_id}).status_code == 409
    assert send("extra").status_code == 409
    assert client.patch(f"/api/v1/complaint-drafts/{draft_id}", headers=user, json={"category": "pothole", "description": "A pothole with a leaking water pipeline", "location": "Near the bus stop", **map_point()}).status_code == 200
    assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=2", headers=user).status_code == 200
    created_case = client.post("/api/v1/cases", headers={**user, "Idempotency-Key": "intake"}, json={"draft_id": draft_id})
    assert created_case.status_code == 201
    assert client.get("/api/v1/conversations", headers=user).json()[0]["case_id"] == created_case.json()["id"]
    assert client.get(f"/api/v1/conversations/{cid}", headers=user).json()["case_id"] == created_case.json()["id"]

def test_clarification_checkpoint_recovers_from_failed_domain_commit(client, monkeypatch):
    from sqlalchemy.orm import Session
    from app.checkpoints import checkpoint_store
    from app.intake_checkpoint import build_graph
    from app.models import Conversation
    user = auth(client, "checkpoint-intake@example.com")
    client.post("/api/v1/users/me/consents", headers=user, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    started = client.post("/api/v1/conversations", headers=user, json={}).json()
    cid = started["id"]
    assert started["clarification"]["type"] == "CLARIFICATION_REQUIRED"
    assert started["clarification"]["field"] == "category"
    initial = client.get(f"/api/v1/conversations/{cid}", headers=user).json()
    assert initial["clarification"]["interruption_id"] == started["clarification"]["interruption_id"]
    assert client.post(f"/api/v1/conversations/{cid}/messages", headers={**user, "Idempotency-Key": "category"}, json={"content": "pothole", "expected_revision": 0}).status_code == 200
    restored = client.get(f"/api/v1/conversations/{cid}", headers=user).json()
    assert restored["clarification"]["field"] == "description"
    thread = restored["state"]["_workflow_thread"]
    original_commit = Session.commit
    def failing_commit(db):
        if any(isinstance(item, Conversation) for item in db.dirty):
            raise RuntimeError("simulated conversation commit failure")
        return original_commit(db)
    monkeypatch.setattr(Session, "commit", failing_commit)
    with pytest.raises(RuntimeError):
        client.post(f"/api/v1/conversations/{cid}/messages", headers={**user, "Idempotency-Key": "description"}, json={"content": "Synthetic private description", "expected_revision": 1})
    monkeypatch.setattr(Session, "commit", original_commit)
    after_failure = client.get(f"/api/v1/conversations/{cid}", headers=user).json()
    assert after_failure["state"]["pending"] == "description"
    assert after_failure["clarification"] is None
    with checkpoint_store() as saver:
        snapshot = build_graph(saver).get_state({"configurable": {"thread_id": thread}})
        assert snapshot.values["pending"] == "location"
        assert "Synthetic private description" not in str(snapshot.values)
    retry = client.post(f"/api/v1/conversations/{cid}/messages", headers={**user, "Idempotency-Key": "description"}, json={"content": "Synthetic private description", "expected_revision": 1})
    assert retry.status_code == 200
    recovered = client.get(f"/api/v1/conversations/{cid}", headers=user).json()
    assert recovered["state"]["pending"] == "location"
    assert recovered["state"]["_workflow_thread"] != thread
    assert recovered["clarification"]["field"] == "location"
    assert [message["content"] for message in recovered["messages"]].count("Synthetic private description") == 1

def test_text_turn_replay_and_revision_conflicts(client):
    owner = auth(client, "turn-owner@example.com")
    other = auth(client, "turn-other@example.com")
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    for headers in (owner, other):
        assert client.post("/api/v1/users/me/consents", headers=headers, json=consent).status_code == 201
    cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    path = f"/api/v1/conversations/{cid}/messages"
    def send(key, content, revision, headers=owner):
        return client.post(path, headers={**headers, "Idempotency-Key": key}, json={"content": content, "expected_revision": revision})
    first = send("one", "pothole", 0)
    assert first.status_code == 200 and first.json()["revision"] == 1
    assert send("one", "pothole", 0).json() == first.json()
    assert send("one", "garbage", 0).status_code == 409
    assert send("new", "stale answer", 0).status_code == 409
    assert send("one", "pothole", 0, headers=other).status_code == 404
    assert send("two", "Deep pothole in the road", 1).json()["revision"] == 2
    final = send("three", "Near test market", 2)
    assert final.status_code == 200 and final.json()["draft_id"]
    assert send("three", "Near test market", 2).json() == final.json()
    assert send("one", "pothole", 0).json() == first.json()
    conversation = client.get(f"/api/v1/conversations/{cid}", headers=owner).json()
    assert len(conversation["messages"]) == 7
    assert conversation["draft_id"] == final.json()["draft_id"]
    assert client.post(path, headers=owner, json={"content": "x", "expected_revision": 3}).status_code == 422
    assert client.post(path, headers={**owner, "Idempotency-Key": "missing-revision"}, json={"content": "x"}).status_code == 422


def test_owner_can_attach_missing_map_point(client):
    owner = auth(client, "map-fix@example.com")
    other = auth(client, "map-other@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Deep pothole near the market entrance", "location": "Demo market", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "map-fix"}, json={"draft_id": draft["id"]}).json()["id"]
    detail = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    issue_id = detail["issue"]["id"]
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        from app.models import Issue, Draft
        issue = db.get(Issue, issue_id)
        issue.latitude = None
        issue.longitude = None
        issue.location_source = None
        issue.location_uncertainty_m = None
        stored = db.get(Draft, draft["id"])
        stored.latitude = None
        stored.longitude = None
        stored.location_source = None
        stored.location_uncertainty_m = None
        db.commit()
    dependency.close()
    missing = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    assert missing["issue"]["latitude"] is None
    denied = client.post(f"/api/v1/cases/{case_id}/map-point", headers=other, json=map_point())
    assert denied.status_code == 404
    attached = client.post(f"/api/v1/cases/{case_id}/map-point", headers=owner, json=map_point())
    assert attached.status_code == 200
    body = attached.json()
    assert body["latitude"] == map_point()["latitude"]
    assert body["longitude"] == map_point()["longitude"]
    assert body["location_source"] == "user_selected"
    again = client.post(f"/api/v1/cases/{case_id}/map-point", headers=owner, json=map_point("beta"))
    assert again.status_code == 409
    restored = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    assert restored["issue"]["latitude"] == map_point()["latitude"]
    assert restored["issue"]["longitude"] == map_point()["longitude"]
    timeline = client.get(f"/api/v1/cases/{case_id}/timeline", headers=owner).json()
    assert any(item["kind"] == "issue.map_point_added" for item in timeline)

def test_nearby_candidates_respect_privacy_and_do_not_merge(client):
    owner = auth(client, "geo-owner@example.com")
    viewer = auth(client, "geo-viewer@example.com")
    payload = {"category": "pothole", "description": "Deep pothole in the road", "location": "Private street address", "latitude": 12.9716, "longitude": 77.5946, "location_source": "user_selected", "location_uncertainty_m": 20}
    assert client.post("/api/v1/complaint-drafts", headers=owner, json={**payload, "longitude": None}).status_code == 422
    def submit_one(public, key):
        d = client.post("/api/v1/complaint-drafts", headers=owner, json={**payload, "public_issue": public}).json()
        client.post(f"/api/v1/complaint-drafts/{d['id']}/confirm?version=1", headers=owner)
        return client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": key}, json={"draft_id": d["id"]}).json()["id"]
    submit_one(False, "private")
    submit_one(True, "public")
    draft = client.post("/api/v1/complaint-drafts", headers=viewer, json={**payload, "latitude": 12.9717}).json()
    result = client.get(f"/api/v1/complaint-drafts/{draft['id']}/related-issues?radius_m=1500", headers=viewer)
    assert result.status_code == 200
    candidates = result.json()["candidates"]
    assert len(candidates) == 1 and candidates[0]["relationship"] == "nearby_same_category_candidate" and candidates[0]["location_precision"] == "coarse_grid"
    assert "Private street address" not in result.text and "latitude" not in candidates[0]
    assert client.get(f"/api/v1/complaint-drafts/{draft['id']}/related-issues", headers=owner).status_code == 404
    assert client.get("/api/v1/cases", headers=owner).json().__len__() == 2
    assert client.get("/api/v1/issues/geojson").status_code in (401, 403)
    geo = client.get("/api/v1/issues/geojson?limit=1", headers=viewer)
    assert geo.status_code == 200
    collection = geo.json()
    assert collection["type"] == "FeatureCollection" and len(collection["features"]) == 1
    feature = collection["features"][0]
    assert feature["geometry"] == {"type": "Point", "coordinates": [77.59, 12.97]}
    assert feature["properties"]["location_precision"] == "coarse_grid"
    assert feature["properties"]["location_uncertainty_m"] == 1000
    assert "Private street address" not in geo.text and "12.9716" not in geo.text
    assert collection["next_cursor"] is None
    assert client.get("/api/v1/issues/geojson?limit=101", headers=viewer).status_code == 422
    submit_one(True, "another-public")
    first = client.get("/api/v1/issues/geojson?limit=1", headers=viewer).json()
    second = client.get("/api/v1/issues/geojson", params={"limit": 1, "cursor": first["next_cursor"]}, headers=viewer).json()
    assert first["next_cursor"] and second["next_cursor"] is None
    assert first["features"][0]["id"] != second["features"][0]["id"]

def test_refresh_rotation_and_session_specific_logout(client):
    body = {"email": "sessions@example.com", "password": "test-password"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    first = client.post("/api/v1/auth/login", json=body).json()
    second = client.post("/api/v1/auth/login", json=body).json()
    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert rotated.status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 401
    rotated_data = rotated.json()
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + rotated_data["access_token"]}).status_code == 200
    assert client.post("/api/v1/auth/logout", headers={"Authorization": "Bearer " + rotated_data["access_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rotated_data["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + first["access_token"]}).status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + second["access_token"]}).status_code == 200

def test_session_list_and_revoke_other_sessions(client):
    body = {"email": "session-list@example.com", "password": "test-password"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    first = client.post("/api/v1/auth/login", json=body).json()
    second = client.post("/api/v1/auth/login", json=body).json()
    first_headers = {"Authorization": "Bearer " + first["access_token"]}
    second_headers = {"Authorization": "Bearer " + second["access_token"]}
    sessions = client.get("/api/v1/auth/sessions", headers=second_headers)
    assert sessions.status_code == 200
    rows = sessions.json()
    assert len(rows) == 2
    assert sum(1 for row in rows if row["current"]) == 1
    assert all(set(row) == {"id", "current", "expires_at", "revoked"} for row in rows)
    assert client.delete("/api/v1/auth/sessions/others", headers=second_headers).status_code == 204
    assert client.get("/api/v1/users/me", headers=second_headers).status_code == 200
    assert client.get("/api/v1/users/me", headers=first_headers).status_code == 401
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert refreshed.status_code == 401
    remaining = client.get("/api/v1/auth/sessions", headers=second_headers).json()
    assert any(row["current"] and not row["revoked"] for row in remaining)
    assert any(not row["current"] and row["revoked"] for row in remaining)

def test_login_throttle_persists_and_returns_retry_after(client):
    import time
    from app.main import digest, secret
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        db.add_all([LoginAttempt(source_hash=digest(secret + ":login:testclient"), attempted_at=int(time.time())) for _ in range(20)])
        db.commit()
    dependency.close()
    response = client.post("/api/v1/auth/login", json={"email": "missing@example.com", "password": "test-password"})
    assert response.status_code == 429 and response.headers["retry-after"] == "60"

def test_register_and_refresh_are_rate_limited(client):
    import time
    from app.main import digest, secret
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        db.add_all([LoginAttempt(source_hash=digest(secret + ":register:testclient"), attempted_at=int(time.time())) for _ in range(20)])
        db.add_all([LoginAttempt(source_hash=digest(secret + ":refresh:testclient"), attempted_at=int(time.time())) for _ in range(20)])
        db.commit()
    dependency.close()
    register = client.post("/api/v1/auth/register", json={"email": "limited-register@example.com", "password": "test-password"})
    assert register.status_code == 429 and register.headers["retry-after"] == "60"
    refresh = client.post("/api/v1/auth/refresh", json={"refresh_token": "x" * 32})
    assert refresh.status_code == 429 and refresh.headers["retry-after"] == "60"

def test_expired_session_rejects_access_and_refresh(client):
    from app.main import digest
    from app.models import AuthSession
    body = {"email": "expired@example.com", "password": "test-password"}
    client.post("/api/v1/auth/register", json=body)
    login_result = client.post("/api/v1/auth/login", json=body).json()
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        db.query(AuthSession).filter_by(refresh_hash=digest(login_result["refresh_token"])).one().expires_at = 1
        db.commit()
    dependency.close()
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + login_result["access_token"]}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": login_result["refresh_token"]}).status_code == 401

def test_resolution_checks_separate_evidence_from_completion():
    from app.domain import assess
    result = assess("Closed", has_evidence=False, tasks=[{"id": "road", "status": "COMPLETED"}], has_work_action=True)
    assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    result = assess("Closed", has_evidence=True, tasks=[{"id": "road", "status": "BLOCKED_BY_DEPENDENCY"}])
    assert result["outcome"] == "INCOMPLETE_RESPONSIBILITIES"
    assert result["checks"]["blocked_task_ids"] == ["road"]
    assert not result["checks"]["physical_resolution_established"]
    result = assess("Closed", has_evidence=True, tasks=[{"id": "road", "status": "COMPLETED"}], has_work_action=True)
    assert result["outcome"] == "CITIZEN_VERIFICATION_PENDING"
    assert not result["checks"]["physical_resolution_established"]

def test_checkpointed_approval_api_enforces_ownership_staleness_and_replay(client):
    owner = auth(client, "graph-owner@example.com")
    other = auth(client, "graph-other@example.com")
    body = {"category": "pothole", "description": "Road is badly damaged near school", "location": "Test street", **map_point()}
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json=body).json()
    draft_id = draft["id"]
    start = client.post(f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version=1", headers=owner)
    assert start.status_code == 201 and start.json()["interruption"]["draft_version"] == 1
    workflow_id = start.json()["workflow_id"]
    decision = {"action": "approve", "draft_version": 1}
    assert client.get(f"/api/v1/approval-workflows/{workflow_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/approval-workflows/{workflow_id}", headers=owner).json()["allowed_actions"] == ["approve", "reject"]
    assert client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=other, json=decision).status_code == 404
    assert client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json=decision).json()["status"] == "APPROVE"
    assert client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json=decision).status_code == 200
    assert client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json={"action": "reject", "draft_version": 1}).status_code == 409
    assert client.patch(f"/api/v1/complaint-drafts/{draft_id}", headers=owner, json=body).status_code == 200
    assert client.get(f"/api/v1/approval-workflows/{workflow_id}", headers=owner).json()["stale"]
    assert client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json=decision).status_code == 409
    assert client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "graph"}, json={"draft_id": draft_id}).status_code == 409
    next_workflow = client.post(f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version=2", headers=owner).json()["workflow_id"]
    assert client.post(f"/api/v1/approval-workflows/{next_workflow}/resume", headers=owner, json={"action": "reject", "draft_version": 2}).json()["status"] == "REJECT"
    assert client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "graph"}, json={"draft_id": draft_id}).status_code == 409

def test_graph_decision_recovers_after_domain_commit_failure(client, monkeypatch):
    from sqlalchemy.orm import Session
    from app.models import ApprovalWorkflow
    owner = auth(client, "recovery@example.com")
    body = {"category": "pothole", "description": "Large pothole near the school", "location": "Test street", **map_point()}
    draft_id = client.post("/api/v1/complaint-drafts", headers=owner, json=body).json()["id"]
    workflow_id = client.post(f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version=1", headers=owner).json()["workflow_id"]
    original_commit = Session.commit
    def failing_commit(db):
        if any(isinstance(item, ApprovalWorkflow) and item.status == "APPROVE" for item in db.dirty):
            raise RuntimeError("simulated domain commit failure")
        return original_commit(db)
    monkeypatch.setattr(Session, "commit", failing_commit)
    with pytest.raises(RuntimeError):
        client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json={"action": "approve", "draft_version": 1})
    monkeypatch.setattr(Session, "commit", original_commit)
    assert client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json={"action": "reject", "draft_version": 1}).status_code == 409
    replay = client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=owner, json={"action": "approve", "draft_version": 1})
    assert replay.status_code == 200 and replay.json()["status"] == "APPROVE"
    assert client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "recovery"}, json={"draft_id": draft_id}).status_code == 201

def test_consent_revocation_and_optional_memory_isolation(client):
    owner = auth(client, "privacy-owner@example.com")
    other = auth(client, "privacy-other@example.com")
    def consent(purpose, granted):
        return client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": purpose, "granted": granted, "policy_version": "v1"})
    assert client.post("/api/v1/memory/records", headers=owner, json={"key": "preferred_locality", "value": "Test locality"}).status_code == 403
    assert consent("OPTIONAL_PERSONAL_MEMORY", True).status_code == 201
    memory = client.post("/api/v1/memory/records", headers=owner, json={"key": "preferred_locality", "value": "Test locality"}).json()
    assert client.delete(f"/api/v1/memory/records/{memory['id']}", headers=other).status_code == 404
    assert client.get("/api/v1/memory/records", headers=owner).json()[0]["value"] == "Test locality"
    assert consent("OPTIONAL_PERSONAL_MEMORY", False).status_code == 201
    assert client.get("/api/v1/memory/records", headers=owner).status_code == 403
    assert consent("OPTIONAL_PERSONAL_MEMORY", True).status_code == 201
    assert client.get("/api/v1/memory/records", headers=owner).json() == []
    assert consent("CONVERSATION_STORAGE", True).status_code == 201
    conversation_id = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    assert consent("CONVERSATION_STORAGE", False).status_code == 201
    assert client.post(f"/api/v1/conversations/{conversation_id}/messages", headers={**owner, "Idempotency-Key": "denied"}, json={"content": "pothole", "expected_revision": 0}).status_code == 403
    assert client.get(f"/api/v1/conversations/{conversation_id}", headers=owner).status_code == 200
    prefs = client.put("/api/v1/users/me/preferences", headers=owner, json={"language": "kn", "communication": "voice", "slow_speech": True}).json()
    assert prefs["language"] == "kn" and prefs["supported_intake_languages"] == ["en", "hi", "kn"]

def test_conversation_supports_interface_language_prompts(client):
    owner = auth(client, "intake-language@example.com")
    assert client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    hindi = client.post("/api/v1/conversations", headers=owner, json={"language": "hi"})
    assert hindi.status_code == 201
    body = hindi.json()
    assert body["language"] == "hi"
    assert body["state"]["question"] == "आप किस समस्या के बारे में बताना चाहते हैं? अपने शब्दों में बताइए।"
    next_turn = client.post(f"/api/v1/conversations/{body['id']}/messages", headers={**owner, "Idempotency-Key": "hindi-category"}, json={"content": "pothole", "expected_revision": body["revision"]}).json()
    assert next_turn["state"]["question"] == "क्या आप थोड़ा और बता सकते हैं? आपको क्या दिख रहा है, और यह कब से है?"
    kannada = client.post("/api/v1/conversations", headers=owner, json={"language": "kn"})
    assert kannada.status_code == 201
    assert kannada.json()["state"]["question"] == "ನೀವು ಯಾವ ಸಮಸ್ಯೆಯ ಬಗ್ಗೆ ಹೇಳಲು ಬಯಸುತ್ತೀರಿ? ನಿಮ್ಮ ಮಾತಿನಲ್ಲೇ ಹೇಳಿ."
    assert client.post("/api/v1/conversations", headers=owner, json={"language": "fr-CA"}).status_code == 422

def test_expired_memory_cleanup_preserves_other_data(client):
    from app.memory_cleanup import purge_expired_memories
    from app.models import MemoryRecord
    from app import worker
    owner = auth(client, "memory-expiry@example.com")
    client.post("/api/v1/users/me/consents", headers=owner, json={"purpose": "OPTIONAL_PERSONAL_MEMORY", "granted": True, "policy_version": "v1"})
    ids = [client.post("/api/v1/memory/records", headers=owner, json={"key": "preferred_locality", "value": value}).json()["id"] for value in ("expired", "future", "no expiry")]
    factory = app.dependency_overrides[session]
    for db in factory():
        db.get(MemoryRecord, ids[0]).expires_at = 100
        db.get(MemoryRecord, ids[1]).expires_at = 101
        db.commit()
        assert purge_expired_memories(db, now=100) == 1
        assert db.get(MemoryRecord, ids[0]) is None
        assert db.get(MemoryRecord, ids[1]) is not None
        assert db.get(MemoryRecord, ids[2]) is not None
        assert purge_expired_memories(db, now=100) == 0
    assert worker.celery_app.conf.beat_schedule["purge-expired-memories"]["task"] == "nagarsuno.purge_expired_memories"

def test_demo_login_capabilities_and_assigned_case_read(client, monkeypatch):
    from app.intake import CATEGORIES, SUPPORTED_INTAKE_LANGUAGES
    from conftest import demo_headers, demo_login_payload
    capabilities = client.get("/api/v1/system/capabilities").json()
    assert capabilities["intake"]["categories"] == sorted(CATEGORIES)
    assert capabilities["intake"]["languages"] == list(SUPPORTED_INTAKE_LANGUAGES)
    assert capabilities["events"]["sse"] is True
    assert capabilities["events"]["sse_scope"] == "notifications_and_case_activity"
    assert capabilities["maps"]["public_geojson"] is True
    assert capabilities["maps"]["style_url"].startswith("https://")
    assert capabilities["external_submission"] is False
    assert capabilities["rti"]["direct_submit"] is False and capabilities["rti"]["portal_url"].startswith("https://")
    assert "CONVERSATION_STORAGE" in client.get("/api/v1/privacy/policy").json()["purposes"]
    assert "EXTERNAL_RTI_PORTAL_HANDOFF" in client.get("/api/v1/privacy/policy").json()["purposes"]
    group_id = "demo-group"
    citizen_headers = demo_headers(client, persona="citizen", group_id=group_id)
    officer_same_group = demo_headers(client, persona="officer", group_id=group_id)
    officer_other_group = demo_headers(client, persona="officer", group_id="other-demo")

    # Non-demo administrator access remains protected.
    admin_headers = login(client, "admin@example.com")
    assert client.get("/api/v1/officer/directory", headers=officer_same_group).status_code == 403

    directory = client.get("/api/v1/officer/directory", headers=admin_headers).json()
    seeded_officer_id = next(row["id"] for row in directory if row["email"] == "officer@example.com")
    client.post("/api/v1/users/me/consents", headers=citizen_headers, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    created = client.post("/api/v1/conversations", headers=citizen_headers, json={"language": "en"}).json()
    assert client.get("/api/v1/conversations", headers=citizen_headers).json()[0]["id"] == created["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen_headers, json={"category": "pothole", "description": "A deep pothole near the market", "location": "Demonstration market", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={draft['version']}", headers=citizen_headers)
    case = client.post("/api/v1/cases", headers={**citizen_headers, "Idempotency-Key": "demo-case"}, json={"draft_id": draft["id"]}).json()
    task_id = client.get(f"/api/v1/cases/{case['id']}", headers=citizen_headers).json()["tasks"][0]["id"]
    # Demo session isolation: only the matching demo-group officer may read the case without assignment.
    assert client.get(f"/api/v1/cases/{case['id']}", headers=officer_other_group).status_code == 404
    same_group = client.get(f"/api/v1/cases/{case['id']}", headers=officer_same_group)
    assert same_group.status_code == 200
    assert same_group.json()["issue"]["location"] == "Demonstration market"

    # Non-demo officers require explicit assignment by an administrator.
    seeded_officer_headers = login(client, "officer@example.com")
    assert client.get(f"/api/v1/cases/{case['id']}", headers=seeded_officer_headers).status_code == 404
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin_headers, json={"officer_id": seeded_officer_id}).status_code == 200
    assigned = client.get(f"/api/v1/cases/{case['id']}", headers=seeded_officer_headers).json()
    assert assigned["tasks"][0]["assigned_to"] == seeded_officer_id
    monkeypatch.setenv("APP_ENV", "production")
    assert client.post("/api/v1/auth/demo", json=demo_login_payload(persona="citizen", group_id="prod-demo")).status_code == 404

def test_valid_refreshes_are_never_throttled_but_invalid_ones_are(client):
    # Many people share one carrier-NAT IP; routine session refreshes must not
    # lock them out. Only guesses with invalid refresh tokens are limited.
    import time
    from app.main import digest, secret
    login = client.post("/api/v1/auth/demo", json={"persona": "citizen"})
    assert login.status_code == 200
    refresh_token = login.json()["refresh_token"]
    for _ in range(30):
        rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
        assert rotated.status_code == 200, rotated.text
        refresh_token = rotated.json()["refresh_token"]
    for _ in range(20):
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": "y" * 40}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": "y" * 40}).status_code == 429
    still_valid = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert still_valid.status_code == 200, still_valid.text

def test_successful_logins_do_not_consume_the_failure_budget(client):
    client.post("/api/v1/auth/register", json={"email": "budget@example.com", "password": "test-password-123"})
    for _ in range(25):
        assert client.post("/api/v1/auth/login", json={"email": "budget@example.com", "password": "test-password-123"}).status_code == 200
