"""Development-only inline outbox drain (no Celery worker locally)."""

import time
from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import session
from app.main import app
from app.models import Base
from fixture_data import map_point
from test_api import auth


@contextmanager
def isolated_app(tmp_path, monkeypatch, inline: str | None):
    import app.main as main
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setenv("APP_ENV", "development")
    if inline is None:
        monkeypatch.delenv("NAGARSUNO_INLINE_OUTBOX", raising=False)
    else:
        monkeypatch.setenv("NAGARSUNO_INLINE_OUTBOX", inline)
    monkeypatch.setattr(main, "INLINE_OUTBOX_INTERVAL_SECONDS", 0.05)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(main, "SessionLocal", factory)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[session] = override
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def make_case(client):
    owner = auth(client, "inline-outbox@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Large pothole near the road", "location": "Test street", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner)
    case_id = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "inline"}, json={"draft_id": draft["id"]}).json()["id"]
    return owner, case_id


def test_inline_outbox_delivers_notifications_when_enabled(tmp_path, monkeypatch):
    with isolated_app(tmp_path, monkeypatch, "1") as client:
        owner, case_id = make_case(client)
        deadline = time.monotonic() + 5
        notes = []
        while time.monotonic() < deadline and not notes:
            notes = client.get("/api/v1/notifications", headers=owner).json()
            time.sleep(0.05)
        assert [item["case_id"] for item in notes] == [case_id]


def test_inline_outbox_is_off_by_default(tmp_path, monkeypatch):
    with isolated_app(tmp_path, monkeypatch, None) as client:
        owner, _case_id = make_case(client)
        time.sleep(0.3)
        assert client.get("/api/v1/notifications", headers=owner).json() == []
