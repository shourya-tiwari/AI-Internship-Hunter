"""Test fixtures.

Strategy: run Alembic once against a dedicated test database, then wrap every test
in an outer transaction that is rolled back afterwards (``session.commit()`` inside a
test becomes a savepoint release). Seed data from the migrations stays visible
because it was committed before the per-test transaction opened.

Requires a reachable PostgreSQL. Set ``TEST_DATABASE_URL`` (CI) or rely on the
default derived from ``DATABASE_URL`` with a ``_test`` suffix.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator

# -- Environment must be set before app modules import -----------------------
_RAW_DB = os.environ.get("DATABASE_URL", "postgresql+psycopg://aih:aih@localhost:5432/aih")
_TEST_DB = os.environ.get("TEST_DATABASE_URL") or (
    _RAW_DB if _RAW_DB.endswith("_test") else f"{_RAW_DB}_test"
)
os.environ.update(
    DATABASE_URL=_TEST_DB,
    TEST_DATABASE_URL=_TEST_DB,
    AUTH_MODE="dev",
    DEV_OWNER_TOKEN="test-owner-token",
    SERVICE_TOKEN="test-service-token",
    OWNER_EMAIL="owner@test.local",
    READINESS_CHECKS="database",
    LOG_JSON="false",
    # M11: the token bucket is exercised directly in test_ratelimit.py; keep it out
    # of the way of the hundreds of requests the rest of the suite makes.
    RATE_LIMIT_ENABLED="false",
    RESUME_STORAGE_DIR=tempfile.mkdtemp(prefix="aih-resumes-"),
    # deterministic Fernet key for the Gmail-token encryption tests (M6)
    TOKEN_ENCRYPTION_KEY="wVNyJ0W08XDGINsPynu03RSbgNwQIkxcTfq_iW8Iq-I=",
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import Engine, make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import get_db  # noqa: E402
from app.main import create_app  # noqa: E402

get_settings.cache_clear()

OWNER_TOKEN = "test-owner-token"
SERVICE_TOKEN = "test-service-token"


def _ensure_database(url: str) -> None:
    parsed = make_url(url)
    admin_url = parsed.set(database="postgres")
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": parsed.database},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    _ensure_database(_TEST_DB)
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    engine = create_engine(_TEST_DB, future=True)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def app(db_session: Session) -> FastAPI:
    application = create_app()

    def _override_get_db() -> Iterator[Session]:
        yield db_session

    application.dependency_overrides[get_db] = _override_get_db
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def owner_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {OWNER_TOKEN}"}


@pytest.fixture
def service_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {SERVICE_TOKEN}"}


@pytest.fixture
def make_company(client: TestClient, owner_headers: dict[str, str]):
    """Factory: create a company via the API and return its serialized data."""
    counter = {"n": 0}

    def _make(**overrides: object) -> dict:
        counter["n"] += 1
        n = counter["n"]
        body: dict[str, object] = {
            "name": f"Company {n}",
            "website": f"https://company{n}.ai",
        }
        body.update(overrides)
        resp = client.post("/api/v1/companies", json=body, headers=owner_headers)
        assert resp.status_code == 201, resp.text
        return resp.json()["data"]

    return _make
