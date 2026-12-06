"""Auth cookies and CSRF protection (Task 4).

Scheme (document this for the frontend in Task 7)
-------------------------------------------------
Two cookies are set on login and on every refresh:

* ``refresh_token``: HttpOnly, ``SameSite=Strict``, ``Path=/api/v1/auth``, ``Secure`` in
  production. JavaScript cannot read it and the browser only sends it to the auth routes.
* ``csrf_token``: *readable* by JavaScript (not HttpOnly), ``Path=/``. It is the
  double-submit value.

Every state-changing endpoint that is authenticated by the refresh cookie
(``/auth/refresh``, ``/auth/logout``) requires **all** of:

1. an ``Origin`` header (or, failing that, ``Referer``) matching ``CORS_ORIGINS``;
2. an ``X-CSRF-Token`` header equal to the ``csrf_token`` cookie.

A cross-site attacker can make the browser send the cookies but can neither read the
cookie to copy it into the header nor forge a trusted ``Origin``.

Endpoints authenticated by the ``Authorization: Bearer`` header (everything else) are not
cookie-authenticated, so a forged cross-site request cannot carry credentials and needs no
CSRF token. This is why the access token lives in memory, not in a cookie.

Frontend flow: call ``POST /auth/refresh`` with ``credentials: 'include'`` and the
``X-CSRF-Token`` header copied from ``document.cookie``; serialise refresh calls, because a
second concurrent use of the same refresh token is treated as token reuse.
"""

from datetime import datetime
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response, status

from app.core.config import get_settings
from app.core.security import generate_csrf_token, tokens_match
from app.db.base import utcnow

REFRESH_COOKIE_PATH = "/api/v1/auth"


def set_auth_cookies(response: Response, *, refresh_token: str, expires_at: datetime) -> None:
    settings = get_settings()
    max_age = max(0, int((expires_at - utcnow()).total_seconds()))
    response.set_cookie(
        settings.refresh_cookie_name,
        refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookies_secure,
        samesite=settings.cookie_samesite,
        path=REFRESH_COOKIE_PATH,
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        generate_csrf_token(),
        max_age=max_age,
        httponly=False,  # the frontend must read it to echo it in the header
        secure=settings.cookies_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        settings.refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookies_secure,
        samesite=settings.cookie_samesite,
    )
    response.delete_cookie(
        settings.csrf_cookie_name,
        path="/",
        secure=settings.cookies_secure,
        samesite=settings.cookie_samesite,
    )


def _request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.lower()
    referer = request.headers.get("referer")
    if referer:
        parts = urlsplit(referer)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}".lower()
    return None


def require_csrf(request: Request) -> None:
    """FastAPI dependency: reject cookie-authenticated requests that fail the CSRF checks."""
    settings = get_settings()
    forbidden = HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")

    allowed = {o.lower().rstrip("/") for o in settings.cors_origins_list}
    origin = _request_origin(request)
    if origin is None or origin not in allowed:
        raise forbidden

    cookie = request.cookies.get(settings.csrf_cookie_name)
    header = request.headers.get(settings.csrf_header_name)
    if not cookie or not header or not tokens_match(cookie, header):
        raise forbidden
