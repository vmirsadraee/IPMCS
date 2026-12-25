"""Activate account status and additional project permissions.

Revision ID: 6c2f91b8e4a0
Revises: 4f9a2c81d605
"""
from alembic import op
from sqlalchemy import Boolean, Column, inspect, text

revision = "6c2f91b8e4a0"
down_revision = "4f9a2c81d605"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "is_active" not in {c["name"] for c in inspect(bind).get_columns("user_accounts")}:
        op.add_column("user_accounts", Column("is_active", Boolean, nullable=False, server_default=text("1")))
    # SQLite cannot alter an existing CHECK constraint in place. The
    # membership table has no inbound FK; rebuild it without changing rows.
    checks = inspect(bind).get_check_constraints("project_memberships")
    if not any("manager" in c["sqltext"] for c in checks):
        with op.batch_alter_table("project_memberships", recreate="always") as batch:
            batch.drop_constraint("ck_project_membership_level", type_="check")
            batch.create_check_constraint("ck_project_membership_level",
                "access_level IN ('owner','manager','member','editor','viewer')")


def downgrade():
    raise RuntimeError("Downgrade would remove active permission restrictions. Use a reviewed backup.")
