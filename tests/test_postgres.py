import json
import os
from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.database import open_database
from app.knowledge import ROOT, Retriever
from app.main import create_app
from scripts.migrate_postgres import migrate
from scripts.replay import events
from test_foundation import headers, machine, settings


@pytest.fixture
def pg_url(monkeypatch):
    if os.getenv("PHASE9_POSTGRES_TEST") != "1":
        pytest.skip("Enable PHASE9_POSTGRES_TEST for real PostgreSQL integration")
    monkeypatch.setenv("DATABASE_BACKEND", "postgresql")
    config = Settings.load()
    if not config.postgres_url.database.endswith("_test"):
        pytest.fail("Select a dedicated database ending in _test")
    engine = open_database(config.postgres_url)
    schema = "verify_" + uuid4().hex
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        yield config.postgres_url.update_query_dict({"options":f"-csearch_path={schema},public"})
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        engine.dispose()


def test_postgres_ranking_and_workflow(pg_url, settings):
    config = replace(settings, postgres_url=pg_url)
    with TestClient(create_app(config)) as api:
        diag = api.get("/api/health/storage")
        assert diag.status_code == 200 and diag.json()["retrieval_backend"] == "pgvector"
        retriever = api.app.state.retriever
        local = Retriever()
        cases = json.loads((ROOT/"results/retrieval_cases.json").read_text())
        for query, _ in cases:
            expected = local.search(query, "FD001")
            actual = retriever.search(query, "FD001")
            assert [r["evidence_id"] for r in actual] == [r["evidence_id"] for r in expected]
            assert [r["similarity"] for r in actual] == pytest.approx([r["similarity"] for r in expected], abs=1e-5)
        assert retriever.search("pressure","wrong family") == []
        auth = headers(api,config)
        mid = machine(api,auth)
        r = api.post(f"/api/machines/{mid}/readings", headers=auth,json=list(events())[-1]).json()
        a = api.post(f"/api/readings/{r['id']}/assessment",headers=auth).json()
        route = f"/api/assessments/{a['id']}/evidence"
        snapshot = api.post(route,headers=auth).json()
        assert snapshot["status"] == "matched" and snapshot["reading_id"] == r["id"]
        assert api.post(route,headers=auth).status_code == 200
        result = api.post(route+f"/{snapshot['snapshot_id']}/recommendation",headers=auth).json()
        assert result["mode"] == "evidence_only"
        rid = result["id"]
        assert api.put(f"/api/recommendations/{rid}/review", headers=auth,json={"decision":"approved","comment":"Test review"}).is_success
        assert api.put(f"/api/recommendations/{rid}/actions/{uuid4()}",headers=auth,json={"kind":"inspection","action":"Test inspection"}).is_success
    with TestClient(create_app(config)) as api:
        assert len(api.get(f"/api/machines/{mid}/maintenance",headers=auth).json()) == 1


def test_verified_copy_and_next_ids(pg_url, settings):
    with TestClient(create_app(settings)) as api:
        auth = headers(api,settings)
        mid = machine(api,auth)
        r = api.post(f"/api/machines/{mid}/readings", headers=auth,json=list(events())[-1]).json()
        a = api.post(f"/api/readings/{r['id']}/assessment",headers=auth).json()
        route = f"/api/assessments/{a['id']}/evidence"
        snapshot = api.post(route,headers=auth).json()
        report = api.post(route+f"/{snapshot['snapshot_id']}/recommendation",headers=auth).json()
        path = f"/api/recommendations/{report['id']}"
        api.put(path+"/review",headers=auth,json={"decision":"approved","comment":"Copy test"}).raise_for_status()
        api.put(path+"/actions/"+str(uuid4()),headers=auth,json={"kind":"inspection","action":"Copied action"}).raise_for_status()
        before = {url:api.get(url,headers=auth).json() for url in (route,path,f"/api/machines/{mid}/maintenance")}
    dst = open_database(pg_url)
    try:
        counts = migrate(settings.database,dst)
        assert len(counts) == 9 and set(counts.values()) == {1}
        with pytest.raises(ValueError,match="Destination contains"):
            migrate(settings.database,dst)
    finally:
        dst.dispose()
    with TestClient(create_app(replace(settings,postgres_url=pg_url))) as api:
        assert headers(api,settings)
        assert {url:api.get(url,headers=auth).json() for url in before} == before
        assert machine(api,auth,"NEW") > mid


def test_missing_vector_rows_and_rollback(pg_url, settings):
    from sqlalchemy.exc import IntegrityError
    from app.database import initialize_schema
    with TestClient(create_app(settings)) as api:
        auth = headers(api,settings)
        mid = machine(api,auth)
        api.post(f"/api/machines/{mid}/readings",headers=auth,json=list(events())[-1]).raise_for_status()
    engine = open_database(pg_url)
    try:
        initialize_schema(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE readings ADD CONSTRAINT refusal CHECK (cycle < 0)")
        with pytest.raises(IntegrityError):
            migrate(settings.database,engine)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM users")) == 0
            assert conn.scalar(text("SELECT count(*) FROM machines")) == 0
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE readings DROP CONSTRAINT refusal")
        assert migrate(settings.database,engine)["machines"] == 1
        with TestClient(create_app(replace(settings,postgres_url=pg_url))) as api:
            auth = headers(api,settings)
            rid = api.post("/api/machines/1/readings",headers=auth,json=list(events())[-1]).json()["id"]
            aid = api.post(f"/api/readings/{rid}/assessment",headers=auth).json()["id"]
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM knowledge_vectors"))
            assert api.get("/api/health/storage").status_code == 503
            assert api.post(f"/api/assessments/{aid}/evidence",headers=auth).status_code == 503
    finally:
        engine.dispose()


def test_postgres_role_and_machine_management(pg_url, settings):
    from sqlalchemy.orm import Session
    from app.auth import create_user
    from app.schemas import UserCreate
    cfg = replace(settings, postgres_url=pg_url)
    with TestClient(create_app(cfg)) as api:
        engineer = headers(api,settings)
        with Session(api.app.state.engine) as db:
            create_user(db,UserCreate(username="owner",password=settings.password,role="admin"))
        owner = headers(api,replace(settings,username="owner"))
        mid = machine(api,engineer)
        eid = api.get("/api/auth/me",headers=engineer).json()["id"]
        path = f"/api/machines/{mid}"
        assert api.patch(path,headers=owner,json={"location":"West","active":False}).is_success
        assert api.post(path+"/readings",headers=engineer,json=next(events())).status_code == 409
        assert api.patch(f"/api/auth/users/{eid}",headers=owner,json={"role":"operator"}).is_success
        assert api.post(path+"/readings",headers=engineer,json=next(events())).status_code == 403
        assert len(api.get("/api/machines?q=west&active=false",headers=engineer).json()) == 1
