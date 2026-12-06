"""Unit tests for password hashing, password policy and token primitives (Task 4)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    JWT_ALGORITHM,
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    needs_rehash,
    validate_password_policy,
    verify_password,
)

PASSWORD = "correct-horse-battery"


# ---- passwords -----------------------------------------------------------------------


def test_hash_and_verify_round_trip() -> None:
    hashed = hash_password(PASSWORD)
    assert hashed.startswith("$argon2id$")
    assert PASSWORD not in hashed
    assert verify_password(hashed, PASSWORD)
    assert not verify_password(hashed, "wrong-password-entirely")


def test_hashes_are_salted() -> None:
    assert hash_password(PASSWORD) != hash_password(PASSWORD)


def test_verify_treats_garbage_hash_as_mismatch() -> None:
    assert not verify_password("not-a-hash", PASSWORD)


def test_needs_rehash_detects_weaker_parameters() -> None:
    from argon2 import PasswordHasher

    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD)
    assert needs_rehash(weak)
    assert not needs_rehash(hash_password(PASSWORD))


@pytest.mark.parametrize(
    "password",
    ["short", "a" * 11, "password123", "PASSWORD1234", "aaaaaaaaaaaaaaaa", "x" * 129],
)
def test_weak_passwords_rejected(password: str) -> None:
    with pytest.raises(ValueError, match="Password"):
        validate_password_policy(password)


def test_good_password_accepted() -> None:
    assert validate_password_policy(PASSWORD) == PASSWORD


# ---- access tokens -------------------------------------------------------------------


def test_access_token_round_trip() -> None:
    user_id, family_id = uuid.uuid4(), uuid.uuid4()
    token, expires = create_access_token(user_id=user_id, family_id=family_id)
    assert decode_access_token(token) == (user_id, family_id)
    assert expires > datetime.now(UTC)


def test_access_token_has_expected_claims_and_no_pii() -> None:
    token, _ = create_access_token(user_id=uuid.uuid4(), family_id=uuid.uuid4())
    claims = jwt.decode(token, options={"verify_signature": False})
    assert set(claims) == {"sub", "sid", "iat", "exp", "jti", "type"}
    assert claims["type"] == "access"


def test_expired_access_token_rejected() -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    token, _ = create_access_token(user_id=uuid.uuid4(), family_id=uuid.uuid4(), now=past)
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_tampered_signature_rejected() -> None:
    token, _ = create_access_token(user_id=uuid.uuid4(), family_id=uuid.uuid4())
    with pytest.raises(InvalidTokenError):
        decode_access_token(token[:-2] + ("AA" if not token.endswith("AA") else "BB"))


def test_token_signed_with_other_secret_rejected() -> None:
    forged = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "jti": "x",
            "type": "access",
        },
        "some-other-secret-some-other-secret-0000",
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_alg_none_token_rejected() -> None:
    unsigned = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "jti": "x",
            "type": "access",
        },
        None,
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned)


def test_wrong_token_type_rejected() -> None:
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "jti": "x",
            "type": "refresh",
        },
        get_settings().jwt_secret,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_missing_claims_rejected() -> None:
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "exp": datetime.now(UTC) + timedelta(minutes=5)},
        get_settings().jwt_secret,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


# ---- opaque tokens -------------------------------------------------------------------


def test_refresh_tokens_are_random_and_hash_is_sha256_hex() -> None:
    a, b = generate_refresh_token(), generate_refresh_token()
    assert a != b
    assert len(a) >= 60
    digest = hash_token(a)
    assert len(digest) == 64
    assert digest != a
    assert digest == hash_token(a)
