"""Create a separate administrator using local database access.

Run from the project root after the database has been initialized.
Passwords are entered interactively, not in command history.
"""
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.auth import create_user
from app.config import Settings
from app.database import open_database
from app.schemas import UserCreate


def main():
    config = Settings.load()
    config.validate()
    if config.postgres_url is None and not config.database.is_file():
        raise SystemExit("Start the application once to initialize the configured database.")
    username = input("New administrator username: ").strip()
    password = getpass("Password (at least 16 characters): ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    try:
        body = UserCreate(username=username, password=password, role="admin")
    except ValidationError:
        raise SystemExit("Invalid username or password. Use 1–64 letters, digits, dots, underscores or hyphens, and a 16–256 character password.")
    engine = open_database(config.database_target)
    try:
        with Session(engine) as db:
            try:
                create_user(db, body)
            except HTTPException as error:
                raise SystemExit(error.detail)
    finally:
        engine.dispose()
    print("Administrator created. Your original engineer account is unchanged.")


if __name__ == "__main__":
    main()
