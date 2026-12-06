"""Password hashing, password policy and token primitives (Task 4).

Design decisions
----------------
* **Passwords:** Argon2id via ``argon2-cffi``. Parameters are explicit so they are
  documented and can be raised later; ``needs_rehash`` lets login upgrade old hashes.
  Hashing is CPU/memory heavy, so the ``*_async`` wrappers run it in a worker thread and
  keep the event loop responsive.
* **Access token:** short-lived HS256 JWT sent in the ``Authorization: Bearer`` header and
  held in memory by the frontend. It is deliberately *not* a cookie: a header token cannot
  be attached by a cross-site request, so access-token endpoints need no CSRF protection.
* **Refresh token:** opaque random string (not a JWT). Only its SHA-256 hex digest is ever
  stored; the raw value exists only in the HttpOnly cookie and in transit.
* **CSRF token:** random value for the double-submit scheme (see ``modules/auth/csrf.py``).
"""

import asyncio
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Final

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

# ---- Passwords -----------------------------------------------------------------------

# OWASP-recommended Argon2id range: 64 MiB memory, 3 iterations, 4 lanes.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4)

PASSWORD_MIN_LENGTH: Final = 12
PASSWORD_MAX_LENGTH: Final = 128  # cap input size so huge passwords cannot be used for DoS

# A deliberately small blocklist of the most common passwords. It is a floor, not a
# substitute for a breached-password check, which can be added later.
_COMMON_PASSWORDS: Final = frozenset(
    {
        "password",
        "password1",
        "password12",
        "password123",
        "password1234",
        "passw0rd1234",
        "123456789012",
        "1234567890123",
        "qwertyuiop12",
        "qwerty123456",
        "qwertyuiopas",
        "iloveyou1234",
        "admin1234567",
        "administrator",
        "welcome12345",
        "letmein12345",
        "changeme1234",
        "abcdefghijkl",
        "abc123456789",
        "111111111111",
        "000000000000",
    }
)


def validate_password_policy(password: str) -> str:
    """Return the password unchanged, or raise ``ValueError`` describing the violation."""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters long")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"Password must be at most {PASSWORD_MAX_LENGTH} characters long")
    if password.lower() in _COMMON_PASSWORDS or len(set(password)) < 4:
        raise ValueError("Password is too common or too repetitive")
    return password


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """True only for a matching password. Malformed hashes count as a mismatch."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


async def hash_password_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


async def verify_password_async(password_hash: str, password: str) -> bool:
    return await asyncio.to_thread(verify_password, password_hash, password)


@lru_cache
def _dummy_hash() -> str:
    return hash_password("timing-equalisation-only-not-a-real-password")


async def burn_password_check(password: str) -> None:
    """Spend the same time as a real verification (unknown email / no password set)."""
    await asyncio.to_thread(verify_password, _dummy_hash(), password)


# ---- Access tokens (JWT) -------------------------------------------------------------

JWT_ALGORITHM: Final = "HS256"
_ACCESS_TYPE: Final = "access"


class InvalidTokenError(Exception):
    """The access token is missing required claims, expired, or fails verification."""


def create_access_token(
    *, user_id: uuid.UUID, family_id: uuid.UUID, now: datetime | None = None
) -> tuple[str, datetime]:
    """Return ``(jwt, expires_at)``. Claims carry ids only; nothing sensitive.

    ``sid`` is the refresh **token family id**: one login = one session from the user's
    point of view. Rotating the refresh token therefore does not invalidate access tokens
    already in flight, while logout, logout-all and reuse detection (which revoke every row
    of the family) do, immediately.
    """
    settings = get_settings()
    issued = now or datetime.now(UTC)
    expires = issued + timedelta(minutes=settings.access_token_ttl_minutes)
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "sid": str(family_id),
        "iat": issued,
        "exp": expires,
        "jti": uuid.uuid4().hex,
        "type": _ACCESS_TYPE,
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=JWT_ALGORITHM), expires


def decode_access_token(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    """Validate signature, expiry, and claims; return ``(user_id, family_id)``."""
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[JWT_ALGORITHM],  # pinned: never trust the token's own "alg"
            options={"require": ["exp", "iat", "sub", "sid", "jti", "type"]},
            leeway=5,
        )
        if claims["type"] != _ACCESS_TYPE:
            raise InvalidTokenError("wrong token type")
        return uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"])
    except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
        raise InvalidTokenError("invalid access token") from exc


# ---- Opaque tokens -------------------------------------------------------------------


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """SHA-256 hex digest (64 chars). Fine for high-entropy random tokens (not passwords)."""
    return hashlib.sha256(token.encode()).hexdigest()


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def tokens_match(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode(), b.encode())
