import secrets
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.hosted import hosted_url
from app.main import create_app
from app.models import User
from scripts.serve import port
from test_foundation import settings
from test_postgres import pg_url


def test_url_policy(monkeypatch):
    url = "postgresql://operator:p%40ss%2Bword@ep-demo.neon.tech/neondb?sslmode=require"
    monkeypatch.setenv("DATABASE_URL",url)
    monkeypatch.setenv("JWT_SECRET",secrets.token_hex(32))
    config=Settings.load()
    config.validate()
    assert config.hosted and config.postgres_url.password=="p@ss+word"
    assert dict(config.postgres_url.query)==dict(sslmode="verify-full",sslrootcert="system",channel_binding="require")
    assert "p@ss" not in repr(config)
    for extra in ("&host=other","&options=x","&sslmode=disable","&sslrootcert=custom"):
        with pytest.raises(ValueError,match="Invalid DATABASE_URL"):
            hosted_url(url+extra)


def test_no_production_sqlite(monkeypatch):
    monkeypatch.setenv("APP_ENV","production")
    monkeypatch.delenv("DATABASE_URL",raising=False)
    with pytest.raises(ValueError):
        Settings.load()


def test_dynamic_port(monkeypatch):
    monkeypatch.delenv("PORT",raising=False)
    assert port()==8000
    monkeypatch.setenv("PORT","10000")
    assert port()==10000
    for value in ("0","99999","x"):
        monkeypatch.setenv("PORT",value)
        with pytest.raises(ValueError):
            port()


def test_hosted_bootstrap(pg_url,settings,monkeypatch):
    config=replace(settings,hosted=True,postgres_url=pg_url,username="owner",password=secrets.token_hex(20))
    monkeypatch.setenv("SEED_FD001","1")
    with pytest.raises(RuntimeError):
        with TestClient(create_app(replace(config,password=""))):
            pass
    for current in (config,replace(config,password="",username="")):
        with TestClient(create_app(current)) as c:
            assert c.get("/docs").status_code==404
            assert c.get("/api/ready").status_code==200
            assert c.get("/api/auth/audit").status_code==401
            assert c.post("/api/auth/login",content=b"x"*65537).status_code==413
            token=c.post("/api/auth/login",json=dict(username=config.username,password=config.password)).json()["access_token"]
            c.headers["Authorization"]="Bearer "+token
            assert c.get("/api/auth/me").json()["role"]=="admin"
            with Session(c.app.state.engine) as db:
                assert db.scalars(select(User.username)).all()==["owner"]
            machines=c.get("/api/machines").json()
            assert len(machines)==1
            mid=machines[0]["id"]
            rows=c.get(f"/api/machines/{mid}/assessments?limit=500").json()
            assert len(rows)==200 and rows[-1]["cycle"]==200
            assert c.post(f"/api/assessments/{rows[-1]['id']}/evidence").json()["evidence"]
