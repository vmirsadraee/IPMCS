"""Local IPMCS database maintenance; never replaces a live database in place."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import errno
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

BACKEND = Path(__file__).resolve().parent
DEFAULT_DATABASE = BACKEND / "ipmcs.db"
BACKUP_DIR = BACKEND.parent.parent / "ipmcs-backups"


def database_path(value=None):
    """The maintenance tool defaults to backend/ipmcs.db, never the CWD."""
    configured = os.environ.get("IPMCS_DB_PATH")
    if value is None and configured:
        path = Path(configured).expanduser()
        if not path.is_absolute():
            raise ValueError("IPMCS_DB_PATH must be an absolute database file path.")
        return path.resolve()
    return Path(value or DEFAULT_DATABASE).expanduser().resolve()


def read_only(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"Database does not exist: {path}")
    # File URI quoting also handles paths containing spaces or # characters.
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def schema_requirements():
    # Metadata inspection does not connect to the application's engine.
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from database import Base
    import models  # noqa: F401
    config = Config(str(BACKEND / "alembic.ini"))
    heads = sorted(ScriptDirectory.from_config(config).get_heads())
    required = {table.name: {col.name for col in table.columns}
                for table in Base.metadata.sorted_tables}
    return heads, required


def inspect_database(path):
    heads, required = schema_requirements()
    with closing(read_only(path)) as db:
        db.execute("BEGIN")
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        recognized = {"projects", "tasks"} <= tables
        integrity = db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        foreign_key_violations = sum(1 for _ in db.execute("PRAGMA foreign_key_check"))
        versions = sorted(row[0] for row in db.execute("SELECT version_num FROM alembic_version")) \
            if "alembic_version" in tables else []
        missing = []
        for table, columns in sorted(required.items()):
            if table not in tables:
                missing.append(table)
            else:
                found = {row[1] for row in db.execute(f"PRAGMA table_info({quoted(table)})")}
                missing.extend(f"{table}.{column}" for column in sorted(columns - found))
        db.rollback()
    return {"recognized": recognized, "integrity": integrity,
            "foreign_key_violations": foreign_key_violations,
            "versions": versions, "heads": heads, "missing": missing}


def current_schema(info):
    return (info["recognized"] and info["integrity"] and not info["foreign_key_violations"]
            and not info["missing"] and info["versions"] == info["heads"])


def show_status(path, info):
    print(f"Database: {path}", flush=True)
    print(f"IPMCS database: {'YES' if info['recognized'] else 'NO'}")
    print(f"SQLite integrity: {'PASS' if info['integrity'] else 'FAIL'}")
    print(f"Foreign-key violations: {info['foreign_key_violations']}")
    print("Schema revision: " + (", ".join(info["versions"]) or "unversioned"))
    print("Expected revision: " + ", ".join(info["heads"]))
    print("Required tables and columns: " + ("PASS" if not info["missing"] else
          "MISSING " + ", ".join(info["missing"])))
    print("Ready for this version: " + ("YES" if current_schema(info) else "NO"), flush=True)


def require_snapshot(info, *, require_fk=False):
    if not info["recognized"]:
        raise ValueError("Not a recognized IPMCS database (projects/tasks missing).")
    if not info["integrity"]:
        raise ValueError("SQLite integrity check failed; no verified copy was published.")
    if require_fk and info["foreign_key_violations"]:
        raise ValueError("Foreign-key violations detected; restore copy refused.")


def check_new_path(path):
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(path) + suffix)
        if candidate.exists() or candidate.is_symlink():
            raise FileExistsError(f"Refusing to overwrite an existing file: {candidate}")
    if not path.parent.is_dir():
        raise ValueError(f"Destination directory does not exist: {path.parent}")


@contextmanager
def stage_for(destination):
    check_new_path(destination)
    # Stage on the destination filesystem, with restrictive permissions.
    with tempfile.TemporaryDirectory(prefix=".ipmcs-stage-", dir=destination.parent) as temp:
        path = Path(temp) / "copy.db"
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        yield path


def publish(stage, destination):
    """Publish only a checked copy. No replacement, even in a race."""
    check_new_path(destination)
    with stage.open("r+b") as source:
        os.fsync(source.fileno())
    # Atomic on filesystems supporting hardlinks. Some WSL/removable drives
    # do not; use exclusive creation there, never rename over an existing DB.
    try:
        os.link(stage, destination)
        return
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.EACCES, errno.EXDEV, errno.ENOSYS,
                             errno.EOPNOTSUPP, errno.EMLINK):
            raise
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as target, stage.open("rb") as source:
            shutil.copyfileobj(source, target)
            target.flush()
            os.fsync(target.fileno())
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def snapshot(source, stage):
    """SQLite's online backup includes committed WAL data, not open writes."""
    started = time.monotonic()
    def progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() - started > 30:
            raise TimeoutError("Database remained busy. Retry when writes have finished.")
    with closing(read_only(source)) as src, closing(sqlite3.connect(stage, timeout=5)) as dst:
        src.backup(dst, pages=128, progress=progress, sleep=0.1)
        dst.commit()
        # A standalone backup should not depend on external WAL sidecars.
        dst.execute("PRAGMA journal_mode=DELETE").fetchone()


