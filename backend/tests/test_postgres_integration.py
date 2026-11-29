from fixture_data import draft_json, map_point
"""Opt-in PostgreSQL integration checks against a dedicated test database.

No tables or databases are dropped. Each run creates synthetic, uniquely named
records; point TEST_POSTGRES_URL and DATABASE_URL only at a disposable database.
"""
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import psycopg
import pytest
from fastapi.testclient import TestClient

URL = os.getenv("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not URL or os.getenv("DATABASE_URL") != URL, reason="requires explicit matching TEST_POSTGRES_URL and DATABASE_URL")

def account(client):
    email = f"pg-{uuid4()}@example.test"
    body = {"email": email, "password": "synthetic-password"}
    # Model distinct directly connected synthetic users so this integration
    # suite does not share one production login rate-limit bucket.
    with TestClient(client.app, client=(f"synthetic-{uuid4()}", 50000)) as onboarding:
        assert onboarding.post("/api/v1/auth/register", json=body).status_code == 201
        login = onboarding.post("/api/v1/auth/login", json=body)
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
    return {"Authorization": "Bearer " + token}

def create_draft(client, headers):
    response = client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "pothole", "description": "Pothole with a leaking water pipeline", "location": "Synthetic test location", **map_point()})
    assert response.status_code == 201
    return response.json()["id"]

def test_postgres_intake_clarification_survives_new_interpreter():
    from app.main import app
    with TestClient(app) as client:
        headers = account(client)
        assert client.post("/api/v1/users/me/consents", headers=headers, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
        started = client.post("/api/v1/conversations", headers=headers, json={}).json()
        cid = started["id"]
        assert client.post(f"/api/v1/conversations/{cid}/messages", headers={**headers, "Idempotency-Key": "category"}, json={"content": "pothole", "expected_revision": 0}).status_code == 200
        state = client.get(f"/api/v1/conversations/{cid}", headers=headers).json()["state"]
        code = "from app.intake_checkpoint import build_graph; from app.checkpoints import checkpoint_store; import sys; c={'configurable':{'thread_id':sys.argv[1]}}; s=checkpoint_store(); p=s.__enter__(); g=build_graph(p); print(g.get_state(c).interrupts[0].value['field']); s.__exit__(None,None,None)"
        recovered = subprocess.run([sys.executable, "-c", code, state["_workflow_thread"]], cwd=os.path.dirname(os.path.dirname(__file__)), check=True, capture_output=True, text=True)
        assert recovered.stdout.strip() == "description"
        assert client.post(f"/api/v1/conversations/{cid}/messages", headers={**headers, "Idempotency-Key": "description"}, json={"content": "Synthetic pothole description", "expected_revision": 1}).json()["state"]["pending"] == "location"

def test_postgres_conversation_deletion_removes_checkpoint_threads():
    from app.main import app
    from app.checkpoints import checkpoint_store
    from app.intake_checkpoint import build_graph, start_clarification
    with TestClient(app) as client:
        headers = account(client)
        assert client.post("/api/v1/users/me/consents", headers=headers, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
        started = client.post("/api/v1/conversations", headers=headers, json={}).json()
        cid, thread = started["id"], started["state"]["_workflow_thread"]
        orphan = start_clarification(cid, {"pending": "category", "question": "Synthetic orphan"})["_workflow_thread"]
        job = client.delete(f"/api/v1/conversations/{cid}", headers=headers)
        assert job.status_code == 202
        assert client.post(f"/api/v1/conversation-deletions/{job.json()['job_id']}/retry", headers=headers).json()["status"] == "COMPLETED"
        assert client.get(f"/api/v1/conversations/{cid}", headers=headers).status_code == 404
        with checkpoint_store() as saver:
            graph = build_graph(saver)
            for target in (thread, orphan):
                assert not graph.get_state({"configurable": {"thread_id": target}}).values

def test_postgres_conflicting_citizen_decisions_record_one_review():
    from app.main import app, hasher
    from app.db import SessionLocal
    from app.models import CitizenFeedback, Task, User
    from sqlalchemy import func, select
    with TestClient(app) as client:
        citizen = account(client)
        email = f"pg-officer-{uuid4()}@example.test"
        with SessionLocal() as db:
            officer = User(email=email, password_hash=hasher.hash("synthetic-password"), role="officer")
            db.add(officer); db.commit(); officer_id = officer.id
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "synthetic-password"}).json()["access_token"]
        officer_headers = {"Authorization": f"Bearer {token}"}
        draft_id = create_draft(client, citizen)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=citizen).status_code == 200
        case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": str(uuid4())}, json={"draft_id": draft_id}).json()["id"]
        with SessionLocal() as db:
            for task in db.scalars(select(Task).where(Task.case_id == case_id)):
                task.assigned_to = officer_id
            db.commit()
        response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer_headers, json={"text": "Synthetic officer response"})
        assert response.status_code == 200, response.text
        version = response.json()["assessment"]["version"]
        barrier = threading.Barrier(2)
        def decide(endpoint):
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                return concurrent_client.post(f"/api/v1/cases/{case_id}/{endpoint}", headers=citizen, json={"comment": "Synthetic review", "assessment_version": version})
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(decide, ["feedback", "dispute"]))
        assert sorted(item.status_code for item in results) == [200, 409], [item.text for item in results]
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(CitizenFeedback).where(CitizenFeedback.case_id == case_id)) == 1

