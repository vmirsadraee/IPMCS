
"""add task duration and project calendars

Revision ID: efcadc5eb270
Revises: 6a9814859afd
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "efcadc5eb270"
down_revision: Union[str, Sequence[str], None] = "6a9814859afd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # Project working calendar
    project_columns = {
        column["name"]
        for column in inspector.get_columns("projects")
    }

    if "working_weekdays" not in project_columns:
        op.add_column(
            "projects",
            sa.Column(
                "working_weekdays",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[0,1,2,3,5,6]'"),
            ),
        )

    # Task duration
    task_columns = {
        column["name"]
        for column in inspector.get_columns("tasks")
    }

    if "duration" not in task_columns:
        op.add_column(
            "tasks",
            sa.Column("duration", sa.Integer(), nullable=True),
        )

    # Positive duration validation without rebuilding tasks
    op.execute("""
        CREATE TRIGGER IF NOT EXISTS ck_task_duration_positive_insert
        BEFORE INSERT ON tasks
        FOR EACH ROW
        WHEN NEW.duration IS NOT NULL AND NEW.duration < 1
        BEGIN
            SELECT RAISE(ABORT, 'task duration must be >= 1');
        END;
    """)

    op.execute("""
        CREATE TRIGGER IF NOT EXISTS ck_task_duration_positive_update
        BEFORE UPDATE OF duration ON tasks
        FOR EACH ROW
        WHEN NEW.duration IS NOT NULL AND NEW.duration < 1
        BEGIN
            SELECT RAISE(ABORT, 'task duration must be >= 1');
        END;
    """)

    # Project calendar exceptions
    if not inspector.has_table("project_calendar_exceptions"):
        op.create_table(
            "project_calendar_exceptions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "project_id",
                sa.Integer(),
                sa.ForeignKey("projects.id"),
                nullable=False,
            ),
            sa.Column("exception_date", sa.Date(), nullable=False),
            sa.Column("is_working_day", sa.Boolean(), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=True),
            sa.UniqueConstraint(
                "project_id",
                "exception_date",
                name="uq_project_calendar_exception_date",
            ),
        )

    # Ensure project_id index exists
    inspector = sa.inspect(bind)
    indexes = {
        index["name"]
        for index in inspector.get_indexes(
            "project_calendar_exceptions"
        )
    }

    if "ix_project_calendar_exceptions_project_id" not in indexes:
        op.create_index(
            "ix_project_calendar_exceptions_project_id",
            "project_calendar_exceptions",
            ["project_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("project_calendar_exceptions"):
        indexes = {
            index["name"]
            for index in inspector.get_indexes(
                "project_calendar_exceptions"
            )
        }

        if "ix_project_calendar_exceptions_project_id" in indexes:
            op.drop_index(
                "ix_project_calendar_exceptions_project_id",
                table_name="project_calendar_exceptions",
            )

        op.drop_table("project_calendar_exceptions")

    op.execute(
        "DROP TRIGGER IF EXISTS ck_task_duration_positive_insert"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ck_task_duration_positive_update"
    )

    task_columns = {
        column["name"] for column in inspector.get_columns("tasks")
    }
    if "duration" in task_columns:
        op.drop_column("tasks", "duration")

    project_columns = {
        column["name"] for column in inspector.get_columns("projects")
    }
    if "working_weekdays" in project_columns:
        op.drop_column("projects", "working_weekdays")
