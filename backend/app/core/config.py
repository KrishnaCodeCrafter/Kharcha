"""Application settings loaded from environment variables (and an optional .env file)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def _reject_wildcard_cors(self) -> "Settings":
        if "*" in self.cors_origins_list:
            raise ValueError("CORS_ORIGINS must list explicit origins; '*' is not allowed")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
