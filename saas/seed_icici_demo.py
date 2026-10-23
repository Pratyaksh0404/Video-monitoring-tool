"""
saas/seed_icici_demo.py
──────────────────────────
Builds the exact hierarchy you described, for real, against a running
Postgres database: Novtek -> ICICI org admin -> Rajasthan state admin ->
Jaipur city admin -> 3 branch managers. Prints every username/password
it creates so you can actually log each one in and see what they can
and can't see, once this is wired into the web login (Milestone 2).

Run once, after bootstrap.py has already created the Novtek super-admin:

    export DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/novisentra
    python3 seed_icici_demo.py

Safe to re-run — skips anything that already exists by username, so it
won't duplicate rows or error out on a second run.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from env_loader import load_env
load_env()

from db import SessionLocal
from models import User
from auth import (
    create_organization, create_org_unit, create_user, PermissionDenied,
)


DEMO_PASSWORD = "ChangeMe123!"   # every seeded account uses this — CHANGE
                                  # before showing this to anyone outside
                                  # your own testing


def get_or_none(db, username):
    return db.query(User).filter_by(username=username).first()


def main():
    db = SessionLocal()

    novtek = db.query(User).filter_by(organization_id=None).first()
    if novtek is None:
        print("No Novtek super-admin found. Run bootstrap.py first.")
        sys.exit(1)

    created = []

    # ── Organization ─────────────────────────────────────────────────────
    org = None
    existing_org_admin = get_or_none(db, "icici_head")
    if existing_org_admin is not None:
        org = existing_org_admin.organization
        print(f"Organization already exists: {org.name}")
    else:
        org = create_organization(db, novtek, name="ICICI Bank",
                                  primary_profile="bank_security")
        db.commit()
        created.append(("Organization", org.name, "-", "-"))

    # ── ICICI org-wide admin (org_unit_id = None = whole org) ──────────────
    icici_head = get_or_none(db, "icici_head")
    if icici_head is None:
        icici_head = create_user(
            db, novtek, organization_id=org.id, org_unit_id=None,
            username="icici_head", password=DEMO_PASSWORD, is_admin=True,
        )
        db.commit()
        created.append(("ICICI org admin (all of India)", "icici_head", DEMO_PASSWORD, "-"))

    # ── Rajasthan state admin ───────────────────────────────────────────
    rajasthan_unit = None
    for u in org.org_units:
        if u.name == "Rajasthan":
            rajasthan_unit = u
    if rajasthan_unit is None:
        rajasthan_unit = create_org_unit(
            db, icici_head, organization_id=org.id, parent_unit_id=None,
            unit_type="state", name="Rajasthan",
        )
        db.commit()

    rajasthan_admin = get_or_none(db, "rajasthan_admin")
    if rajasthan_admin is None:
        rajasthan_admin = create_user(
            db, icici_head, organization_id=org.id, org_unit_id=rajasthan_unit.id,
            username="rajasthan_admin", password=DEMO_PASSWORD, is_admin=True,
        )
        db.commit()
        created.append(("Rajasthan state admin", "rajasthan_admin", DEMO_PASSWORD, "Rajasthan only"))

    # ── Jaipur city admin ────────────────────────────────────────────────
    jaipur_unit = None
    for u in db.query(type(rajasthan_unit)).filter_by(parent_unit_id=rajasthan_unit.id).all():
        if u.name == "Jaipur":
            jaipur_unit = u
    if jaipur_unit is None:
        jaipur_unit = create_org_unit(
            db, rajasthan_admin, organization_id=org.id,
            parent_unit_id=rajasthan_unit.id, unit_type="city", name="Jaipur",
        )
        db.commit()

    jaipur_admin = get_or_none(db, "jaipur_admin")
    if jaipur_admin is None:
        jaipur_admin = create_user(
            db, rajasthan_admin, organization_id=org.id, org_unit_id=jaipur_unit.id,
            username="jaipur_admin", password=DEMO_PASSWORD, is_admin=True,
        )
        db.commit()
        created.append(("Jaipur city admin", "jaipur_admin", DEMO_PASSWORD, "Jaipur only"))

    # ── 3 branch managers under Jaipur ──────────────────────────────────
    for i in range(1, 4):
        branch_username = f"branch_{i}_manager"
        if get_or_none(db, branch_username) is not None:
            continue
        branch_unit = create_org_unit(
            db, jaipur_admin, organization_id=org.id,
            parent_unit_id=jaipur_unit.id, unit_type="branch",
            name=f"Branch #{i} — MI Road" if i == 1 else f"Branch #{i}",
        )
        db.commit()
        create_user(
            db, jaipur_admin, organization_id=org.id, org_unit_id=branch_unit.id,
            username=branch_username, password=DEMO_PASSWORD, is_admin=True,
        )
        db.commit()
        created.append((f"Branch #{i} manager", branch_username, DEMO_PASSWORD,
                        f"Branch #{i} only"))

    db.close()

    print("\n" + "=" * 72)
    print("Seed complete. Log in as each of these once web login is wired up:")
    print("=" * 72)
    for role, username, password, scope in created:
        print(f"  {role:32s} | {username:20s} | {password:14s} | sees: {scope}")
    if not created:
        print("  (nothing new — everything already existed from a previous run)")
    print("\nAll demo accounts use the SAME password on purpose, for testing "
          "only — change this in production. Try logging in as "
          "jaipur_admin and confirm you can see all 3 branches but NOT "
          "Rajasthan's other cities; try branch_1_manager and confirm you "
          "see only Branch #1.")


if __name__ == "__main__":
    main()
