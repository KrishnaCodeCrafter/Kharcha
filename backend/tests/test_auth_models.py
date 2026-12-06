"""Constraint tests for the Phase 1 auth tables (database-backed)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import (
    EmailVerificationToken,
    PasswordResetToken,
    User,
    UserPreference,
    UserSession,
)


def _user(email: str = "a@x.com", **kwargs: object) -> User:
    kwargs.setdefault("password_hash", "$argon2id$stub")
    return User(email=email, **kwargs)


async def _persisted_user(db: AsyncSession, email: str = "a@x.com") -> User:
    user = _user(email)
    db.add(user)
    await db.flush()
    return user


def _session_row(user_id: uuid.UUID, token_hash: str = "h" * 64) -> UserSession:
    now = datetime.now(UTC)
    return UserSession(
        user_id=user_id,
        refresh_token_hash=token_hash,
        token_family_id=uuid.uuid4(),
        created_at=now,
        expires_at=now + timedelta(days=30),
    )


# ---- users -------------------------------------------------------------------------


async def test_user_defaults(db_session: AsyncSession) -> None:
    user = await _persisted_user(db_session)
    await db_session.refresh(user)
    assert user.status == "active"
    assert user.is_email_verified is False
    assert user.failed_login_count == 0
    assert user.deleted_at is None


async def test_duplicate_email_rejected_case_insensitively(db_session: AsyncSession) -> None:
    await _persisted_user(db_session, "A@x.com")
    db_session.add(_user("a@x.com"))
    with pytest.raises(IntegrityError, match="uq_users_email_lower"):
        await db_session.flush()


async def test_exact_duplicate_email_rejected(db_session: AsyncSession) -> None:
    await _persisted_user(db_session, "a@x.com")
    db_session.add(_user("a@x.com"))
    with pytest.raises(IntegrityError, match="uq_users_email_lower"):
        await db_session.flush()


async def test_invalid_status_rejected(db_session: AsyncSession) -> None:
    db_session.add(_user(status="banned"))
    with pytest.raises(IntegrityError, match="ck_users_status_allowed"):
        await db_session.flush()


async def test_negative_failed_login_count_rejected(db_session: AsyncSession) -> None:
    db_session.add(_user(failed_login_count=-1))
    with pytest.raises(IntegrityError, match="ck_users_failed_login_count_non_negative"):
        await db_session.flush()


async def test_user_needs_a_credential(db_session: AsyncSession) -> None:
    db_session.add(User(email="nocred@x.com"))
    with pytest.raises(IntegrityError, match="ck_users_credential_present"):
        await db_session.flush()


async def test_google_only_user_allowed_and_google_sub_unique(db_session: AsyncSession) -> None:
    db_session.add(User(email="g1@x.com", google_sub="sub-1"))
    await db_session.flush()
    db_session.add(User(email="g2@x.com", google_sub="sub-1"))
    with pytest.raises(IntegrityError, match="uq_users_google_sub"):
        await db_session.flush()


# ---- user_preferences --------------------------------------------------------------


async def test_preference_defaults(db_session: AsyncSession) -> None:
    user = await _persisted_user(db_session)
    db_session.add(UserPreference(user_id=user.id))
    await db_session.flush()
    pref = (await db_session.execute(select(UserPreference))).scalar_one()
    assert (pref.currency, pref.timezone) == ("INR", "Asia/Kolkata")


@pytest.mark.parametrize("currency", ["inr", "IN", "I1R"])
async def test_invalid_currency_rejected(db_session: AsyncSession, currency: str) -> None:
    user = await _persisted_user(db_session)
    db_session.add(UserPreference(user_id=user.id, currency=currency))
    with pytest.raises(IntegrityError, match="ck_user_preferences_currency_iso4217_format"):
        await db_session.flush()


async def test_overlong_currency_rejected(db_session: AsyncSession) -> None:
    # Longer than 3 chars is rejected by the VARCHAR(3) column itself, before the CHECK
    # constraint runs, so Postgres raises a data error rather than an IntegrityError.
    user = await _persisted_user(db_session)
    db_session.add(UserPreference(user_id=user.id, currency="RUPEE"))
    with pytest.raises(DBAPIError, match="too long"):
        await db_session.flush()


async def test_preferences_are_one_to_one(db_session: AsyncSession) -> None:
    user = await _persisted_user(db_session)
    db_session.add(UserPreference(user_id=user.id))
    await db_session.flush()
    db_session.expunge_all()
    db_session.add(UserPreference(user_id=user.id))
    with pytest.raises(IntegrityError, match="pk_user_preferences"):
        await db_session.flush()


async def test_preference_requires_existing_user(db_session: AsyncSession) -> None:
    db_session.add(UserPreference(user_id=uuid.uuid4()))
    with pytest.raises(IntegrityError, match="fk_user_preferences_user_id_users"):
        await db_session.flush()


# ---- sessions and tokens -----------------------------------------------------------


async def test_session_refresh_token_hash_unique(db_session: AsyncSession) -> None:
    user = await _persisted_user(db_session)
    db_session.add(_session_row(user.id))
    await db_session.flush()
    db_session.add(_session_row(user.id))
    with pytest.raises(IntegrityError, match="uq_sessions_refresh_token_hash"):
        await db_session.flush()


async def test_session_must_expire_after_creation(db_session: AsyncSession) -> None:
    user = await _persisted_user(db_session)
    row = _session_row(user.id)
    row.expires_at = row.created_at - timedelta(seconds=1)
    db_session.add(row)
    with pytest.raises(IntegrityError, match="ck_sessions_expires_after_created"):
        await db_session.flush()


async def test_session_requires_existing_user(db_session: AsyncSession) -> None:
    db_session.add(_session_row(uuid.uuid4()))
    with pytest.raises(IntegrityError, match="fk_sessions_user_id_users"):
        await db_session.flush()


async def test_deleting_user_cascades_to_owned_rows(db_session: AsyncSession) -> None:
    user = await _persisted_user(db_session)
    db_session.add_all([UserPreference(user_id=user.id), _session_row(user.id)])
    await db_session.flush()
    await db_session.delete(user)
    await db_session.flush()
    db_session.expunge_all()
    assert (await db_session.execute(select(UserSession))).first() is None
    assert (await db_session.execute(select(UserPreference))).first() is None


@pytest.mark.parametrize("model", [EmailVerificationToken, PasswordResetToken])
async def test_token_hash_unique(
    db_session: AsyncSession, model: type[EmailVerificationToken | PasswordResetToken]
) -> None:
    user = await _persisted_user(db_session)
    expires = datetime.now(UTC) + timedelta(hours=1)
    db_session.add(model(user_id=user.id, token_hash="t" * 64, expires_at=expires))
    await db_session.flush()
    db_session.add(model(user_id=user.id, token_hash="t" * 64, expires_at=expires))
    with pytest.raises(IntegrityError, match="token_hash"):
        await db_session.flush()