def test_postgres_response_notification_delivered_once_under_competing_consumers():
    from app.main import app, hasher
    from app.db import SessionLocal
    from app.models import Notification, OutboxEvent, Task, User
    from app.outbox import drain_notifications
    from sqlalchemy import func, select
    with TestClient(app) as client:
        citizen = account(client)
        email = f"notification-officer-{uuid4()}@example.test"
        with SessionLocal() as db:
            officer = User(email=email, password_hash=hasher.hash("synthetic-password"), role="officer")
            db.add(officer); db.commit(); officer_id = officer.id
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "synthetic-password"}).json()["access_token"]
        draft_id = create_draft(client, citizen)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=citizen).status_code == 200
        case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": str(uuid4())}, json={"draft_id": draft_id}).json()["id"]
        with SessionLocal() as db:
            for task in db.scalars(select(Task).where(Task.case_id == case_id)): task.assigned_to = officer_id
            db.commit()
        response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers={"Authorization": f"Bearer {token}"}, json={"text": "Synthetic response"})
        assert response.status_code == 200
        with SessionLocal() as db:
            event_id = db.scalar(select(OutboxEvent.id).where(OutboxEvent.aggregate_id == case_id, OutboxEvent.event_type == "resolution.verification.requested"))
            assert event_id
        barrier = threading.Barrier(2)
        def consume():
            with SessionLocal() as db:
                barrier.wait(timeout=10)
                return drain_notifications(db)
        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(lambda _: consume(), range(2)))
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Notification).where(Notification.outbox_event_id == event_id)) == 1

def test_postgres_same_key_officer_response_creates_one_result_and_event():
    from app.main import app, hasher
    from app.db import SessionLocal
    from app.models import OfficialResponse, OutboxEvent, ResolutionAssessment, Task, User
    from sqlalchemy import func, select
    with TestClient(app) as client:
        citizen = account(client)
        email = f"response-officer-{uuid4()}@example.test"
        with SessionLocal() as db:
            officer = User(email=email, password_hash=hasher.hash("synthetic-password"), role="officer")
            db.add(officer); db.commit(); officer_id = officer.id
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "synthetic-password"}).json()["access_token"]
        draft_id = create_draft(client, citizen)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=citizen).status_code == 200
        cid = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": str(uuid4())}, json={"draft_id": draft_id}).json()["id"]
        with SessionLocal() as db:
            for task in db.scalars(select(Task).where(Task.case_id == cid)): task.assigned_to = officer_id
            db.commit()
        barrier = threading.Barrier(2)
        def send():
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                return concurrent_client.post(f"/api/v1/cases/{cid}/official-responses", headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "same-response"}, json={"text": "Synthetic response"})
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: send(), range(2)))
        assert [item.status_code for item in results] == [200, 200], [item.text for item in results]
        assert results[0].json() == results[1].json()
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(OfficialResponse).where(OfficialResponse.case_id == cid)) == 1
            assert db.scalar(select(func.count()).select_from(ResolutionAssessment).where(ResolutionAssessment.case_id == cid)) == 1
            assert db.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.aggregate_id == cid, OutboxEvent.event_type == "resolution.verification.requested")) == 1

