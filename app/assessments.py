from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from .database import conflict_insert
from sqlalchemy.orm import Session

from time import perf_counter
from .observability import event
from .auth import current_user, engineer
from .database import session
from .inference import score
from .health_analysis import health, trends
from .machines import lookup
from .models import Assessment, Reading

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


def reading_result(db, row):
    reading = db.get(Reading, row.reading_id)
    stmt = select(Assessment, Reading.cycle).join(Reading).where(
        Reading.machine_id == reading.machine_id, Reading.cycle <= reading.cycle
    ).order_by(Reading.cycle.desc()).limit(10)
    return serialize(row, trends(list(reversed(db.execute(stmt).all()))))


def serialize(row, trend):
    return dict(health=health(row, trend), trend=trend, id=row.id, reading_id=row.reading_id, model_version=row.model_version,
                anomaly=row.anomaly, failure_score=row.failure_score, details=row.deviations)


def find(db, reading_id):
    if db.get(Reading,reading_id) is None:
        raise HTTPException(404,"Reading not found")
    return db.scalar(select(Assessment).where(Assessment.reading_id == reading_id))


@router.post("/readings/{reading_id}/assessment", status_code=201, dependencies=[Depends(engineer)],
             responses={200: {"description":"Previously assessed"}})
def generate(reading_id: int, request: Request, response: Response, db: Session = Depends(session)):
    existing = find(db,reading_id)
    if existing:
        response.status_code = 200
        return reading_result(db, existing)
    if request.app.state.bundle is None:
        raise HTTPException(503,"FD001 model unavailable. Check artifacts and restart.")
    started = perf_counter()
    try:
        values = score(request.app.state.bundle, db.get(Reading,reading_id).sensors)
        event("ml.inference",started=started,status="ok")
    except ValueError as error:
        event("ml.inference",started=started,status="invalid")
        raise HTTPException(422,str(error)) from error
    statement = conflict_insert(db, Assessment).values(reading_id=reading_id, **values).on_conflict_do_nothing(
        index_elements=["reading_id"]).returning(Assessment.id)
    new_id = db.scalar(statement)
    db.commit()
    if new_id is None:
        response.status_code = 200
    return reading_result(db, find(db,reading_id))


@router.get("/readings/{reading_id}/assessment")
def get_assessment(reading_id: int, db: Session = Depends(session)):
    row = find(db,reading_id)
    if row is None:
        raise HTTPException(404,"Reading has no assessment")
    return reading_result(db, row)


@router.get("/machines/{machine_id}/assessments")
def history(machine_id: int, after_cycle: int = Query(0,ge=0), limit: int = Query(100,ge=1,le=500),
            db: Session = Depends(session)):
    lookup(db,machine_id)
    statement = select(Assessment,Reading.cycle).join(Reading).where(
        Reading.machine_id == machine_id, Reading.cycle > after_cycle).order_by(Reading.cycle).limit(limit)
    preceding = select(Assessment, Reading.cycle).join(Reading).where(
        Reading.machine_id == machine_id, Reading.cycle <= after_cycle).order_by(Reading.cycle.desc()).limit(9)
    window = list(reversed(db.execute(preceding).all())) if after_cycle else []
    results = []
    for row, cycle in db.execute(statement):
        window = window[-9:] + [(row, cycle)]
        results.append(dict(cycle=cycle, **serialize(row,trends(window))))
    return results
