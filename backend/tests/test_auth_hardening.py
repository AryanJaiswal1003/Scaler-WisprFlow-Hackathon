"""BE-14 refresh-token reuse detection and per-account login limits."""
import app.main as main
from test_api import client  # noqa: F401  (shared API fixture)


def signed_in(client, email="reuse@example.com"):
    body = {"email": email, "password": "test-password-123"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    return client.post("/api/v1/auth/login", json=body).json()


def refresh(client, token):
    return client.post("/api/v1/auth/refresh", json={"refresh_token": token})


def test_replaying_a_rotated_refresh_token_signs_the_whole_session_out(client, monkeypatch):
    monkeypatch.setattr(main, "REFRESH_REUSE_GRACE_SECONDS", 0)
    stolen = signed_in(client)["refresh_token"]
    current = refresh(client, stolen).json()["refresh_token"]
    replay = refresh(client, stolen)
    assert replay.status_code == 401
    # The legitimate holder's newer token is now dead too: the session was revoked.
    assert refresh(client, current).status_code == 401


def test_a_near_simultaneous_duplicate_refresh_does_not_revoke_the_session(client):
    first = signed_in(client, "race@example.com")["refresh_token"]
    current = refresh(client, first).json()["refresh_token"]
    assert refresh(client, first).status_code == 401  # second request in the same moment
    assert refresh(client, current).status_code == 200


def test_failed_logins_lock_only_the_targeted_account_for_a_while(client):
    signed_in(client, "victim@example.com")
    signed_in(client, "neighbour@example.com")
    for _ in range(main.LOGIN_FAILURES_PER_ACCOUNT):
        assert client.post("/api/v1/auth/login", json={"email": "victim@example.com", "password": "wrong-password"}).status_code == 401
    locked = client.post("/api/v1/auth/login", json={"email": "Victim@Example.com ", "password": "test-password-123"})
    assert locked.status_code == 429 and locked.headers["retry-after"]
    assert client.post("/api/v1/auth/login", json={"email": "neighbour@example.com", "password": "test-password-123"}).status_code == 200
