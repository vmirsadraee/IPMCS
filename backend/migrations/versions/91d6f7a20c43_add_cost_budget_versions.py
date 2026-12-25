"""Add immutable, independently versioned resource budgets.

Revision ID: 91d6f7a20c43
Revises: ab41c72f0e29
"""
from alembic import op
from sqlalchemy import (CheckConstraint, Column, DateTime, ForeignKey,
                        Integer, JSON, String, Text, UniqueConstraint, inspect, text)

revision = "91d6f7a20c43"
down_revision = "ab41c72f0e29"
branch_labels = None
depends_on = None

TABLE = "project_cost_baselines"


def upgrade():
    if TABLE not in inspect(op.get_bind()).get_table_names():
        op.create_table(
            TABLE,
            Column("id", Integer, primary_key=True),
            Column("project_id", Integer, ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
            Column("version", Integer, nullable=False),
            Column("title", String(200), nullable=False),
            Column("reason", Text, nullable=False),
            Column("accepted_at", DateTime, nullable=False),
            Column("digest", String(64), nullable=False),
            Column("snapshot", JSON, nullable=False),
            UniqueConstraint("project_id", "version", name="uq_project_cost_baseline_version"),
            CheckConstraint("version >= 1", name="ck_project_cost_baseline_version"),
        )


def downgrade():
    if TABLE in inspect(op.get_bind()).get_table_names():
        if op.get_bind().execute(text(f"SELECT 1 FROM {TABLE} LIMIT 1")).first():
            raise RuntimeError("Export and explicitly archive accepted cost budgets before downgrade.")
        op.drop_table(TABLE)
