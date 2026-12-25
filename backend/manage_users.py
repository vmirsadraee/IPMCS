"""Create or reset a local administrator. Run in backend with its venv."""
import argparse
from getpass import getpass

from sqlalchemy import inspect
from auth_routes import create_account
from database import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create-admin", "reset-password"])
    parser.add_argument("username")
    parser.add_argument("--display-name")
    args = parser.parse_args()
    if not {"user_accounts", "user_sessions"} <= set(inspect(engine).get_table_names()):
        parser.error("Run python -m alembic upgrade head first.")
    password = getpass("Password (at least 12 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    try:
        create_account(args.username, args.display_name or args.username, password,
                       reset=args.action == "reset-password")
    except ValueError as exc:
        parser.error(str(exc))
    print("Administrator account created." if args.action == "create-admin" else "Password reset; previous sessions revoked.")


if __name__ == "__main__":
    main()
