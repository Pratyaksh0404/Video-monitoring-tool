"""
saas/bootstrap.py
────────────────────
One-time setup script. Run this exactly once against a fresh database:

    export DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/novisentra
    export NOVTEK_ADMIN_USERNAME=novtek_admin
    export NOVTEK_ADMIN_PASSWORD=<a real password>
    python3 bootstrap.py

Creates every table from models.py, then creates the very first Novtek
super-admin account directly (bypassing create_user()'s permission check
on purpose — there is no acting_user yet for the very first account to be
created by; every account after this one must go through auth.create_user()).
"""

import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from env_loader import load_env
load_env()   # loads .env from the project root — same as flask_app.py does,
             # so this script sees DATABASE_URL/NOVTEK_ADMIN_* without you
             # needing to $env:X="..." separately for every standalone script

from werkzeug.security import generate_password_hash

from db import engine, SessionLocal
from models import Base, User


def bootstrap():
    username = os.environ.get("NOVTEK_ADMIN_USERNAME")
    password = os.environ.get("NOVTEK_ADMIN_PASSWORD")

    if not username or not password:
        print("Set NOVTEK_ADMIN_USERNAME and NOVTEK_ADMIN_PASSWORD "
              "environment variables before running bootstrap.py.")
        sys.exit(1)

    print("Creating tables from models.py ...")
    Base.metadata.create_all(engine)

    db = SessionLocal()
    try:
        existing = db.query(User).filter_by(username=username).first()
        if existing is not None:
            print(f"User '{username}' already exists — nothing to do.")
            return

        admin = User(
            id=uuid.uuid4(),
            organization_id=None,   # None + None org_unit = Novtek super-admin
            org_unit_id=None,
            is_admin=True,
            username=username,
            password_hash=generate_password_hash(password),
            created_by_user_id=None,   # the one and only row allowed to have this be NULL
            is_active=True,
        )
        db.add(admin)
        db.commit()
        print(f"Novtek super-admin '{username}' created.")
    finally:
        db.close()


if __name__ == "__main__":
    bootstrap()
