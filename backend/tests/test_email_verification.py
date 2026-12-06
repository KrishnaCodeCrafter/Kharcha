"""Email verification API tests (Task 5 §3.2). Database-backed; skipped without a test DB."""

import logging
import re
from datetime import timedelta

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.email import EmailMessage
from app.core.security import hash_token
from app.db.base import utcnow
from app.modules.auth.models import EmailVerificationToken, User, UserSession

PASSWORD = "correct-horse-battery"
EMAIL = "user@example.com"
S = get_settings()
_TOKEN_RE = re.compile(r"/auth/verify-email\?token=([A-Za-z0-9_\-]+)")


async def _register(client: AsyncClient, email: str = EMAIL) -> Response:
    return await client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})


async def _login(client: AsyncClient, email: str = EMAIL) -> Response:
    return await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})


async def _verify(client: AsyncClient, token: str) -> Response:
    return await client.post("/api/v1/auth/verify-email", json={"token": token})


async def _resend(client: AsyncClient, email: str = EMAIL) -> Response:
    return await client.post("/api/v1/auth/resend-verification", json={"email": email})


def _token_in(message: EmailMessage) -> str:
    match = _TOKEN_RE.search(message.text)
    assert match, message.text
    return match.group(1)


async def _user(db: AsyncSession, email: str = EMAIL) -> User:
    return (await db.execute(select(User).where(User.email == email))).scalar_one()


async def _token_rows(db: AsyncSession) -> list[EmailVerificationToken]:
    return list((await db.execute(select(EmailVerificationToken))).scalars().all())


@pytest.fixture(autouse=True)
def _fresh_cookie_jar(db_client: AsyncClient) -> None:
    db_client.cookies.clear()


# ---- registration sends the link -----------------------------------------------------


