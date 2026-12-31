"""Track one disposable personal example per account.

Revision ID: ab2e91c74d60
Revises: 7f31a8c2d6e4
"""
from alembic import op
from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, inspect

revision = "ab2e91c74d60"
down_revision = "7f31a8c2d6e4"
branch_labels = None
depends_on = None


def upgrade():
    if "personal_demo_projects" not in inspect(op.get_bind()).get_table_names():
        op.create_table(
            "personal_demo_projects",
            Column("user_id", Integer, ForeignKey("user_accounts.id", ondelete="RESTRICT"), primary_key=True),
            Column("project_id", Integer, ForeignKey("projects.id", ondelete="RESTRICT"), unique=True, nullable=False),
            Column("instance_id", String(32), unique=True, nullable=False),
            Column("template_digest", String(64), nullable=False),
            Column("created_at", BigInteger, nullable=False),
        )


def downgrade():
    raise RuntimeError("Personal demo provenance must be preserved. Restore a reviewed backup instead.")
