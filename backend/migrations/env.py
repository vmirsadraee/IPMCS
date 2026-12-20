
import sys
from pathlib import Path
from logging.config import fileConfig

from alembic import context

# Ensure the backend directory is available for imports.
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from database import Base, engine, DATABASE_URL
import models  # noqa: F401 - registers all models with Base.metadata


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Use the existing IPMCS SQLAlchemy metadata.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Reuse the existing IPMCS engine and SQLite configuration.
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
