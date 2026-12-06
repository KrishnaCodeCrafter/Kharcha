"""Password reset API tests (Task 5 §3.3). Database-backed; skipped without a test DB."""

import logging
import re
from datetime import timedelta

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.email import EmailMessage
from app.core.security import hash_token, verify_password
from app.db.base import utcnow
from app.modules.auth.models import PasswordResetToken, User, UserSession

PASSWORD = "correct-horse-battery"
NEW_PASSWORD = "brand-new-horse-staple"
EMAIL = "user@example.com"
S = get_settings()
_TOKEN_RE = re.compile(r"/auth/reset-password\?token=([A-Za-z0-9_\-]+)")


async def _register(client: AsyncClient, email: str = EMAIL) -> Response:
    return await client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})


async def _login(client: AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def _forgot(client: AsyncClient, email: str = EMAIL) -> Response:
    return await client.post("/api/v1/auth/forgot-password", json={"email": email})


async def _reset(client: AsyncClient, token: str, password: str = NEW_PASSWORD) -> Response:
    return await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": password}
    )


async def _user(db: AsyncSession, email: str = EMAIL) -> User:
    return (await db.execute(select(User).where(User.email == email))).scalar_one()


async def _signed_in(client: AsyncClient, db: AsyncSession, email: str = EMAIL) -> Response:
    """Register, verify straight in the database, then log in."""
    assert (await _register(client, email)).status_code == 202
    user = await _user(db, email)
    user.is_email_verified = True
    user.email_verified_at = utcnow()
    await db.commit()
    resp = await _login(client, email)
    assert resp.status_code == 200, resp.text
    return resp


def _reset_emails(outbox: list[EmailMessage]) -> list[EmailMessage]:
    return [m for m in outbox if m.subject == "Reset your password"]


def _token_in(message: EmailMessage) -> str:
    match = _TOKEN_RE.search(message.text)
    assert match, message.text
    return match.group(1)


