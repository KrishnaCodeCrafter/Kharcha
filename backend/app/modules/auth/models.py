"""ORM models for identity and authentication (Task 3, Phase 1 tables).

Tables: ``users``, ``user_preferences``, ``sessions``, ``email_verification_tokens`` and
``password_reset_tokens``. See ``docs/database-schema.md`` for the full schema design.

Decisions:

* **Email uniqueness is case-insensitive** via a unique index on ``lower(email)`` (no
  ``citext`` extension needed, so it works on any managed Postgres). The service layer
  also lowercases on write so stored values are canonical.
* ``password_hash`` is nullable so Google-only accounts can exist; a check constraint
  guarantees every user has at least one credential.
* Raw refresh / verification / reset tokens are **never stored**, only their SHA-256 hex
  digests (64 chars).
* Enums are ``varchar`` + named CHECK constraints (easy to migrate, no ``ALTER TYPE``).
"""

import uuid
from datetime import datetime
from enum import StrEnum
from ipaddress import IPv4Address, IPv6Address

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UserOwnedMixin,
    UUIDPrimaryKeyMixin,
    utcnow,
)
from app.db.types import CurrencyCode


class UserStatus(StrEnum):
    ACTIVE = "active"
    PENDING_DELETION = "pending_deletion"
    DISABLED = "disabled"


class User(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=UserStatus.ACTIVE.value,
        server_default=UserStatus.ACTIVE.value,
    )
    google_sub: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("uq_users_email_lower", func.lower(email), unique=True),
        CheckConstraint(
            "status IN ('active', 'pending_deletion', 'disabled')", name="status_allowed"
        ),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_non_negative"),
        CheckConstraint(
            "password_hash IS NOT NULL OR google_sub IS NOT NULL", name="credential_present"
        ),
    )


class UserPreference(Base, TimestampMixin):
    """1:1 with ``users``; ``user_id`` is both primary key and foreign key.

    ``UserOwnedMixin`` is intentionally not used: its ``user_id`` is a plain indexed
    column, whereas here it is the primary key.
    """

    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    currency: Mapped[str] = mapped_column(
        CurrencyCode, nullable=False, default="INR", server_default="INR"
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Asia/Kolkata", server_default="Asia/Kolkata"
    )
    date_format: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DD/MM/YYYY", server_default="DD/MM/YYYY"
    )
    locale: Mapped[str] = mapped_column(
        String(35), nullable=False, default="en-IN", server_default="en-IN"
    )

    __table_args__ = (CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso4217_format"),)


class UserSession(Base, UUIDPrimaryKeyMixin, UserOwnedMixin):
    """A refresh-token session (table ``sessions``).

    Named ``UserSession`` to avoid clashing with SQLAlchemy's ``Session``. Rotation links
    old to new through ``replaced_by_session_id``; all sessions of one login share a
    ``token_family_id`` so reuse of a rotated token can revoke the whole family.
    """

    __tablename__ = "sessions"

    refresh_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    token_family_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, index=True
    )
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # asyncpg returns ``inet`` as an ipaddress object, so the annotation says so. Serialise
    # with ``str(...)`` when exposing it (e.g. the sessions list in Task 6).
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET, nullable=True)
    device_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (CheckConstraint("expires_at > created_at", name="expires_after_created"),)


class _OneTimeTokenMixin(UUIDPrimaryKeyMixin, UserOwnedMixin):
    """Shared shape of single-use emailed tokens. Only the hash is stored."""

    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class EmailVerificationToken(Base, _OneTimeTokenMixin):
    __tablename__ = "email_verification_tokens"


class PasswordResetToken(Base, _OneTimeTokenMixin):
    __tablename__ = "password_reset_tokens"