def test_postgres_concurrent_escalation_creation_and_export_edit():
    from app.main import app, hasher
    from app.db import SessionLocal
    from app.models import Escalation, EscalationExport, Task, User
    from sqlalchemy import func, select
    with TestClient(app) as client:
        citizen = account(client)
        email = f"escalation-officer-{uuid4()}@example.test"
        with SessionLocal() as db:
            officer = User(email=email, password_hash=hasher.hash("synthetic-password"), role="officer")
            db.add(officer); db.commit(); officer_id = officer.id
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "synthetic-password"}).json()["access_token"]
        officer_headers = {"Authorization": f"Bearer {token}"}
        draft_id = create_draft(client, citizen)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=citizen).status_code == 200
        cid = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": str(uuid4())}, json={"draft_id": draft_id}).json()["id"]
        with SessionLocal() as db:
            for task in db.scalars(select(Task).where(Task.case_id == cid)): task.assigned_to = officer_id
            db.commit()
        assessment = client.post(f"/api/v1/cases/{cid}/official-responses", headers=officer_headers, json={"text": "Synthetic response"}).json()["assessment"]
        assert client.post(f"/api/v1/cases/{cid}/dispute", headers=citizen, json={"comment": "Synthetic dispute", "assessment_version": assessment["version"]}).status_code == 200
        barrier = threading.Barrier(2)
        def create():
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                return concurrent_client.post(f"/api/v1/cases/{cid}/escalations", headers={**citizen, "Idempotency-Key": "same-escalation"})
        with ThreadPoolExecutor(max_workers=2) as executor:
            created = list(executor.map(lambda _: create(), range(2)))
        assert [item.status_code for item in created] == [201, 201], [item.text for item in created]
        dossier = created[0].json()
        assert created[1].json()["id"] == dossier["id"]
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Escalation).where(Escalation.case_id == cid)) == 1
        eid = dossier["id"]
        assert client.post(f"/api/v1/escalations/{eid}/approve", headers=citizen, json={"version": dossier["version"], "content_hash": dossier["content_hash"]}).status_code == 200
        barrier = threading.Barrier(2)
        def export_or_edit(action):
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                if action == "export": return concurrent_client.post(f"/api/v1/escalations/{eid}/export", headers=citizen)
                return concurrent_client.patch(f"/api/v1/escalations/{eid}", headers=citizen, json={"content": "Synthetic updated dossier", "version": dossier["version"]})
        with ThreadPoolExecutor(max_workers=2) as executor:
            exported, edited = list(executor.map(export_or_edit, ["export", "edit"]))
        assert edited.status_code == 200 and exported.status_code in (200, 409)
        if exported.status_code == 200: assert exported.text == dossier["content"]
        with SessionLocal() as db:
            rows = db.scalars(select(EscalationExport).where(EscalationExport.escalation_id == eid)).all()
            assert len(rows) == (1 if exported.status_code == 200 else 0)
            if rows: assert rows[0].version == dossier["version"] and rows[0].content_hash == dossier["content_hash"]

