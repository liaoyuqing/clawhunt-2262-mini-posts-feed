"""Alembic parity check. Runs only when a PostgreSQL admin URL is provided."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from sqlalchemy import create_engine, inspect, text

from app.models import Base

pytestmark = pytest.mark.pg

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRATCH_DATABASE = "clawhunt_2262_migration_check"


def _admin_url() -> str | None:
    return os.environ.get("TEST_PG_ADMIN_URL", "").strip() or None


def _with_database(url: str, database: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/" + database, parts.query, parts.fragment))


def _drop_database(admin_engine, database: str) -> None:
    with admin_engine.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))


def test_alembic_upgrade_matches_model_metadata() -> None:
    admin = _admin_url()
    if not admin:
        pytest.skip("TEST_PG_ADMIN_URL is not set")

    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT", future=True)
    target_url = _with_database(admin, SCRATCH_DATABASE)
    target_engine = None
    try:
        _drop_database(admin_engine, SCRATCH_DATABASE)
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{SCRATCH_DATABASE}"'))

        environment = dict(os.environ, MINI_DATABASE_URL=target_url)
        completed = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=str(REPO_ROOT),
            env=environment,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr

        target_engine = create_engine(target_url, future=True)
        inspector = inspect(target_engine)
        tables = set(inspector.get_table_names())
        assert "alembic_version" in tables
        assert set(Base.metadata.tables).issubset(tables), tables

        for table_name, table in Base.metadata.tables.items():
            migrated = {column["name"] for column in inspector.get_columns(table_name)}
            declared = {column.name for column in table.columns}
            assert migrated == declared, table_name
    finally:
        if target_engine is not None:
            target_engine.dispose()
        _drop_database(admin_engine, SCRATCH_DATABASE)
        admin_engine.dispose()
