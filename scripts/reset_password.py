"""Offline reset by an authorized database owner. Passwords never enter argv."""
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hasher
from app.config import Settings
from app.database import open_database
from app.models import User
from app.observability import record


def reset(engine, username, password):
    if not 16 <= len(password) <= 256 or not password.strip() or not password.isprintable():
        raise ValueError("Choose a printable password of 16 to 256 characters.")
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.username==username))
        if user is None:
            raise ValueError("Unknown account.")
        user.password_hash = hasher.hash(password)
        db.flush()
        record(db, None, "password.reset.local", user.id)
        db.commit()


def main():
    config = Settings.load()
    config.validate()
    if config.postgres_url is None and not config.database.is_file():
        raise SystemExit("Check DATABASE_PATH. Database does not exist.")
    username = input("Existing username: ").strip()
    password = getpass("New password: ")
    if password != getpass("Confirm new password: "):
        raise SystemExit("Passwords differ.")
    engine = open_database(config.database_target)
    try:
        reset(engine, username, password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit("Reset failed. Check the database and account configuration.") from None
    finally:
        engine.dispose()
    print("Password updated. Existing sessions for this account have expired.")
    if username == config.username:
        print("Update ENGINEER_PASSWORD privately for the replay client and future seeds.")


if __name__ == "__main__":
    main()
