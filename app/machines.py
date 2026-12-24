from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .auth import current_user, engineer
from .database import session
from .models import Machine, Reading
from .schemas import MachineIn, MachineOut, ReadingIn, ReadingOut

router = APIRouter(prefix="/api/machines", dependencies=[Depends(current_user)])


def lookup(db, machine_id):
    machine = db.get(Machine, machine_id)
    if machine is None:
        raise HTTPException(404, "Machine not found")
    return machine


@router.post("", response_model=MachineOut, status_code=201,
             dependencies=[Depends(engineer)])
def register(body: MachineIn, db: Session = Depends(session)):
    statement = insert(Machine).values(**body.model_dump()).on_conflict_do_nothing(
        index_elements=["code"]).returning(Machine.id)
    machine_id = db.scalar(statement)
    if machine_id is None:
        raise HTTPException(409, "Machine code already registered")
    db.commit()
    return db.get(Machine, machine_id)


@router.get("", response_model=list[MachineOut])
def machines(db: Session = Depends(session)):
    return db.scalars(select(Machine).order_by(Machine.id)).all()


@router.get("/{machine_id}", response_model=MachineOut)
def get_machine(machine_id: int, db: Session = Depends(session)):
    return lookup(db, machine_id)


@router.post("/{machine_id}/readings", response_model=ReadingOut, status_code=201,
             dependencies=[Depends(engineer)],
             responses={200: {"description": "Identical replay"}, 409: {"description": "Cycle conflict"}})
def ingest(machine_id: int, body: ReadingIn, response: Response, db: Session = Depends(session)):
    lookup(db, machine_id)
    stamp = body.observed_at.astimezone(timezone.utc).isoformat()
    values = body.sensors.model_dump()
    statement = insert(Reading).values(machine_id=machine_id, cycle=body.cycle,
        observed_at=stamp, sensors=values).on_conflict_do_nothing(
            index_elements=["machine_id", "cycle"]).returning(Reading.id)
    reading_id = db.scalar(statement)
    if reading_id is None:
        existing = db.scalar(select(Reading).where(Reading.machine_id == machine_id,
                                                   Reading.cycle == body.cycle))
        if existing.observed_at != stamp or existing.sensors != values:
            raise HTTPException(409, "Cycle already stored with different data")
        response.status_code = 200
        return existing
    db.commit()
    return db.get(Reading, reading_id)


@router.get("/{machine_id}/readings", response_model=list[ReadingOut])
def history(machine_id: int, after_cycle: int = Query(0, ge=0),
            limit: int = Query(100, ge=1, le=500), db: Session = Depends(session)):
    lookup(db, machine_id)
    return db.scalars(select(Reading).where(Reading.machine_id == machine_id,
                      Reading.cycle > after_cycle).order_by(Reading.cycle).limit(limit)).all()
