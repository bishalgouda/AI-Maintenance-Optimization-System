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


def migrate_management(engine):
    """Add Phase 8 fields to existing SQLite tables in one write transaction."""
    additions = {
        "users": {"active": "BOOLEAN NOT NULL DEFAULT 1"},
        "machines": {
            "machine_type": "TEXT NOT NULL DEFAULT 'Turbofan'",
            "location": "TEXT NOT NULL DEFAULT 'Unspecified'",
            "operational_status": "TEXT NOT NULL DEFAULT 'unknown'",
            "active": "BOOLEAN NOT NULL DEFAULT 1",
        },
    }
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        for table, columns in additions.items():
            present = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for name, declaration in columns.items():
                if name not in present:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
