"""
saas/models.py
────────────────
SQLAlchemy ORM models mirroring schema.sql exactly. Targets PostgreSQL
(uses the ltree column type via sqlalchemy_utils / a small custom type
below, since SQLAlchemy has no built-in ltree support).

These models do NOT contain any permission logic themselves — see
permissions.py for that, and auth.py for where the two get wired together.
Keeping the ORM layer "dumb" (just column definitions and relationships)
is deliberate: it means permissions.py stays testable without ever
importing SQLAlchemy or touching a database.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Column, String, Boolean, ForeignKey, TIMESTAMP, Integer, CheckConstraint,
    UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.types import UserDefinedType

Base = declarative_base()


class LTREE(UserDefinedType):
    """
    Minimal SQLAlchemy wrapper for Postgres' native `ltree` type. Only
    implements what this project needs (store/read as a plain string) —
    the actual subtree queries use the `<@` operator directly in raw SQL
    fragments via `.op("<@")`, since that operator has no SQLAlchemy
    built-in.
    """
    cache_ok = True

    def get_col_spec(self, **kw):
        return "LTREE"

    def bind_processor(self, dialect):
        def process(value):
            return str(value) if value is not None else None
        return process

    def result_processor(self, dialect, coltype):
        def process(value):
            return str(value) if value is not None else None
        return process


def _uuid_pk():
    return Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Organization(Base):
    __tablename__ = "organizations"

    id = _uuid_pk()
    name = Column(String, nullable=False)
    primary_profile = Column(String, nullable=False)
    status = Column(String, nullable=False, default="active")
    created_by_user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())

    org_units = relationship("OrgUnit", back_populates="organization",
                              cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint(
            "primary_profile IN ('guard_monitoring','bank_security',"
            "'retail_analytics','warehouse_ops')",
            name="ck_org_primary_profile",
        ),
        CheckConstraint("status IN ('active','suspended')", name="ck_org_status"),
    )


class OrgUnit(Base):
    __tablename__ = "org_units"

    id = _uuid_pk()
    organization_id = Column(PG_UUID(as_uuid=True),
                              ForeignKey("organizations.id", ondelete="CASCADE"),
                              nullable=False)
    parent_unit_id = Column(PG_UUID(as_uuid=True),
                             ForeignKey("org_units.id", ondelete="CASCADE"))
    unit_type = Column(String, nullable=False)
    name = Column(String, nullable=False)
    path = Column(LTREE, nullable=False)
    depth = Column(Integer, nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())

    organization = relationship("Organization", back_populates="org_units")
    parent = relationship("OrgUnit", remote_side=[id])
    cameras = relationship("Camera", back_populates="org_unit")

    __table_args__ = (
        UniqueConstraint("organization_id", "path", name="uq_org_units_path"),
    )


class User(Base):
    __tablename__ = "users"

    id = _uuid_pk()
    organization_id = Column(PG_UUID(as_uuid=True),
                              ForeignKey("organizations.id", ondelete="CASCADE"))
    org_unit_id = Column(PG_UUID(as_uuid=True),
                          ForeignKey("org_units.id", ondelete="CASCADE"))
    is_admin = Column(Boolean, nullable=False, default=False)
    username = Column(String, nullable=False, unique=True)
    email = Column(String)
    phone = Column(String)
    password_hash = Column(String, nullable=False)
    created_by_user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id"))
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    last_login_at = Column(TIMESTAMP(timezone=True))

    organization = relationship("Organization", foreign_keys=[organization_id])
    org_unit = relationship("OrgUnit", foreign_keys=[org_unit_id])

    @property
    def is_novtek_super_admin(self) -> bool:
        """A user with no organization at all is Novtek platform staff."""
        return self.organization_id is None


class Camera(Base):
    __tablename__ = "cameras"

    id = _uuid_pk()
    org_unit_id = Column(PG_UUID(as_uuid=True),
                          ForeignKey("org_units.id", ondelete="CASCADE"),
                          nullable=False)
    name = Column(String, nullable=False)
    source = Column(String, nullable=False)   # encrypt before persisting — see auth.py
    profile_id = Column(String, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())

    org_unit = relationship("OrgUnit", back_populates="cameras")


class Alert(Base):
    __tablename__ = "alerts"

    id = _uuid_pk()
    camera_id = Column(PG_UUID(as_uuid=True),
                        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    org_unit_id = Column(PG_UUID(as_uuid=True),
                          ForeignKey("org_units.id", ondelete="CASCADE"), nullable=False)
    organization_id = Column(PG_UUID(as_uuid=True),
                              ForeignKey("organizations.id", ondelete="CASCADE"),
                              nullable=False)
    profile_id = Column(String, nullable=False)
    alert_type = Column(String, nullable=False)
    severity = Column(String, nullable=False)
    guard_id = Column(String)
    zone = Column(String)
    occurred_at = Column(TIMESTAMP(timezone=True), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("severity IN ('high','medium','low')", name="ck_alert_severity"),
    )


class Snapshot(Base):
    __tablename__ = "snapshots"

    id = _uuid_pk()
    alert_id = Column(PG_UUID(as_uuid=True),
                       ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False)
    org_unit_id = Column(PG_UUID(as_uuid=True),
                          ForeignKey("org_units.id", ondelete="CASCADE"), nullable=False)
    organization_id = Column(PG_UUID(as_uuid=True),
                              ForeignKey("organizations.id", ondelete="CASCADE"),
                              nullable=False)
    storage_key = Column(String, nullable=False)   # cloud object storage key
    captured_at = Column(TIMESTAMP(timezone=True), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())


class Session(Base):
    __tablename__ = "sessions"

    token = Column(String, primary_key=True)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                      nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    expires_at = Column(TIMESTAMP(timezone=True), nullable=False)
    revoked = Column(Boolean, nullable=False, default=False)


class ConsentLog(Base):
    __tablename__ = "consent_log"

    id = _uuid_pk()
    accepted_by = Column(String, nullable=False)
    accepted_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    policy_version = Column(String, nullable=False)
