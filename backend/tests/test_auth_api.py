"""Auth API tests (Task 4). Database-backed; skipped when TEST_DATABASE_URL is unset."""

import logging
import uuid
from datetime import timedelta
from http.cookies import SimpleCookie

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import create_access_token, hash_token
from app.db.base import utcnow
from app.modules.auth.models import User, UserPreference, UserSession

PASSWORD = "correct-horse-battery"
ORIGIN = {"Origin": "http://localhost:4200"}
S = get_settings()

# The test's own DB session, set by the autouse fixture below so helpers such as ``_verify``
# can reach the same isolated transaction the app under test uses.
_DB: dict[str, AsyncSession] = {}


def _cookie(resp: Response, name: str) -> str | None:
    """Read a cookie from Set-Cookie headers directly (independent of the client jar)."""
    for raw in resp.headers.get_list("set-cookie"):
        parsed: SimpleCookie = SimpleCookie()
        parsed.load(raw)
        if name in parsed:
            return parsed[name].value
    return None


def _set_cookie_header(resp: Response, name: str) -> str:
    return next(h for h in resp.headers.get_list("set-cookie") if h.startswith(f"{name}="))


async def _register(
    client: AsyncClient, email: str = "user@example.com", password: str = PASSWORD
) -> Response:
    return await client.post("/api/v1/auth/register", json={"email": email, "password": password})


async def _login(
    client: AsyncClient, email: str = "user@example.com", password: str = PASSWORD
) -> Response:
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def _verify(email: str = "user@example.com") -> None:
    """Mark a registered user's email as verified (what the Task 5 link flow does)."""
    db = _DB["session"]
    user = (
        await db.execute(select(User).where(func.lower(User.email) == email.lower()))
    ).scalar_one()
    user.is_email_verified = True
    user.email_verified_at = utcnow()
    await db.commit()


async def _signed_in(client: AsyncClient, email: str = "user@example.com") -> Response:
    """Register, verify the email, then log in: the only way to get a session."""
    assert (await _register(client, email)).status_code == 202
    await _verify(email)
    resp = await _login(client, email)
    assert resp.status_code == 200, resp.text
    return resp


async def _refresh(
    client: AsyncClient,
    refresh: str | None,
    csrf: str | None,
    *,
    origin: bool = True,
    csrf_header: bool = True,
) -> Response:
    cookies = []
    if refresh:
        cookies.append(f"{S.refresh_cookie_name}={refresh}")
    if csrf:
        cookies.append(f"{S.csrf_cookie_name}={csrf}")
    headers = {"Cookie": "; ".join(cookies)} if cookies else {}
    if origin:
        headers.update(ORIGIN)
    if csrf_header and csrf:
        headers[S.csrf_header_name] = csrf
    return await client.post("/api/v1/auth/refresh", headers=headers)


