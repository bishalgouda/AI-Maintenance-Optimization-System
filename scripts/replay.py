"""Send historical engine 100 to the running local API using ordinary HTTP."""
import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.config import Settings
from app.inference import FEATURES, ROOT

CODE = "NASA-FD001-HIST-100"
NAME = "Historical NASA FD001 replay — engine 100"


def events():
    anchor = datetime(2000,1,1,tzinfo=timezone.utc)
    with (ROOT/"replay/engine_100.csv").open(encoding="utf-8") as file:
        for expected,row in enumerate(csv.DictReader(file),1):
            cycle = int(row["cycle"])
            if cycle != expected or int(row["engine"]) != 100:
                raise ValueError("Unexpected replay trajectory")
            yield dict(cycle=cycle,observed_at=(anchor+timedelta(minutes=cycle-1)).isoformat(),
                       sensors={key:float(row[key]) for key in FEATURES})


def run(call, limit=None):
    status, machine = call("POST","/machines",dict(code=CODE,name=NAME,family="FD001"))
    if status == 409:
        _, machines = call("GET","/machines")
        machine = next(m for m in machines if m["code"] == CODE)
        if machine["name"] != NAME or machine["family"] != "FD001":
            raise ValueError("Replay machine code already in use")
    counts = {"machine_id":machine["id"],"cycles":0,"new_readings":0,"new_assessments":0}
    for event in events():
        if limit is not None and event["cycle"] > limit:
            break
        status, reading = call("POST",f"/machines/{machine['id']}/readings",event)
        if status not in (200,201):
            raise ValueError(f"Replay conflict at cycle {event['cycle']}")
        counts["new_readings"] += int(status == 201)
        status, _ = call("POST",f"/readings/{reading['id']}/assessment")
        counts["new_assessments"] += int(status == 201)
        counts["cycles"] += 1
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--limit",type=int,help="Replay the first N cycles")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    config = Settings.load()
    headers = {"Content-Type":"application/json"}

    def call(method,path,body=None):
        req = Request(f"http://127.0.0.1:{args.port}/api"+path,method=method,headers=headers,
                      data=json.dumps(body).encode() if body is not None else None)
        try:
            with urlopen(req,timeout=30) as res:
                return res.status,json.load(res)
        except HTTPError as error:
            if error.code == 409:
                return error.code,json.load(error)
            raise RuntimeError(f"{method} {path}: HTTP {error.code} {error.read().decode()}") from error

    _, token = call("POST","/auth/login",dict(username=config.username,password=config.password))
    headers["Authorization"] = "Bearer "+token["access_token"]
    print(json.dumps(run(call,args.limit),indent=2))


if __name__ == "__main__":
    main()
