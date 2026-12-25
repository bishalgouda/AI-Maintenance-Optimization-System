import io
import json
import logging
import secrets
from dataclasses import replace
from unittest.mock import patch

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import create_user
from app.main import create_app
from app.observability import logger
from app.schemas import UserCreate
from scripts.reset_password import reset
from scripts.rotate_jwt import rotate
from scripts.replay import events
from test_foundation import settings, headers, machine
from test_postgres import pg_url


def test_throttle_expiry_and_generic_error(settings):
    with TestClient(create_app(settings)) as api:
        body = {"username":settings.username, "password":"invalid"}
        with patch("app.security.monotonic",return_value=100):
            for _ in range(5):
                assert api.post("/api/auth/login",json=body).status_code==401
            limited=api.post("/api/auth/login",json=body)
            assert limited.status_code==429 and int(limited.headers["retry-after"])>0
        with patch("app.security.monotonic",return_value=162):
            assert headers(api,settings)


def test_safe_logs_and_readiness(settings):
    sink=io.StringIO()
    handler=logging.StreamHandler(sink)
    logger.addHandler(handler)
    marker=secrets.token_hex(16)
    try:
        with TestClient(create_app(settings)) as api:
            auth=headers(api,settings)
            assert api.get("/api/live").status_code==200
            response=api.get("/api/ready")
            assert response.status_code==200 and response.headers["x-request-id"]
            api.get("/api/knowledge/search",params={"q":marker},headers=auth)
            api.post("/api/auth/login",json={"username":marker,"password":marker})
            mid=machine(api,auth)
            rid=api.post(f"/api/machines/{mid}/readings",headers=auth,json=list(events())[-1]).json()["id"]
            aid=api.post(f"/api/readings/{rid}/assessment",headers=auth).json()["id"]
            path=f"/api/assessments/{aid}/evidence"
            snapshot=api.post(path,headers=auth).json()
            api.post(path+f"/{snapshot['snapshot_id']}/recommendation",headers=auth).raise_for_status()
            api.app.state.bundle=None
            assert api.get("/api/ready").status_code==503
            assert api.get("/api/live").status_code==200
        output=sink.getvalue()
        assert all(x not in output for x in [marker,settings.password,settings.secret,auth["Authorization"][7:],
                                              snapshot["query"],snapshot["evidence"][0]["excerpt"]])
        rows=[json.loads(line) for line in output.splitlines()]
        assert {"ml.inference","api.request","api.error","rag.search","gemini.request"} <= {r["event"] for r in rows}
        assert any(r["event"]=="gemini.request" and r["status"]=="missing_key" for r in rows)
        assert all(r["request_id"] and r["duration_ms"]>=0 for r in rows)
    finally:
        logger.removeHandler(handler)


def check_accounts(settings):
    with TestClient(create_app(settings)) as api:
        with Session(api.app.state.engine) as db:
            create_user(db,UserCreate(username="owner",role="admin",password=settings.password))
        owner=headers(api,replace(settings,username="owner"))
        engineer=headers(api,settings)
        body={"username":"reader","password":settings.password,"role":"operator"}
        api.post("/api/auth/users",headers=owner,json=body).raise_for_status()
        reader=headers(api,replace(settings,username="reader"))
        for role in [reader,engineer]:
            assert api.get("/api/auth/audit",headers=role).status_code==403
        assert api.get("/api/auth/audit").status_code==401
        mid=machine(api,owner)
        api.patch(f"/api/machines/{mid}",headers=owner,json={"location":"Private Test Area"}).raise_for_status()
        entries=api.get("/api/auth/audit",headers=owner).json()
        assert entries[0]["action"]=="machine.update.location"
        assert "Private Test Area" not in str(entries)
        assert api.get("/api/auth/audit",params={"before":entries[0]["id"],"limit":1},headers=owner).json()==entries[1:2]
        new=secrets.token_urlsafe(30)
        reset(api.app.state.engine,settings.username,new)
        assert api.get("/api/auth/me",headers=engineer).status_code==401
        assert headers(api,replace(settings,password=new))
        assert api.get("/api/auth/me",headers=reader).status_code==200
    with TestClient(create_app(settings)) as api:
        assert api.get("/api/auth/audit",headers=owner).json()[0]["action"]=="password.reset.local"


def test_sqlite_audit_reset(settings):
    check_accounts(settings)


def test_postgres_audit_reset(pg_url,settings):
    check_accounts(replace(settings,postgres_url=pg_url))


def test_secret_rotation(tmp_path,settings):
    path=tmp_path/".env"
    path.write_text("JWT_SECRET="+settings.secret+"\nOTHER=keep\n")
    with TestClient(create_app(settings)) as api:
        old=headers(api,settings)
    rotate(path)
    values=dotenv_values(path)
    assert values["OTHER"]=="keep" and values["JWT_SECRET"]!=settings.secret
    with TestClient(create_app(replace(settings,secret=values["JWT_SECRET"]))) as api:
        assert api.get("/api/auth/me",headers=old).status_code==401
    path.write_text("JWT_SECRET=a\nJWT_SECRET=b\n")
    with pytest.raises(ValueError):
        rotate(path)
    assert path.read_text()=="JWT_SECRET=a\nJWT_SECRET=b\n"


def test_legacy_token_and_invalid_inputs(settings):
    import jwt
    import time
    with TestClient(create_app(settings)) as api:
        now=int(time.time())
        old=jwt.encode({"sub":"1","iss":"fd001-maintenance","iat":now,"exp":now+300},
                       settings.secret,algorithm="HS256")
        assert api.get("/api/auth/me",headers={"Authorization":"Bearer "+old}).status_code==401
        auth=headers(api,settings)
        assert api.post("/api/machines",headers=auth,json={"code":"BAD","name":"bad\x00name"}).status_code==422
        assert api.get("/api/auth/me",headers={"Authorization":"Bearer "+"x"*4097}).status_code==401
        with pytest.raises(ValueError):
            replace(settings,secret=" "*40).validate()


def test_audit_transfer(pg_url,settings):
    from app.database import open_database
    from scripts.migrate_postgres import migrate
    with TestClient(create_app(settings)) as api:
        with Session(api.app.state.engine) as db:
            create_user(db,UserCreate(username="manager",role="admin",password=settings.password))
        auth=headers(api,replace(settings,username="manager"))
        machine(api,auth)
        original=api.get("/api/auth/audit",headers=auth).json()
    target=open_database(pg_url)
    try:
        assert migrate(settings.database,target)["admin_audit"]==len(original)
    finally:
        target.dispose()
    with TestClient(create_app(replace(settings,postgres_url=pg_url))) as api:
        assert api.get("/api/auth/audit",headers=auth).json()==original
