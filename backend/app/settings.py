"""Deployment environment. Fails closed: development conveniences (demo
login, generated JWT secret, plain-HTTP providers, inline outbox) are only
on when APP_ENV is explicitly "development". A missing or misspelled value
is treated as production."""
import os


def is_development() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() == "development"
