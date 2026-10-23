"""
saas/auth.py
──────────────
Wires permissions.py's pure rules to real database rows. This is the ONLY
place allowed to actually create a User or OrgUnit row — every write path
in the future API must go through create_user()/create_org_unit() here,
never construct a User()/OrgUnit() directly, so the permission check can
never accidentally be skipped.
"""

import uuid
from typing import Optional

from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.orm import Session

from models import User, OrgUnit, Organization
from permissions import UserScope, can_create_user, can_create_org_unit


class PermissionDenied(Exception):
    pass


def scope_for(db: Session, acting_user: User) -> UserScope:
    """
    Build a UserScope from a real User row. Call this once per request
    (after authenticating the session) and pass the resulting scope into
    every subsequent permission check and query filter for that request.
    """
    org_unit_path = None
    if acting_user.org_unit_id is not None:
        unit = db.get(OrgUnit, acting_user.org_unit_id)
        org_unit_path = unit.path if unit else None

    return UserScope(
        user_id=str(acting_user.id),
        is_novtek_super_admin=acting_user.is_novtek_super_admin,
        organization_id=(str(acting_user.organization_id)
                          if acting_user.organization_id else None),
        org_unit_path=org_unit_path,
        is_admin=acting_user.is_admin,
    )


def authenticate(db: Session, username: str, password: str) -> Optional[User]:
    user = db.query(User).filter_by(username=username, is_active=True).first()
    if user is None:
        return None
    if not check_password_hash(user.password_hash, password):
        return None
    return user


def create_organization(db: Session, acting_user: User, name: str,
                         primary_profile: str) -> Organization:
    """
    Only Novtek super-admins may create a new tenant. This is checked
    directly here (rather than via permissions.py) because creating an
    organization has no "target path" to reason about yet — it's a
    simpler, one-sided rule.
    """
    if not acting_user.is_novtek_super_admin:
        raise PermissionDenied("Only Novtek staff can onboard a new organization.")

    org = Organization(
        id=uuid.uuid4(), name=name, primary_profile=primary_profile,
        status="active", created_by_user_id=acting_user.id,
    )
    db.add(org)
    db.flush()
    return org


def create_org_unit(db: Session, acting_user: User, organization_id: uuid.UUID,
                     parent_unit_id: Optional[uuid.UUID], unit_type: str,
                     name: str) -> OrgUnit:
    scope = scope_for(db, acting_user)

    parent_path = None
    parent_depth = -1
    if parent_unit_id is not None:
        parent = db.get(OrgUnit, parent_unit_id)
        if parent is None or str(parent.organization_id) != str(organization_id):
            raise PermissionDenied("Parent org_unit not found in this organization.")
        parent_path = parent.path
        parent_depth = parent.depth

    if not can_create_org_unit(scope, str(organization_id), parent_path):
        raise PermissionDenied(
            "You do not have permission to create a unit at this location."
        )

    new_id = uuid.uuid4()
    # ltree labels can't contain dashes — use the hex form of the UUID.
    label = new_id.hex
    path = f"{parent_path}.{label}" if parent_path else label

    unit = OrgUnit(
        id=new_id, organization_id=organization_id, parent_unit_id=parent_unit_id,
        unit_type=unit_type, name=name, path=path, depth=parent_depth + 1,
    )
    db.add(unit)
    db.flush()
    return unit


def create_user(db: Session, acting_user: User, organization_id: Optional[uuid.UUID],
                 org_unit_id: Optional[uuid.UUID], username: str, password: str,
                 is_admin: bool, email: Optional[str] = None,
                 phone: Optional[str] = None) -> User:
    """
    Create a new login. Enforces can_create_user() from permissions.py —
    this is what stops a branch manager from creating an admin anywhere
    outside their own branch, and stops anyone from minting a peer at
    their own level. See test_permissions.py for the full rule set this
    depends on.
    """
    scope = scope_for(db, acting_user)

    target_path = None
    if org_unit_id is not None:
        unit = db.get(OrgUnit, org_unit_id)
        if unit is None or str(unit.organization_id) != str(organization_id):
            raise PermissionDenied("Target org_unit not found in this organization.")
        target_path = unit.path

    target_org_id = str(organization_id) if organization_id else None
    if not can_create_user(scope, target_org_id, target_path, is_admin):
        raise PermissionDenied(
            "You do not have permission to create a user at this location/level."
        )

    if db.query(User).filter_by(username=username).first() is not None:
        raise ValueError(f"Username '{username}' already exists.")

    user = User(
        id=uuid.uuid4(), organization_id=organization_id, org_unit_id=org_unit_id,
        is_admin=is_admin, username=username, email=email, phone=phone,
        password_hash=generate_password_hash(password), created_by_user_id=acting_user.id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user
