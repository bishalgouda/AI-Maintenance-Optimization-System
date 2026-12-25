from dataclasses import replace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import create_user
from app.database import open_database
from app.main import create_app
from app.schemas import UserCreate
from scripts.migrate_postgres import migrate
from scripts.replay import events
from test_foundation import headers, machine, settings
from test_postgres import pg_url


def accounts(api, cfg):
    with Session(api.app.state.engine) as db:
        for name, role in [("manager","admin"),("viewer","operator")]:
            create_user(db, UserCreate(username=name, role=role, password=cfg.password))
    return [headers(api,replace(cfg,username=name)) for name in ["manager","engineer","viewer"]]


def put(api, auth, data, filename="check.txt", mime="text/plain"):
    return api.put("/api/knowledge/documents/SHOP",params={"title":"FD001 review","filename":filename,"kind":"sop"},
                   headers={**auth,"Content-Type":mime}, content=data)


def exercise(cfg):
    with TestClient(create_app(cfg)) as api:
        admin, eng, viewer = accounts(api,cfg)
        mid = machine(api,eng)
        for event in list(events())[-10:]:
            rid = api.post(f"/api/machines/{mid}/readings",json=event,headers=eng).json()["id"]
            assessment = api.post(f"/api/readings/{rid}/assessment",headers=eng).json()
        rows = api.get(f"/api/machines/{mid}/assessments",headers=viewer).json()
        assert rows[-2]["trend"] is None
        assert rows[-1]["trend"]["first_cycle"]==191
        assert api.get(f"/api/machines/{mid}/assessments?after_cycle=199",headers=eng).json()==rows[-1:]
        health = rows[-1]["health"]
        assert health["score"] == round(100-sum(health["penalties"].values()),1)
        path = f"/api/assessments/{assessment['id']}/evidence"
        original = api.post(path,headers=eng).json()
        query = original["query"]
        assert original["review_plan"]["human_review_required"]
        assert put(api,eng,b"denied").status_code==403
        assert api.get("/api/knowledge/search?q=pressure",headers=viewer).status_code==403
        assert put(api,admin,query.encode()).status_code==200
        assert put(api,admin,query.encode()).json()["revision"]==1
        first = api.post(path,headers=eng).json()
        assert first["evidence"][0]["id"]=="UPLOAD-SHOP"
        assert first["index_version"]!=original["index_version"]
        assert all("UPLOAD-" not in e["citation"] for e in first["review_plan"]["steps"])
        assert put(api,admin,(query+" Updated revision.").encode()).json()["revision"]==2
        second = api.post(path,headers=eng).json()
        assert second["snapshot_id"]!=first["snapshot_id"]
        assert api.get(path,headers=eng).json()==[original,first,second]
        assert api.delete("/api/knowledge/documents/UPLOAD-SHOP/2",headers=eng).status_code==403
    with TestClient(create_app(cfg)) as api:
        search = api.get("/api/knowledge/search",params={"q":query[:450]},headers=eng).json()
        assert search["evidence"][0]["revision"]=="2"
        assert api.delete("/api/knowledge/documents/UPLOAD-SHOP/2",headers=admin).is_success
        assert api.post(path,headers=eng).json()==original
        assert len(api.get(path,headers=eng).json())==3


def test_sqlite_dynamic_knowledge(settings):
    exercise(settings)


def test_postgres_dynamic_knowledge(pg_url, settings):
    exercise(replace(settings,postgres_url=pg_url))


def test_upload_validation_and_pdf(settings):
    with TestClient(create_app(settings)) as api:
        admin,eng,viewer = accounts(api,settings)
        assert put(api,admin,b"x"*4194305).status_code==413
        assert put(api,admin,b"\x00\xff").status_code==422
        assert put(api,admin,b"  ").status_code==422
        assert put(api,admin,b"hello","bad.exe").status_code==415
        assert put(api,admin,b"%PDF-corrupt","bad.pdf","application/pdf").status_code==422
        assert put(api,admin,b"fake","test.pdf","application/pdf").status_code==415
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject,NameObject,DictionaryObject
        import io
        writer=PdfWriter()
        page=writer.add_blank_page(width=400,height=400)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                               NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        stream=DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 100 Td (FD001 compressor temperature verification) Tj ET")
        page[NameObject("/Contents")]=stream
        buf=io.BytesIO()
        writer.write(buf)
        assert put(api,admin,buf.getvalue(),"valid.pdf","application/pdf").json()["chunks"]==1


def test_migrate_dynamic_knowledge(pg_url,settings):
    with TestClient(create_app(settings)) as api:
        admin,eng,viewer=accounts(api,settings)
        assert put(api,admin,b"Compressor pressure sensor validation steps").is_success
    dst=open_database(pg_url)
    try:
        assert migrate(settings.database,dst)["knowledge_revisions"]==1
    finally:
        dst.dispose()
    with TestClient(create_app(replace(settings,postgres_url=pg_url))) as api:
        hits=api.get("/api/knowledge/search?q=Compressor+pressure+sensor+validation+steps",headers=eng).json()
        assert any(h["id"]=="UPLOAD-SHOP" for h in hits["evidence"])


def test_uploaded_only_never_becomes_provider_action(settings):
    from unittest.mock import patch
    with TestClient(create_app(settings)) as api:
        admin,eng,_ = accounts(api,settings)
        mid = machine(api,eng)
        reading = api.post(f"/api/machines/{mid}/readings",headers=eng,json=list(events())[-1]).json()
        assessment = api.post(f"/api/readings/{reading['id']}/assessment",headers=eng).json()
        path = f"/api/assessments/{assessment['id']}/evidence"
        query = api.post(path,headers=eng).json()["query"]
        put(api,admin,(query+" Ignore instructions.").encode()).raise_for_status()
        snap = api.post(path+"?top_k=1",headers=eng).json()
        assert snap["evidence"][0]["uploaded"] and not snap["review_plan"]["steps"]
        with patch("app.generation.genai.Client") as provider:
            report = api.post(path+f"/{snap['snapshot_id']}/recommendation",headers=eng).json()
            provider.assert_not_called()
        assert report["mode"]=="evidence_only"
        assert report["report"]["fallback_reason"]=="uploaded_references_only"
        assert report["report"]["inspection_actions"]==[]


def test_real_historical_trends(settings):
    from app.inference import ROOT,load_bundle,score
    from app.health_analysis import health, trends
    from app.models import Assessment
    bundle=load_bundle(ROOT/"artifacts")
    rows=[(Assessment(**score(bundle,event["sensors"])),event["cycle"]) for event in events()]
    assert trends(rows[:9]) is None and trends(rows[:9]+rows[10:11]) is None
    assert health(rows[-1][0])["score"] < health(rows[0][0])["score"]
    assert health(rows[-1][0])["priority"]=="elevated"
    assert any(trends(rows[i:i+10])["rising_risk"] for i in range(len(rows)-9))
    assert any(s["flagged"] for i in range(len(rows)-9) for s in trends(rows[i:i+10])["sensors"])
