"""Request/response models for the auth endpoints."""

import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.core.security import PASSWORD_MAX_LENGTH, validate_password_policy

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalise_email(value: str) -> str:
    """Trim and lowercase so the stored value is canonical (uniqueness is on lower())."""
    email = value.strip().lower()
    if len(email) > 320 or not _EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address")
    return email


Email = Annotated[str, AfterValidator(_normalise_email)]


class RegisterRequest(BaseModel):
    email: Email
    password: str

    @field_validator("password")
    @classmethod
    def _check_policy(cls, value: str) -> str:
        return validate_password_policy(value)


class LoginRequest(BaseModel):
    email: Email
    # Only a length cap here: login must not leak the password policy or reject old
    # passwords; it just must not hash an unbounded input.
    password: str = Field(max_length=PASSWORD_MAX_LENGTH)


class MessageResponse(BaseModel):
    message: str


class VerifyEmailRequest(BaseModel):
    # Real tokens are 43 chars; the cap only stops absurd inputs reaching the hash/lookup.
    token: str = Field(min_length=1, max_length=256)


class ResendVerificationRequest(BaseModel):
    email: Email


class ForgotPasswordRequest(BaseModel):
    email: Email


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _check_policy(cls, value: str) -> str:
        return validate_password_policy(value)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth token type label, not a secret
    expires_at: datetime


class PreferencesRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    currency: str
    timezone: str
    date_format: str
    locale: str


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    is_email_verified: bool
    created_at: datetime
    preferences: PreferencesRead | None = None
