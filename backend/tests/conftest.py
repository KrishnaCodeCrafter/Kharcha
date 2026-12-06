"""Test configuration. Environment must be set before the app module is imported.

Database tests run against ``TEST_DATABASE_URL`` only (never the dev database):

* the database name must end in ``_test`` (hard guard), and is created if missing;
* the schema is built once per session from ``Base.metadata`` (``create_all``); a separate
  test (tests/test_migrations.py) checks the Alembic path on a scratch database;
* every test runs inside an outer transaction that is rolled back afterwards, so even
  code that calls ``session.commit()`` (services do) leaves no data behind.

Fixtures: ``client`` (no database), ``db_session``, ``db_client`` (``get_db`` overridden
with ``db_session``), ``scratch_database_url`` (throwaway DB for migration tests) and
``outbox`` (emails sent through the in-memory sender during a test).
"""

import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/test")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-0123456789")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:4200")
# Pin the in-memory sender: an environment variable beats the repo's .env file, so an
# EMAIL_BACKEND=smtp (Mailpit) line in a developer's .env cannot leak into the test run.
os.environ.setdefault("EMAIL_BACKEND", "memory")

import asyncio  # noqa: E402
import re  # noqa: E402
from collections.abc import AsyncIterator, Coroutine, Iterator  # noqa: E402
from typing import TYPE_CHECKING, Any  # noqa: E402

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import URL, make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import get_rate_limiter  # noqa: E402
from app.db import registry  # noqa: E402, F401
from app.db.base import Base  # noqa: E402
from app.db.session import get_db, make_engine  # noqa: E402
from app.main import app  # noqa: E402

if TYPE_CHECKING:
    from app.core.email import EmailMessage

_SAFE_DB_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run a coroutine from a sync fixture on a private loop (leaves pytest's loops alone)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _require_test_url() -> URL:
    raw = get_settings().test_database_url
    if not raw:
        pytest.skip("TEST_DATABASE_URL is not set; database tests are skipped")
    url = make_url(raw)
    name = url.database or ""
    if not _SAFE_DB_NAME.match(name) or not name.endswith("_test"):
        pytest.fail(
            "TEST_DATABASE_URL must point at a database whose name ends in '_test' "
            f"(got {name!r}); refusing to run tests against it"
        )
    return url


async def _create_database(url: URL) -> None:
    admin = make_engine(url.set(database="postgres"), use_pool=False)
    try:
        async with admin.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}
            )
            if not exists:
                quoted = conn.dialect.identifier_preparer.quote(str(url.database))
                await conn.execute(text(f"CREATE DATABASE {quoted}"))  # noqa: S608
    finally:
        await admin.dispose()


async def _drop_database(url: URL) -> None:
    admin = make_engine(url.set(database="postgres"), use_pool=False)
    try:
        async with admin.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
            quoted = conn.dialect.identifier_preparer.quote(str(url.database))
            await conn.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))  # noqa: S608
    finally:
        await admin.dispose()


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    """The limiter is process-wide; clear it so one test's requests never throttle another."""
    get_rate_limiter().reset()


@pytest.fixture(scope="session")
def test_database_url() -> URL:
    return _require_test_url()


@pytest.fixture(scope="session")
def _schema(test_database_url: URL) -> Iterator[None]:
    """Create the test database (if needed) and a fresh schema from the ORM metadata."""

    async def setup() -> None:
        await _create_database(test_database_url)
        engine = make_engine(test_database_url, use_pool=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()

    _run(setup())
    yield


@pytest.fixture
async def db_session(test_database_url: URL, _schema: None) -> AsyncIterator[AsyncSession]:
    """Session bound to an outer transaction that is always rolled back.

    ``create_savepoint`` makes ``session.commit()`` release a savepoint instead of the
    outer transaction, so service-style commits are isolated too.
    """
    engine = make_engine(test_database_url, use_pool=False)
    try:
        async with engine.connect() as connection:
            outer = await connection.begin()
            session = AsyncSession(
                bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
            try:
                yield session
            finally:
                await session.close()
                await outer.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """HTTP client for endpoints that do not touch the database."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def db_client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """HTTP client whose ``get_db`` dependency yields the isolated ``db_session``."""

    async def _override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def scratch_database_url(test_database_url: URL) -> Iterator[URL]:
    """A throwaway database (``<test db>_migrations_test``) for Alembic round-trip tests."""
    url = test_database_url.set(database=f"{test_database_url.database}_migrations_test")
    _run(_drop_database(url))
    _run(_create_database(url))
    try:
        yield url
    finally:
        _run(_drop_database(url))


@pytest.fixture
def outbox() -> Iterator[list["EmailMessage"]]:
    """Emails sent through the in-memory sender during one test (cleared before and after)."""
    from app.core.email import InMemoryEmailSender, get_email_sender

    sender = get_email_sender()
    assert isinstance(sender, InMemoryEmailSender)
    sender.clear()
    yield sender.outbox
    sender.clear()
