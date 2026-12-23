"""Add append-only physical-progress observations.

Revision ID: 8d0b43620e17
Revises: 71bc942fe6d1
"""
from alembic import op
import sqlalchemy as sa

revision = "8d0b43620e17"
down_revision = "71bc942fe6d1"
branch_labels = None
depends_on = None

TABLE = "project_baseline_progress_observations"


def upgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE):
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("baseline_id", sa.Integer(), sa.ForeignKey("project_schedule_baselines.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("actual_progress", sa.Float(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.UniqueConstraint("baseline_id", "digest", name="uq_baseline_progress_observation_digest"),
        sa.CheckConstraint("actual_progress >= 0 AND actual_progress <= 100", name="ck_baseline_observation_progress"),
    )


def downgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE):
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {TABLE} LIMIT 1")).first():
            raise RuntimeError("Export and explicitly archive physical-progress observations before downgrade.")
        op.drop_table(TABLE)
