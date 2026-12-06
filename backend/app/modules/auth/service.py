"""Auth use cases (Task 4). The service owns commit/rollback; it never touches HTTP.

Security properties implemented here:

* Registration never reveals whether an email exists (the password is hashed either way so
  timing matches, and the caller returns one generic response). New addresses are emailed a
  verification link; existing ones get an "already have an account" notice.
* Verification and reset-style tokens are random, single-use, expire, and only their
  SHA-256 digest is stored. The raw value exists only in the email.
* Login returns one error for unknown email, wrong password, locked, and disabled accounts,
  and spends an Argon2 verification in every branch.
* Unverified accounts never hold a session: login with the right password raises
  ``EmailNotVerifiedError`` (403) and refresh revokes the family.
* Refresh tokens rotate on every use. Presenting an already-rotated/revoked token revokes
  the whole ``token_family_id`` (reuse detection). Rows are locked with ``FOR UPDATE`` so
  two concurrent refreshes with one token cannot both succeed; the loser is treated as
  reuse, which is why the frontend must serialise its refresh calls.
* Only SHA-256 digests of refresh tokens are stored.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from ipaddress import IPv4Address, IPv6Address

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.email import EmailMessage, build_frontend_link
from app.core.email_render import EmailTemplate, render_email
from app.core.security import (
    burn_password_check,
    create_access_token,
    generate_refresh_token,
    hash_password_async,
    hash_token,
    needs_rehash,
    verify_password_async,
)
from app.db.base import utcnow as now_utc
from app.modules.auth.models import (
    EmailVerificationToken,
    PasswordResetToken,
    User,
    UserPreference,
    UserSession,
    UserStatus,
)

type IPAddress = IPv4Address | IPv6Address


class AuthError(Exception):
    """Authentication failed. The message is always generic and safe to show."""


class EmailTokenError(Exception):
    """The emailed token is unknown, expired, already used, or its account is unusable.

    One exception for every cause, so the response cannot be used to probe which it was.
    """


class EmailNotVerifiedError(Exception):
    """Credentials were correct but the email address is not verified yet.

    Deliberately *not* an ``AuthError``: it is raised only after a correct password, so
    surfacing it as a distinct 403 does not reveal whether an email is registered, and the
    client needs it to offer "resend verification". No session is ever issued in this case.
    """


@dataclass(frozen=True)
class IssuedSession:
    session: UserSession
    refresh_token: str  # raw value: goes into the cookie only, never stored or logged
    access_token: str
    access_expires_at: datetime
    user: User


def _is_usable(user: User) -> bool:
    return user.status == UserStatus.ACTIVE.value and user.deleted_at is None


def _may_hold_session(user: User) -> bool:
    """Policy: an account must be usable *and* have a verified email to hold a session."""
    return _is_usable(user) and user.is_email_verified


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(func.lower(User.email) == email.lower()))
    return result.scalar_one_or_none()


# ---- Email verification --------------------------------------------------------------


def _hours(count: int) -> str:
    return "1 hour" if count == 1 else f"{count} hours"


async def _issue_verification_email(db: AsyncSession, user: User, *, now: datetime) -> EmailMessage:
    """Create a fresh verification token (flushed, not committed) and build the email.

    Earlier unused tokens are deleted first, so only the newest link ever works. The raw
    token exists only inside the returned message; the database gets its SHA-256 digest.
    """
    ttl_hours = get_settings().email_verification_ttl_hours
    await db.execute(
        delete(EmailVerificationToken).where(
            EmailVerificationToken.user_id == user.id,
            EmailVerificationToken.used_at.is_(None),
        )
    )
    raw = secrets.token_urlsafe(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=now + timedelta(hours=ttl_hours),
        )
    )
    await db.flush()
    return render_email(
        EmailTemplate.VERIFY_EMAIL,
        to=user.email,
        link=build_frontend_link("/auth/verify-email", {"token": raw}),
        expires_in=_hours(ttl_hours),
    )


async def verify_email(db: AsyncSession, *, token: str) -> None:
    """Consume a verification token and mark the email verified. No session is created."""
    now = now_utc()
    result = await db.execute(
        select(EmailVerificationToken)
        .where(EmailVerificationToken.token_hash == hash_token(token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = result.scalar_one_or_none()
    if row is None:
        audit.emit("email_verify_failed", reason="unknown_token")
        raise EmailTokenError
    if row.used_at is not None:
        audit.emit("email_verify_failed", user_id=str(row.user_id), reason="already_used")
        raise EmailTokenError
    if row.expires_at <= now:
        audit.emit("email_verify_failed", user_id=str(row.user_id), reason="expired")
        raise EmailTokenError
    user = await db.get(User, row.user_id)
    if user is None or not _is_usable(user):
        audit.emit("email_verify_failed", user_id=str(row.user_id), reason="user_unusable")
        raise EmailTokenError

    row.used_at = now
    if not user.is_email_verified:
        user.is_email_verified = True
        user.email_verified_at = now
    await db.commit()
    audit.emit("email_verified", user_id=str(user.id))


async def resend_verification(db: AsyncSession, *, email: str) -> EmailMessage | None:
    """Issue a new link for an unverified account; ``None`` (send nothing) otherwise.

    The caller answers identically whether or not a message comes back, so the response
    never reveals whether the email is registered or already verified.
    """
    user = await get_user_by_email(db, email)
    if user is None or user.is_email_verified or not _is_usable(user):
        audit.emit("verification_resend_skipped")
        return None
    message = await _issue_verification_email(db, user, now=now_utc())
    await db.commit()
    audit.emit("verification_resent", user_id=str(user.id))
    return message


# ---- Password reset ------------------------------------------------------------------


async def _revoke_user_sessions(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    """Revoke every active session of the user (no commit). Returns how many."""
    result = await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
        .returning(UserSession.id)
    )
    return len(result.all())


async def request_password_reset(db: AsyncSession, *, email: str) -> EmailMessage | None:
    """Issue a reset link if the account exists; ``None`` (send nothing) otherwise.

    The caller answers identically either way, so this never reveals whether an email is
    registered. Earlier unused reset links are deleted: only the newest one works.
    """
    user = await get_user_by_email(db, email)
    if user is None or not _is_usable(user):
        audit.emit("password_reset_requested_skipped")
        return None
    now = now_utc()
    ttl_minutes = get_settings().password_reset_ttl_minutes
    await db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
        )
    )
    raw = secrets.token_urlsafe(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=now + timedelta(minutes=ttl_minutes),
        )
    )
    await db.commit()
    audit.emit("password_reset_requested", user_id=str(user.id))
    return render_email(
        EmailTemplate.RESET_PASSWORD,
        to=user.email,
        link=build_frontend_link("/auth/reset-password", {"token": raw}),
        expires_in=f"{ttl_minutes} minutes",
    )


async def reset_password(db: AsyncSession, *, token: str, new_password: str) -> EmailMessage:
    """Consume a reset token, set the new password and sign the user out everywhere.

    The password policy is enforced by the request schema before this runs. Returns the
    "your password was changed" notice for the caller to send.
    """
    now = now_utc()
    result = await db.execute(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_token(token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = result.scalar_one_or_none()
    if row is None:
        audit.emit("password_reset_failed", reason="unknown_token")
        raise EmailTokenError
    if row.used_at is not None:
        audit.emit("password_reset_failed", user_id=str(row.user_id), reason="already_used")
        raise EmailTokenError
    if row.expires_at <= now:
        audit.emit("password_reset_failed", user_id=str(row.user_id), reason="expired")
        raise EmailTokenError
    user = await db.get(User, row.user_id)
    if user is None or not _is_usable(user):
        audit.emit("password_reset_failed", user_id=str(row.user_id), reason="user_unusable")
        raise EmailTokenError

    user.password_hash = await hash_password_async(new_password)
    # Whoever owns the inbox has proven control, so a lockout from failed guesses is lifted.
    user.failed_login_count = 0
    user.locked_until = None
    row.used_at = now
    await db.execute(  # any other outstanding reset links are now meaningless
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
        )
    )
    revoked = await _revoke_user_sessions(db, user.id, now)
    await db.commit()
    audit.emit("password_reset_success", user_id=str(user.id), sessions_revoked=revoked)
    return render_email(EmailTemplate.PASSWORD_CHANGED, to=user.email)


# ---- Registration --------------------------------------------------------------------


async def register(db: AsyncSession, *, email: str, password: str) -> EmailMessage | None:
    """Create a user and default preferences; return the email the caller must send.

    A new address gets a verification link. An address that is already registered gets an
    "you already have an account" notice instead, so the HTTP response stays identical for
    both. Returns ``None`` only when we lost a race with a concurrent registration.
    """
    password_hash = await hash_password_async(password)  # always hash: uniform timing
    existing = await get_user_by_email(db, email)
    if existing is not None:
        audit.emit("register_duplicate_email")
        return render_email(EmailTemplate.ALREADY_REGISTERED, to=existing.email)
    user = User(email=email, password_hash=password_hash)
    db.add(user)
    try:
        await db.flush()
        db.add(UserPreference(user_id=user.id))
        message = await _issue_verification_email(db, user, now=now_utc())
        await db.commit()
    except IntegrityError:
        # Lost a race with a concurrent registration of the same email.
        await db.rollback()
        audit.emit("register_duplicate_email")
        return None
    audit.emit("register_success", user_id=str(user.id))
    return message


# ---- Sessions ------------------------------------------------------------------------


async def _create_session(
    db: AsyncSession,
    user: User,
    *,
    now: datetime,
    expires_at: datetime,
    family_id: uuid.UUID,
    user_agent: str | None,
    ip_address: IPAddress | None,
) -> tuple[UserSession, str]:
    raw = generate_refresh_token()
    row = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(raw),
        token_family_id=family_id,
        user_agent=user_agent[:512] if user_agent else None,
        ip_address=ip_address,
        created_at=now,
        last_used_at=now,
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    return row, raw


def _issue(user: User, session: UserSession, raw: str, now: datetime) -> IssuedSession:
    access, access_exp = create_access_token(
        user_id=user.id, family_id=session.token_family_id, now=now
    )
    return IssuedSession(
        session=session,
        refresh_token=raw,
        access_token=access,
        access_expires_at=access_exp,
        user=user,
    )


# ---- Login ---------------------------------------------------------------------------


async def login(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    user_agent: str | None,
    ip_address: IPAddress | None,
) -> IssuedSession:
    settings = get_settings()
    now = now_utc()
    user = await get_user_by_email(db, email)

    if user is None or user.password_hash is None:
        await burn_password_check(password)
        audit.emit("login_failed", reason="unknown_or_no_password")
        raise AuthError

    locked = user.locked_until is not None and user.locked_until > now
    if locked:
        # Still spend the hashing time, and do not extend or reveal the lock.
        await burn_password_check(password)
        audit.emit("login_failed", user_id=str(user.id), reason="locked")
        raise AuthError

    if not await verify_password_async(user.password_hash, password):
        user.failed_login_count += 1
        if user.failed_login_count >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_count = 0
            audit.emit("account_locked", user_id=str(user.id))
        await db.commit()  # persist the counter even though the request will fail
        audit.emit("login_failed", user_id=str(user.id), reason="bad_password")
        raise AuthError

    if not _is_usable(user):
        audit.emit("login_failed", user_id=str(user.id), reason="status")
        raise AuthError

    user.failed_login_count = 0
    user.locked_until = None
    if not user.is_email_verified:
        # Policy: blocked until verified. The password was right, so say why, but never
        # create a session or set cookies.
        await db.commit()
        audit.emit("login_blocked_unverified", user_id=str(user.id))
        raise EmailNotVerifiedError
    if needs_rehash(user.password_hash):
        user.password_hash = await hash_password_async(password)

    family_id = uuid.uuid4()
    session, raw = await _create_session(
        db,
        user,
        now=now,
        expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
        family_id=family_id,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await db.commit()
    audit.emit("login_success", user_id=str(user.id), session_id=str(session.id))
    return _issue(user, session, raw, now)


# ---- Refresh (rotation + reuse detection) --------------------------------------------


async def _revoke_family(db: AsyncSession, family_id: uuid.UUID, now: datetime) -> None:
    await db.execute(
        update(UserSession)
        .where(UserSession.token_family_id == family_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def refresh(
    db: AsyncSession,
    *,
    refresh_token: str,
    user_agent: str | None,
    ip_address: IPAddress | None,
) -> IssuedSession:
    settings = get_settings()
    now = now_utc()

    result = await db.execute(
        select(UserSession)
        .where(UserSession.refresh_token_hash == hash_token(refresh_token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    old = result.scalar_one_or_none()
    if old is None:
        audit.emit("refresh_failed", reason="unknown_token")
        raise AuthError

    if old.revoked_at is not None:
        # A rotated or logged-out token came back: assume it was stolen, kill the family.
        await _revoke_family(db, old.token_family_id, now)
        await db.commit()
        audit.emit("refresh_reuse_detected", user_id=str(old.user_id))
        raise AuthError

    if old.expires_at <= now:
        audit.emit("refresh_failed", user_id=str(old.user_id), reason="expired")
        raise AuthError

    user = await db.get(User, old.user_id)
    if user is None or not _may_hold_session(user):
        await _revoke_family(db, old.token_family_id, now)
        await db.commit()
        audit.emit("refresh_failed", user_id=str(old.user_id), reason="user_unusable")
        raise AuthError

    # Absolute cap: however often it is refreshed, a login cannot outlive this deadline.
    family_start = await db.scalar(
        select(func.min(UserSession.created_at)).where(
            UserSession.token_family_id == old.token_family_id
        )
    )
    deadline = (family_start or old.created_at) + timedelta(days=settings.refresh_absolute_max_days)
    if deadline <= now:
        await _revoke_family(db, old.token_family_id, now)
        await db.commit()
        audit.emit("refresh_failed", user_id=str(user.id), reason="absolute_max_age")
        raise AuthError

    new, raw = await _create_session(
        db,
        user,
        now=now,
        expires_at=min(now + timedelta(days=settings.refresh_token_ttl_days), deadline),
        family_id=old.token_family_id,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    old.revoked_at = now
    old.replaced_by_session_id = new.id
    old.last_used_at = now
    await db.commit()
    audit.emit("refresh_success", user_id=str(user.id), session_id=str(new.id))
    return _issue(user, new, raw, now)


# ---- Logout --------------------------------------------------------------------------


async def logout(db: AsyncSession, *, refresh_token: str | None) -> None:
    """Revoke the session behind this refresh token. Idempotent and never raises."""
    if not refresh_token:
        return
    now = now_utc()
    result = await db.execute(
        select(UserSession).where(
            UserSession.refresh_token_hash == hash_token(refresh_token),
            UserSession.revoked_at.is_(None),
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return
    row.revoked_at = now
    await db.commit()
    audit.emit("logout", user_id=str(row.user_id), session_id=str(row.id))


async def logout_all(db: AsyncSession, *, user_id: uuid.UUID) -> int:
    """Revoke every active session of the user. Returns how many were revoked."""
    result = await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now_utc())
        .returning(UserSession.id)
    )
    count = len(result.all())
    await db.commit()
    audit.emit("logout_all", user_id=str(user_id), sessions_revoked=count)
    return count