def _auth(resp: Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _request_token(client: AsyncClient, outbox: list[EmailMessage]) -> str:
    assert (await _forgot(client)).status_code == 202
    return _token_in(_reset_emails(outbox)[-1])


@pytest.fixture(autouse=True)
def _fresh_cookie_jar(db_client: AsyncClient) -> None:
    db_client.cookies.clear()


# ---- forgot-password -----------------------------------------------------------------


async def test_forgot_password_emails_a_link_and_stores_only_its_hash(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    outbox.clear()
    assert (await _forgot(db_client)).status_code == 202

    [message] = outbox
    assert message.to == EMAIL
    assert f"{S.frontend_base_url}/auth/reset-password?token=" in message.text
    token = _token_in(message)
    [row] = (await db_session.execute(select(PasswordResetToken))).scalars().all()
    assert row.token_hash == hash_token(token)
    assert token not in row.token_hash
    ttl = row.expires_at - row.created_at
    assert timedelta(minutes=S.password_reset_ttl_minutes) - timedelta(seconds=5) < ttl
    assert ttl <= timedelta(hours=1)  # reset links must stay short-lived


async def test_forgot_password_does_not_reveal_whether_the_email_is_registered(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    outbox.clear()
    known = await _forgot(db_client)
    unknown = await _forgot(db_client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m.to for m in outbox] == [EMAIL]  # only the real account got mail


async def test_requesting_again_invalidates_the_previous_link(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    old = await _request_token(db_client, outbox)
    new = await _request_token(db_client, outbox)
    assert old != new
    assert await db_session.scalar(select(func.count()).select_from(PasswordResetToken)) == 1
    assert (await _reset(db_client, old)).status_code == 400
    assert (await _reset(db_client, new)).status_code == 200


async def test_forgot_password_sends_nothing_for_a_disabled_account(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    (await _user(db_session)).status = "disabled"
    await db_session.flush()
    outbox.clear()
    assert (await _forgot(db_client)).status_code == 202
    assert outbox == []


# ---- reset-password ------------------------------------------------------------------


async def test_reset_sets_the_new_password_and_sends_a_changed_notice(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    outbox.clear()

    resp = await _reset(db_client, token)
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert "access_token" not in resp.text  # resetting never signs anyone in

    user = await _user(db_session)
    await db_session.refresh(user)
    assert user.password_hash is not None
    assert verify_password(user.password_hash, NEW_PASSWORD)
    assert NEW_PASSWORD not in user.password_hash

    [notice] = outbox
    assert (notice.to, notice.subject) == (EMAIL, "Your password was changed")
    assert "http" not in notice.text  # no link: nothing for an attacker to click

    assert (await _login(db_client, password=PASSWORD)).status_code == 401  # old one is dead
    assert (await _login(db_client, password=NEW_PASSWORD)).status_code == 200


async def test_reset_revokes_every_session_of_that_user_only(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    first = await _signed_in(db_client, db_session)
    second = await _login(db_client)  # a second device
    other = await _signed_in(db_client, db_session, "other@example.com")
    token = await _request_token(db_client, outbox)

    assert (await _reset(db_client, token)).status_code == 200

    for resp in (first, second):
        assert (await db_client.get("/api/v1/users/me", headers=_auth(resp))).status_code == 401
    assert (await db_client.get("/api/v1/users/me", headers=_auth(other))).status_code == 200

    user = await _user(db_session)
    live = await db_session.scalar(
        select(func.count())
        .select_from(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
    )
    assert live == 0


async def test_reset_clears_this_browsers_auth_cookies(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    resp = await _reset(db_client, token)
    cleared = [h.lower() for h in resp.headers.get_list("set-cookie")]
    assert any(h.startswith(f"{S.refresh_cookie_name}=") and "max-age=0" in h for h in cleared)


async def test_reset_link_works_only_once(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    assert (await _reset(db_client, token)).status_code == 200
    again = await _reset(db_client, token, "another-new-password-9")
    assert again.status_code == 400
    assert again.json()["code"] == "invalid_token"
    # The second attempt changed nothing.
    assert (await _login(db_client, password=NEW_PASSWORD)).status_code == 200


async def test_expired_reset_link_is_rejected_and_the_password_is_unchanged(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    [row] = (await db_session.execute(select(PasswordResetToken))).scalars().all()
    row.created_at = utcnow() - timedelta(hours=2)
    row.expires_at = utcnow() - timedelta(hours=1)
    await db_session.flush()

    assert (await _reset(db_client, token)).status_code == 400
    assert (await _login(db_client, password=PASSWORD)).status_code == 200


async def test_every_bad_reset_token_gets_the_same_response(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert (await _reset(db_client, token)).status_code == 200  # consume it

    responses = [
        await _reset(db_client, tampered),  # tampered
        await _reset(db_client, "never-issued"),  # unknown
        await _reset(db_client, token),  # reused
    ]
    assert {r.status_code for r in responses} == {400}
    assert len({r.text for r in responses}) == 1


async def test_weak_password_is_rejected_without_consuming_the_link(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    for weak in ("short", "password1234", "x" * 200):
        assert (await _reset(db_client, token, weak)).status_code == 422
    assert (await _reset(db_client, token)).status_code == 200  # the link still works


async def test_reset_lifts_a_lockout(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    user = await _user(db_session)
    user.failed_login_count = 3
    user.locked_until = utcnow() + timedelta(minutes=10)
    await db_session.flush()
    assert (await _login(db_client)).status_code == 401  # locked, even with the right password

    token = await _request_token(db_client, outbox)
    assert (await _reset(db_client, token)).status_code == 200
    await db_session.refresh(user)
    row = (
        await db_session.execute(
            select(User.failed_login_count, User.locked_until).where(User.id == user.id)
        )
    ).one()
    assert (row.failed_login_count, row.locked_until) == (0, None)
    assert (await _login(db_client, password=NEW_PASSWORD)).status_code == 200


async def test_reset_does_not_verify_an_unverified_account(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)  # never verified
    token = await _request_token(db_client, outbox)
    assert (await _reset(db_client, token)).status_code == 200
    user = await _user(db_session)
    await db_session.refresh(user)
    assert user.is_email_verified is False
    login = await _login(db_client, password=NEW_PASSWORD)
    assert login.status_code == 403
    assert login.json()["code"] == "email_not_verified"


async def test_reset_token_of_a_disabled_account_is_rejected(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    (await _user(db_session)).status = "disabled"
    await db_session.flush()
    assert (await _reset(db_client, token)).status_code == 400


# ---- rate limiting -------------------------------------------------------------------


async def test_forgot_password_is_rate_limited_per_email(
    db_client: AsyncClient, outbox: list[EmailMessage]
) -> None:
    limit = S.rate_limit_forgot_password_per_email
    statuses = [(await _forgot(db_client, "t@example.com")).status_code for _ in range(limit + 1)]
    assert statuses[:limit] == [202] * limit
    assert statuses[limit] == 429
    assert outbox == []  # unknown address: throttled identically, and no mail


async def test_forgot_password_is_rate_limited_per_ip(db_client: AsyncClient) -> None:
    limit = S.rate_limit_forgot_password_per_ip
    statuses = [
        (await _forgot(db_client, f"user{i}@example.com")).status_code for i in range(limit + 1)
    ]
    assert statuses[:limit] == [202] * limit
    assert statuses[limit] == 429


async def test_reset_password_is_rate_limited_per_ip(db_client: AsyncClient) -> None:
    limit = S.rate_limit_reset_password_per_ip
    statuses = [(await _reset(db_client, f"guess-{i}")).status_code for i in range(limit + 1)]
    assert statuses[:limit] == [400] * limit
    assert statuses[limit] == 429


# ---- secrets never leak --------------------------------------------------------------


async def test_reset_tokens_and_passwords_never_appear_in_logs(
    db_client: AsyncClient,
    db_session: AsyncSession,
    outbox: list[EmailMessage],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    await _signed_in(db_client, db_session)
    token = await _request_token(db_client, outbox)
    await _reset(db_client, token)
    await _reset(db_client, token)  # the failure path

    logged = "\n".join(
        record.getMessage() + " " + " ".join(str(v) for v in record.__dict__.values())
        for record in caplog.records
    )
    for secret in (token, NEW_PASSWORD, PASSWORD):
        assert secret not in logged
    assert "password_reset_success" in logged  # audit hooks do fire
