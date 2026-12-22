import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.knowledge import ROOT, Retriever, chunks
from app.main import create_app
from app.models import Machine
from scripts.replay import events
from test_foundation import headers, machine, settings


@pytest.fixture(scope="module")
def engine():
    return Retriever()


def test_loader_and_chunk_boundaries(tmp_path):
    doc = json.loads((ROOT/"knowledge/ANOM.json").read_bytes())
    doc["sections"] = [" ".join(["measurement"]*85)]
    p = tmp_path/"a.json"
    p.write_text(json.dumps(doc))
    a,b = chunks(tmp_path)
    assert a["evidence_id"] != b["evidence_id"]
    assert [len(r["excerpt"].split()) for r in (a,b)] == [72,13]
    (tmp_path/"duplicate.json").write_bytes(p.read_bytes())
    with pytest.raises(ValueError,match="Duplicate"):
        chunks(tmp_path)
    doc["equipment_family"] = ""
    p.write_text(json.dumps(doc))
    with pytest.raises(ValidationError):
        chunks(tmp_path)


def test_real_embedding_index_and_rank(engine):
    query = "HPC outlet pressure drift"
    a,b = engine.encoder.encode([query,query])
    assert a.shape == (384,) and np.allclose(a,b) and np.linalg.norm(a)==pytest.approx(1)
    results = engine.search(query,"FD001")
    assert results == engine.search(query,"FD001")
    assert results[0]["id"]=="PRESS-C" and len({r["id"] for r in results})==len(results)
    np.testing.assert_allclose(engine.matrix,engine.encoder.encode([r["title"]+". "+r["excerpt"] for r in engine.rows]),atol=1e-6)


def test_applicability_and_abstention(engine):
    assert not engine.search("HPC outlet temperature","other-family")
    assert not engine.search("How long should I bake sourdough bread?","FD001")
    assert not engine.search("HPC outlet temperature","FD001",minimum=1)
    results = engine.search("HPC pressure risk anomaly","FD001",k=5,sensors={"sensor_2"},flags=set(),minimum=-1)
    assert all(r["topic"] in {"sensor","general"} for r in results)
    assert all(not r["sensors"] or "sensor_2" in r["sensors"] for r in results)


def test_persisted_replay_cases_and_outage(settings,tmp_path):
    trajectory=list(events())
    with TestClient(create_app(settings)) as api:
        auth=headers(api,settings)
        mid=machine(api,auth,"HISTORICAL-TEST")
        cases=[]
        for event in (trajectory[0],trajectory[-1]):
            rid=api.post(f"/api/machines/{mid}/readings",json=event,headers=auth).json()["id"]
            aid=api.post(f"/api/readings/{rid}/assessment",headers=auth).json()["id"]
            path=f"/api/assessments/{aid}/evidence"
            assert api.get(path).status_code==api.post(path).status_code==401
            assert api.post(path+"?top_k=0",headers=auth).status_code==422
            res=api.post(path,headers=auth)
            assert res.status_code==201
            snap=res.json()
            assert snap["reading_id"]==rid and snap["cycle"]==event["cycle"] and snap["evidence"]
            assert api.post(path,headers=auth).json()==snap
            cases.append(snap)
        assert cases[0]["query"]!=cases[1]["query"] and cases[0]["snapshot_id"]!=cases[1]["snapshot_id"]
        assert api.get("/api/assessments/9000/evidence",headers=auth).status_code==404
        with Session(api.app.state.engine) as db:
            db.get(Machine,mid).family="unsupported-test-family"
            db.commit()
        unmatched=api.post(path+"?top_k=1",headers=auth).json()
        assert unmatched["status"]=="insufficient_evidence" and unmatched["evidence"]==[]
    with TestClient(create_app(settings,evidence_root=tmp_path)) as api:
        assert api.post(path,headers=auth).status_code==503
        assert api.get(path,headers=auth).json()==[cases[-1],unmatched]
        assert api.get("/api/health").status_code==200
