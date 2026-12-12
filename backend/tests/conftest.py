"""Test fixtures.

Integration tests need a dedicated, disposable PostgreSQL database given by
TEST_DATABASE_URL (default: postgresql+psycopg://finance:finance@localhost:5432/finance_test).
For safety the database name must end in ``_test``; its schema is dropped and rebuilt
with Alembic at the start of the run, and all tables are truncated between tests.
Pure unit tests under tests/unit do not touch the database.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://finance:finance@localhost:5432/finance_test"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("AUTH_RATE_LIMIT_ATTEMPTS", "1000")

BACKEND_DIR = Path(__file__).resolve().parents[1]
TABLES = [
    "audit_events",
    "budgets",
    "recurring_occurrences",
    "transactions",
    "recurring_rules",
    "import_jobs",
    "categories",
    "sessions",
    "users",
]


def _assert_test_database(url: str) -> None:
    from sqlalchemy.engine import make_url

    name = make_url(url).database or ""
    if not name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run destructive tests against database '{name}'. "
            "Point TEST_DATABASE_URL at a database whose name ends in _test."
        )


def alembic_config(url: str = TEST_DATABASE_URL):
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def reset_schema(engine) -> None:
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="session")
def engine():
    from alembic import command

    from app.db.session import get_engine

    _assert_test_database(TEST_DATABASE_URL)
    eng = get_engine()
    reset_schema(eng)
    command.upgrade(alembic_config(), "head")
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(request) -> Iterator[None]:
    if "unit" in Path(str(request.fspath)).parts or "migrations" in request.keywords:
        yield
        return
    eng = request.getfixturevalue("engine")
    from sqlalchemy import text

    from app.api.v1 import auth

    auth.login_limiter.reset()
    auth.register_limiter.reset()
    yield
    with eng.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db(engine):
    from app.db.session import get_sessionmaker

    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


class ApiClient:
    """Thin wrapper around TestClient that remembers the CSRF token."""

    def __init__(self, client) -> None:
        self.client = client
        self.user: dict | None = None

    def _headers(self, extra: dict | None = None) -> dict:
        headers = dict(extra or {})
        csrf = self.client.cookies.get("pft_csrf")
        if csrf:
            headers.setdefault("X-CSRF-Token", csrf)
        return headers

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, headers=None, **kw):
        return self.client.post(url, headers=self._headers(headers), **kw)

    def patch(self, url, headers=None, **kw):
        return self.client.patch(url, headers=self._headers(headers), **kw)

    def delete(self, url, headers=None, **kw):
        return self.client.delete(url, headers=self._headers(headers), **kw)

    # helpers -------------------------------------------------------------
    def categories(self, kind: str | None = None) -> dict[str, dict]:
        params = {"kind": kind} if kind else None
        return {c["name"]: c for c in self.get("/api/v1/categories", params=params).json()}

    def category_id(self, name: str) -> str:
        return self.categories()[name]["id"]

    def add_tx(self, **fields) -> dict:
        body = {
            "type": "expense",
            "amount": "100.00",
            "transaction_date": "2026-10-15",
            "category_id": self.category_id(
                "Salary" if fields.get("type") == "income" else "Food and groceries"
            ),
        }
        body.update(fields)
        response = self.post("/api/v1/transactions", json=body)
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def make_client(engine) -> Callable[..., ApiClient]:
    from fastapi.testclient import TestClient

    from app.main import app

    clients: list = []

    def factory(email: str = "alice@example.com", password: str = "correct-horse-42",
                register: bool = True) -> ApiClient:
        # Unhandled errors become the API's generic 500 response instead of being re-raised.
        tc = TestClient(app, raise_server_exceptions=False)
        clients.append(tc)
        api = ApiClient(tc)
        if register:
            r = api.post(
                "/api/v1/auth/register",
                json={"email": email, "password": password, "display_name": email.split("@")[0]},
            )
            assert r.status_code == 201, r.text
            api.user = r.json()["user"]
        return api

    yield factory
    for tc in clients:
        tc.close()


@pytest.fixture
def alice(make_client) -> ApiClient:
    return make_client("alice@example.com")


@pytest.fixture
def bob(make_client) -> ApiClient:
    return make_client("bob@example.com")
