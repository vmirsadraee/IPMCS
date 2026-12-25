
from pathlib import Path
import os

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import declarative_base, sessionmaker

# Keep the historical CWD convention for older scripts. The operational
# launcher and new tests specify an absolute path, shared with Alembic.
configured_path = os.environ.get("IPMCS_DB_PATH")
if configured_path:
    path = Path(configured_path).expanduser()
    if not path.is_absolute():
        raise ValueError("IPMCS_DB_PATH must be an absolute database file path.")
    DATABASE_URL = URL.create("sqlite", database=str(path.resolve()))
else:
    DATABASE_URL = "sqlite:///./ipmcs.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(
    dbapi_connection,
    connection_record,
):
    """
    Enable SQLite foreign key enforcement
    for every new database connection.
    """
    cursor = dbapi_connection.cursor()

    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
