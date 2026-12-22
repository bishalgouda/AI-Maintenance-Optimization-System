import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.inference import FEATURES, ROOT, deviations, load_bundle, score
from app.main import create_app
from scripts.replay import events, run
from training.prepare import label_frame, splits
from test_foundation import headers, machine, payload, settings


def test_labels_features_and_engine_partition():
    raw = pd.DataFrame([[eng,cycle,*range(24)] for eng,n in [(1,34),(2,6)] for cycle in range(1,n+1)])
    df = label_frame(raw)
    assert list(df.columns) == ["engine","cycle",*FEATURES,"rul","target"]
    assert df.iloc[0].rul == 33 and df.iloc[2].target == 0 and df.iloc[3].target == 1
    assert df.iloc[-1].rul == 0 and df.iloc[-6].rul == 5
    ids = splits()
    assert sorted(sum(ids.values(),[])) == list(range(1,101))
    assert ids["replay"] == [100]


def test_healthy_baseline_and_reading_specificity():
    b = load_bundle(ROOT/"artifacts")
    x = b["mean"].copy()
    for i in [0,4]:
        changed = x.copy()
        changed[i] += 3*b["std"][i]
        row = score(b,dict(reversed(list(zip(FEATURES,changed)))))["deviations"]["sensors"][0]
        assert row["feature"] == FEATURES[i] and row["direction"] == "above"
        assert row["z_score"] == pytest.approx(3)
    assert all(row["z_score"] is None for row in deviations(x,x,np.zeros(6)))


def test_loader_rejects_missing_damaged_and_incompatible(tmp_path):
    with pytest.raises(ValueError):
        load_bundle(tmp_path)
    shutil.copytree(ROOT/"artifacts",tmp_path,dirs_exist_ok=True)
    p = tmp_path/"manifest.json"
    original = p.read_text()
    meta = json.loads(original)
    meta["features"].reverse()
    p.write_text(json.dumps(meta))
    with pytest.raises(ValueError):
        load_bundle(tmp_path)
    p.write_text(original)
    (tmp_path/"fd001.joblib").write_bytes(b"damaged")
    with pytest.raises(ValueError):
        load_bundle(tmp_path)


def test_replay_restart_model_outage(settings,tmp_path):
    with TestClient(create_app(settings)) as api:
        auth = headers(api,settings)
        def call(method,path,body=None):
            r = api.request(method,"/api"+path,json=body,headers=auth)
            assert r.status_code in (200,201,409)
            return r.status_code,r.json()
        first = run(call,3)
        assert first["new_assessments"] == first["new_readings"] == 3
        assert run(call,3)["new_assessments"] == 0
        path = f"/api/machines/{first['machine_id']}/assessments"
        rows = api.get(path,headers=auth).json()
        assert [row["cycle"] for row in rows] == [1,2,3]
        assert api.get(path+"?after_cycle=1&limit=1",headers=auth).json() == rows[1:2]
    with TestClient(create_app(settings,artifact_dir=tmp_path/"absent")) as api:
        assert api.get(path,headers=auth).json() == rows
        rid = rows[0]["reading_id"]
        assert api.post(f"/api/readings/{rid}/assessment",headers=auth).status_code == 200
        mid = machine(api,auth,"M001")
        rid = api.post(f"/api/machines/{mid}/readings",json=payload(),headers=auth).json()["id"]
        endpoint = f"/api/readings/{rid}/assessment"
        assert api.post(endpoint,headers=auth).status_code == 503
        assert api.get(endpoint,headers=auth).status_code == 404


def test_access_unknown_invalid_and_concurrent(settings):
    with TestClient(create_app(settings)) as api:
        auth = headers(api,settings)
        mid = machine(api,auth)
        base = f"/api/machines/{mid}/readings"
        rid = api.post(base,json=payload(),headers=auth).json()["id"]
        url = f"/api/readings/{rid}/assessment"
        assert api.post(url).status_code == api.get(url).status_code == 401
        assert api.get(f"/api/machines/{mid}/assessments").status_code == 401
        assert api.post("/api/readings/987654/assessment",headers=auth).status_code == 404
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _:api.post(url,headers=auth),range(4)))
        assert sorted(r.status_code for r in results) == [200,200,200,201]
        assert len({r.json()["id"] for r in results}) == 1
        bad = payload(2)
        bad["sensors"]["sensor_2"] = 1e300
        rid = api.post(base,json=bad,headers=auth).json()["id"]
        assert api.post(f"/api/readings/{rid}/assessment",headers=auth).status_code == 422


def test_replay_matches_reserved_engine():
    rows = list(events())
    assert len(rows) == 200 and [r["cycle"] for r in rows] == list(range(1,201))
    assert rows[0]["observed_at"] == "2000-01-01T00:00:00+00:00"
    assert rows == list(events())