def backup_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    with stage_for(destination) as stage:
        # Validate the completed snapshot, not an earlier live read.
        snapshot(source, stage)
        info = inspect_database(stage)
        require_snapshot(info)
        publish(stage, destination)
    return info


def restore_copy(source, destination):
    """Create a rehearsal/recovery copy. Logins must be re-established."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    with stage_for(destination) as stage:
        snapshot(source, stage)
        info = inspect_database(stage)
        require_snapshot(info, require_fk=True)
        with closing(sqlite3.connect(stage)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            sessions = 0
            if "user_sessions" in tables:
                sessions = db.execute("DELETE FROM user_sessions").rowcount
            # A restored backup must not reactivate an already-used mailbox proof.
            if "pending_registrations" in tables:
                db.execute("DELETE FROM pending_registrations")
            if "google_oauth_flows" in tables:
                db.execute("DELETE FROM google_oauth_flows")
            db.commit()
        info = inspect_database(stage)
        require_snapshot(info, require_fk=True)
        publish(stage, destination)
    return info, sessions


def child_environment(path):
    return {**os.environ, "IPMCS_DB_PATH": str(path.resolve())}


def initialize_database(destination):
    """On a new file only, create the historical base then migrate to head."""
    destination = Path(destination).resolve()
    with stage_for(destination) as stage:
        env = child_environment(stage)
        subprocess.run([sys.executable, "-c",
                        "from database import Base, engine; import models; "
                        "Base.metadata.create_all(engine); engine.dispose()"],
                       cwd=BACKEND, env=env, check=True)
        # Existing base revision assumes original tables already exist.
        # Run the real migration chain to create migration-only objects.
        subprocess.run([sys.executable, "-m", "alembic", "-c", str(BACKEND / "alembic.ini"),
                        "upgrade", "head"], cwd=BACKEND, env=env, check=True)
        info = inspect_database(stage)
        if not current_schema(info):
            raise ValueError("Fresh database did not reach the current schema.")
        publish(stage, destination)
    return info


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--database", help="Existing database (default backend/ipmcs.db, or IPMCS_DB_PATH).")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status", help="Read-only integrity, foreign keys and schema checks.")
    b = commands.add_parser("backup", help="Create a verified SQLite snapshot; never overwrite.")
    b.add_argument("destination", nargs="?", help="New .db path (default: sibling ipmcs-backups folder).")
    r = commands.add_parser("restore-copy", help="Restore to a NEW file with previous sessions revoked.")
    r.add_argument("source")
    r.add_argument("destination")
    commands.add_parser("init", help="Initialize and migrate a NEW database only.")
    server = commands.add_parser("serve", help="Check the configured DB and run the local API.")
    server.add_argument("--reload", action="store_true", help="Development autoreload.")
    server.add_argument("--port", type=int, default=8000, help="Local port (Vite defaults to 8000).")
    args = parser.parse_args()
    try:
        path = database_path(args.database)
        # Schema metadata and subprocesses use the very same explicit path.
        os.environ["IPMCS_DB_PATH"] = str(path)
        if args.action == "status":
            info = inspect_database(path)
            show_status(path, info)
            return 0 if current_schema(info) else 1
        if args.action == "backup":
            if args.destination is None:
                BACKUP_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
                dest = BACKUP_DIR / f"ipmcs-{stamp}.db"
            else:
                dest = Path(args.destination).expanduser().resolve()
            info = backup_database(path, dest)
            show_status(dest, info)
            print(f"Backup saved: {dest}")
            if not current_schema(info):
                print("WARNING: Snapshot preserved, but schema or foreign-key checks need review.")
            return 0
        if args.action == "restore-copy":
            dest = Path(args.destination).expanduser().resolve()
            info, count = restore_copy(args.source, dest)
            show_status(dest, info)
            print(f"Recovery copy saved: {dest}")
            print(f"Previous sessions removed from recovery copy: {count}")
            print("Original database and backup were not replaced.")
            if not current_schema(info):
                print("WARNING: Review/migrate this separate copy before serving it.")
            return 0
        if args.action == "init":
            show_status(path, initialize_database(path))
            print("New database initialized. Create the first administrator with manage_users.py.")
            return 0
        info = inspect_database(path)
        show_status(path, info)
        if not current_schema(info):
            raise ValueError("Server not started. Resolve the database checks first.")
        if not 1024 <= args.port <= 65535:
            raise ValueError("Port must be between 1024 and 65535.")
        print(f"Starting local API at http://127.0.0.1:{args.port}", flush=True)
        cmd = [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(args.port)]
        if args.reload:
            cmd.append("--reload")
        # No shell, no internet exposure, explicit DB path and backend cwd.
        if os.name == "posix":
            os.chdir(BACKEND)
            os.execve(sys.executable, cmd, child_environment(path))
        return subprocess.call(cmd, cwd=BACKEND, env=child_environment(path))
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