def test_postgres_reassignment_blocks_inflight_officer_upload():
    import io
    from PIL import Image
    from app.main import app, hasher
    from app.db import SessionLocal
    from app.models import Task, TaskEvidence, User
    from sqlalchemy import func, select
    with TestClient(app) as client:
        citizen = account(client)
        email = f"upload-officer-{uuid4()}@example.test"
        with SessionLocal() as db:
            former = User(email=email, password_hash=hasher.hash("synthetic-password"), role="officer")
            replacement = User(email=f"replacement-{uuid4()}@example.test", password_hash=hasher.hash("synthetic-password"), role="officer")
            db.add_all([former, replacement]); db.commit()
            former_id, replacement_id = former.id, replacement.id
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "synthetic-password"}).json()["access_token"]
        officer = {"Authorization": f"Bearer {token}"}
        draft_id = create_draft(client, citizen)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=citizen).status_code == 200
        case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": str(uuid4())}, json={"draft_id": draft_id}).json()["id"]
        with SessionLocal() as db:
            task = db.scalar(select(Task).where(Task.case_id == case_id))
            task.assigned_to = former_id; task_id = task.id; db.commit()
        image = io.BytesIO(); Image.new("RGB", (20, 20), "blue").save(image, "PNG")
        dsn = URL.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(dsn) as blocker:
            blocker.execute("SELECT id FROM citizen_cases WHERE id = %s FOR UPDATE", (case_id,))
            def upload():
                with TestClient(app) as concurrent_client:
                    return concurrent_client.post(f"/api/v1/tasks/{task_id}/evidence", headers=officer, data={"description": "Synthetic test image"}, files={"file": ("photo.png", image.getvalue(), "image/png")})
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(upload)
                try:
                    deadline = time.monotonic() + 10
                    with psycopg.connect(dsn, autocommit=True) as observer:
                        waiting = 0
                        while time.monotonic() < deadline:
                            waiting = observer.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock' AND query ILIKE '%citizen_cases%'").fetchone()[0]
                            if waiting: break
                            time.sleep(0.05)
                        assert waiting, "Upload did not reach the locked case"
                    blocker.execute("UPDATE department_tasks SET assigned_to = %s WHERE id = %s", (replacement_id, task_id))
                    blocker.commit()
                finally:
                    blocker.rollback()
                result = future.result(timeout=10)
        assert result.status_code == 404, result.text
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(TaskEvidence).where(TaskEvidence.task_id == task_id)) == 0

def test_postgres_clarification_recovers_after_domain_commit_failure(monkeypatch):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from app.main import app
    from app.db import SessionLocal
    from app.models import Conversation, ConversationMessage, ConversationTurn
    with TestClient(app) as client:
        headers = account(client)
        assert client.post("/api/v1/users/me/consents", headers=headers, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
        cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]
        path = f"/api/v1/conversations/{cid}/messages"
        body = {"content": "pothole", "expected_revision": 0}
        keyed = {**headers, "Idempotency-Key": "recover-category"}
        original_commit = Session.commit
        def fail_commit(db):
            if any(isinstance(record, Conversation) and record.id == cid for record in db.dirty):
                raise RuntimeError("synthetic failure after checkpoint")
            return original_commit(db)
        monkeypatch.setattr(Session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="synthetic failure"):
            client.post(path, headers=keyed, json=body)
        monkeypatch.setattr(Session, "commit", original_commit)
        recovered = client.get(f"/api/v1/conversations/{cid}", headers=headers).json()
        assert recovered["revision"] == 0 and recovered["clarification"] is None
        response = client.post(path, headers=keyed, json=body)
        assert response.status_code == 200 and response.json()["revision"] == 1
        assert client.post(path, headers=keyed, json=body).json() == response.json()
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(ConversationTurn).where(ConversationTurn.conversation_id == cid)) == 1
            assert db.scalar(select(func.count()).select_from(ConversationMessage).where(ConversationMessage.conversation_id == cid)) == 3

