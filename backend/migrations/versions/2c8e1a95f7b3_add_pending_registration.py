"""Add short-lived pending email registrations and a delivery budget.

Revision ID: 2c8e1a95f7b3
Revises: 9b7e4c2a61d0
"""
from alembic import op
from sqlalchemy import BigInteger, CheckConstraint, Column, Integer, String, inspect

revision = "2c8e1a95f7b3"
down_revision = "9b7e4c2a61d0"
branch_labels = None
depends_on = None


def upgrade():
    tables = inspect(op.get_bind()).get_table_names()
    if "pending_registrations" not in tables:
        op.create_table(
            "pending_registrations",
            Column("email", String(254, collation="NOCASE"), primary_key=True),
            Column("token_hash", String(64), unique=True, nullable=False),
            Column("requested_at", BigInteger, nullable=False),
            Column("expires_at", BigInteger, nullable=False),
            CheckConstraint("expires_at > requested_at", name="ck_pending_registration_period"),
        )
        op.create_index("ix_pending_registrations_expires_at", "pending_registrations", ["expires_at"])
    if "registration_mail_attempts" not in tables:
        op.create_table(
            "registration_mail_attempts",
            Column("id", Integer, primary_key=True),
            Column("requested_at", BigInteger, nullable=False),
        )
        op.create_index("ix_registration_mail_attempts_requested_at",
                        "registration_mail_attempts", ["requested_at"])


def downgrade():
    raise RuntimeError("Disable registration and review any pending proofs before restoring a prior backup.")
