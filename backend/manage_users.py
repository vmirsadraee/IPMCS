"""Manage local accounts and explicit project access (trusted OS operator only)."""
import argparse
from getpass import getpass
import os
from pathlib import Path

# The local command, like database_admin.py, selects backend/ipmcs.db
# independent of the launching directory. Imports by tests/demo scripts
# retain their explicitly configured or historical CWD database.
if __name__ == "__main__" and not os.getenv("IPMCS_DB_PATH"):
    os.environ["IPMCS_DB_PATH"] = str(Path(__file__).resolve().with_name("ipmcs.db"))

from sqlalchemy import inspect, select
from auth_routes import create_account, normalize_username
from database import engine, SessionLocal
from access_service import begin_transaction
from models import Project, ProjectMembership, PersonalDemoProject, UserAccount
from account_audit import record_event


def change_membership(username: str, project_code: str, *, revoke: bool = False, level: str | None = None):
    """Grant/revoke edit access locally; never remove a project's owner."""
    if level is not None and level not in {"manager","member","editor","viewer"}:
        raise ValueError("Invalid project level.")
    username = normalize_username(username)
    with SessionLocal() as db:
        begin_transaction(db, True)
        user = db.scalar(select(UserAccount).where(UserAccount.username == username))
        project = db.scalar(select(Project).where(Project.code == project_code.strip()))
        if user is None:
            raise ValueError("User does not exist.")
        if user.role != "member":
            raise ValueError("Administrators already have access to all projects.")
        if project is None:
            raise ValueError("Project does not exist.")
        if db.scalar(select(PersonalDemoProject.project_id).where(PersonalDemoProject.project_id == project.id)) is not None:
            raise ValueError("Personal example memberships cannot be changed.")
        row = db.get(ProjectMembership, (project.id, user.id))
        if revoke:
            if row is not None and row.access_level == "owner":
                raise ValueError("An owner's access cannot be revoked.")
            if row is not None:
                record_event(db, actor="local CLI", action="membership_revoked", target=user.username, project=project, previous=row.access_level)
                db.delete(row)
        elif not user.is_active:
            raise ValueError("Account is inactive.")
        elif row is None:
            db.add(ProjectMembership(project_id=project.id, user_id=user.id, access_level=level or "member"))
            record_event(db, actor="local CLI", action="membership_granted", target=user.username, project=project, current=level or "member")
        elif level is not None and row.access_level != "owner" and row.access_level != level:
            record_event(db, actor="local CLI", action="membership_changed", target=user.username, project=project, previous=row.access_level, current=level)
            row.access_level = level
        db.commit()


def list_accounts():
    with SessionLocal() as db:
        print("Username | Display name | Role | Active")
        for user in db.scalars(select(UserAccount).order_by(UserAccount.username)):
            print(f"{user.username} | {user.display_name} | {user.role} | {user.is_active}")


def list_access(username):
    with SessionLocal() as db:
        user = db.scalar(select(UserAccount).where(UserAccount.username == normalize_username(username)))
        if user is None:
            raise ValueError("User does not exist.")
        if user.role == "administrator":
            print("Administrator: all projects.")
            return
        rows = db.execute(select(Project.code, ProjectMembership.access_level)
                          .join(ProjectMembership, ProjectMembership.project_id == Project.id)
                          .where(ProjectMembership.user_id == user.id).order_by(Project.code))
        print("Project code | Access")
        for code, level in rows:
            print(f"{code} | {level}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("create-admin", "create-user", "reset-password"):
        command = commands.add_parser(action)
        command.add_argument("username")
        command.add_argument("--display-name")
    for action in ("grant-project", "revoke-project"):
        command = commands.add_parser(action)
        command.add_argument("username")
        command.add_argument("project_code")
        if action == "grant-project":
            command.add_argument("--level", choices=("manager","member","editor","viewer"), default=None)
    commands.add_parser("list-users")
    command = commands.add_parser("list-access")
    command.add_argument("username")
    args = parser.parse_args()
    selected = Path(engine.url.database).resolve()
    print(f"Database: {selected}", flush=True)
    if not selected.is_file():
        parser.error("Database does not exist. Use database_admin.py status or init first.")
    inspector = inspect(engine)
    if not {"user_accounts", "user_sessions", "project_memberships", "account_audit_events", "user_identities", "user_subscriptions"} <= set(inspector.get_table_names()) or \
       not {"role", "is_active", "email", "email_verified_at", "created_at"} <= {col["name"] for col in inspector.get_columns("user_accounts")}:
        parser.error("Run python -m alembic upgrade head first.")
    try:
        if args.action == "list-users":
            list_accounts()
        elif args.action == "list-access":
            list_access(args.username)
        elif args.action in {"grant-project", "revoke-project"}:
            revoke = args.action == "revoke-project"
            change_membership(args.username, args.project_code, revoke=revoke, level=getattr(args,"level",None))
            print("Project access revoked." if revoke else "Project access granted.")
        else:
            password = getpass("Password (at least 12 characters): ")
            if password != getpass("Confirm password: "):
                parser.error("Passwords do not match.")
            reset = args.action == "reset-password"
            role = "member" if args.action == "create-user" else "administrator"
            create_account(args.username, args.display_name or args.username, password,
                           reset=reset, role=role)
            if reset:
                print("Password reset; previous sessions revoked. Role unchanged.")
            else:
                print("Administrator account created." if role == "administrator" else "Member account created.")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
