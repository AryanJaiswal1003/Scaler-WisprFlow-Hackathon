import os
import sqlite3
import subprocess
import sys
from pathlib import Path
import pytest


def test_legacy_evidence_survives_private_storage_migrations(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "legacy-evidence.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("028")
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO evidence_assets (id,draft_id,owner_id,data,media_type,sha256,width,height,created_at) VALUES (?,?,?,?,?,?,?,?,?)", ("citizen", "draft", "user", b"old citizen bytes", "image/png", "a" * 64, 1, 1, "2026-01-01"))
        db.execute("INSERT INTO task_evidence (id,task_id,uploader_id,data,media_type,sha256,width,height,description,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)", ("officer", "task", "user", b"old officer bytes", "image/png", "b" * 64, 1, 1, "test", "2026-01-01"))
    upgrade("head")
    with sqlite3.connect(database) as db:
        for table, expected in (("evidence_assets", b"old citizen bytes"), ("task_evidence", b"old officer bytes")):
            assert db.execute(f"SELECT data, storage_object_id FROM {table}").fetchone() == (expected, None)
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(f"UPDATE {table} SET data = NULL")
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(f"UPDATE {table} SET storage_object_id = 'synthetic'")

def test_existing_assessments_are_preserved_and_numbered(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "migration.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("013")
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO resolution_assessments (id,case_id,response_id,outcome,explanation,checks,created_at) VALUES (?,?,?,?,?,?,?)", ("old-a", "case-1", "response-1", "INSUFFICIENT_EVIDENCE", "original", "{}", "2026-01-01 00:00:00"))
        db.execute("INSERT INTO resolution_assessments (id,case_id,response_id,outcome,explanation,checks,created_at) VALUES (?,?,?,?,?,?,?)", ("old-b", "case-1", "response-2", "INCOMPLETE_RESPONSIBILITIES", "later", "{}", "2026-01-02 00:00:00"))
    upgrade("head")
    with sqlite3.connect(database) as db:
        rows = db.execute("SELECT id, version, rules_version, explanation FROM resolution_assessments ORDER BY version").fetchall()
        assert rows == [("old-a", 1, "legacy", "original"), ("old-b", 2, "legacy", "later")]

def test_legacy_unsubmitted_approval_is_invalidated_for_routing_review(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "legacy.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("014")
    with sqlite3.connect(database) as db:
        for draft in ("pending", "submitted"):
            db.execute("INSERT INTO complaint_drafts (id,owner_id,category,description,location,version,confirmed_version,public_issue) VALUES (?,?,?,?,?,?,?,?)", (draft, "user-1", "pothole", "Test description", "Test street", 1, 1, False))
        db.execute("INSERT INTO citizen_cases (id,owner_id,draft_id,issue_id,idempotency_key,description,status,created_at) VALUES (?,?,?,?,?,?,?,?)", ("case-1", "user-1", "submitted", "issue-1", "key-1", "Test description", "ASSIGNED", "2026-01-01 00:00:00"))
    upgrade("head")
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT id, confirmed_version FROM complaint_drafts ORDER BY id").fetchall() == [("pending", None), ("submitted", 1)]

def test_legacy_case_dimensions_are_backfilled_without_losing_status(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "case-dimensions.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("020")
    with sqlite3.connect(database) as db:
        for status in ("ASSIGNED", "AWAITING_CITIZEN_VERIFICATION", "DISPUTED", "ESCALATION_DRAFTED", "RESOLVED"):
            db.execute("INSERT INTO citizen_cases (id,owner_id,draft_id,issue_id,idempotency_key,description,status,created_at) VALUES (?,?,?,?,?,?,?,?)", (status, "user", status, "issue", status, "synthetic", status, "2026-01-01"))
        db.execute("INSERT INTO official_responses (id,case_id,text,has_evidence,created_at) VALUES (?,?,?,?,?)", ("response", "DISPUTED", "reported", 0, "2026-01-01"))
        db.execute("INSERT INTO case_events (id,case_id,actor_id,kind,detail,created_at) VALUES (?,?,?,?,?,?)", ("event", "DISPUTED", "actor", "task.action", "synthetic", "2026-01-01"))
    upgrade("021")
    with sqlite3.connect(database) as db:
        rows = {row[0]: row[1:] for row in db.execute("SELECT id,status,lifecycle_status,administrative_outcome,citizen_verification FROM citizen_cases")}
    assert rows["ASSIGNED"] == ("ASSIGNED", "ASSIGNED", "OPEN", "NOT_REQUESTED")
    assert rows["AWAITING_CITIZEN_VERIFICATION"] == ("AWAITING_CITIZEN_VERIFICATION", "ASSIGNED", "OPEN", "PENDING")
    assert rows["DISPUTED"] == ("DISPUTED", "IN_PROGRESS", "RESPONSE_RECORDED", "DISPUTED")
    assert rows["ESCALATION_DRAFTED"][-1] == "DISPUTED"
    assert rows["RESOLVED"] == ("RESOLVED", "CLOSED", "OPEN", "CONFIRMED")

def test_legacy_escalations_survive_export_audit_migration(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "legacy-escalations.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("022")
    with sqlite3.connect(database) as db:
        for identifier in ("first", "second"):
            db.execute("INSERT INTO escalation_dossiers (id,case_id,owner_id,content,approved,version,created_at) VALUES (?,?,?,?,?,?,?)", (identifier, "case", "user", "retained text", False, 1, "2026-01-01"))
    upgrade("023")
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT id,content,creation_key FROM escalation_dossiers ORDER BY id").fetchall() == [("first", "retained text", None), ("second", "retained text", None)]

def test_legacy_escalation_approval_and_export_survive_manifest_migration(tmp_path):
    import hashlib
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "legacy-manifest.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("023")
    old_hash = hashlib.sha256(b"legacy approved text").hexdigest()
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO escalation_dossiers (id,case_id,owner_id,content,approved,version,approved_version,approved_hash,created_at) VALUES (?,?,?,?,?,?,?,?,?)", ("legacy", "case", "user", "legacy approved text", True, 1, 1, old_hash, "2026-01-01"))
        db.execute("INSERT INTO escalation_exports (id,escalation_id,actor_id,version,content_hash,created_at) VALUES (?,?,?,?,?,?)", ("export", "legacy", "user", 1, old_hash, "2026-01-01"))
    upgrade("024")
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT approved,approved_hash,source_manifest FROM escalation_dossiers WHERE id='legacy'").fetchone() == (1, old_hash, None)
        assert db.execute("SELECT content_hash,format FROM escalation_exports WHERE id='export'").fetchone() == (old_hash, "text")

def test_pending_deletion_survives_retry_metadata_migration(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "legacy-deletions.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("025")
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO conversation_deletions (id,owner_id,conversation_id,status,created_at) VALUES (?,?,?,?,?)", ("job", "user", "conversation", "PENDING", "2026-01-01"))
    upgrade("026")
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT status,attempt_count,last_attempt_at,last_error_code FROM conversation_deletions WHERE id='job'").fetchone() == ("PENDING", 0, None, None)

def test_legacy_officer_responses_survive_idempotency_migration(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "legacy-responses.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("027")
    with sqlite3.connect(database) as db:
        for identifier in ("first", "second"):
            db.execute("INSERT INTO official_responses (id,case_id,text,has_evidence,created_at) VALUES (?,?,?,?,?)", (identifier, "case", "Retained response", False, "2026-01-01"))
    upgrade("028")
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT id,text,created_by,idempotency_key,request_hash,result_snapshot FROM official_responses ORDER BY id").fetchall() == [("first", "Retained response", None, None, None, None), ("second", "Retained response", None, None, None, None)]

def test_existing_work_records_keep_their_department_task(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "event-subject.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + database.as_posix()}
    def upgrade(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade("026")
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO department_tasks (id,case_id,key,agency,action,depends_on,status,assigned_to) VALUES (?,?,?,?,?,?,?,?)", ("short", "case-1", "short", "Water", "Investigate", None, "COMPLETED", None))
        db.execute("INSERT INTO department_tasks (id,case_id,key,agency,action,depends_on,status,assigned_to) VALUES (?,?,?,?,?,?,?,?)", ("water", "case-1", "water", "Water", "Investigate reported water leak", None, "COMPLETED", None))
        db.execute("INSERT INTO department_tasks (id,case_id,key,agency,action,depends_on,status,assigned_to) VALUES (?,?,?,?,?,?,?,?)", ("same", "case-1", "same", "Road", "Inspect road", None, "READY", None))
        db.execute("INSERT INTO department_tasks (id,case_id,key,agency,action,depends_on,status,assigned_to) VALUES (?,?,?,?,?,?,?,?)", ("twin", "case-1", "twin", "Road", "Inspect road", None, "READY", None))
        db.execute("INSERT INTO case_events (id,case_id,actor_id,kind,detail,created_at) VALUES (?,?,?,?,?,?)", ("work", "case-1", "actor", "task.action", "Investigate reported water leak: Inspected leak", "2026-01-01"))
        db.execute("INSERT INTO case_events (id,case_id,actor_id,kind,detail,created_at) VALUES (?,?,?,?,?,?)", ("tied", "case-1", "actor", "task.action", "Inspect road: noted", "2026-01-01"))
        db.execute("INSERT INTO case_events (id,case_id,actor_id,kind,detail,created_at) VALUES (?,?,?,?,?,?)", ("plain", "case-1", "actor", "case.created", "Created internally", "2026-01-01"))
    upgrade("head")
    with sqlite3.connect(database) as db:
        rows = dict(db.execute("SELECT id, subject_id FROM case_events").fetchall())
    assert rows["work"] == "water"
    assert rows["tied"] is None
    assert rows["plain"] is None
