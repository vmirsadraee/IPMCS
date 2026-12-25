"""Role-based accounts and explicit project access.

Revision ID: 4f9a2c81d605
Revises: 3c5a9e71b842
"""
from alembic import op
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, inspect, text

revision = "4f9a2c81d605"
down_revision = "3c5a9e71b842"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # The old schema had foreign keys but not composite project-local foreign
    # keys. Never activate isolation over an inconsistent legacy database.
    for sql in (
        """SELECT 1 FROM tasks t JOIN tasks p ON p.id=t.parent_task_id
           WHERE t.project_id<>p.project_id LIMIT 1""",
        """SELECT 1 FROM task_dependencies d JOIN tasks p ON p.id=d.predecessor_task_id
           JOIN tasks s ON s.id=d.successor_task_id
           WHERE p.project_id<>s.project_id LIMIT 1""",
        """SELECT 1 FROM task_resource_plans p JOIN tasks t ON t.id=p.task_id
           JOIN project_resources r ON r.id=p.resource_id
           WHERE t.project_id<>r.project_id LIMIT 1""",
    ):
        if bind.execute(text(sql)).first():
            raise RuntimeError("Cross-project legacy references detected. Review the database before enabling project isolation.")
    if "role" not in {col["name"] for col in inspect(bind).get_columns("user_accounts")}:
        # All existing accounts were explicitly created as administrators, so
        # retain those rights. Any future accounts are members unless specified.
        op.add_column("user_accounts", Column(
            "role", String(20), CheckConstraint("role IN ('administrator','member')",
                                              name="ck_user_account_role"),
            nullable=False, server_default=text("'member'")))
        bind.execute(text("UPDATE user_accounts SET role = 'administrator'"))
    if "project_memberships" not in inspect(bind).get_table_names():
        op.create_table("project_memberships",
            Column("project_id", Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
            Column("user_id", Integer, ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
            Column("access_level", String(12), nullable=False),
            CheckConstraint("access_level IN ('owner','member')", name="ck_project_membership_level"))
        op.create_index("ix_project_memberships_user_id", "project_memberships", ["user_id"])


def downgrade():
    # Downgrading would turn isolated users into administrators, so fail closed.
    raise RuntimeError("Downgrade would remove active project access restrictions. Restore an explicitly reviewed backup instead.")
