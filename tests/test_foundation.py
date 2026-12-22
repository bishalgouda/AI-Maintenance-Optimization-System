from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import ISSUER, hasher
from app.config import Settings
from app.main import create_app
from app.models import Assessment, MaintenanceRecord, Reading, Recommendation, User


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "db.sqlite", "engineer", "test-only-password-123", "a" * 48)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as api:
        yield api


def headers(client, settings):
    r = client.post("/api/auth/login", json={"username": settings.username, "password": settings.password})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def machine(client, auth, code="M001"):
    r = client.post("/api/machines", headers=auth, json={"code": code, "name": "Demo engine"})
    assert r.status_code == 201
    return r.json()["id"]


def payload(cycle=1):
    return {"cycle": cycle, "observed_at": "2026-12-04T10:00:00Z",
            "sensors": dict(sensor_2=642.1, sensor_3=1590, sensor_4=1400,
                            sensor_7=553, sensor_11=47, sensor_15=8.4)}


def test_health_schema_and_seed(client, settings):
    assert client.get("/api/health").json() == {"status": "ok", "database": "reachable"}
    assert set(inspect(client.app.state.engine).get_table_names()) == {
        "users", "machines", "readings", "assessments", "recommendations", "maintenance_records", "evidence_snapshots", "recommendation_reviews", "action_requests"}
    with Session(client.app.state.engine) as db:
        user = db.get(User, 1)
        assert user.password_hash.startswith("$argon2id$") and hasher.verify(user.password_hash, settings.password)


def test_auth(client, settings):
    assert client.get("/api/machines").status_code == 401
    for username in ("engineer", "unknown"):
        assert client.post("/api/auth/login", json={"username": username, "password": "wrong"}).status_code == 401
    claims = {"sub": "1", "iss": ISSUER, "iat": datetime.now(timezone.utc)}
    for seconds, key in [(-1, settings.secret), (600, "b"*48)]:
        token = jwt.encode(dict(claims, exp=claims["iat"] + timedelta(seconds=seconds)), key, algorithm="HS256")
        assert client.get("/api/machines", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_machines(client, settings):
    auth = headers(client, settings)
    mid = machine(client, auth)
    assert client.get(f"/api/machines/{mid}", headers=auth).json()["code"] == "M001"
    assert len(client.get("/api/machines", headers=auth).json()) == 1
    assert client.post("/api/machines", headers=auth, json={"code":"M001","name":"Duplicate"}).status_code == 409
    assert client.get("/api/machines/999/readings", headers=auth).status_code == 404
    assert client.post("/api/machines/999/readings", headers=auth,json=payload()).status_code == 404


def test_replay_history_restart(settings):
    with TestClient(create_app(settings)) as api:
        auth = headers(api, settings)
        path = f"/api/machines/{machine(api, auth)}/readings"
        for cycle in (3, 1, 2):
            assert api.post(path, headers=auth,json=payload(cycle)).status_code == 201
        r = api.post(path, headers=auth,json=dict(payload(), observed_at="2026-12-04T15:30:00+05:30"))
        assert r.status_code == 200
        changed = payload()
        changed["sensors"]["sensor_2"] += 1
        assert api.post(path, headers=auth,json=changed).status_code == 409
    with TestClient(create_app(settings)) as api:
        rows = api.get(path,headers=auth).json()
        assert [r["cycle"] for r in rows] == [1,2,3]
        assert rows[0]["sensors"] == payload()["sensors"]
        assert api.get(path+"?after_cycle=1&limit=1", headers=auth).json() == rows[1:2]


def test_validation(client, settings):
    auth = headers(client,settings)
    path = f"/api/machines/{machine(client,auth)}/readings"
    for change in [{"cycle":0},{"cycle":True},{"observed_at":"2025-01-01T12:00:00"},
                   {"sensors":{}},{"unexpected":1}]:
        assert client.post(path,headers=auth,json=dict(payload(),**change)).status_code == 422
    for value in [True, "NaN", "642"]:
        body = payload()
        body["sensors"]["sensor_2"] = value
        assert client.post(path,headers=auth,json=body).status_code == 422
    assert client.get(path,headers=auth).json() == []


def test_concurrent_replay(client, settings):
    auth = headers(client,settings)
    path = f"/api/machines/{machine(client,auth)}/readings"
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: client.post(path,headers=auth,json=payload()), range(4)))
    assert sorted(r.status_code for r in results) == [200,200,200,201]
    assert len({r.json()["id"] for r in results}) == 1


def test_foreign_keys_and_future_links(client, settings):
    auth = headers(client,settings)
    path = f"/api/machines/{machine(client,auth)}/readings"
    rid = client.post(path,headers=auth,json=payload()).json()["id"]
    with Session(client.app.state.engine) as db:
        a = Assessment(reading_id=rid,model_version="fixture",anomaly=False,failure_score=.1,deviations={})
        db.add(a)
        db.flush()
        rec = Recommendation(assessment_id=a.id,mode="fixture",body="Test",evidence=[])
        db.add(rec)
        db.flush()
        action = MaintenanceRecord(recommendation_id=rec.id,technician_id=1,kind="preventive",
                                   status="closed",action="Test",recorded_at=payload()["observed_at"])
        db.add(action)
        db.commit()
        assert db.get(Reading, a.reading_id).cycle == 1
        db.delete(rec)
        with pytest.raises(IntegrityError):
            db.commit()


def test_missing_secrets(settings):
    with pytest.raises(ValueError), TestClient(create_app(Settings(settings.database,"engineer","",""))):
        pass
