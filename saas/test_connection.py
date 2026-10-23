"""
saas/test_connection.py
──────────────────────────
Run this FIRST, before bootstrap.py, before touching novisentra/auth/*
again. It does nothing except prove DATABASE_URL actually connects to a
real, reachable Postgres server. If this doesn't pass cleanly, nothing
else in Milestone 2 can work — don't proceed until it does.

    export DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/novisentra
    python3 test_connection.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from env_loader import load_env

def main():
    load_env()
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        print("✗ DATABASE_URL is not set. Set it in .env or the environment first.")
        sys.exit(1)

    print(f"Testing connection to: {db_url.split('@')[-1] if '@' in db_url else db_url}")

    try:
        from sqlalchemy import create_engine, text
    except ImportError:
        print("✗ sqlalchemy is not installed. Run: pip install -r saas/requirements.txt")
        sys.exit(1)

    try:
        engine = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 8})
        with engine.connect() as conn:
            result = conn.execute(text("SELECT version()")).scalar()
            print(f"✓ Connected successfully.")
            print(f"  Server: {result}")
    except Exception as e:
        print(f"✗ Connection FAILED: {type(e).__name__}: {e}")
        print("\nDo not proceed to bootstrap.py or touch novisentra/auth/* until this passes.")
        sys.exit(1)

    print("\n✓ Postgres is reachable. Safe to proceed with bootstrap.py.")


if __name__ == "__main__":
    main()