async def test_register_emails_a_verification_link_and_stores_only_its_hash(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    assert (await _register(db_client)).status_code == 202
    [message] = outbox
    assert message.to == EMAIL
    assert message.subject == "Verify your email address"
    assert message.text.count("http") >= 1
    assert f"{S.frontend_base_url}/auth/verify-email?token=" in message.text

    token = _token_in(message)
    [row] = await _token_rows(db_session)
    assert row.token_hash == hash_token(token)
    assert token not in row.token_hash
    assert row.used_at is None
    ttl = row.expires_at - row.created_at
    assert timedelta(hours=S.email_verification_ttl_hours) - timedelta(seconds=5) < ttl


async def test_duplicate_registration_sends_a_notice_not_a_verification_link(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    first = await _register(db_client)
    outbox.clear()
    second = await _register(db_client, EMAIL.upper())
    assert (first.status_code, first.json()) == (second.status_code, second.json())

    [message] = outbox
    assert message.to == EMAIL
    assert message.subject == "You already have an account"
    assert "verify-email" not in message.text
    assert len(await _token_rows(db_session)) == 1  # no second token was minted


# ---- verify-email --------------------------------------------------------------------


async def test_valid_token_verifies_the_email_and_creates_no_session(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)
    resp = await _verify(db_client, _token_in(outbox[0]))
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert not resp.headers.get_list("set-cookie")  # verifying never signs anyone in
    assert "access_token" not in resp.text

    user = await _user(db_session)
    await db_session.refresh(user)
    assert user.is_email_verified is True
    assert user.email_verified_at is not None
    assert await db_session.scalar(select(func.count()).select_from(UserSession)) == 0

    assert (await _login(db_client)).status_code == 200  # now login works


async def test_verification_link_works_only_once(
    db_client: AsyncClient, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)
    token = _token_in(outbox[0])
    assert (await _verify(db_client, token)).status_code == 200
    reuse = await _verify(db_client, token)
    assert reuse.status_code == 400
    assert reuse.json()["code"] == "invalid_token"


async def test_expired_token_is_rejected_and_leaves_the_user_unverified(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)
    [row] = await _token_rows(db_session)
    row.created_at = utcnow() - timedelta(hours=30)
    row.expires_at = utcnow() - timedelta(hours=6)
    await db_session.flush()

    resp = await _verify(db_client, _token_in(outbox[0]))
    assert resp.status_code == 400
    user = await _user(db_session)
    await db_session.refresh(user)
    assert user.is_email_verified is False
    await db_session.refresh(row)
    assert row.used_at is None


async def test_every_bad_token_gets_the_same_response(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)
    good = _token_in(outbox[0])
    tampered = good[:-1] + ("A" if good[-1] != "A" else "B")

    used = _token_in(outbox[0])
    assert (await _verify(db_client, used)).status_code == 200  # consume it

    responses = [
        await _verify(db_client, tampered),  # tampered
        await _verify(db_client, "never-issued"),  # unknown
        await _verify(db_client, used),  # reused
    ]
    assert {r.status_code for r in responses} == {400}
    assert len({r.text for r in responses}) == 1  # indistinguishable from each other


async def test_token_of_a_disabled_account_is_rejected(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)
    user = await _user(db_session)
    user.status = "disabled"
    await db_session.flush()
    assert (await _verify(db_client, _token_in(outbox[0]))).status_code == 400
    await db_session.refresh(user)
    assert user.is_email_verified is False


async def test_verify_email_rejects_malformed_bodies(db_client: AsyncClient) -> None:
    assert (await db_client.post("/api/v1/auth/verify-email", json={})).status_code == 422
    assert (await _verify(db_client, "")).status_code == 422
    assert (await _verify(db_client, "x" * 300)).status_code == 422


async def test_verify_email_is_rate_limited_per_ip(db_client: AsyncClient) -> None:
    limit = S.rate_limit_verify_email_per_ip
    statuses = [(await _verify(db_client, f"guess-{i}")).status_code for i in range(limit + 1)]
    assert statuses[:limit] == [400] * limit
    assert statuses[limit] == 429


# ---- resend-verification -------------------------------------------------------------


async def test_resend_invalidates_the_old_link_and_issues_a_new_one(
    db_client: AsyncClient, db_session: AsyncSession, outbox: list[EmailMessage]
) -> None:
    await _register(db_client)
    old = _token_in(outbox[0])

    resp = await _resend(db_client)  # no login needed: blocked users have no session
    assert resp.status_code == 202
    assert len(outbox) == 2
    new = _token_in(outbox[1])
    assert new != old

    rows = await _token_rows(db_session)
    assert [r.token_hash for r in rows] == [hash_token(new)]  # only the newest survives

    assert (await _verify(db_client, old)).status_code == 400
    assert (await _verify(db_client, new)).status_code == 200


async def test_resend_answers_identically_for_unknown_unverified_and_verified_emails(
    db_client: AsyncClient, outbox: list[EmailMessage]
) -> None:
    await _register(db_client, "pending@example.com")
    await _register(db_client, "done@example.com")
    await _verify(db_client, _token_in(outbox[1]))
    outbox.clear()

    known = await _resend(db_client, "pending@example.com")
    verified = await _resend(db_client, "done@example.com")
    unknown = await _resend(db_client, "nobody@example.com")

    assert {r.status_code for r in (known, verified, unknown)} == {202}
    assert known.json() == verified.json() == unknown.json()
    assert [m.to for m in outbox] == ["pending@example.com"]  # only the pending one got mail


async def test_resend_is_rate_limited_per_email(
    db_client: AsyncClient, outbox: list[EmailMessage]
) -> None:
    limit = S.rate_limit_resend_verification_per_email
    statuses = [
        (await _resend(db_client, "target@example.com")).status_code for _ in range(limit + 1)
    ]
    assert statuses[:limit] == [202] * limit
    assert statuses[limit] == 429
    assert outbox == []  # unknown address: throttled the same way, and no mail either


async def test_resend_is_rate_limited_per_ip(db_client: AsyncClient) -> None:
    limit = S.rate_limit_resend_verification_per_ip
    statuses = [
        (await _resend(db_client, f"user{i}@example.com")).status_code for i in range(limit + 1)
    ]
    assert statuses[:limit] == [202] * limit
    assert statuses[limit] == 429


# ---- secrets never leak --------------------------------------------------------------


async def test_verification_tokens_never_appear_in_logs(
    db_client: AsyncClient, outbox: list[EmailMessage], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await _register(db_client)
    await _resend(db_client)
    tokens = [_token_in(m) for m in outbox]
    await _verify(db_client, tokens[-1])
    await _verify(db_client, tokens[0])  # the invalidated one: a failure path

    logged = "\n".join(
        record.getMessage() + " " + " ".join(str(v) for v in record.__dict__.values())
        for record in caplog.records
    )
    for token in tokens:
        assert token not in logged
    assert "email_verified" in logged  # audit hooks do fire
