import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import initialize_schema, open_database
from app.main import create_app
from test_foundation import settings


def test_sqlite_readiness_and_unknown_schema(settings):
    with TestClient(create_app(settings)) as api:
        status = api.get("/api/health/storage").json()
        assert status == {"backend":"sqlite","schema_revision":9,"retrieval_ready":True,
                          "retrieval_backend":"numpy","vector_version":None}
    with sqlite3.connect(settings.database) as db:
        db.execute("PRAGMA user_version=10")
    engine = open_database(settings.database)
    try:
        with pytest.raises(ValueError, match="Unsupported"):
            initialize_schema(engine)
    finally:
        engine.dispose()
    with sqlite3.connect(settings.database) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 10


def test_private_connection_configuration(monkeypatch):
    monkeypatch.setenv("DATABASE_BACKEND","postgresql")
    monkeypatch.setenv("POSTGRES_PASSWORD","")
    with pytest.raises(ValueError, match="Configure POSTGRES_PASSWORD"):
        Settings.load()
    value = "synthetic /@#% integration fixture"
    monkeypatch.setenv("POSTGRES_PASSWORD",value)
    cfg = Settings.load()
    assert cfg.database_target.password == value
    assert value not in repr(cfg)
