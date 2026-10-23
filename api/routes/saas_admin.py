"""
api/routes/saas_admin.py
────────────────────────────
The actual API a logged-in admin uses to build out their hierarchy —
create an organization (Novtek only), create org_units (states, cities,
branches, or whatever a given buyer calls them), and create the users
who administer each one. Every write here goes through
saas/auth.py's permission-enforced functions — nothing in this file
bypasses saas/permissions.py's rules.

Uses your EXISTING session auth unchanged (api.middleware.session_auth
.get_current_user()) — this does NOT require the auth-backend swap to be
re-applied. It bridges whatever user is currently logged in (today: the
old SQLite-backed User; after the swap: the Postgres-backed one) into a
saas.permissions.UserScope, so these routes work correctly either way.

Endpoints:
    POST /api/v1/saas/organizations       — create a tenant (Novtek only)
    POST /api/v1/saas/org-units           — create a node in the hierarchy
    POST /api/v1/saas/users               — create a scoped login
    GET  /api/v1/saas/hierarchy           — the org_unit tree this user can see
    GET  /api/v1/saas/users               — the users this user can see
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "saas"))

from flask import Blueprint, jsonify, request
from api.middleware.session_auth import require_login

saas_admin_bp = Blueprint("saas_admin", __name__)


def _build_scope(current_user, db):
    """
    Bridges the logged-in user (from the existing session auth) into a
    saas.permissions.UserScope, by looking up their corresponding row in
    the central saas database. Returns None if this user has no saas
    identity yet (e.g. still running the pre-migration SQLite auth) —
    callers should treat that as "not authorized for hierarchy actions."
    """
    from permissions import UserScope
    from models import User as SaasUser, OrgUnit

    saas_user = db.get(SaasUser, current_user.id)
    if saas_user is None:
        return None

    org_unit_path = None
    if saas_user.org_unit_id is not None:
        unit = db.get(OrgUnit, saas_user.org_unit_id)
        org_unit_path = unit.path if unit else None

    return UserScope(
        user_id=str(saas_user.id),
        is_novtek_super_admin=saas_user.is_novtek_super_admin,
        organization_id=(str(saas_user.organization_id)
                          if saas_user.organization_id else None),
        org_unit_path=org_unit_path,
        is_admin=saas_user.is_admin,
    ), saas_user


def register(app):

    @saas_admin_bp.route("/api/v1/saas/organizations", methods=["POST"])
    @require_login
    def create_organization_route():
        from flask import g
        from db import SessionLocal
        from auth import create_organization, PermissionDenied

        body = request.get_json(silent=True) or {}
        name = body.get("name", "").strip()
        primary_profile = body.get("primary_profile", "").strip()

        if not name or primary_profile not in (
            "guard_monitoring", "bank_security", "retail_analytics", "warehouse_ops"
        ):
            return jsonify({
                "error": "name is required and primary_profile must be one of "
                         "guard_monitoring, bank_security, retail_analytics, warehouse_ops"
            }), 400

        db = SessionLocal()
        try:
            scope_result = _build_scope(g.current_user, db)
            if scope_result is None:
                return jsonify({"error": "No matching saas account for this session — "
                                          "has the auth backend been switched over yet?"}), 403
            _, saas_user = scope_result

            try:
                org = create_organization(db, saas_user, name=name,
                                          primary_profile=primary_profile)
            except PermissionDenied as e:
                return jsonify({"error": str(e)}), 403

            return jsonify({
                "ok": True,
                "organization": {"id": str(org.id), "name": org.name,
                                 "primary_profile": org.primary_profile},
            })
        finally:
            db.close()

    @saas_admin_bp.route("/api/v1/saas/org-units", methods=["POST"])
    @require_login
    def create_org_unit_route():
        from flask import g
        from db import SessionLocal
        from auth import create_org_unit, PermissionDenied
        import uuid

        body = request.get_json(silent=True) or {}
        organization_id = body.get("organization_id")
        parent_unit_id = body.get("parent_unit_id")   # None = top-level unit
        unit_type = body.get("unit_type", "").strip()
        name = body.get("name", "").strip()

        if not organization_id or not unit_type or not name:
            return jsonify({
                "error": "organization_id, unit_type, and name are all required"
            }), 400

        db = SessionLocal()
        try:
            scope_result = _build_scope(g.current_user, db)
            if scope_result is None:
                return jsonify({"error": "No matching saas account for this session."}), 403
            _, saas_user = scope_result

            try:
                unit = create_org_unit(
                    db, saas_user,
                    organization_id=uuid.UUID(organization_id),
                    parent_unit_id=(uuid.UUID(parent_unit_id) if parent_unit_id else None),
                    unit_type=unit_type, name=name,
                )
            except PermissionDenied as e:
                return jsonify({"error": str(e)}), 403
            except ValueError as e:
                return jsonify({"error": f"Invalid id format: {e}"}), 400

            return jsonify({
                "ok": True,
                "org_unit": {"id": str(unit.id), "name": unit.name,
                            "unit_type": unit.unit_type, "path": unit.path,
                            "depth": unit.depth},
            })
        finally:
            db.close()

    @saas_admin_bp.route("/api/v1/saas/users", methods=["POST"])
    @require_login
    def create_scoped_user_route():
        """
        Create a new login scoped to an org_unit. This is what a branch
        manager uses to add an operator at their own branch, what a city
        admin uses to add a branch manager under them, and so on — the
        SAME endpoint for every level, because saas/permissions.py's
        can_create_user() is what actually decides whether the request
        is allowed, not this route.
        """
        from flask import g
        from db import SessionLocal
        from auth import create_user, PermissionDenied
        import uuid

        body = request.get_json(silent=True) or {}
        organization_id = body.get("organization_id")
        org_unit_id = body.get("org_unit_id")   # None = org-wide admin
        username = body.get("username", "").strip()
        password = body.get("password", "")
        is_admin = bool(body.get("is_admin", False))

        if not organization_id or not username or not password:
            return jsonify({
                "error": "organization_id, username, and password are required"
            }), 400
        if len(password) < 8:
            return jsonify({"error": "Password must be at least 8 characters."}), 400

        db = SessionLocal()
        try:
            scope_result = _build_scope(g.current_user, db)
            if scope_result is None:
                return jsonify({"error": "No matching saas account for this session."}), 403
            _, saas_user = scope_result

            try:
                new_user = create_user(
                    db, saas_user,
                    organization_id=uuid.UUID(organization_id),
                    org_unit_id=(uuid.UUID(org_unit_id) if org_unit_id else None),
                    username=username, password=password, is_admin=is_admin,
                )
            except PermissionDenied as e:
                return jsonify({"error": str(e)}), 403
            except ValueError as e:
                # Duplicate username, or malformed id
                return jsonify({"error": str(e)}), 400

            return jsonify({
                "ok": True,
                "user": {"id": str(new_user.id), "username": new_user.username,
                        "is_admin": new_user.is_admin},
            })
        finally:
            db.close()

    @saas_admin_bp.route("/api/v1/saas/hierarchy", methods=["GET"])
    @require_login
    def get_visible_hierarchy():
        """Returns the org_unit tree this user can see — everything at or
        below their own node, or the whole org if they're the org-wide
        admin, or everything if they're Novtek."""
        from flask import g
        from db import SessionLocal
        from models import OrgUnit
        from permissions import is_subtree_of

        db = SessionLocal()
        try:
            scope_result = _build_scope(g.current_user, db)
            if scope_result is None:
                return jsonify({"error": "No matching saas account for this session."}), 403
            scope, saas_user = scope_result

            if scope.is_novtek_super_admin:
                units = db.query(OrgUnit).all()
            elif scope.organization_id is None:
                units = []
            else:
                all_units = db.query(OrgUnit).filter_by(
                    organization_id=saas_user.organization_id
                ).all()
                if scope.org_unit_path is None:
                    units = all_units   # org-wide admin sees everything in their org
                else:
                    units = [u for u in all_units
                            if is_subtree_of(u.path, scope.org_unit_path)]

            return jsonify({
                "units": [
                    {"id": str(u.id), "name": u.name, "unit_type": u.unit_type,
                     "parent_unit_id": str(u.parent_unit_id) if u.parent_unit_id else None,
                     "path": u.path, "depth": u.depth}
                    for u in units
                ]
            })
        finally:
            db.close()

    @saas_admin_bp.route("/api/v1/saas/users", methods=["GET"])
    @require_login
    def list_visible_users():
        """Returns the users this admin can see — same subtree scoping
        rule as the hierarchy endpoint above."""
        from flask import g
        from db import SessionLocal
        from models import User as SaasUser, OrgUnit
        from permissions import is_subtree_of

        db = SessionLocal()
        try:
            scope_result = _build_scope(g.current_user, db)
            if scope_result is None:
                return jsonify({"error": "No matching saas account for this session."}), 403
            scope, saas_user = scope_result

            if scope.is_novtek_super_admin:
                users = db.query(SaasUser).all()
            elif scope.organization_id is None:
                users = []
            else:
                all_users = db.query(SaasUser).filter_by(
                    organization_id=saas_user.organization_id
                ).all()
                if scope.org_unit_path is None:
                    users = all_users
                else:
                    unit_cache = {}
                    def _path_of(unit_id):
                        if unit_id is None:
                            return None
                        if unit_id not in unit_cache:
                            u = db.get(OrgUnit, unit_id)
                            unit_cache[unit_id] = u.path if u else None
                        return unit_cache[unit_id]

                    users = [
                        u for u in all_users
                        if u.org_unit_id is not None
                        and is_subtree_of(_path_of(u.org_unit_id), scope.org_unit_path)
                    ]

            return jsonify({
                "users": [
                    {"id": str(u.id), "username": u.username, "is_admin": u.is_admin,
                     "org_unit_id": str(u.org_unit_id) if u.org_unit_id else None,
                     "is_active": u.is_active}
                    for u in users
                ]
            })
        finally:
            db.close()

    app.register_blueprint(saas_admin_bp)
