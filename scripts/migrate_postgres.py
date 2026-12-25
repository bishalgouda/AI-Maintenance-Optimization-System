"""Copy a Phase 8/9/10 SQLite database into an empty PostgreSQL application schema."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select, text

from app.config import Settings
from app.database import initialize_schema, open_database
from app.models import Base
from app.observability import audit
from app.documents import documents, store_vectors


def digest_row(hasher, row):
    data = json.dumps(dict(row), sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()
    hasher.update(len(data).to_bytes(8, "big") + data)


def migrate(source_path, target):
    if target.dialect.name != "postgresql":
        raise ValueError("Destination must be PostgreSQL")
    source_path = Path(source_path).resolve(strict=True)
    source = create_engine("sqlite://", creator=lambda: sqlite3.connect(source_path.as_uri()+"?mode=ro", uri=True))
    tables = Base.metadata.sorted_tables
    counts = {}
    try:
        with source.connect() as src:
            src.exec_driver_sql("BEGIN")
            if src.exec_driver_sql("PRAGMA user_version").scalar() not in (0,9):
                raise ValueError("Unsupported source schema revision")
            if src.exec_driver_sql("PRAGMA integrity_check").scalars().all() != ["ok"]:
                raise ValueError("SQLite integrity check failed")
            if src.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise ValueError("Source contains broken relationships")
            schema = inspect(src)
            if schema.has_table(audit.name):
                tables.append(audit)
            if schema.has_table(documents.name):
                tables.append(documents)
            if set(schema.get_table_names()) != {t.name for t in tables}:
                raise ValueError("Unexpected source tables; review schema before migration")
            for table in tables:
                if {c["name"] for c in schema.get_columns(table.name)} != set(table.columns.keys()):
                    raise ValueError(f"Unexpected source columns in {table.name}; upgrade a backup first")
            initialize_schema(target)
            with target.begin() as dst:
                if audit in tables:
                    audit.create(dst, checkfirst=True)
                elif inspect(dst).has_table(audit.name) and dst.scalar(select(func.count()).select_from(audit)):
                    raise ValueError("Destination contains audit history")
                if documents in tables:
                    documents.create(dst, checkfirst=True)
                elif inspect(dst).has_table(documents.name) and dst.scalar(select(func.count()).select_from(documents)):
                    raise ValueError("Destination contains knowledge revisions")
                names = ", ".join(t.name for t in tables)
                dst.exec_driver_sql(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE")
                if any(dst.scalar(select(func.count()).select_from(t)) for t in tables):
                    raise ValueError("Destination contains application records; use a fresh database")
                for table in tables:
                    stmt = select(table).order_by(*table.primary_key.columns)
                    expected, actual = hashlib.sha256(), hashlib.sha256()
                    count = 0
                    for batch in src.execute(stmt).mappings().partitions(500):
                        rows = [dict(r) for r in batch]
                        dst.execute(table.insert(), rows)
                        for row in rows:
                            digest_row(expected, row)
                            if table is documents:
                                store_vectors(dst,row["info"],row["passages"],row["vectors"])
                        count += len(rows)
                    for row in dst.execute(stmt).mappings():
                        digest_row(actual, row)
                    if actual.digest() != expected.digest():
                        raise ValueError(f"Copy verification failed for {table.name}")
                    counts[table.name] = count
                    if "id" in table.primary_key.columns:
                        next_id = 1 + (dst.scalar(select(func.max(table.c.id))) or 0)
                        sequence = dst.scalar(text("SELECT pg_get_serial_sequence(:name,'id')"), {"name":table.name})
                        if not sequence:
                            raise ValueError(f"Missing sequence for {table.name}")
                        # ALTER is transactional, unlike setval. Sequence name is server-quoted.
                        dst.exec_driver_sql(f"ALTER SEQUENCE {sequence} RESTART WITH {int(next_id)}")
        return counts
    finally:
        source.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    config = Settings.load()
    if config.postgres_url is None:
        parser.error("Set DATABASE_BACKEND=postgresql in local configuration")
    engine = open_database(config.postgres_url)
    try:
        counts = migrate(args.source, engine)
        print(json.dumps({"verified_rows":counts}, indent=2))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit(f"Migration failed ({type(error).__name__}); check database access and schema.") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
