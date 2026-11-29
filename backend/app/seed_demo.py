"""Explicit local demo bootstrap. Never enable this in a public deployment."""
import os
import sys
from sqlalchemy import select
from .db import SessionLocal
from .main import hasher
from .models import User
from .settings import is_development

def main():
    if not is_development():
        sys.exit("Demo bootstrap is available only in development mode")
    password = os.getenv("DEMO_PASSWORD", "")
    if len(password) < 12:
        sys.exit("Set DEMO_PASSWORD to at least 12 characters before running this command")
    with SessionLocal() as db:
        for email, role in (("demo-citizen@nagarsuno.local", "citizen"), ("demo-officer@nagarsuno.local", "officer"), ("demo-admin@nagarsuno.local", "admin")):
            existing = db.scalar(select(User).where(User.email == email))
            if existing:
                if existing.role != role:
                    sys.exit(f"Existing account {email} has a different role; no roles were changed")
                continue
            db.add(User(email=email, role=role, password_hash=hasher.hash(password)))
        db.commit()
    print("Demo accounts created where absent. Existing accounts and passwords were not changed.")

if __name__ == "__main__": main()
