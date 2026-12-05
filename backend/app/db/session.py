"""Async engine, session factory and the ``get_db`` FastAPI dependency.

Transaction policy (Task 2):

* The **service layer owns the transaction boundary**: services call
  ``await session.commit()`` (or use ``async with session.begin()``) once a use case
  has succeeded. **Repositories never commit** - they only add/query/flush.
* ``get_db`` yields one session per request and guarantees rollback on error and close
  on exit; anything not committed by a service is discarded.
* Financial writes (Task 10) must perform the transaction row and all of its ledger /
  account entries inside a single database transaction, committed once by the service.
"""

from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


def make_engine(url: str | URL, *, use_pool: bool = True) -> AsyncEngine:
    """Build an async engine. Every connection is pinned to the UTC session timezone.

    ``use_pool=False`` uses ``NullPool`` (tests, Alembic): no connections outlive a call,
    which also avoids cross-event-loop reuse problems.
    """
    settings = get_settings()
    kwargs: dict[str, object] = {
        "echo": settings.db_echo,
        "connect_args": {"server_settings": {"timezone": "UTC"}},
    }
    if use_pool:
        kwargs.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_pre_ping=True,  # drop connections that died while idle
        )
    else:
        kwargs["poolclass"] = NullPool
    return create_async_engine(url, **kwargs)


@lru_cache
def get_engine() -> AsyncEngine:
    return make_engine(get_settings().database_url)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: after a service commits, objects stay readable without an
    # implicit refresh (which would raise in async code).
    return async_sessionmaker(get_engine(), class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, rollback on error, always closed."""
    async with get_sessionmaker()() as session:
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise


DbSession = Annotated[AsyncSession, Depends(get_db)]
