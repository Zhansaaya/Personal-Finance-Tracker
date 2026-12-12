"""Migrations are tested on their own scratch database (``<test db>_migrations``) so
they never interfere with the main test database."""

from __future__ import annotations

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from tests.conftest import TEST_DATABASE_URL, alembic_config, reset_schema

pytestmark = pytest.mark.migrations


@pytest.fixture(scope="module")
def migration_url():
    url = make_url(TEST_DATABASE_URL)
    scratch = url.set(database=f"{url.database}_migrations")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch.database}"'))
        conn.execute(text(f'CREATE DATABASE "{scratch.database}"'))
    admin.dispose()
    yield scratch.render_as_string(hide_password=False)
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch.database}" WITH (FORCE)'))
    admin.dispose()


def test_upgrade_empty_database_to_head(migration_url):
    engine = create_engine(migration_url)
    reset_schema(engine)
    command.upgrade(alembic_config(migration_url), "head")
    tables = set(inspect(engine).get_table_names())
    assert {"users", "transactions", "categories", "budgets", "recurring_rules",
            "recurring_occurrences", "import_jobs", "sessions", "audit_events"} <= tables
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "0002_user_locale"
        )
    engine.dispose()


def test_upgrade_preserves_existing_records(migration_url):
    engine = create_engine(migration_url)
    reset_schema(engine)
    cfg = alembic_config(migration_url)
    command.upgrade(cfg, "0001_initial")
    with engine.begin() as conn:
        uid = conn.execute(text(
            "INSERT INTO users (email, password_hash) VALUES ('old@example.com', 'x') RETURNING id"
        )).scalar()
        cid = conn.execute(text(
            "INSERT INTO categories (user_id, name, kind) VALUES (:u, 'Food', 'expense') "
            "RETURNING id"), {"u": uid}).scalar()
        conn.execute(text(
            "INSERT INTO transactions (user_id, type, amount, currency, category_id, "
            "transaction_date) VALUES (:u, 'expense', 123.45, 'KZT', :c, '2026-10-01')"),
            {"u": uid, "c": cid})
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        row = conn.execute(text("SELECT email, locale FROM users")).one()
        assert row == ("old@example.com", "ru-KZ")  # new column filled by server default
        amount = conn.execute(text("SELECT amount FROM transactions")).scalar()
        assert str(amount) == "123.45"
    # Downgrade of the additive migration keeps data, and upgrading again works.
    command.downgrade(cfg, "0001_initial")
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM transactions")).scalar() == 1
    engine.dispose()


def test_app_startup_does_not_create_or_drop_tables(migration_url, monkeypatch):
    """Importing and starting the app must not touch the schema or data."""
    engine = create_engine(migration_url)
    reset_schema(engine)
    monkeypatch.setenv("DATABASE_URL", migration_url)
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok"}
    assert inspect(engine).get_table_names() == []
    engine.dispose()
