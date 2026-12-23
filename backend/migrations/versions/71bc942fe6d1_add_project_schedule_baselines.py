"""Add append-only project schedule baseline versions.

Revision ID: 71bc942fe6d1
Revises: efcadc5eb270
"""
from alembic import op
import sqlalchemy as sa

revision = "71bc942fe6d1"
down_revision = "efcadc5eb270"
branch_labels = None
depends_on = None

TABLE = "project_schedule_baselines"


def upgrade():
    # The existing application also creates missing tables on startup.
    if sa.inspect(op.get_bind()).has_table(TABLE):
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("activity_count", sa.Integer(), nullable=False),
        sa.Column("planned_start", sa.Date(), nullable=False),
        sa.Column("planned_finish", sa.Date(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.UniqueConstraint("project_id", "version", name="uq_project_schedule_baseline_version"),
        sa.CheckConstraint("version >= 1", name="ck_project_schedule_baseline_version"),
        sa.CheckConstraint("source IN ('recorded', 'network')", name="ck_project_schedule_baseline_source"),
        sa.CheckConstraint("activity_count >= 1", name="ck_project_schedule_baseline_count"),
        sa.CheckConstraint("planned_finish >= planned_start", name="ck_project_schedule_baseline_dates"),
    )


def downgrade():
    # A downgrade must not silently erase accepted schedules.
    if sa.inspect(op.get_bind()).has_table(TABLE):
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {TABLE} LIMIT 1")).first():
            raise RuntimeError("Export and explicitly archive accepted schedule baselines before downgrade.")
        op.drop_table(TABLE)
