from fastapi import Request
from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import Session


def open_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path.resolve())),
                           connect_args={"check_same_thread": False, "timeout": 10})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def session(request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db
