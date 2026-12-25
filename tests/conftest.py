import pytest


@pytest.fixture(autouse=True)
def isolate_default_database(monkeypatch):
    # Subprocess tests must never inherit a developer's PostgreSQL connection.
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
