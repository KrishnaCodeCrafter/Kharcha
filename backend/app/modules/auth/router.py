"""Auth and current-user endpoints (Task 4)."""

import ipaddress
from collections.abc import Awaitable, Callable
from ipaddress import IPv4Address, IPv6Address
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.email import EmailMessage, get_email_sender, send_email_safely
from app.core.rate_limit import client_ip, get_rate_limiter
from app.db.session import DbSession
from app.modules.auth import service
from app.modules.auth.cookies import clear_auth_cookies, require_csrf, set_auth_cookies
from app.modules.auth.dependencies import AuthContext, CurrentUser, get_auth_context
from app.modules.auth.models import UserPreference
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    PreferencesRead,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserRead,
    VerifyEmailRequest,
)
from app.modules.auth.service import (
    AuthError,
    EmailNotVerifiedError,
    EmailTokenError,
    IssuedSession,
)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])

# One message for every outcome, so the response never reveals whether an email exists.
REGISTER_MESSAGE = (
    "If this email can be registered, check your inbox for a link to verify it. "
    "You need to verify your email address before you can sign in."
)
RESEND_VERIFICATION_MESSAGE = (
    "If this email belongs to an account that still needs verifying, "
    "we have sent a new verification link."
)
EMAIL_VERIFIED_MESSAGE = "Your email address is verified. You can now sign in."
RESET_LINK_SENT_MESSAGE = (
    "If an account exists for this email, we have sent a link to reset the password."
)
RESET_DONE_MESSAGE = "Your password has been reset. Sign in with your new password."
_LOGIN_FAILED = "Invalid email or password"
_EMAIL_NOT_VERIFIED = "Email address not verified"
_REFRESH_FAILED = "Invalid or expired session"
_INVALID_VERIFICATION_LINK = "This verification link is invalid or has expired"
_INVALID_RESET_LINK = "This password reset link is invalid or has expired"


def _queue_email(background: BackgroundTasks, message: EmailMessage | None) -> None:
    """Send after the response, so mail latency never shows and cannot fail the request."""
    if message is not None:
        background.add_task(send_email_safely, get_email_sender(), message)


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
async def register(
    body: RegisterRequest, db: DbSession, background: BackgroundTasks
) -> MessageResponse:
    message = await service.register(db, email=body.email, password=body.password)
    _queue_email(background, message)
    return MessageResponse(message=REGISTER_MESSAGE)


@auth_router.post(
    "/verify-email",
    response_model=MessageResponse,
    dependencies=[Depends(ip_rate_limit("verify-email", "rate_limit_verify_email_per_ip"))],
)
async def verify_email(body: VerifyEmailRequest, db: DbSession) -> Response:
    """Consume the emailed token. Does not sign the user in: they still log in normally."""
    try:
        await service.verify_email(db, token=body.token)
    except EmailTokenError:
        return JSONResponse(
            {"detail": _INVALID_VERIFICATION_LINK, "code": "invalid_token"},
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        MessageResponse(message=EMAIL_VERIFIED_MESSAGE).model_dump(),
        headers={"Cache-Control": "no-store"},
    )


@auth_router.post(
    "/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageResponse,
    dependencies=[
        Depends(ip_rate_limit("resend-verification", "rate_limit_resend_verification_per_ip"))
    ],
)
async def resend_verification(
    body: ResendVerificationRequest, db: DbSession, background: BackgroundTasks
) -> MessageResponse:
    """Unauthenticated (blocked users have no session). Same answer for every email."""
    settings = get_settings()
    get_rate_limiter().hit(
        f"resend-verification:email:{body.email}",
        limit=settings.rate_limit_resend_verification_per_email,
        window_seconds=settings.rate_limit_window_seconds,
    )
    message = await service.resend_verification(db, email=body.email)
    _queue_email(background, message)
    return MessageResponse(message=RESEND_VERIFICATION_MESSAGE)


@auth_router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageResponse,
    dependencies=[Depends(ip_rate_limit("forgot-password", "rate_limit_forgot_password_per_ip"))],
)
async def forgot_password(
    body: ForgotPasswordRequest, db: DbSession, background: BackgroundTasks
) -> MessageResponse:
    """Same answer whether or not the email is registered."""
    settings = get_settings()
    get_rate_limiter().hit(
        f"forgot-password:email:{body.email}",
        limit=settings.rate_limit_forgot_password_per_email,
        window_seconds=settings.rate_limit_window_seconds,
    )
    message = await service.request_password_reset(db, email=body.email)
    _queue_email(background, message)
    return MessageResponse(message=RESET_LINK_SENT_MESSAGE)


@auth_router.post(
    "/reset-password",
    response_model=MessageResponse,
    dependencies=[Depends(ip_rate_limit("reset-password", "rate_limit_reset_password_per_ip"))],
)
async def reset_password(
    body: ResetPasswordRequest, db: DbSession, background: BackgroundTasks
) -> Response:
    """Consume the emailed token, set the password, and end every session of the user."""
    try:
        notice = await service.reset_password(db, token=body.token, new_password=body.new_password)
    except EmailTokenError:
        return JSONResponse(
            {"detail": _INVALID_RESET_LINK, "code": "invalid_token"},
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Cache-Control": "no-store"},
        )
    _queue_email(background, notice)
    response = JSONResponse(
        MessageResponse(message=RESET_DONE_MESSAGE).model_dump(),
        headers={"Cache-Control": "no-store"},
    )
    clear_auth_cookies(response)  # this browser's own session just ended too
    return response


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
