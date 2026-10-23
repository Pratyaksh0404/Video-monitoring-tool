-- ============================================================================
-- schema.sql
-- ============================================================================
-- NoviSentra multi-tenant SaaS foundation.
--
-- Design summary (see chat for the full reasoning):
--   - organizations  = tenants / buyers (ICICI Bank, a retail chain, ...)
--   - org_units      = the delegation tree INSIDE one organization
--                       (country -> state -> city -> branch, or shallower/
--                       deeper as each buyer needs). Uses Postgres' native
--                       `ltree` extension so "give me everything under this
--                       node" is a single indexed query instead of a
--                       recursive CTE.
--   - users          = every login, at every level, including Novtek staff.
--                       A user's authority is entirely defined by which
--                       org_unit they are rooted at (org_unit_id) plus
--                       whether is_admin=true (can create org_units and
--                       users inside their own subtree) or false (operator
--                       / view-only). There is deliberately NO fixed role
--                       enum ("state_manager", "branch_manager", ...) —
--                       those are just org_unit.unit_type labels, because
--                       different buyers need different tree depths and a
--                       fixed enum can't flex to that.
--   - cameras        = attached to a branch-level (leaf) org_unit.
--   - alerts/snapshots = every row is stamped with BOTH org_unit_id and
--                       organization_id, denormalized directly onto the
--                       row, specifically so that every scoped dashboard
--                       query is a single indexed WHERE clause with no
--                       join required. This is the mechanism that makes
--                       per-branch / per-city / per-state / per-country
--                       data isolation actually fast at real volume.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS ltree;
CREATE EXTENSION IF NOT EXISTS "pgcrypto";  -- for gen_random_uuid()

-- ----------------------------------------------------------------------------
-- organizations — one row per buyer/tenant. Only Novtek staff can create these.
-- ----------------------------------------------------------------------------
CREATE TABLE organizations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL,
    -- The detection profile this buyer primarily operates under. Individual
    -- cameras can still be assigned a different profile_id if one buyer
    -- genuinely spans more than one context (e.g. a conglomerate running
    -- both warehouse_ops and retail_analytics sites) — this column is the
    -- default/primary product they purchased, not a hard constraint.
    primary_profile     TEXT NOT NULL
                        CHECK (primary_profile IN
                               ('guard_monitoring', 'bank_security',
                                'retail_analytics', 'warehouse_ops')),
    status              TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'suspended')),
    created_by_user_id  UUID,               -- FK added after users table exists
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- org_units — the delegation tree inside one organization.
-- ----------------------------------------------------------------------------
CREATE TABLE org_units (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    parent_unit_id      UUID REFERENCES org_units(id) ON DELETE CASCADE,
    -- Free-text label for what this level IS in this buyer's org — e.g.
    -- 'state', 'district', 'branch' for ICICI, or just 'store' for a small
    -- retailer with a flat 1-level tree. Not an enum on purpose — depth
    -- and naming vary per buyer.
    unit_type           TEXT NOT NULL,
    name                TEXT NOT NULL,
    -- ltree path, e.g. 'icici.rajasthan.jaipur.branch_147'. Each label is
    -- the org_unit's own id with dashes replaced by underscores (ltree
    -- labels can't contain dashes), so the path is always unique and stable
    -- even if two units share a display name ("Jaipur" in two states).
    path                LTREE NOT NULL,
    depth               INTEGER NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (organization_id, path)
);

CREATE INDEX idx_org_units_path        ON org_units USING GIST (path);
CREATE INDEX idx_org_units_org         ON org_units (organization_id);
CREATE INDEX idx_org_units_parent      ON org_units (parent_unit_id);

-- ----------------------------------------------------------------------------
-- users — every login in the system, including Novtek platform staff.
-- ----------------------------------------------------------------------------
CREATE TABLE users (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    -- NULL for Novtek super-admins only — they sit above every tenant.
    organization_id     UUID REFERENCES organizations(id) ON DELETE CASCADE,
    -- The org_unit this user is rooted at. NULL means "root of the whole
    -- organization" (used by the buyer's top-level org admin, e.g. the
    -- ICICI head office account). Also NULL for Novtek super-admins.
    org_unit_id         UUID REFERENCES org_units(id) ON DELETE CASCADE,
    -- true  = can create child org_units and child users inside their own
    --         subtree (a "manager" at whatever level they sit).
    -- false = operator / view-only dashboard user. Cannot create anyone.
    is_admin            BOOLEAN NOT NULL DEFAULT false,
    -- Novtek platform staff (organization_id IS NULL) are always treated
    -- as super-admins with unrestricted visibility — enforced in
    -- permissions.py, not by a role string here.
    username            TEXT NOT NULL UNIQUE,
    email               TEXT,
    phone               TEXT,
    password_hash       TEXT NOT NULL,
    created_by_user_id  UUID REFERENCES users(id),   -- NULL only for the bootstrap super-admin
    is_active           BOOLEAN NOT NULL DEFAULT true,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at       TIMESTAMPTZ,

    -- A user must either be a Novtek super-admin (no org, no unit) or
    -- belong to a real organization. Prevents an orphaned half-scoped row.
    CHECK (
        (organization_id IS NULL AND org_unit_id IS NULL)
        OR (organization_id IS NOT NULL)
    )
);

