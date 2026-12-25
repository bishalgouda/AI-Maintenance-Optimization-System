from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from .database import conflict_insert
from sqlalchemy.orm import Session

from .auth import current_user, engineer
from .database import session
from .inference import score
from .machines import lookup
from .models import Assessment, Reading

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


def serialize(row):
    return dict(id=row.id, reading_id=row.reading_id, model_version=row.model_version,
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
        return serialize(existing)
    if request.app.state.bundle is None:
        raise HTTPException(503,"FD001 model unavailable. Check artifacts and restart.")
    try:
        values = score(request.app.state.bundle, db.get(Reading,reading_id).sensors)
    except ValueError as error:
        raise HTTPException(422,str(error)) from error
    statement = conflict_insert(db, Assessment).values(reading_id=reading_id, **values).on_conflict_do_nothing(
        index_elements=["reading_id"]).returning(Assessment.id)
    new_id = db.scalar(statement)
    db.commit()
    if new_id is None:
        response.status_code = 200
    return serialize(find(db,reading_id))


@router.get("/readings/{reading_id}/assessment")
def get_assessment(reading_id: int, db: Session = Depends(session)):
    row = find(db,reading_id)
    if row is None:
        raise HTTPException(404,"Reading has no assessment")
    return serialize(row)


@router.get("/machines/{machine_id}/assessments")
def history(machine_id: int, after_cycle: int = Query(0,ge=0), limit: int = Query(100,ge=1,le=500),
            db: Session = Depends(session)):
    lookup(db,machine_id)
    statement = select(Assessment,Reading.cycle).join(Reading).where(
        Reading.machine_id == machine_id, Reading.cycle > after_cycle).order_by(Reading.cycle).limit(limit)
    return [dict(cycle=cycle, **serialize(row)) for row,cycle in db.execute(statement)]
