import logging

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import JsonFormatter


async def test_health_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_swagger_docs_available_outside_production(client: AsyncClient) -> None:
    assert (await client.get("/docs")).status_code == 200


async def test_cors_allows_configured_origin_with_credentials(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"Origin": "http://localhost:4200"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"
    assert response.headers["access-control-allow-credentials"] == "true"


async def test_cors_rejects_unknown_origin(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_wildcard_cors_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            database_url="postgresql+asyncpg://u:p@h/db",
            jwt_secret="x" * 32,
            cors_origins="*",
        )


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url="postgresql+asyncpg://u:p@h/db", jwt_secret="short")


def test_json_logging_redacts_sensitive_fields() -> None:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "login", (), None)
    record.password = "hunter2"  # noqa: S105
    record.refresh_token = "abc"  # noqa: S105
    record.user_id = "u1"
    output = JsonFormatter().format(record)
    assert "hunter2" not in output
    assert "abc" not in output
    assert '"user_id": "u1"' in output
