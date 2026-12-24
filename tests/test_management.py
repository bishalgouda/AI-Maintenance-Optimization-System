import sqlite3

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import create_user
from app.config import Settings
from app.main import create_app
from app.schemas import UserCreate


def test_legacy_migration_and_management(tmp_path):
    settings = Settings(tmp_path/"old.sqlite", "engineer", "legacy-test-password", "k"*48)
    with sqlite3.connect(settings.database) as db:
        db.executescript("""
            CREATE TABLE machines(id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT, family TEXT);
            INSERT INTO machines VALUES (72,'OLD','Original','FD001');
            CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT UNIQUE,password_hash TEXT,role TEXT);
        """)
    with TestClient(create_app(settings)) as api:
        with Session(api.app.state.engine) as db:
            admin = create_user(db, UserCreate(username="owner", password="isolated-admin-password", role="admin"))
            aid = admin.id
        def login(name, password):
            result = api.post("/api/auth/login", json={"username":name,"password":password})
            return {"Authorization":"Bearer "+result.json()["access_token"]}
        owner = login("owner","isolated-admin-password")
        engineer = login(settings.username,settings.password)
        assert api.get("/api/machines/72", headers=owner).json()["operational_status"] == "unknown"
        item = "/api/machines/72"
        changes = {"machine_type":"Test rig","location":"Bay_4","operational_status":"offline"}
        assert api.patch(item,headers=engineer,json=changes).status_code == 403
        assert api.patch(item,headers=owner,json=changes).status_code == 200
        for query,count in [({"q":"bay_4","machine_type":"Test rig","operational_status":"offline"},1),
                            ({"q":"%"},0),({"active":"false"},0),({"location":"Other"},0)]:
            assert len(api.get("/api/machines",params=query,headers=engineer).json()) == count
        payload = dict(cycle=1,observed_at="2025-01-01T00:00:00Z",
                       sensors={f"sensor_{n}":1 for n in (2,3,4,7,11,15)})
        assert api.post(item+"/readings",headers=owner,json=payload).status_code == 201
        assert api.patch(item,headers=owner,json={"active":False}).is_success
        assert api.post(item+"/readings",headers=owner,json=payload).status_code == 200
        assert api.post(item+"/readings",headers=owner,json=dict(payload,cycle=2)).status_code == 409
        assert api.patch(item,headers=owner,json={"name":None}).status_code == 422
        assert api.patch(item,headers=owner,json={"family":"X"}).status_code == 422
        eid = api.get("/api/auth/me",headers=engineer).json()["id"]
        assert api.patch(f"/api/auth/users/{aid}",headers=owner,json={"active":False}).status_code == 409
        assert api.patch(f"/api/auth/users/{eid}",headers=owner,json={"role":"operator"}).is_success
        assert api.post(item+"/readings",headers=engineer,json=payload).status_code == 403
        assert api.patch(f"/api/auth/users/{eid}",headers=owner,json={"active":False}).is_success
        assert api.get("/api/auth/me",headers=engineer).status_code == 401
        assert api.post("/api/auth/login",json={"username":settings.username,"password":settings.password}).status_code == 401
    with TestClient(create_app(settings)) as api:
        assert api.get(item,headers=owner).json()["active"] is False
        assert len(api.get(item+"/readings",headers=owner).json()) == 1
        assert api.get("/api/auth/me",headers=engineer).status_code == 401
