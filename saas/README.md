# NoviSentra SaaS Foundation — RBAC + Multi-Tenant Data Model

This is the foundation layer only, as agreed: database schema, ORM models,
and the access-control logic. No Flask routes or UI yet — that's the next
step once this is confirmed correct.

## What's here

| File | Purpose |
|---|---|
| `schema.sql` | Production Postgres DDL. Uses the `ltree` extension for the org hierarchy. |
| `models.py` | SQLAlchemy ORM models matching the schema exactly. |
| `permissions.py` | Pure, dependency-free RBAC rules — no database, no Flask. This is the core logic. |
| `auth.py` | Wires `permissions.py` to real database rows. Every user/org_unit creation must go through here. |
| `db.py` | Session setup, reads `DATABASE_URL` from environment. |
| `bootstrap.py` | One-time script: creates tables + the very first Novtek super-admin. |
| `test_permissions.py` | Real tests — 31 assertions, all passing, reproducing your exact ICICI scenario. Run with `python3 test_permissions.py`. |

## Why the permission logic has no fixed role names

Deliberately no `state_manager` / `branch_manager` enum anywhere. A user's
authority is just: which `org_unit` they're rooted at, plus whether
`is_admin=True` (can create org_units and users inside their own subtree)
or `False` (view-only operator). The *label* — "state manager", "district
head", whatever a given buyer calls it — lives on `org_unit.unit_type`,
which is free text. This is what lets ICICI have a 4-level tree
(state → district → city → branch) while a smaller retail buyer has a
1-level tree (org admin → store manager) with the exact same code.

## Setup (once you have a Postgres instance)

```bash
pip install -r requirements.txt

export DATABASE_URL="postgresql+psycopg2://user:pass@host:5432/novisentra"
export NOVTEK_ADMIN_USERNAME="novtek_admin"
export NOVTEK_ADMIN_PASSWORD="<a real password — not this one>"

python3 bootstrap.py
```

This creates every table and the first Novtek super-admin. Every account
after that — the ICICI org admin, every state/city/branch admin, every
operator — is created via `auth.create_user()` by whoever is already
logged in and has the right to create it, which is exactly what
`permissions.py` decides.

## Verifying the logic yourself

```bash
python3 test_permissions.py
```

31 tests, reproducing: Novtek → ICICI org admin → Rajasthan state admin →
Jaipur city admin → 3 branch managers, plus a second state (Gujarat) to
prove branches in one state can never see another. Includes a dedicated
test for the exact "does 'rajasthan2' accidentally match 'rajasthan'"
class of bug that broke the snapshot filename parser earlier in this
project — same mistake, different subsystem, guarded against here on
purpose.

## How this connects to the existing camera pipeline

Nothing in `main_web.py`, `camera_manager.py`, or the detection pipeline
needs to change to support this. The connection points are:

1. **`camera_config.yaml` becomes rows in the `cameras` table**, each tied
   to a branch-level `org_unit_id`, instead of one shared file for every
   camera in a single deployment.
2. **`alert_manager.send_alert()`** gets one addition: after building the
   alert dict it already builds today, it also inserts a row into
   `alerts` (and `snapshots`, pointing at the uploaded cloud storage key
   instead of a local file path) — stamped with that camera's
   `org_unit_id` and `organization_id`.
3. **Email/Telegram/WhatsApp delivery stays exactly as-is** — this system
   doesn't replace those channels, it sits alongside them as the
   queryable, role-scoped source of truth for the dashboard.

None of this is wired up yet — that's deliberately the next step, once
you've reviewed this foundation.

## What's NOT done yet (next steps, in order)

1. Flask routes for login/session + the CRUD endpoints for
   organizations/org_units/users, all calling into `auth.py`.
2. The upload path from each branch's `snapshot_manager.py` to cloud
   object storage, writing the `storage_key` into the `snapshots` table.
3. A migration script for your current single-site `camera_config.yaml`
   into a first real `organizations` + `org_units` + `cameras` dataset.
4. The hierarchical admin panel UI.
