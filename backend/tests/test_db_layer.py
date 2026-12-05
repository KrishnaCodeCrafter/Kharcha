"""Mixin, naming-convention and session tests.

``Widget`` is registered on ``Base.metadata`` at import time, so the session-scoped schema
fixture in conftest (which runs after collection) creates its table.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import MetaData, Table, Uuid, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db import session as session_module
from app.db.base import (
    NAMING_CONVENTION,
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UserOwnedMixin,
    UUIDPrimaryKeyMixin,
)
from app.db.types import CurrencyCode, MinorUnits


class Widget(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "test_widgets"

    name: Mapped[str] = mapped_column()
    amount_minor: Mapped[int] = mapped_column(MinorUnits)
    currency: Mapped[str] = mapped_column(CurrencyCode)


def _widget(name: str = "w") -> Widget:
    return Widget(name=name, amount_minor=12345, currency="INR")


# ---- mixins (database) -------------------------------------------------------------


async def test_uuid_is_generated(db_session: AsyncSession) -> None:
    w = _widget()
    db_session.add(w)
    await db_session.flush()
    assert isinstance(w.id, uuid.UUID)
    assert w.id.version == 4


async def test_timestamps_are_utc_aware(db_session: AsyncSession) -> None:
    w = _widget()
    db_session.add(w)
    await db_session.flush()
    await db_session.refresh(w)
    for value in (w.created_at, w.updated_at):
        assert value.tzinfo is not None
        assert value.utcoffset() == timedelta(0)
    assert abs(datetime.now(UTC) - w.created_at) < timedelta(minutes=1)


async def test_updated_at_changes_on_update(db_session: AsyncSession) -> None:
    w = _widget()
    db_session.add(w)
    await db_session.flush()
    before = w.updated_at
    w.name = "renamed"
    await db_session.flush()
    assert w.updated_at > before
    assert w.updated_at.tzinfo is not None


async def test_soft_delete_mixin(db_session: AsyncSession) -> None:
    w = _widget()
    db_session.add(w)
    await db_session.flush()
    assert w.deleted_at is None
    assert not w.is_deleted
    w.deleted_at = datetime.now(UTC)
    assert w.is_deleted


async def test_money_columns_round_trip_exactly(db_session: AsyncSession) -> None:
    w = _widget()
    db_session.add(w)
    await db_session.commit()  # service-style commit; still rolled back after the test
    db_session.expire_all()
    loaded = (await db_session.execute(select(Widget))).scalar_one()
    assert loaded.amount_minor == 12345
    assert loaded.currency == "INR"


# ---- session / connection ----------------------------------------------------------


async def test_connection_timezone_is_utc(db_session: AsyncSession) -> None:
    result = await db_session.execute(select(func.current_setting("timezone")))
    assert result.scalar_one() == "UTC"


async def test_get_db_rolls_back_on_error_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    class FakeSession:
        async def __aenter__(self) -> "FakeSession":
            return self

        async def __aexit__(self, *exc: object) -> None:
            events.append("closed")

        async def rollback(self) -> None:
            events.append("rollback")

    monkeypatch.setattr(session_module, "get_sessionmaker", lambda: lambda: FakeSession())

    agen: AsyncIterator[Any] = session_module.get_db()
    await anext(agen)
    with pytest.raises(RuntimeError):
        await agen.athrow(RuntimeError("boom"))  # type: ignore[attr-defined]
    assert events == ["rollback", "closed"]


# ---- isolation ---------------------------------------------------------------------
# These two run in definition order: the first commits, the second proves nothing leaked.


async def test_isolation_a_commit_inside_test(db_session: AsyncSession) -> None:
    db_session.add(_widget("leak-check"))
    await db_session.commit()
    assert (await db_session.execute(select(func.count()).select_from(Widget))).scalar_one() == 1


async def test_isolation_b_no_data_left_behind(db_session: AsyncSession) -> None:
    assert (await db_session.execute(select(func.count()).select_from(Widget))).scalar_one() == 0


async def test_db_client_overrides_get_db(db_client: Any) -> None:
    response = await db_client.get("/api/v1/health")
    assert response.status_code == 200


# ---- naming convention (no database) -----------------------------------------------


def test_naming_convention_names_constraints_and_indexes() -> None:
    class IsolatedBase(DeclarativeBase):
        metadata = MetaData(naming_convention=NAMING_CONVENTION)

    class User(IsolatedBase):
        __tablename__ = "users"
        id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)

    class Owned(IsolatedBase, UUIDPrimaryKeyMixin, UserOwnedMixin):
        __tablename__ = "owned"
        code: Mapped[str] = mapped_column(unique=True)

    assert User.__tablename__ == "users"
    table = Owned.__table__
    assert isinstance(table, Table)
    assert table.primary_key.name == "pk_owned"
    assert {c.name for c in table.constraints} >= {"pk_owned", "uq_owned_code"}
    assert {fkc.name for fkc in table.foreign_key_constraints} == {"fk_owned_user_id_users"}
    assert {i.name for i in table.indexes} == {"ix_owned_user_id"}

    user_id = table.c.user_id
    assert user_id.nullable is False
    assert user_id.index is True
