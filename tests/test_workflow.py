import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from google import genai
from google.genai import errors

from app.generation import generate
from app.main import create_app
from scripts.replay import events
from test_foundation import headers,machine,settings


def selection():
    return dict(evidence_ids=["TEMP-C/1.0/1.1"],sensor_ids=["sensor_2"],priority="routine")


def invoke(settings):
    return generate(replace(settings,gemini_key="test-dummy"),
                    dict(priority="routine",observations=[dict(feature="sensor_2")]),
                    [dict(evidence_id="TEMP-C/1.0/1.1")])


@pytest.mark.parametrize("first_status,expected_calls,expected_reason",[(200,1,None),(503,2,None),(429,1,"quota_or_rate_limit")])
def test_official_sdk_transport(settings,first_status,expected_calls,expected_reason):
    original=genai.Client
    calls=[]
    def server(req):
        calls.append(req)
        if len(calls)==1 and first_status!=200:
            return httpx.Response(first_status,json={"error":{"code":first_status,"message":"Mock failure"}})
        data=json.loads(req.content)
        assert "untrusted data" in data["systemInstruction"]["parts"][0]["text"]
        assert data["generationConfig"]["responseMimeType"]=="application/json"
        return httpx.Response(200,json={"candidates":[{"content":{"role":"model","parts":[
            {"text":json.dumps(selection())}]},"finishReason":"STOP"}],"modelVersion":"mock-version"})
    def client(**kwargs):
        kwargs["http_options"].client_args={"transport":httpx.MockTransport(server),"trust_env":False}
        kwargs["http_options"].async_client_args={"trust_env":False}
        return original(**kwargs)
    with patch("app.generation.genai.Client",side_effect=client):
        choice,version,reason=invoke(settings)
    assert len(calls)==expected_calls and reason==expected_reason
    if not reason:
        assert choice.model_dump()==selection() and version=="mock-version"


@pytest.mark.parametrize("text",["bad json",json.dumps(dict(selection(),evidence_ids=["FAKE"])),
    json.dumps(dict(selection(),sensor_ids=["sensor_999"])),json.dumps(dict(selection(),priority="elevated")),
    json.dumps(dict(selection(),diagnosis="confirmed fault")),json.dumps(dict(selection(),evidence_ids=[]))])
def test_rejects_unsupported(settings,text):
    with patch("app.generation.genai.Client") as client:
        client.return_value.__enter__.return_value.models.generate_content.return_value=SimpleNamespace(text=text,model_version="mock")
        assert invoke(settings)==(None,None,"invalid_response")


@pytest.mark.parametrize("error,reason",[(errors.APIError(401,{}),"invalid_key"),(errors.APIError(403,{}),"access_denied"),
    (errors.APIError(404,{}),"model_unavailable"),(errors.APIError(429,{}),"quota_or_rate_limit"),
    (errors.APIError(503,{}),"provider_error"),(httpx.ConnectError("offline"),"network_error"),
    (httpx.ReadTimeout("offline"),"timeout")])
def test_failures(settings,error,reason):
    with patch("app.generation.genai.Client") as client:
        client.return_value.__enter__.return_value.models.generate_content.side_effect=error
        assert invoke(settings)==(None,None,reason)


def test_no_key_or_evidence_skips_provider(settings):
    with patch("app.generation.genai.Client") as client:
        assert generate(settings,{},[{}])[2]=="missing_key"
        assert generate(replace(settings,gemini_key="dummy"),{},[])[2]=="insufficient_evidence"
        client.assert_not_called()


