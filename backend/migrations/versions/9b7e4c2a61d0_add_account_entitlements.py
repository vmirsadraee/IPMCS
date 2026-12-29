"""Add account contact, external identities and current subscription entitlements.

Revision ID: 9b7e4c2a61d0
Revises: 35e9c7a2d8b1
"""
import time
from alembic import op
from sqlalchemy import BigInteger, CheckConstraint, Column, ForeignKey, Integer, String, UniqueConstraint, inspect, text

revision = "9b7e4c2a61d0"
down_revision = "35e9c7a2d8b1"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {c["name"] for c in inspect(bind).get_columns("user_accounts")}
    # Add nullable columns only: do not rebuild this referenced table.
    if "email" not in columns:
        op.add_column("user_accounts", Column("email", String(254, collation="NOCASE"), nullable=True))
    if "email_verified_at" not in columns:
        op.add_column("user_accounts", Column("email_verified_at", BigInteger, nullable=True))
    if "created_at" not in columns:
        op.add_column("user_accounts", Column("created_at", BigInteger, nullable=True))
    if "ix_user_accounts_email" not in {i["name"] for i in inspect(bind).get_indexes("user_accounts")}:
        op.create_index("ix_user_accounts_email", "user_accounts", ["email"], unique=True)

    if "user_identities" not in inspect(bind).get_table_names():
        op.create_table(
            "user_identities",
            Column("id", Integer, primary_key=True),
            Column("user_id", Integer, ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False),
            Column("provider", String(20), nullable=False),
            Column("issuer", String(255), nullable=False),
            Column("subject", String(255), nullable=False),
            Column("created_at", BigInteger, nullable=False),
            UniqueConstraint("issuer", "subject", name="uq_user_identity_issuer_subject"),
            CheckConstraint("provider IN ('google','apple','microsoft')", name="ck_user_identity_provider"),
        )
        op.create_index("ix_user_identities_user_id", "user_identities", ["user_id"])

    if "user_subscriptions" not in inspect(bind).get_table_names():
        op.create_table(
            "user_subscriptions",
            Column("user_id", Integer, ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
            Column("plan", String(20), nullable=False),
            Column("starts_at", BigInteger, nullable=False),
            Column("expires_at", BigInteger, nullable=True),
            CheckConstraint(
                "(plan = 'permanent' AND expires_at IS NULL) OR "
                "(plan = 'trial' AND expires_at IS NOT NULL AND expires_at > starts_at)",
                name="ck_user_subscription_period",
            ),
        )

    # Backfill existing accounts, including inactive ones, without modifying
    # their roles, credentials, sessions, memberships or recorded creation date.
    # This timestamp is the grant time, not the original account creation time.
    bind.execute(text("""
        INSERT INTO user_subscriptions (user_id, plan, starts_at, expires_at)
        SELECT a.id, 'permanent', :now, NULL FROM user_accounts a
        WHERE NOT EXISTS (SELECT 1 FROM user_subscriptions s WHERE s.user_id = a.id)
    """), {"now": int(time.time())})


def downgrade():
    raise RuntimeError("Account identity/entitlement history must not be discarded. Restore a reviewed backup instead.")
