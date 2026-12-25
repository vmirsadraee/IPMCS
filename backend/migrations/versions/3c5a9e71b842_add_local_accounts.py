"""Add local administrator accounts and revocable sessions.

Revision ID: 3c5a9e71b842
Revises: 91d6f7a20c43
"""
from alembic import op
from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, inspect, text

revision = "3c5a9e71b842"
down_revision = "91d6f7a20c43"
branch_labels = None
depends_on = None


def upgrade():
    tables = inspect(op.get_bind()).get_table_names()
    if "user_accounts" not in tables:
        op.create_table("user_accounts",
            Column("id", Integer, primary_key=True),
            Column("username", String(64), unique=True, nullable=False),
            Column("display_name", String(120), nullable=False),
            Column("password_hash", String(256), nullable=False),
            Column("failed_attempts", Integer, server_default=text("0"), nullable=False),
            Column("locked_until", BigInteger, server_default=text("0"), nullable=False))
    if "user_sessions" not in tables:
        op.create_table("user_sessions",
            Column("token_hash", String(64), primary_key=True),
            Column("user_id", Integer, ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False),
            Column("expires_at", BigInteger, nullable=False))
        op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
        op.create_index("ix_user_sessions_expires_at", "user_sessions", ["expires_at"])


def downgrade():
    tables = inspect(op.get_bind()).get_table_names()
    if "user_accounts" in tables and op.get_bind().execute(text("SELECT 1 FROM user_accounts LIMIT 1")).first():
        raise RuntimeError("Archive account data explicitly before downgrade.")
    if "user_sessions" in tables:
        op.drop_table("user_sessions")
    if "user_accounts" in tables:
        op.drop_table("user_accounts")
