"""Auth and current-user endpoints (Task 4)."""

import ipaddress
from collections.abc import Awaitable, Callable
from ipaddress import IPv4Address, IPv6Address
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.rate_limit import client_ip, get_rate_limiter
from app.db.session import DbSession
from app.modules.auth import service
from app.modules.auth.cookies import clear_auth_cookies, require_csrf, set_auth_cookies
from app.modules.auth.dependencies import AuthContext, CurrentUser, get_auth_context
from app.modules.auth.models import UserPreference
from app.modules.auth.schemas import (
    LoginRequest,
    MessageResponse,
    PreferencesRead,
    RegisterRequest,
    TokenResponse,
    UserRead,
)
from app.modules.auth.service import AuthError, EmailNotVerifiedError, IssuedSession

auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])

# One message for every outcome, so the response never reveals whether an email exists.
REGISTER_MESSAGE = (
    "If this email can be registered, check your inbox for a link to verify it. "
    "You need to verify your email address before you can sign in."
)
_LOGIN_FAILED = "Invalid email or password"
_EMAIL_NOT_VERIFIED = "Email address not verified"
_REFRESH_FAILED = "Invalid or expired session"


def ip_rate_limit(scope: str, limit_setting: str) -> Callable[[Request], Awaitable[None]]:
    """Dependency factory: limit a route per client IP using a named setting.

    ``async`` on purpose: it then runs on the event loop rather than a worker thread, so the
    limiter's shared state is never mutated concurrently.
    """

    async def dependency(request: Request) -> None:
        settings = get_settings()
        get_rate_limiter().hit(
            f"{scope}:ip:{client_ip(request)}",
            limit=getattr(settings, limit_setting),
            window_seconds=settings.rate_limit_window_seconds,
        )

    return dependency


def _ip_address(request: Request) -> IPv4Address | IPv6Address | None:
    """Peer address if it is a real IP (the column is ``inet``), else None."""
    try:
        return ipaddress.ip_address(client_ip(request))
    except ValueError:
        return None


def _token_response(issued: IssuedSession) -> Response:
    """Access token in the body; refresh + CSRF tokens in cookies. Never cacheable."""
    body = TokenResponse(access_token=issued.access_token, expires_at=issued.access_expires_at)
    response = JSONResponse(body.model_dump(mode="json"), headers={"Cache-Control": "no-store"})
    set_auth_cookies(
        response, refresh_token=issued.refresh_token, expires_at=issued.session.expires_at
    )
    return response


@auth_router.post(
    "/register",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageResponse,
    dependencies=[Depends(ip_rate_limit("register", "rate_limit_register_per_ip"))],
)
async def register(body: RegisterRequest, db: DbSession) -> MessageResponse:
    await service.register(db, email=body.email, password=body.password)
    return MessageResponse(message=REGISTER_MESSAGE)


@auth_router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(ip_rate_limit("login", "rate_limit_login_per_ip"))],
)
async def login(body: LoginRequest, request: Request, db: DbSession) -> Response:
    settings = get_settings()
    get_rate_limiter().hit(
        f"login:email:{body.email}",
        limit=settings.rate_limit_login_per_email,
        window_seconds=settings.rate_limit_window_seconds,
    )
    try:
        issued = await service.login(
            db,
            email=body.email,
            password=body.password,
            user_agent=request.headers.get("user-agent"),
            ip_address=_ip_address(request),
        )
    except EmailNotVerifiedError:
        # Correct password, unverified email: no session and no cookies. The machine-readable
        # code lets the frontend offer "resend verification email".
        return JSONResponse(
            {"detail": _EMAIL_NOT_VERIFIED, "code": "email_not_verified"},
            status_code=status.HTTP_403_FORBIDDEN,
            headers={"Cache-Control": "no-store"},
        )
    except AuthError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, _LOGIN_FAILED) from None
    return _token_response(issued)


@auth_router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[
        Depends(ip_rate_limit("refresh", "rate_limit_refresh_per_ip")),
        Depends(require_csrf),
    ],
)
async def refresh(request: Request, db: DbSession) -> Response:
    settings = get_settings()
    token = request.cookies.get(settings.refresh_cookie_name)
    failure = JSONResponse({"detail": _REFRESH_FAILED}, status_code=status.HTTP_401_UNAUTHORIZED)
    if not token:
        return failure
    try:
        issued = await service.refresh(
            db,
            refresh_token=token,
            user_agent=request.headers.get("user-agent"),
            ip_address=_ip_address(request),
        )
    except AuthError:
        clear_auth_cookies(failure)  # drop the dead cookie so the client stops retrying
        return failure
    return _token_response(issued)


@auth_router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf)],
)
async def logout(request: Request, db: DbSession) -> Response:
    await service.logout(db, refresh_token=request.cookies.get(get_settings().refresh_cookie_name))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response


@auth_router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    ctx: Annotated[AuthContext, Depends(get_auth_context)], db: DbSession
) -> Response:
    await service.logout_all(db, user_id=ctx.user.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response


@users_router.get("/me", response_model=UserRead)
async def me(user: CurrentUser, db: DbSession) -> UserRead:
    # The id comes from the verified access token, never from the client.
    prefs = await db.get(UserPreference, user.id)
    return UserRead(
        id=user.id,
        email=user.email,
        is_email_verified=user.is_email_verified,
        created_at=user.created_at,
        preferences=PreferencesRead.model_validate(prefs) if prefs else None,
    )
