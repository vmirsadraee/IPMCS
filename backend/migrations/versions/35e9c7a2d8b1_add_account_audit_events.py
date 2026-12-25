"""Append-only account and membership audit history.

Revision ID: 35e9c7a2d8b1
Revises: 6c2f91b8e4a0
"""
from alembic import op
from sqlalchemy import BigInteger, Column, Integer, String, inspect

revision = "35e9c7a2d8b1"
down_revision = "6c2f91b8e4a0"
branch_labels = None
depends_on = None


def upgrade():
    if "account_audit_events" not in inspect(op.get_bind()).get_table_names():
        op.create_table(
            "account_audit_events",
            Column("id", Integer, primary_key=True),
            Column("occurred_at", BigInteger, nullable=False),
            Column("actor", String(64), nullable=False),
            Column("action", String(40), nullable=False),
            Column("target", String(64), nullable=False),
            Column("project_id", Integer, nullable=True),
            Column("project_code", String(50), nullable=True),
            Column("previous", String(20), nullable=True),
            Column("current", String(20), nullable=True),
        )
        op.create_index("ix_account_audit_events_target", "account_audit_events", ["target"])


def downgrade():
    raise RuntimeError("Account audit history is retained; restore a reviewed backup instead.")