ALTER TABLE organizations
    ADD CONSTRAINT fk_org_created_by
    FOREIGN KEY (created_by_user_id) REFERENCES users(id);

CREATE INDEX idx_users_org       ON users (organization_id);
CREATE INDEX idx_users_org_unit  ON users (org_unit_id);

-- ----------------------------------------------------------------------------
-- cameras — attached to a branch-level (leaf) org_unit.
-- ----------------------------------------------------------------------------
CREATE TABLE cameras (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_unit_id         UUID NOT NULL REFERENCES org_units(id) ON DELETE CASCADE,
    name                TEXT NOT NULL,
    -- RTSP URL / webcam index / file path. Encrypt at the application layer
    -- before this reaches the database — see auth.py note.
    source              TEXT NOT NULL,
    profile_id          TEXT NOT NULL
                        CHECK (profile_id IN
                               ('guard_monitoring', 'bank_security',
                                'retail_analytics', 'warehouse_ops')),
    enabled             BOOLEAN NOT NULL DEFAULT true,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_cameras_org_unit ON cameras (org_unit_id);

-- ----------------------------------------------------------------------------
-- alerts — org_unit_id / organization_id are denormalized from cameras so
-- every scoped dashboard query is a single indexed WHERE, no join needed.
-- ----------------------------------------------------------------------------
CREATE TABLE alerts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    camera_id           UUID NOT NULL REFERENCES cameras(id) ON DELETE CASCADE,
    org_unit_id         UUID NOT NULL REFERENCES org_units(id) ON DELETE CASCADE,
    organization_id     UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    profile_id          TEXT NOT NULL,
    alert_type          TEXT NOT NULL,
    severity            TEXT NOT NULL CHECK (severity IN ('high', 'medium', 'low')),
    guard_id            TEXT,
    zone                TEXT,
    occurred_at         TIMESTAMPTZ NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_alerts_org_unit   ON alerts (org_unit_id, occurred_at DESC);
CREATE INDEX idx_alerts_org        ON alerts (organization_id, occurred_at DESC);
CREATE INDEX idx_alerts_camera     ON alerts (camera_id, occurred_at DESC);

-- ----------------------------------------------------------------------------
-- snapshots — evidence images. storage_key points into central cloud object
-- storage (e.g. S3), per the "admins should view evidence directly" decision.
-- ----------------------------------------------------------------------------
CREATE TABLE snapshots (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    alert_id            UUID NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    org_unit_id         UUID NOT NULL REFERENCES org_units(id) ON DELETE CASCADE,
    organization_id     UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    -- Cloud object storage key, e.g.:
    --   icici_bank/rajasthan/jaipur/branch_147/bank_security/2026-08-17/...jpg
    storage_key         TEXT NOT NULL,
    captured_at         TIMESTAMPTZ NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_snapshots_alert ON snapshots (alert_id);

-- ----------------------------------------------------------------------------
-- sessions — server-side session tokens, replacing the old per-deployment
-- SQLite sessions table with the exact same design (opaque token, stored
-- row, explicit revoke) — just backed by the central database now, since
-- login has moved from "per-install SQLite" to "central multi-tenant".
-- ----------------------------------------------------------------------------
CREATE TABLE sessions (
    token               TEXT PRIMARY KEY,
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at          TIMESTAMPTZ NOT NULL,
    revoked             BOOLEAN NOT NULL DEFAULT false
);

CREATE INDEX idx_sessions_user ON sessions (user_id);
CREATE INDEX idx_sessions_expires ON sessions (expires_at);

-- ----------------------------------------------------------------------------
-- consent_log — carried over unchanged from the old schema (privacy
-- policy acceptance tracking). Kept exactly as it was; not currently
-- populated in the data migrated from the old SQLite database.
-- ----------------------------------------------------------------------------
CREATE TABLE consent_log (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    accepted_by         TEXT NOT NULL,
    accepted_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    policy_version      TEXT NOT NULL
);
