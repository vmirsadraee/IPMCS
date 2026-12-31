"""Add short-lived browser-bound Google authorization transactions.

Revision ID: 7f31a8c2d6e4
Revises: 2c8e1a95f7b3
"""
from alembic import op
from sqlalchemy import BigInteger, CheckConstraint, Column, String, inspect

revision = "7f31a8c2d6e4"
down_revision = "2c8e1a95f7b3"
branch_labels = None
depends_on = None


def upgrade():
    if "google_oauth_flows" not in inspect(op.get_bind()).get_table_names():
        op.create_table(
            "google_oauth_flows",
            Column("state_hash", String(64), primary_key=True),
            Column("browser_hash", String(64), unique=True, nullable=False),
            Column("nonce_hash", String(64), nullable=False),
            Column("code_verifier", String(128), nullable=False),
            Column("previous_session_hash", String(64), nullable=True),
            Column("requested_at", BigInteger, nullable=False),
            Column("expires_at", BigInteger, nullable=False),
            CheckConstraint("expires_at > requested_at", name="ck_google_oauth_flow_period"),
        )
        op.create_index("ix_google_oauth_flows_expires_at", "google_oauth_flows", ["expires_at"])


def downgrade():
    raise RuntimeError("Disable Google login and invalidate pending flows before restoring a reviewed backup.")