def test_postgres_concurrent_text_turns_replay_and_reject_stale_answers():
    from app.main import app
    from app.db import SessionLocal
    from app.models import ConversationMessage, ConversationTurn
    from sqlalchemy import func, select
    with TestClient(app) as client:
        headers = account(client)
        assert client.post("/api/v1/users/me/consents", headers=headers, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
        cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]
        path = f"/api/v1/conversations/{cid}/messages"
        def race(requests):
            barrier = threading.Barrier(2)
            def send(request):
                key, content, revision = request
                with TestClient(app) as concurrent_client:
                    barrier.wait(timeout=10)
                    return concurrent_client.post(path, headers={**headers, "Idempotency-Key": key}, json={"content": content, "expected_revision": revision})
            with ThreadPoolExecutor(max_workers=2) as executor:
                return list(executor.map(send, requests))
        replay = race([("same", "pothole", 0), ("same", "pothole", 0)])
        assert [response.status_code for response in replay] == [200, 200], [response.text for response in replay]
        assert replay[0].json() == replay[1].json()
        conflict = race([("a", "First synthetic description", 1), ("b", "Second synthetic description", 1)])
        assert sorted(response.status_code for response in conflict) == [200, 409], [response.text for response in conflict]
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(ConversationTurn).where(ConversationTurn.conversation_id == cid)) == 2
            assert db.scalar(select(func.count()).select_from(ConversationMessage).where(ConversationMessage.conversation_id == cid)) == 5
        sid = client.post("/api/v1/voice/sessions", headers=headers, json={"conversation_id": cid}).json()["id"]
        barrier = threading.Barrier(2)
        def mixed(channel):
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                if channel == "voice":
                    return concurrent_client.post(f"/api/v1/voice/sessions/{sid}/turns", headers=headers, json={"turn_id": str(uuid4()), "transcript": "Synthetic voice location", "expected_revision": 2})
                return concurrent_client.post(path, headers={**headers, "Idempotency-Key": "text-location"}, json={"content": "Synthetic text location", "expected_revision": 2})
        with ThreadPoolExecutor(max_workers=2) as executor:
            mixed_results = list(executor.map(mixed, ["voice", "text"]))
        assert sorted(response.status_code for response in mixed_results) == [200, 409], [response.text for response in mixed_results]

def test_postgres_checkpoint_reopen_and_concurrent_idempotency():
    from app.main import app
    from app.db import SessionLocal
    from app.models import Case, Notification, OutboxEvent
    from app.outbox import drain_notifications
    from sqlalchemy import func, select
    with TestClient(app) as client:
        headers = account(client)
        draft_id = create_draft(client, headers)
        started = client.post(f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version=1", headers=headers)
        assert started.status_code == 201, started.text
        workflow_id = started.json()["workflow_id"]
        # A separate interpreter must be able to read the paused checkpoint.
        code = "from app.approval_graph import build_graph; from app.checkpoints import checkpoint_store; import sys; c={'configurable':{'thread_id':sys.argv[1]}}; s=checkpoint_store(); p=s.__enter__(); g=build_graph(p); print(g.get_state(c).values['draft_id']); s.__exit__(None,None,None)"
        recovered = subprocess.run([sys.executable, "-c", code, workflow_id], cwd=os.path.dirname(os.path.dirname(__file__)), check=True, capture_output=True, text=True)
        assert recovered.stdout.strip() == draft_id
        # Each route call also opens a new PostgreSQL checkpoint connection.
        resumed = client.post(f"/api/v1/approval-workflows/{workflow_id}/resume", headers=headers, json={"action": "approve", "draft_version": 1})
        assert resumed.status_code == 200, resumed.text
        barrier = threading.Barrier(2)
        key = f"pg-{uuid4()}"
        def submit():
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                return concurrent_client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft_id})
        with ThreadPoolExecutor(max_workers=2) as executor:
            replies = list(executor.map(lambda _: submit(), range(2)))
        assert [r.status_code for r in replies] == [201, 201], [r.text for r in replies]
        case_id = replies[0].json()["id"]
        assert replies[1].json()["id"] == case_id
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Case).where(Case.draft_id == draft_id)) == 1
            assert db.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.aggregate_id == case_id)) == 1
            assert drain_notifications(db) >= 1
            assert db.scalar(select(func.count()).select_from(Notification).where(Notification.case_id == case_id)) == 1

