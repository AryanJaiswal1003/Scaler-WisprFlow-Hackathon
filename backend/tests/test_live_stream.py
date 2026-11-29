from fixture_data import draft_json, map_point
"""Opt-in network test: runs an isolated API and synthetic SQLite database."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import jwt
import pytest


@pytest.mark.skipif(os.getenv("TEST_LIVE_STREAM") != "1", reason="opt-in live server test")
def test_stream_over_real_http_and_logout(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + (tmp_path / "live-stream.db").as_posix(), "APP_ENV": "development", "JWT_SECRET": "synthetic-live-stream-secret-at-least-32-bytes"}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root, env=env, check=True, capture_output=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 30
        with httpx.Client(base_url=url, timeout=5) as client:
            while True:
                try:
                    if client.get("/health/live").status_code == 200: break
                except httpx.TransportError:
                    pass
                if server.poll() is not None or time.monotonic() >= deadline: pytest.fail("Isolated API did not start")
                time.sleep(0.1)
            login = {"email": "stream-synthetic@example.test", "password": "synthetic-password"}
            assert client.post("/api/v1/auth/register", json=login).status_code == 201
            session = client.post("/api/v1/auth/login", json=login).json()
            token = session["access_token"]
            claims = jwt.decode(token, env["JWT_SECRET"], algorithms=["HS256"])
            claims["exp"] = int(time.time()) + 4
            short_token = jwt.encode(claims, env["JWT_SECRET"], algorithm="HS256")
            short_headers = {"Authorization": f"Bearer {short_token}"}
            with client.stream("GET", "/api/v1/events/stream", headers=short_headers) as expiring:
                expiring_lines = expiring.iter_lines()
                assert next(expiring_lines) == "event: notifications.sync"
                assert "event: session.expired" not in list(expiring_lines)
            assert client.get("/api/v1/users/me", headers=short_headers).status_code == 401
            refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": session["refresh_token"]})
            assert refreshed.status_code == 200
            token = refreshed.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            with client.stream("GET", "/api/v1/events/stream", headers=headers) as response:
                assert response.status_code == 200
                lines = response.iter_lines()
                assert next(lines) == "event: notifications.sync"
                draft = client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "pothole", "description": "Synthetic damaged road", "location": "Synthetic location", **map_point()}).json()
                assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=headers).status_code == 200
                case_response = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": "live-stream-test"}, json={"draft_id": draft["id"]})
                assert case_response.status_code == 201
                case_id = case_response.json()["id"]
                subprocess.run([sys.executable, "-c", "from app.db import SessionLocal; from app.outbox import drain_notifications; db = SessionLocal(); drain_notifications(db); db.close()"], cwd=root, env=env, check=True, capture_output=True)
                assert any(line == "event: notifications.sync" for line in lines)
                with client.stream("GET", f"/api/v1/cases/{case_id}/events/stream", headers=headers) as case_stream:
                    case_lines = case_stream.iter_lines()
                    assert next(case_lines).startswith("id: ")
                    assert next(case_lines) == "event: case.activity"
                    user_id = client.get("/api/v1/users/me", headers=headers).json()["id"]
                    script = "from app.db import SessionLocal; from app.models import Event; import sys; db=SessionLocal(); db.add(Event(case_id=sys.argv[1],actor_id=sys.argv[2],kind='synthetic.change',detail='private synthetic detail')); db.commit(); db.close()"
                    subprocess.run([sys.executable, "-c", script, case_id, user_id], cwd=root, env=env, check=True, capture_output=True)
                    assert any('"type":"synthetic.change"' in line for line in case_lines)
                    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
                    assert any(line == "event: session.expired" for line in case_lines)
                assert any(line == "event: session.expired" for line in lines)
    finally:
        server.terminate()
        try: server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)
