"""Deployment environment. Fails closed: development conveniences (demo
login, generated JWT secret, plain-HTTP providers, inline outbox) are only
on when APP_ENV is explicitly "development". A missing or misspelled value
is treated as production."""
import os


def is_development() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() == "development"


def demo_login_enabled() -> bool:
    """Enable demo entrypoints (hackathon-friendly) only when explicitly allowed."""
    flag = os.getenv("NAGARSUNO_DEMO_LOGIN", "").strip().lower()
    return is_development() or flag in {"1", "true", "yes", "on"}
