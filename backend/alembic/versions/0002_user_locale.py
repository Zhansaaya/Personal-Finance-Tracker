"""Add user display locale preference.

Revision ID: 0002_user_locale
Revises: 0001_initial
Create Date: 2026-10-25

Additive migration with a server default, so it is safe on a database that
already contains users.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_user_locale"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("locale", sa.Text(), nullable=False, server_default="ru-KZ"),
    )
    op.create_check_constraint(
        "ck_users_locale_format",
        "users",
        "locale ~ '^[a-z]{2,3}(-[A-Z]{2})?$'",
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_locale_format", "users", type_="check")
    op.drop_column("users", "locale")