def test_postgres_draft_lock_revalidates_version_after_wait():
    from app.main import app
    from app.db import SessionLocal
    from app.models import Case
    from sqlalchemy import func, select
    with TestClient(app) as client:
        headers = account(client)
        draft_id = create_draft(client, headers)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=headers).status_code == 200
        dsn = URL.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(dsn) as lock_connection:
            lock_connection.execute("SELECT id FROM complaint_drafts WHERE id = %s FOR UPDATE", (draft_id,))
            def submit():
                with TestClient(app) as concurrent_client:
                    return concurrent_client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": f"locked-{uuid4()}"}, json={"draft_id": draft_id})
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(submit)
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    with psycopg.connect(dsn) as observer:
                        waiting = observer.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock' AND query LIKE %s", ("%complaint_drafts%FOR UPDATE%",)).fetchone()[0]
                    if waiting: break
                    time.sleep(0.05)
                if not waiting:
                    lock_connection.rollback()
                    future.result(timeout=10)
                    pytest.fail("Submission did not reach the locked draft row")
                lock_connection.execute("UPDATE complaint_drafts SET version = version + 1, confirmed_version = NULL WHERE id = %s", (draft_id,))
                lock_connection.commit()
                result = future.result(timeout=10)
                assert result.status_code == 409, result.text
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Case).where(Case.draft_id == draft_id)) == 0

def test_postgres_concurrent_refresh_and_notification_consumers():
    from app.main import app
    from app.db import SessionLocal
    from app.models import Notification
    from app.outbox import drain_notifications
    from sqlalchemy import func, select
    credentials = {"email": f"pg-refresh-{uuid4()}@example.test", "password": "synthetic-password"}
    with TestClient(app) as client:
        assert client.post("/api/v1/auth/register", json=credentials).status_code == 201
        login = client.post("/api/v1/auth/login", json=credentials).json()
        barrier = threading.Barrier(2)
        def refresh():
            with TestClient(app) as request_client:
                barrier.wait(timeout=10)
                return request_client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: refresh(), range(2)))
        assert sorted(response.status_code for response in responses) == [200, 401]
        token = next(response.json()["access_token"] for response in responses if response.status_code == 200)
        headers = {"Authorization": "Bearer " + token}
        draft_id = create_draft(client, headers)
        assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=headers).status_code == 200
        case_id = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": f"worker-{uuid4()}"}, json={"draft_id": draft_id}).json()["id"]
        barrier = threading.Barrier(2)
        def consume():
            with SessionLocal() as db:
                barrier.wait(timeout=10)
                return drain_notifications(db)
        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(lambda _: consume(), range(2)))
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Notification).where(Notification.case_id == case_id)) == 1

def test_postgres_concurrent_image_job_claim():
    import io
    from PIL import Image
    from app.main import app
    from app.db import SessionLocal
    from app.models import EvidenceAssessment, ProcessingJob
    from app.vision_jobs import process_next_image_job
    from sqlalchemy import func, select
    with TestClient(app) as client:
        headers = account(client)
        draft_id = create_draft(client, headers)
        image = io.BytesIO(); Image.new("RGB", (20, 20), "white").save(image, "PNG")
        evidence = client.post("/api/v1/evidence", headers=headers, data={"draft_id": draft_id, "consent": "true"}, files={"file": ("test.png", image.getvalue(), "image/png")})
        assert evidence.status_code == 201, evidence.text
        evidence_id = evidence.json()["id"]
        queued = client.post(f"/api/v1/evidence/{evidence_id}/analysis-jobs", headers={**headers, "Idempotency-Key": f"image-{uuid4()}"}, json={"provider": "keyless"})
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["id"]
        barrier = threading.Barrier(2)
        def process():
            with SessionLocal() as db:
                barrier.wait(timeout=10)
                return process_next_image_job(db)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: process(), range(2)))
        assert results.count(job_id) == 1
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            assert job.status == "SUCCEEDED" and job.attempt_count == 1
            assert db.scalar(select(func.count()).select_from(EvidenceAssessment).where(EvidenceAssessment.evidence_id == evidence_id)) == 1

