from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_user, hasher
from app.config import Settings
from app.main import create_app
from app.models import User
from app.schemas import UserCreate


def test_role_permissions_and_existing_login(tmp_path):
    settings = Settings(tmp_path / "roles.sqlite", "engineer",
                        "test-only-password-123", "a" * 48)
    with TestClient(create_app(settings)) as client:
        with Session(client.app.state.engine) as db:
            create_user(db, UserCreate(username="testadmin", password="test-admin-password-123",
                                       role="admin"))

        def login(username, password):
            response = client.post("/api/auth/login", json={"username": username, "password": password})
            assert response.status_code == 200
            return {"Authorization": "Bearer " + response.json()["access_token"]}

        admin = login("testadmin", "test-admin-password-123")
        engineer = login(settings.username, settings.password)
        body = {"username": "testoperator", "password": "test-operator-password-123", "role": "operator"}

        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/auth/me", headers=engineer).json()["role"] == "engineer"
        assert client.get("/api/auth/me", headers=admin).json()["role"] == "admin"
        assert client.post("/api/auth/users", json=body, headers=engineer).status_code == 403
        assert client.get("/api/auth/users", headers=engineer).status_code == 403
        created = client.post("/api/auth/users", json=body, headers=admin)
        assert created.status_code == 201
        assert set(created.json()) == {"id", "username", "role"}
        assert client.post("/api/auth/users", json=body, headers=admin).status_code == 409
        assert client.post("/api/auth/users", json=dict(body, role="owner"), headers=admin).status_code == 422
        assert client.get("/api/auth/users", headers=admin).status_code == 200

        with Session(client.app.state.engine) as db:
            user = db.scalar(select(User).where(User.username == body["username"]))
            assert user.password_hash != body["password"]
            assert hasher.verify(user.password_hash, body["password"])

        operator = login(body["username"], body["password"])
        assert client.get("/api/auth/me", headers=operator).json()["role"] == "operator"
        assert client.get("/api/auth/users", headers=operator).status_code == 403
        assert client.post("/api/auth/users", json=body, headers=operator).status_code == 403
        machine = client.post("/api/machines", headers=admin, json={"code": "ROLE1", "name": "Demo"})
        assert machine.status_code == 201
        mid = machine.json()["id"]
        reading_body = {"cycle": 1, "observed_at": "2026-12-04T10:00:00Z", "sensors": {
            "sensor_2": 642.1, "sensor_3": 1590, "sensor_4": 1400,
            "sensor_7": 553, "sensor_11": 47, "sensor_15": 8.4}}
        reading = client.post(f"/api/machines/{mid}/readings", headers=engineer, json=reading_body)
        assert reading.status_code == 201
        rid = reading.json()["id"]
        assert client.get("/api/machines", headers=operator).status_code == 200
        assert client.get(f"/api/machines/{mid}", headers=operator).status_code == 200
        assert client.get(f"/api/machines/{mid}/readings", headers=operator).status_code == 200
        assert client.get(f"/api/machines/{mid}/assessments", headers=operator).status_code == 200
        assert client.post("/api/machines", headers=operator, json={"code": "DENIED", "name": "No"}).status_code == 403
        assert client.post(f"/api/machines/{mid}/readings", headers=operator, json=reading_body).status_code == 403
        assert client.post(f"/api/readings/{rid}/assessment", headers=operator).status_code == 403
        assert client.get(f"/api/machines/{mid}/recommendations", headers=operator).status_code == 403
        assert client.get(f"/api/machines/{mid}/maintenance", headers=operator).status_code == 403

        # Permissions are looked up from the database, not cached in JWT claims.
        with Session(client.app.state.engine) as db:
            user = db.scalar(select(User).where(User.username == "testoperator"))
            user.role = "engineer"
            db.commit()
        assert client.get("/api/auth/me", headers=operator).json()["role"] == "engineer"
