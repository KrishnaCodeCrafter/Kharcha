"""Declarative base, naming convention and reusable column mixins.

Decisions (Task 2):

* **Primary keys are UUIDv4 generated client-side** (``uuid.uuid4``), so the id is known
  before flush and never leaks row counts. A ``gen_random_uuid()`` server default
  covers raw SQL inserts. UUIDs are the public-facing identifier (plan rule 2).
* **All timestamps are ``timestamptz`` and stored in UTC** (plan rule 8). ``created_at``
  has a server default; ``updated_at`` is set client-side on insert/update so async
  sessions never need a refresh to read it. Conversion to the user's timezone happens
  at the edges (API output, period calculations), never in storage.
* Constraint/index names follow ``NAMING_CONVENTION`` so Alembic output is stable.
  Check constraints MUST be given an explicit ``name=`` (the ``ck`` template needs it).
"""

import uuid
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import DateTime, ForeignKey, MetaData, Uuid, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION: Final[dict[str, str]] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utcnow() -> datetime:
    """Timezone-aware current time in UTC. Never use naive ``datetime.now()``."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # Any bare ``Mapped[datetime]`` becomes timestamptz rather than a naive timestamp.
    type_annotation_map = {datetime: DateTime(timezone=True)}


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class SoftDeleteMixin:
    """For later use (e.g. voiding transactions). NULL means the row is live."""

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class UserOwnedMixin:
    """Every user-owned table carries ``user_id`` (plan rule 1: scope all queries by it).

    Requires the ``users`` table (Task 3); do not apply this mixin before it exists.
    """

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
