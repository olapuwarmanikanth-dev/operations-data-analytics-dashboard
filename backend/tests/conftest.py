"""DB tests run against TEST_DATABASE_URL, whose opsdash schemas are dropped and recreated.
Never point it at a database you care about."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from opsdash.config import get_settings
from opsdash.db import connect, migrate

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def db_url() -> str:
    url = get_settings().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL not configured")
    assert "test" in url.rsplit("/", 1)[-1], "refusing to run against a non-test database"
    return url


def reset(conn: psycopg.Connection) -> None:
    conn.execute("DROP SCHEMA IF EXISTS raw, clean, analytics, ops CASCADE")
    conn.execute("DROP TABLE IF EXISTS public.schema_migrations")
    conn.commit()
    migrate(conn)


@pytest.fixture
def db(db_url: str) -> Iterator[psycopg.Connection]:
    with connect(db_url) as conn:
        reset(conn)
        yield conn


@pytest.fixture
def fixture_dir(tmp_path: Path) -> Path:
    target = tmp_path / "raw"
    target.mkdir()
    shutil.copy(FIXTURES / "kpi_orders.csv", target / "orders_2026-03.csv")
    return target


@pytest.fixture
def loaded(db: psycopg.Connection, fixture_dir: Path) -> psycopg.Connection:
    from opsdash.ingest import ingest_file, source_files
    from opsdash.pipeline import transform

    for path in source_files(fixture_dir):
        ingest_file(db, path)
    transform(db)
    return db


@pytest.fixture
def client(loaded: psycopg.Connection) -> Iterator[TestClient]:
    from opsdash.api import app, get_conn

    loaded.commit()
    loaded.autocommit = True

    def override() -> Iterator[psycopg.Connection]:
        yield loaded

    app.dependency_overrides[get_conn] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
