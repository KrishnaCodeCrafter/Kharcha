"""Application settings loaded from environment variables (and an optional .env file)."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Hosts that mean "this machine": fine for development, never for a deployed environment.
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class Settings(BaseSettings):
    """All configuration comes from the environment; nothing secret is hardcoded."""

    model_config = SettingsConfigDict(
        # Repo-root .env is shared with docker-compose; backend/.env overrides it.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = Field(description="SQLAlchemy async URL (postgresql+asyncpg://...)")
    # Tests must never run against the dev database; see tests/conftest.py for the guard
    # (the database name has to end in "_test").
    test_database_url: str | None = None

    # Connection pool (ignored for NullPool engines used in tests/migrations).
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=20, ge=0)
    db_pool_timeout: int = Field(default=30, ge=1)
    db_echo: bool = False

    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = Field(min_length=32, description="Signing secret for access tokens")

    # Comma-separated list of explicit origins. Wildcards are not allowed because
    # cookie-based auth requires credentialed CORS.
    cors_origins: str = "http://localhost:4200"

    # ---- Authentication (Task 4) --------------------------------------------------
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=30, ge=1)
    # Hard cap on a session family's lifetime, however often it is refreshed.
    refresh_absolute_max_days: int = Field(default=90, ge=1)
    refresh_cookie_name: str = "refresh_token"
    csrf_cookie_name: str = "csrf_token"
    csrf_header_name: str = "X-CSRF-Token"
    # None = secure cookies in production only (the test client talks plain http).
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict"] = "strict"

    max_failed_logins: int = Field(default=5, ge=1)
    lockout_minutes: int = Field(default=15, ge=1)

    # Rate limits, per IP (and per email for login), in requests per window.
    rate_limit_window_seconds: int = Field(default=60, ge=1)
    rate_limit_login_per_ip: int = Field(default=30, ge=1)
    rate_limit_login_per_email: int = Field(default=10, ge=1)
    rate_limit_register_per_ip: int = Field(default=10, ge=1)
    rate_limit_refresh_per_ip: int = Field(default=60, ge=1)
    rate_limit_verify_email_per_ip: int = Field(default=20, ge=1)
    # Resend sends mail, so it is much tighter than the endpoints above. The per-email limit
    # also stops someone mail-bombing a victim from many IPs; it applies to unknown emails
    # too, so hitting it reveals nothing about whether an account exists.
    rate_limit_resend_verification_per_ip: int = Field(default=10, ge=1)
    rate_limit_resend_verification_per_email: int = Field(default=3, ge=1)
    # Forgot-password sends mail too, so it gets the same tight limits as resend.
    rate_limit_forgot_password_per_ip: int = Field(default=10, ge=1)
    rate_limit_forgot_password_per_email: int = Field(default=3, ge=1)
    rate_limit_reset_password_per_ip: int = Field(default=20, ge=1)

    # ---- Emailed one-time tokens (Task 5) -----------------------------------------
    email_verification_ttl_hours: int = Field(default=24, ge=1)
    # Reset links are short-lived: they grant account takeover if intercepted.
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=60)

    # ---- Email (Task 5) -----------------------------------------------------------
    # None = "memory" when ENVIRONMENT=test, otherwise "smtp" (Mailpit in development).
    # "console" and "memory" never deliver mail, so production rejects them.
    email_backend: Literal["smtp", "console", "memory"] | None = None
    smtp_host: str = "localhost"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = False
    email_from: str = "Expense Tracker <no-reply@expense-tracker.local>"
    # Base URL of the Angular app: emailed verify/reset/cancel links point here.
    frontend_base_url: str = "http://localhost:4200"
    app_name: str = "Expense Tracker"

    @property
    def cookies_secure(self) -> bool:
        return self.is_production if self.cookie_secure is None else self.cookie_secure

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def resolved_email_backend(self) -> Literal["smtp", "console", "memory"]:
        if self.email_backend is not None:
            return self.email_backend
        return "memory" if self.environment == "test" else "smtp"

    @model_validator(mode="after")
    def _reject_wildcard_cors(self) -> "Settings":
        if "*" in self.cors_origins_list:
            raise ValueError("CORS_ORIGINS must list explicit origins; '*' is not allowed")
        return self

    @model_validator(mode="after")
    def _reject_non_delivering_email_backend_in_production(self) -> "Settings":
        if self.is_production and self.email_backend in ("console", "memory"):
            raise ValueError(
                "EMAIL_BACKEND must be 'smtp' in production; "
                f"'{self.email_backend}' would silently drop every email"
            )
        return self

    @model_validator(mode="after")
    def _reject_dev_email_defaults_in_production(self) -> "Settings":
        # The development defaults point at this machine. In production they would mail
        # verification/reset links to localhost (or over http) and fail every send quietly.
        if not self.is_production:
            return self
        url = urlparse(self.frontend_base_url)
        if url.scheme != "https" or (url.hostname or "") in _LOOPBACK_HOSTS:
            raise ValueError(
                "FRONTEND_BASE_URL must be the public https URL of the app in production "
                "(emailed links are built from it)"
            )
        if self.smtp_host in _LOOPBACK_HOSTS:
            raise ValueError("SMTP_HOST must be a real mail server in production, not localhost")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
