"""Alembic CI check: upgrade / check / downgrade / upgrade on a scratch database."""

import os
import subprocess  # noqa: S404
import sys
from pathlib import Path

from sqlalchemy.engine import URL

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _alembic(url: URL, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DATABASE_URL": url.render_as_string(hide_password=False)}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _ok(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, f"{result.args}\n{result.stdout}\n{result.stderr}"
    return result.stdout + result.stderr


def test_upgrade_downgrade_round_trip(scratch_database_url: URL) -> None:
    _ok(_alembic(scratch_database_url, "upgrade", "head"))
    assert "0002" in _ok(_alembic(scratch_database_url, "current"))
    # Models and migrations must agree (fails once a model lacks a migration).
    _ok(_alembic(scratch_database_url, "check"))
    _ok(_alembic(scratch_database_url, "downgrade", "base"))
    _ok(_alembic(scratch_database_url, "upgrade", "head"))


def test_phase1_migration_downgrades_one_step(scratch_database_url: URL) -> None:
    _ok(_alembic(scratch_database_url, "upgrade", "head"))
    _ok(_alembic(scratch_database_url, "downgrade", "0001"))
    assert "0001" in _ok(_alembic(scratch_database_url, "current"))
    _ok(_alembic(scratch_database_url, "upgrade", "head"))
