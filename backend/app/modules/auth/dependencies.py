"""Reusable auth dependencies (Task 4).

Every protected handler derives the user from here and nowhere else: a user id supplied by
the client is never proof of ownership (plan rule 4).
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.core.security import InvalidTokenError, decode_access_token
from app.db.base import utcnow
from app.db.session import DbSession
from app.modules.auth.models import User, UserSession, UserStatus

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: UserSession


def _unauthorized() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_auth_context(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthContext:
    """Validate the access token, then check the session and user are still live.

    A JWT alone is never enough: the ``sid`` session must exist, belong to ``sub``, be
    unrevoked and unexpired. This is how logout and reuse detection take effect before the
    access token's own expiry.
    """
    if credentials is None:
        raise _unauthorized()
    try:
        user_id, family_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _unauthorized() from None

    # populate_existing: always read current revocation state, never a cached copy.
    # The token's ``sid`` is a refresh-token family id; the login is live while the family
    # still has an unrevoked, unexpired row. Rotation keeps it live; logout, logout-all and
    # reuse detection revoke every row, ending it at once.
    session = (
        (
            await db.execute(
                select(UserSession)
                .where(
                    UserSession.token_family_id == family_id,
                    UserSession.user_id == user_id,
                    UserSession.revoked_at.is_(None),
                    UserSession.expires_at > utcnow(),
                )
                .limit(1)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .first()
    )
    if session is None:
        raise _unauthorized()

    user = (
        await db.execute(
            select(User).where(User.id == user_id).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if (
        user is None
        or user.status != UserStatus.ACTIVE.value
        or user.deleted_at is not None
        or not user.is_email_verified  # policy: unverified accounts are blocked everywhere
    ):
        raise _unauthorized()

    return AuthContext(user=user, session=session)


async def get_current_user(ctx: Annotated[AuthContext, Depends(get_auth_context)]) -> User:
    """The signed-in user. Always active and email-verified; see ``get_auth_context``."""
    return ctx.user


CurrentUser = Annotated[User, Depends(get_current_user)]
