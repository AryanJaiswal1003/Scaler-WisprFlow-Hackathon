"""PL-1: development conveniences must be opt-in, never the default."""
import pytest

from app import seed_demo
from app.settings import is_development
from test_api import client  # noqa: F401  (shared API fixture)


@pytest.mark.parametrize("value", [None, "", "prod", "Production", "dev", " staging "])
def test_anything_but_an_explicit_development_value_is_not_development(monkeypatch, value):
    if value is None: monkeypatch.delenv("APP_ENV", raising=False)
    else: monkeypatch.setenv("APP_ENV", value)
    assert is_development() is False


@pytest.mark.parametrize("value", ["development", " Development "])
def test_explicit_development_is_development(monkeypatch, value):
    monkeypatch.setenv("APP_ENV", value)
    assert is_development() is True


def test_a_forgotten_app_env_switches_demo_login_off(client, monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    assert client.post("/api/v1/auth/demo", json={"persona": "citizen", "group_id": "missing-env"}).status_code == 404
    assert client.get("/api/v1/system/capabilities").json()["auth"]["demo_login"] is False


def test_a_forgotten_app_env_refuses_to_seed_demo_accounts(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("DEMO_PASSWORD", "long-enough-test-password")
    monkeypatch.setattr(seed_demo, "SessionLocal", None)  # must exit before touching any database
    with pytest.raises(SystemExit, match="development"): seed_demo.main()
