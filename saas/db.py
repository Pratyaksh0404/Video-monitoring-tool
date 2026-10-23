"""
saas/db.py
────────────
Database engine/session setup. Reads connection info from the
DATABASE_URL environment variable — never hardcoded, matching the same
convention already used everywhere else in NoviSentra (SMTP, Twilio,
Telegram, camera credentials all come from env vars, not config files).

Expected format:
    DATABASE_URL=postgresql+psycopg2://user:password@host:5432/novisentra
"""

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg2://localhost:5432/novisentra"
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session():
    """Yield a session, always closing it — use as a context manager or
    in a Flask `with get_session() as db:` pattern once wired into routes."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