def _auth(resp: Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(autouse=True)
def _fresh_cookie_jar(db_client: AsyncClient, db_session: AsyncSession) -> None:
    db_client.cookies.clear()
    _DB["session"] = db_session


# ---- registration --------------------------------------------------------------------


async def test_register_creates_user_with_default_preferences(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    resp = await _register(db_client)
    assert resp.status_code == 202
    # The message must not promise immediate sign-in: verification is required first.
    assert "verify" in resp.json()["message"].lower()
    assert "now sign in" not in resp.json()["message"].lower()
    user = (await db_session.execute(select(User))).scalar_one()
    assert user.email == "user@example.com"
    assert user.is_email_verified is False  # new accounts start unverified
    assert user.password_hash and user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    pref = await db_session.get(UserPreference, user.id)
    assert pref is not None
    assert (pref.currency, pref.timezone) == ("INR", "Asia/Kolkata")


async def test_register_duplicate_email_is_non_enumerating(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    first = await _register(db_client, "dup@example.com")
    second = await _register(db_client, "DUP@Example.com", "another-long-password-1")
    assert (first.status_code, first.json()) == (second.status_code, second.json())
    count = await db_session.scalar(select(func.count()).select_from(User))
    assert count == 1
    # The original password still works; the duplicate request did not overwrite it.
    await _verify("dup@example.com")
    assert (await _login(db_client, "dup@example.com")).status_code == 200


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("not-an-email", PASSWORD),
        ("user@example.com", "short"),
        ("user@example.com", "password1234"),
        ("user@example.com", "x" * 200),
    ],
)
async def test_register_validation(db_client: AsyncClient, email: str, password: str) -> None:
    resp = await _register(db_client, email, password)
    assert resp.status_code == 422


# ---- login and /users/me -------------------------------------------------------------


async def test_register_login_me_happy_path(db_client: AsyncClient) -> None:
    resp = await _signed_in(db_client)
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert resp.headers["cache-control"] == "no-store"

    refresh_header = _set_cookie_header(resp, S.refresh_cookie_name).lower()
    assert "httponly" in refresh_header
    assert "samesite=strict" in refresh_header
    assert "path=/api/v1/auth" in refresh_header
    csrf_header = _set_cookie_header(resp, S.csrf_cookie_name).lower()
    assert "httponly" not in csrf_header  # JS must be able to read the double-submit value

    me = await db_client.get("/api/v1/users/me", headers=_auth(resp))
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"
    assert me.json()["preferences"]["currency"] == "INR"
    assert "password" not in me.text


async def test_login_stores_session_metadata_and_only_hashes(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    resp = await db_client.post(
        "/api/v1/auth/register", json={"email": "u@example.com", "password": PASSWORD}
    )
    assert resp.status_code == 202
    await _verify("u@example.com")
    resp = await db_client.post(
        "/api/v1/auth/login",
        json={"email": "u@example.com", "password": PASSWORD},
        headers={"User-Agent": "pytest-agent"},
    )
    raw = _cookie(resp, S.refresh_cookie_name)
    assert raw
    row = (await db_session.execute(select(UserSession))).scalar_one()
    assert row.refresh_token_hash == hash_token(raw)
    assert row.refresh_token_hash != raw
    assert row.user_agent == "pytest-agent"
    assert str(row.ip_address) == "127.0.0.1"  # asyncpg returns inet as an ipaddress object
    assert raw not in row.refresh_token_hash


async def test_wrong_password_and_unknown_email_are_indistinguishable(
    db_client: AsyncClient,
) -> None:
    await _register(db_client)
    wrong = await _login(db_client, password="not-the-password-1")
    unknown = await _login(db_client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert not wrong.headers.get_list("set-cookie")


@pytest.mark.parametrize("header", [None, "Bearer not-a-jwt", "Basic abc", "Bearer "])
async def test_me_rejects_missing_or_invalid_token(
    db_client: AsyncClient, header: str | None
) -> None:
    headers = {"Authorization": header} if header else {}
    resp = await db_client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


async def test_me_rejects_expired_token(db_client: AsyncClient, db_session: AsyncSession) -> None:
    await _signed_in(db_client)
    row = (await db_session.execute(select(UserSession))).scalar_one()
    token, _ = create_access_token(
        user_id=row.user_id, family_id=row.token_family_id, now=utcnow() - timedelta(hours=1)
    )
    resp = await db_client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


async def test_me_rejects_token_for_unknown_session(db_client: AsyncClient) -> None:
    await _signed_in(db_client)
    token, _ = create_access_token(user_id=uuid.uuid4(), family_id=uuid.uuid4())
    resp = await db_client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


async def test_disabled_user_cannot_log_in_or_use_existing_token(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    resp = await _signed_in(db_client)
    user = (await db_session.execute(select(User))).scalar_one()
    user.status = "disabled"
    await db_session.flush()
    assert (await db_client.get("/api/v1/users/me", headers=_auth(resp))).status_code == 401
    assert (await _login(db_client)).status_code == 401


# ---- unverified accounts are blocked -------------------------------------------------


async def test_unverified_user_with_correct_password_gets_403_and_no_session(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    await _register(db_client)
    resp = await _login(db_client)
    assert resp.status_code == 403
    assert resp.json() == {"detail": "Email address not verified", "code": "email_not_verified"}
    assert resp.headers["cache-control"] == "no-store"
    assert not resp.headers.get_list("set-cookie")  # no refresh or CSRF cookie
    assert "access_token" not in resp.text
    assert await db_session.scalar(select(func.count()).select_from(UserSession)) == 0


async def test_unverified_user_with_wrong_password_looks_like_an_unknown_email(
    db_client: AsyncClient,
) -> None:
    await _register(db_client)
    wrong = await _login(db_client, password="not-the-password-1")
    unknown = await _login(db_client, email="nobody@example.com")
    # Only someone who knows the password learns the account is unverified.
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_login_succeeds_once_the_email_is_verified(db_client: AsyncClient) -> None:
    await _register(db_client)
    assert (await _login(db_client)).status_code == 403
    await _verify()
    assert (await _login(db_client)).status_code == 200


async def test_disabled_unverified_user_gets_the_generic_401(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    await _register(db_client)
    user = (await db_session.execute(select(User))).scalar_one()
    user.status = "disabled"
    await db_session.flush()
    resp = await _login(db_client)
    assert resp.status_code == 401  # status is not leaked as a 403


async def test_user_who_loses_verification_cannot_use_token_or_refresh(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    refresh = _cookie(login, S.refresh_cookie_name)
    csrf = _cookie(login, S.csrf_cookie_name)
    user = (await db_session.execute(select(User))).scalar_one()
    user.is_email_verified = False
    await db_session.flush()

    assert (await db_client.get("/api/v1/users/me", headers=_auth(login))).status_code == 401
    assert (await _refresh(db_client, refresh, csrf)).status_code == 401
    # The refresh attempt also ended the login: the whole token family is revoked.
    live = await db_session.scalar(
        select(func.count()).select_from(UserSession).where(UserSession.revoked_at.is_(None))
    )
    assert live == 0


# ---- refresh: rotation, reuse, expiry ------------------------------------------------


async def test_refresh_rotates_token_and_revokes_old_session(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    old_refresh = _cookie(login, S.refresh_cookie_name)
    csrf = _cookie(login, S.csrf_cookie_name)

    resp = await _refresh(db_client, old_refresh, csrf)
    assert resp.status_code == 200, resp.text
    new_refresh = _cookie(resp, S.refresh_cookie_name)
    assert new_refresh and new_refresh != old_refresh
    assert resp.json()["access_token"]

    rows = (await db_session.execute(select(UserSession))).scalars().all()
    assert len(rows) == 2
    old = next(r for r in rows if r.refresh_token_hash == hash_token(str(old_refresh)))
    new = next(r for r in rows if r.refresh_token_hash == hash_token(new_refresh))
    assert old.revoked_at is not None
    assert old.replaced_by_session_id == new.id
    assert new.revoked_at is None
    assert old.token_family_id == new.token_family_id

    # Access tokens issued before the rotation keep working until they expire.
    assert (await db_client.get("/api/v1/users/me", headers=_auth(login))).status_code == 200
    assert (await db_client.get("/api/v1/users/me", headers=_auth(resp))).status_code == 200


async def test_replaying_a_rotated_refresh_token_revokes_the_whole_family(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    old_refresh = _cookie(login, S.refresh_cookie_name)
    csrf = _cookie(login, S.csrf_cookie_name)

    rotated = await _refresh(db_client, old_refresh, csrf)
    assert rotated.status_code == 200
    newest_refresh = _cookie(rotated, S.refresh_cookie_name)

    replay = await _refresh(db_client, old_refresh, csrf)
    assert replay.status_code == 401

    rows = (await db_session.execute(select(UserSession))).scalars().all()
    assert rows
    assert all(r.revoked_at is not None for r in rows)
    # The legitimately newest token and every access token die with the family.
    assert (await _refresh(db_client, newest_refresh, csrf)).status_code == 401
    assert (await db_client.get("/api/v1/users/me", headers=_auth(rotated))).status_code == 401


async def test_expired_refresh_token_cannot_create_a_session(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    row = (await db_session.execute(select(UserSession))).scalar_one()
    row.created_at = utcnow() - timedelta(days=40)
    row.expires_at = utcnow() - timedelta(days=10)
    await db_session.flush()

    resp = await _refresh(
        db_client, _cookie(login, S.refresh_cookie_name), _cookie(login, S.csrf_cookie_name)
    )
    assert resp.status_code == 401
    count = await db_session.scalar(select(func.count()).select_from(UserSession))
    assert count == 1


async def test_refresh_respects_absolute_maximum_age(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    row = (await db_session.execute(select(UserSession))).scalar_one()
    row.created_at = utcnow() - timedelta(days=S.refresh_absolute_max_days + 1)
    row.expires_at = utcnow() + timedelta(days=5)  # still "valid", but the family is too old
    await db_session.flush()

    resp = await _refresh(
        db_client, _cookie(login, S.refresh_cookie_name), _cookie(login, S.csrf_cookie_name)
    )
    assert resp.status_code == 401


async def test_refresh_with_unknown_or_missing_token_is_401(db_client: AsyncClient) -> None:
    assert (await _refresh(db_client, "unknown-token", "csrf-value")).status_code == 401
    assert (await _refresh(db_client, None, "csrf-value")).status_code == 401


# ---- CSRF ----------------------------------------------------------------------------


async def test_refresh_without_csrf_header_is_rejected(db_client: AsyncClient) -> None:
    login = await _signed_in(db_client)
    resp = await _refresh(
        db_client,
        _cookie(login, S.refresh_cookie_name),
        _cookie(login, S.csrf_cookie_name),
        csrf_header=False,
    )
    assert resp.status_code == 403


async def test_refresh_with_mismatched_csrf_is_rejected(db_client: AsyncClient) -> None:
    login = await _signed_in(db_client)
    resp = await db_client.post(
        "/api/v1/auth/refresh",
        headers={
            **ORIGIN,
            "Cookie": (
                f"{S.refresh_cookie_name}={_cookie(login, S.refresh_cookie_name)}; "
                f"{S.csrf_cookie_name}=real"
            ),
            S.csrf_header_name: "forged",
        },
    )
    assert resp.status_code == 403


async def test_refresh_from_foreign_or_missing_origin_is_rejected(
    db_client: AsyncClient,
) -> None:
    login = await _signed_in(db_client)
    refresh, csrf = _cookie(login, S.refresh_cookie_name), _cookie(login, S.csrf_cookie_name)
    assert (await _refresh(db_client, refresh, csrf, origin=False)).status_code == 403

    headers = {
        "Origin": "https://evil.example",
        "Cookie": f"{S.refresh_cookie_name}={refresh}; {S.csrf_cookie_name}={csrf}",
        S.csrf_header_name: str(csrf),
    }
    resp = await db_client.post("/api/v1/auth/refresh", headers=headers)
    assert resp.status_code == 403


async def test_rejected_csrf_does_not_rotate_or_revoke(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    await _refresh(
        db_client,
        _cookie(login, S.refresh_cookie_name),
        _cookie(login, S.csrf_cookie_name),
        csrf_header=False,
    )
    row = (await db_session.execute(select(UserSession))).scalar_one()
    assert row.revoked_at is None


async def test_logout_requires_csrf(db_client: AsyncClient) -> None:
    await _signed_in(db_client)
    assert (await db_client.post("/api/v1/auth/logout")).status_code == 403


# ---- logout --------------------------------------------------------------------------


async def test_logout_revokes_session_and_clears_cookies(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    login = await _signed_in(db_client)
    refresh, csrf = _cookie(login, S.refresh_cookie_name), _cookie(login, S.csrf_cookie_name)
    resp = await db_client.post(
        "/api/v1/auth/logout",
        headers={
            **ORIGIN,
            "Cookie": f"{S.refresh_cookie_name}={refresh}; {S.csrf_cookie_name}={csrf}",
            S.csrf_header_name: str(csrf),
        },
    )
    assert resp.status_code == 204
    assert "max-age=0" in _set_cookie_header(resp, S.refresh_cookie_name).lower()

    row = (await db_session.execute(select(UserSession))).scalar_one()
    assert row.revoked_at is not None
    assert (await db_client.get("/api/v1/users/me", headers=_auth(login))).status_code == 401
    assert (await _refresh(db_client, refresh, csrf)).status_code == 401


async def test_logout_all_revokes_every_session_of_the_user_only(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    first = await _signed_in(db_client)
    second = await _login(db_client)  # a second device
    assert second.status_code == 200
    other = await _signed_in(db_client, "other@example.com")

    resp = await db_client.post("/api/v1/auth/logout-all", headers=_auth(first))
    assert resp.status_code == 204

    assert (await db_client.get("/api/v1/users/me", headers=_auth(first))).status_code == 401
    assert (await db_client.get("/api/v1/users/me", headers=_auth(second))).status_code == 401
    assert (await db_client.get("/api/v1/users/me", headers=_auth(other))).status_code == 200

    other_user = (
        await db_session.execute(select(User).where(User.email == "other@example.com"))
    ).scalar_one()
    active = await db_session.scalar(
        select(func.count())
        .select_from(UserSession)
        .where(UserSession.user_id == other_user.id, UserSession.revoked_at.is_(None))
    )
    assert active == 1


async def test_logout_all_requires_authentication(db_client: AsyncClient) -> None:
    assert (await db_client.post("/api/v1/auth/logout-all")).status_code == 401


# ---- lockout and rate limiting -------------------------------------------------------


async def test_account_locks_after_repeated_failures_even_with_correct_password(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    await _register(db_client)
    await _verify()  # lockout is about the password, so use a verified account
    for _ in range(S.max_failed_logins):
        assert (await _login(db_client, password="wrong-password-1")).status_code == 401

    user = (await db_session.execute(select(User))).scalar_one()
    assert user.locked_until is not None
    assert user.locked_until > utcnow()

    locked = await _login(db_client)  # correct password, but the account is locked
    assert locked.status_code == 401
    assert locked.json() == (await _login(db_client, password="wrong-password-1")).json()

    # Lock expiry restores access, and success resets the counter.
    user.locked_until = utcnow() - timedelta(seconds=1)
    await db_session.flush()
    assert (await _login(db_client)).status_code == 200
    await db_session.refresh(user)
    assert user.failed_login_count == 0
    assert user.locked_until is None


async def test_login_is_rate_limited_per_ip(db_client: AsyncClient) -> None:
    limit = S.rate_limit_login_per_ip
    statuses = [
        (await _login(db_client, email=f"user{i}@example.com")).status_code
        for i in range(limit + 1)
    ]
    assert statuses[:limit] == [401] * limit
    assert statuses[limit] == 429


async def test_login_is_rate_limited_per_email(db_client: AsyncClient) -> None:
    limit = S.rate_limit_login_per_email
    statuses = [
        (await _login(db_client, email="same@example.com", password="x" * 12)).status_code
        for _ in range(limit + 1)
    ]
    assert statuses[-1] == 429
    resp = await _login(db_client, email="same@example.com")
    assert resp.headers["retry-after"].isdigit()


async def test_register_is_rate_limited(db_client: AsyncClient) -> None:
    limit = S.rate_limit_register_per_ip
    statuses = [
        (await _register(db_client, email=f"r{i}@example.com")).status_code
        for i in range(limit + 1)
    ]
    assert statuses[:limit] == [202] * limit
    assert statuses[limit] == 429


# ---- logs never contain secrets ------------------------------------------------------


async def test_passwords_and_tokens_never_appear_in_logs(
    db_client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    login = await _signed_in(db_client)
    refresh, csrf = _cookie(login, S.refresh_cookie_name), _cookie(login, S.csrf_cookie_name)
    await _refresh(db_client, refresh, csrf)
    await _login(db_client, password="wrong-password-1")
    await db_client.get("/api/v1/users/me", headers=_auth(login))

    logged = "\n".join(
        record.getMessage() + " " + " ".join(str(v) for v in record.__dict__.values())
        for record in caplog.records
    )
    secrets_to_check = [
        PASSWORD,
        "wrong-password-1",
        str(refresh),
        str(csrf),
        login.json()["access_token"],
    ]
    for secret in secrets_to_check:
        assert secret not in logged
    assert "login_success" in logged  # audit hooks do fire
