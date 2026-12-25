from fastapi import Request
from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import Session


def open_database(path):
    if isinstance(path, URL):
        limits = dict(pool_size=2,max_overflow=1,pool_timeout=8,pool_recycle=240) if path.query.get("sslmode") else {}
        return create_engine(path, **limits, pool_pre_ping=True, hide_parameters=True,
                             connect_args={"connect_timeout": 5})
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path.resolve())),
                           hide_parameters=True, connect_args={"check_same_thread": False, "timeout": 10})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def session(request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


def migrate_management(conn):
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
    for table, columns in additions.items():
        present = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
        for name, declaration in columns.items():
            if name not in present:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")


def conflict_insert(db, table):
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert(table)


def lock_management(db, table):
    from sqlalchemy import text
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    else:
        # Serialize changes to account permissions or machine ingestion/deactivation.
        statements = {"users":"LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE",
                      "machines":"LOCK TABLE machines IN SHARE ROW EXCLUSIVE MODE"}
        db.execute(text(statements[table]))


def initialize_schema(engine):
    from .models import Base
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            version = conn.exec_driver_sql("PRAGMA user_version").scalar_one()
            if version not in (0, 9):
                raise ValueError("Unsupported SQLite schema revision")
            Base.metadata.create_all(conn)
            migrate_management(conn)
            conn.exec_driver_sql("PRAGMA user_version=9")
        return
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(91800009)")
        conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS maintenance_schema
            (singleton integer PRIMARY KEY CHECK(singleton=1), version integer NOT NULL)""")
        version = conn.exec_driver_sql("SELECT version FROM maintenance_schema").scalar()
        if version not in (None, 9):
            raise ValueError("Unsupported PostgreSQL schema revision")
        if version is None:
            from sqlalchemy import inspect
            conflicts = set(inspect(conn).get_table_names()) & set(Base.metadata.tables)
            if conflicts:
                raise ValueError("Unversioned PostgreSQL application tables found; use an empty database")
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        Base.metadata.create_all(conn)
        conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS knowledge_vectors (
            index_version text NOT NULL, position integer NOT NULL, evidence_id text NOT NULL,
            embedding vector(384) NOT NULL, PRIMARY KEY(index_version,position),
            UNIQUE(index_version,evidence_id))""")
        conn.exec_driver_sql("""INSERT INTO maintenance_schema VALUES(1,9)
                                ON CONFLICT(singleton) DO NOTHING""")