def test_postgis_spatial_index_and_private_candidate_filtering():
    from app.main import app
    from app.db import engine, SessionLocal
    from app.models import Case
    from sqlalchemy import text
    with engine.begin() as connection:
        assert connection.execute(text("SELECT postgis_version() ")).scalar()
        connection.execute(text("SET LOCAL enable_seqscan = off"))
        plan = "\n".join(row[0] for row in connection.execute(text("""EXPLAIN SELECT id FROM infrastructure_issues
            WHERE latitude IS NOT NULL AND longitude IS NOT NULL
              AND ST_DWithin((ST_SetSRID(ST_MakePoint(longitude, latitude), 4326))::geography,
                (ST_SetSRID(ST_MakePoint(44.5432, 0.1234), 4326))::geography, 2300, false)""")))
        assert "ix_issues_geography_gist" in plan
    with TestClient(app) as client:
        owner, viewer = account(client), account(client)
        payload = {"category": "pothole", "description": "Synthetic pothole near a test location", "location": "Private synthetic street", "latitude": 0.1234, "longitude": 44.5432, "location_source": "user_selected"}
        def submit(public):
            draft = client.post("/api/v1/complaint-drafts", headers=owner, json={**payload, "public_issue": public, **map_point()}).json()
            assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200
            created = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": f"spatial-{uuid4()}"}, json={"draft_id": draft["id"]})
            assert created.status_code == 201, created.text
            with SessionLocal() as db: return db.get(Case, created.json()["id"]).issue_id
        private_id, public_id = submit(False), submit(True)
        viewer_draft = client.post("/api/v1/complaint-drafts", headers=viewer, json={**payload, "latitude": 0.1235}).json()
        result = client.get(f"/api/v1/complaint-drafts/{viewer_draft['id']}/related-issues?radius_m=1500", headers=viewer)
        assert result.status_code == 200, result.text
        candidates = result.json()["candidates"]
        assert public_id in [item["issue_id"] for item in candidates]
        assert private_id not in [item["issue_id"] for item in candidates]
        public_result = next(item for item in candidates if item["issue_id"] == public_id)
        assert public_result["location_precision"] == "coarse_grid"
        assert "Private synthetic street" not in result.text and "latitude" not in public_result
        owner_draft = client.post("/api/v1/complaint-drafts", headers=owner, json=payload).json()
        own_results = client.get(f"/api/v1/complaint-drafts/{owner_draft['id']}/related-issues?radius_m=1500", headers=owner).json()["candidates"]
        assert next(item for item in own_results if item["issue_id"] == private_id)["location_precision"] == "reported"

def test_postgis_prefilter_does_not_drop_public_grid_candidate():
    from app.main import app
    from app.db import SessionLocal
    from app.models import Case
    with TestClient(app) as client:
        owner, viewer = account(client), account(client)
        reported = {"category": "pothole", "description": "Synthetic road issue for grid boundary test", "location": "Synthetic grid location", "latitude": 14.12499, "longitude": 72.05499, "location_source": "user_selected", "public_issue": True}
        draft = client.post("/api/v1/complaint-drafts", headers=owner, json=reported).json()
        assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200
        created = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": f"grid-{uuid4()}"}, json={"draft_id": draft["id"]})
        assert created.status_code == 201
        with SessionLocal() as db: issue_id = db.get(Case, created.json()["id"]).issue_id
        query = {**reported, "latitude": 14.12, "longitude": 72.05, "public_issue": False}
        viewer_draft = client.post("/api/v1/complaint-drafts", headers=viewer, json=query).json()
        response = client.get(f"/api/v1/complaint-drafts/{viewer_draft['id']}/related-issues?radius_m=20", headers=viewer)
        assert response.status_code == 200, response.text
        candidate = next(item for item in response.json()["candidates"] if item["issue_id"] == issue_id)
        assert candidate["location_precision"] == "coarse_grid"
