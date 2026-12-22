"""Full HTTP lifecycle with two independent Uvicorn PIDs and disposable local state."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
# Run the real application; replace only the remote Gemini client in process one.
MOCK_SERVER = """
import json,sys,uvicorn,httpx
from types import SimpleNamespace
from unittest.mock import patch
def reply(*,model,contents,config):
    data=json.loads(contents)
    case=data['case']
    if case['cycle']==1:
        raise httpx.ConnectError('simulated offline')
    output=dict(priority=case['priority'],evidence_ids=[data['evidence'][0]['evidence_id']],
                sensor_ids=[case['observations'][0]['feature']])
    return SimpleNamespace(text=json.dumps(output),model_version='test-fixture-only')
with patch('app.generation.genai.Client') as client:
    client.return_value.__enter__.return_value.models.generate_content.side_effect=reply
    uvicorn.run('app.main:app',host='127.0.0.1',port=int(sys.argv[1]),log_level='warning')
"""


def test_shutdown_restart_all_records(tmp_path):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1",0))
        port=reserve.getsockname()[1]
    password=secrets.token_urlsafe(24)
    env=dict(os.environ,DATABASE_PATH=str(tmp_path/"verify.sqlite3"),ENGINEER_USERNAME="testengineer",
             ENGINEER_PASSWORD=password,JWT_SECRET=secrets.token_urlsafe(48),GEMINI_API_KEY="")
    url=f"http://127.0.0.1:{port}/api"
    baseline={}
    pids=[]
    with httpx.Client(base_url=url,trust_env=False,timeout=30) as api:
        for first in (True,False):
            args=(["-c",MOCK_SERVER,str(port)] if first else
                  ["-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port)])
            process=subprocess.Popen([sys.executable,*args],cwd=ROOT,stdout=subprocess.DEVNULL,
                env=dict(env,GEMINI_API_KEY="unused-mock-key" if first else ""))
            pids.append(process.pid)
            try:
                for _ in range(200):
                    assert process.poll() is None
                    try:
                        if api.get("/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.1)
                else:
                    raise AssertionError("Server startup timed out")
                token=api.post("/auth/login",json={"username":"testengineer","password":password}).raise_for_status().json()
                api.headers["Authorization"]="Bearer "+token["access_token"]
                if first:
                    result=subprocess.check_output([sys.executable,"-m","scripts.replay","--port",str(port)],cwd=ROOT,env=env)
                    mid=json.loads(result)["machine_id"]
                    path=f"/machines/{mid}"
                    endpoints=["/machines",path+"/readings?limit=500",path+"/assessments?limit=500",
                               path+"/recommendations",path+"/maintenance"]
                    assessments=api.get(endpoints[2]).raise_for_status().json()
                    assert len(assessments)==200
                    for a,decision,mode in [(assessments[0],"rejected","evidence_only"),(assessments[-1],"approved","gemini")]:
                        evidence=f"/assessments/{a['id']}/evidence"
                        sid=api.post(evidence).raise_for_status().json()["snapshot_id"]
                        create=evidence+f"/{sid}/recommendation"
                        r=api.post(create).raise_for_status().json()
                        assert r["mode"]==mode
                        item=f"/recommendations/{r['id']}"
                        api.put(item+"/review",json={"decision":decision,"comment":"Educational test review."}).raise_for_status()
                        action_url=item+"/actions/"+str(uuid4())
                        body={"kind":"inspection","action":"Compared simulated readings."}
                        action=api.put(action_url,json=body)
                        assert action.status_code==(201 if decision=="approved" else 409)
                        endpoints.extend([evidence,item])
                    assert len(api.get(endpoints[1]).json())==200
                    baseline={ep:api.get(ep).raise_for_status().json() for ep in endpoints}
                else:
                    assert {ep:api.get(ep).raise_for_status().json() for ep in baseline}==baseline
                    assert api.post(create).status_code==200
                    assert api.put(action_url,json=body).status_code==200
                    assert len(api.get(path+"/maintenance").json())==1
                    duplicate=subprocess.check_output([sys.executable,"-m","scripts.replay","--port",str(port)],cwd=ROOT,env=env)
                    assert json.loads(duplicate)["new_readings"]==json.loads(duplicate)["new_assessments"]==0
            finally:
                process.terminate()
                process.wait(timeout=30)
    assert len(set(pids))==2
