"""Initial schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-10-25
"""

from pathlib import Path

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

_SQL_FILE = Path(__file__).with_name("0001_initial_schema.sql")

_TABLES_IN_DROP_ORDER = [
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


def upgrade() -> None:
    # The schema is kept as reviewed plain SQL so constraints are easy to audit.
    op.execute(_SQL_FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    for table in _TABLES_IN_DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
