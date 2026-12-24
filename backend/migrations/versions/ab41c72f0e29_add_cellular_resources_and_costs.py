"""Add resource catalog, leaf plans and auditable actual usage.

Revision ID: ab41c72f0e29
Revises: 8d0b43620e17
"""
from alembic import op
from sqlalchemy import (
    BigInteger, CheckConstraint, Column, Date, DateTime, ForeignKey,
    Integer, String, Text, UniqueConstraint, inspect, text,
)

revision = "ab41c72f0e29"
down_revision = "8d0b43620e17"
branch_labels = None
depends_on = None

TABLES = (
    "project_resource_settings", "project_resources", "task_resource_plans",
    "task_resource_usage",
)


def upgrade():
    # Keep migration self-contained and compatible with create_all on startup.
    existing = set(inspect(op.get_bind()).get_table_names())
    if TABLES[0] not in existing:
        op.create_table(TABLES[0],
            Column("project_id", Integer, ForeignKey("projects.id", ondelete="RESTRICT"), primary_key=True),
            Column("currency", String(3), nullable=False))
    if TABLES[1] not in existing:
        op.create_table(TABLES[1],
            Column("id", Integer, primary_key=True),
            Column("project_id", Integer, ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
            Column("code", String(50), nullable=False), Column("name", String(200), nullable=False),
            Column("category", String(20), nullable=False), Column("unit", String(30), nullable=False),
            UniqueConstraint("project_id", "code", name="uq_project_resource_code"),
            CheckConstraint("category IN ('labor','equipment','material','subcontract','other')", name="ck_project_resource_category"))
        op.create_index("ix_project_resources_project_id", TABLES[1], ["project_id"])
    if TABLES[2] not in existing:
        op.create_table(TABLES[2],
            Column("id", Integer, primary_key=True),
            Column("resource_id", Integer, ForeignKey("project_resources.id", ondelete="RESTRICT"), nullable=False),
            Column("task_id", Integer, ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
            Column("quantity_milli", BigInteger, nullable=False), Column("rate_cents", BigInteger, nullable=False),
            UniqueConstraint("task_id", "resource_id", name="uq_task_resource_plan"),
            CheckConstraint("quantity_milli BETWEEN 0 AND 999999999999999", name="ck_resource_plan_quantity"),
            CheckConstraint("rate_cents BETWEEN 0 AND 999999999999999", name="ck_resource_plan_rate"))
        op.create_index("ix_task_resource_plans_resource_id", TABLES[2], ["resource_id"])
        op.create_index("ix_task_resource_plans_task_id", TABLES[2], ["task_id"])
    if TABLES[3] not in existing:
        op.create_table(TABLES[3],
            Column("id", Integer, primary_key=True),
            Column("plan_id", Integer, ForeignKey("task_resource_plans.id", ondelete="RESTRICT"), nullable=False),
            Column("usage_date", Date, nullable=False), Column("reference", String(100), nullable=False),
            Column("quantity_milli", BigInteger, nullable=False), Column("rate_cents", BigInteger, nullable=False),
            Column("note", Text, nullable=True), Column("recorded_at", DateTime, nullable=False),
            Column("voided_at", DateTime, nullable=True), Column("void_reason", Text, nullable=True),
            UniqueConstraint("plan_id", "reference", name="uq_resource_usage_reference"),
            CheckConstraint("quantity_milli BETWEEN 1 AND 999999999999999", name="ck_resource_usage_quantity"),
            CheckConstraint("rate_cents BETWEEN 0 AND 999999999999999", name="ck_resource_usage_rate"),
            CheckConstraint("(voided_at IS NULL AND void_reason IS NULL) OR "
                            "(voided_at IS NOT NULL AND void_reason IS NOT NULL)", name="ck_resource_void_pair"))
        op.create_index("ix_task_resource_usage_plan_id", TABLES[3], ["plan_id"])


def downgrade():
    existing = set(inspect(op.get_bind()).get_table_names())
    # Preflight ALL tables before dropping anything.
    for table in TABLES:
        if table in existing and op.get_bind().execute(text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Export and explicitly archive resource/cost records before downgrade.")
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)
