"""
saas/migrate_sqlite_users.py
──────────────────────────────
One-time migration: copies every user from the OLD SQLite
config/novisentra.db into the new central Postgres database, as Novtek
platform-level accounts (organization_id=None) — since every user in
the old system was, by definition, someone with full access to the one
single-tenant deployment, which is exactly what a Novtek super-admin is
in the new model.

Password hashes are copied VERBATIM, not reset — the old system and the
new system both use werkzeug's generate_password_hash/check_password_hash
with the same defaults, so an existing hash verifies correctly against
the same plaintext password with zero changes. Nobody needs a password
reset because of this migration.

Run once, after bootstrap.py:

    export DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/novisentra
    python3 migrate_sqlite_users.py /path/to/old/config/novisentra.db
"""

import sys
import sqlite3
import uuid
import datetime
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from env_loader import load_env
load_env()

from db import SessionLocal
from models import User


def main():
    if len(sys.argv) != 2:
        print("Usage: python3 migrate_sqlite_users.py /path/to/novisentra.db")
        sys.exit(1)

    sqlite_path = sys.argv[1]
    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row

    old_users = conn.execute(
        "SELECT username, password_hash, role, created_at FROM users"
    ).fetchall()
    conn.close()

    if not old_users:
        print("No users found in the old database — nothing to migrate.")
        return

    db = SessionLocal()
    migrated, skipped = 0, 0
    try:
        for row in old_users:
            existing = db.query(User).filter_by(username=row["username"]).first()
            if existing is not None:
                print(f"  skip  {row['username']} (already exists)")
                skipped += 1
                continue

            try:
                created_at = datetime.datetime.fromisoformat(row["created_at"])
            except Exception:
                created_at = datetime.datetime.utcnow()

            new_user = User(
                id=uuid.uuid4(),
                organization_id=None,     # Novtek platform-level — see docstring
                org_unit_id=None,
                is_admin=(row["role"] == "admin"),
                username=row["username"],
                password_hash=row["password_hash"],   # copied verbatim, not re-hashed
                created_by_user_id=None,
                is_active=True,
                created_at=created_at,
            )
            db.add(new_user)
            db.commit()
            print(f"  ✓     {row['username']} (role={row['role']}) migrated, "
                  f"password unchanged")
            migrated += 1
    finally:
        db.close()

    print(f"\nDone. {migrated} user(s) migrated, {skipped} skipped (already existed).")
    print("Existing passwords for migrated users work exactly as before — "
          "no reset needed.")


if __name__ == "__main__":
    main()