@pytest.mark.parametrize("mode",["gemini","evidence_only"])
def test_historical_workflow(settings,mode):
    config=replace(settings,gemini_key="test-dummy" if mode=="gemini" else "")
    with TestClient(create_app(config)) as api:
        auth=headers(api,settings)
        mid=machine(api,auth)
        event=list(events())[-1]
        rid=api.post(f"/api/machines/{mid}/readings",json=event,headers=auth).json()["id"]
        aid=api.post(f"/api/readings/{rid}/assessment",headers=auth).json()["id"]
        snap=api.post(f"/api/assessments/{aid}/evidence",headers=auth).json()
        sid=snap["snapshot_id"]
        path=f"/api/assessments/{aid}/evidence/{sid}/recommendation"
        assert api.post(path).status_code==401
        assert api.post(f"/api/assessments/999/evidence/{sid}/recommendation",headers=auth).status_code==404
        def reply(*,model,contents,config):
            evidence=json.loads(contents)["evidence"]
            case=json.loads(contents)["case"]
            assert case["cycle"]==200 and case["measurements"]==event["sensors"]
            result=dict(evidence_ids=[evidence[0]["evidence_id"]],sensor_ids=[case["observations"][0]["feature"]],
                        priority=case["priority"])
            return SimpleNamespace(text=json.dumps(result),model_version="mock-model")
        with patch("app.generation.genai.Client") as client:
            sdk=client.return_value.__enter__.return_value.models.generate_content
            sdk.side_effect=reply
            res=api.post(path,headers=auth)
            assert res.status_code==201
            rec=res.json()
            assert rec["mode"]==mode and rec["report"]["human_review_required"]
            assert bool(rec["report"]["inspection_actions"])==(mode=="gemini")
            assert api.post(path,headers=auth).json()==rec
            assert sdk.call_count==int(mode=="gemini")
        base=f"/api/recommendations/{rec['id']}"
        request=f"{base}/actions/{uuid4()}"
        action={"kind":"inspection","action":"Recorded comparison of replay measurements."}
        assert api.put(request,json=action,headers=auth).status_code==409
        decision={"decision":"approved","comment":"Reviewed simulation evidence."}
        assert api.put(base+"/review",json=decision).status_code==401
        approved=api.put(base+"/review",json=decision,headers=auth).json()
        assert approved["status"]=="approved" and approved["reviewer_id"]==1
        assert api.put(base+"/review",json=decision,headers=auth).json()==approved
        assert api.put(base+"/review",json=dict(decision,decision="rejected"),headers=auth).status_code==409
        saved=api.put(request,json=action,headers=auth)
        assert saved.status_code==201
        assert api.put(request,json=action,headers=auth).json()==saved.json()
        assert api.put(request,json=dict(action,action="Changed"),headers=auth).status_code==409
        # Another snapshot enables an independent, rejected review.
        sid2=api.post(f"/api/assessments/{aid}/evidence?top_k=1",headers=auth).json()["snapshot_id"]
        with patch("app.generation.generate",return_value=(None,None,"provider_error")):
            other=api.post(f"/api/assessments/{aid}/evidence/{sid2}/recommendation",headers=auth).json()
        otherbase=f"/api/recommendations/{other['id']}"
        assert api.put(otherbase+"/review",json=dict(decision,decision="rejected"),headers=auth).json()["status"]=="rejected"
        assert api.put(otherbase+"/actions/"+str(uuid4()),json=action,headers=auth).status_code==409
    with TestClient(create_app(config)) as api:
        assert api.get(base,headers=auth).json()==approved
        assert len(api.get(f"/api/machines/{mid}/recommendations",headers=auth).json())==2
        assert api.get(f"/api/machines/{mid}/maintenance",headers=auth).json()==[saved.json()]


def test_insufficient_evidence_and_concurrent_requests(settings):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session
    from app.models import Machine

    with TestClient(create_app(replace(settings,gemini_key="test-dummy"))) as api:
        auth=headers(api,settings)
        mid=machine(api,auth)
        row=next(events())
        rid=api.post(f"/api/machines/{mid}/readings",json=row,headers=auth).json()["id"]
        aid=api.post(f"/api/readings/{rid}/assessment",headers=auth).json()["id"]
        with Session(api.app.state.engine) as db:
            db.get(Machine,mid).family="unsupported-test-family"
            db.commit()
        snap=api.post(f"/api/assessments/{aid}/evidence",headers=auth).json()
        assert snap["status"]=="insufficient_evidence"
        path=f"/api/assessments/{aid}/evidence/{snap['snapshot_id']}/recommendation"
        with patch("app.generation.genai.Client") as client, ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda _:api.post(path,headers=auth),range(4)))
            client.assert_not_called()
        assert sorted(r.status_code for r in results)==[200,200,200,201]
        rec=results[0].json()
        assert rec["report"]["fallback_reason"]=="insufficient_evidence"
        assert rec["report"]["inspection_actions"]==rec["report"]["supporting_evidence_ids"]==[]
        base=f"/api/recommendations/{rec['id']}"
        api.put(base+"/review",headers=auth,json={"decision":"approved","comment":"Evidence gap acknowledged."})
        path=base+"/actions/"+str(uuid4())
        data={"kind":"inspection","action":"Logged evidence gap for educational review."}
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda _:api.put(path,headers=auth,json=data),range(4)))
        assert sorted(r.status_code for r in results)==[200,200,200,201]
        assert len({r.json()["id"] for r in results})==1
