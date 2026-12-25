"""Manage local accounts and explicit project access (trusted OS operator only)."""
import argparse
from getpass import getpass

from sqlalchemy import inspect, select
from auth_routes import create_account, normalize_username
from database import engine, SessionLocal
from access_service import begin_transaction
from models import Project, ProjectMembership, UserAccount


def change_membership(username: str, project_code: str, *, revoke: bool = False):
    """Grant/revoke edit access locally; never remove a project's owner."""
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
        row = db.get(ProjectMembership, (project.id, user.id))
        if revoke:
            if row is not None and row.access_level == "owner":
                raise ValueError("An owner's access cannot be revoked.")
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(ProjectMembership(project_id=project.id, user_id=user.id, access_level="member"))
        db.commit()


def list_accounts():
    with SessionLocal() as db:
        print("Username | Display name | Role")
        for user in db.scalars(select(UserAccount).order_by(UserAccount.username)):
            print(f"{user.username} | {user.display_name} | {user.role}")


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
    commands.add_parser("list-users")
    command = commands.add_parser("list-access")
    command.add_argument("username")
    args = parser.parse_args()
    inspector = inspect(engine)
    if not {"user_accounts", "user_sessions", "project_memberships"} <= set(inspector.get_table_names()) or \
       "role" not in {col["name"] for col in inspector.get_columns("user_accounts")}:
        parser.error("Run python -m alembic upgrade head first.")
    try:
        if args.action == "list-users":
            list_accounts()
        elif args.action == "list-access":
            list_access(args.username)
        elif args.action in {"grant-project", "revoke-project"}:
            revoke = args.action == "revoke-project"
            change_membership(args.username, args.project_code, revoke=revoke)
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
