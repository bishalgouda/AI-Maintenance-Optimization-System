from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select, or_
from .database import conflict_insert, lock_management
from sqlalchemy.orm import Session

from .observability import record
from .auth import current_user, engineer, admin
from .database import session
from .models import Machine, Reading
from .schemas import MachineIn, MachineOut, ReadingIn, ReadingOut, MachineUpdate, Status

router = APIRouter(prefix="/api/machines", dependencies=[Depends(current_user)])


def lookup(db, machine_id):
    machine = db.get(Machine, machine_id)
    if machine is None:
        raise HTTPException(404, "Machine not found")
    return machine


@router.post("", response_model=MachineOut, status_code=201,
             dependencies=[Depends(engineer)])
def register(body: MachineIn, db: Session = Depends(session), actor=Depends(engineer)):
    statement = conflict_insert(db, Machine).values(**body.model_dump()).on_conflict_do_nothing(
        index_elements=["code"]).returning(Machine.id)
    machine_id = db.scalar(statement)
    if machine_id is None:
        raise HTTPException(409, "Machine code already registered")
    if actor.role == "admin":
        record(db, actor.id, "machine.create", machine_id)
    db.commit()
    return db.get(Machine, machine_id)


@router.get("", response_model=list[MachineOut])
def machines(q: str = Query("", max_length=120), machine_type: str | None = None,
             location: str | None = None, operational_status: Status | None = None,
             active: bool | None = None, db: Session = Depends(session)):
    query = select(Machine)
    if q.strip():
        query = query.where(or_(*(column.icontains(q.strip(), autoescape=True)
                                for column in (Machine.code, Machine.name, Machine.location, Machine.machine_type))))
    for column, value in ((Machine.machine_type, machine_type), (Machine.location, location),
                          (Machine.operational_status, operational_status), (Machine.active, active)):
        if value is not None:
            query = query.where(column == value)
    return db.scalars(query.order_by(Machine.id)).all()


@router.patch("/{machine_id}", response_model=MachineOut, dependencies=[Depends(admin)])
def update_machine(machine_id: int, body: MachineUpdate, db: Session = Depends(session), actor=Depends(admin)):
    changes = body.model_dump(exclude_unset=True)
    if not changes or None in changes.values():
        raise HTTPException(422, "Supply one or more non-null machine fields")
    machine = lookup(db, machine_id)
    for field, value in changes.items():
        setattr(machine, field, value)
    record(db, actor.id, "machine.update."+("+".join(sorted(changes))), machine.id)
    db.commit()
    return machine


@router.get("/{machine_id}", response_model=MachineOut)
def get_machine(machine_id: int, db: Session = Depends(session)):
    return lookup(db, machine_id)


@router.post("/{machine_id}/readings", response_model=ReadingOut, status_code=201,
             dependencies=[Depends(engineer)],
             responses={200: {"description": "Identical replay"}, 409: {"description": "Cycle conflict"}})
def ingest(machine_id: int, body: ReadingIn, response: Response, db: Session = Depends(session)):
    lock_management(db, "machines")
    machine = lookup(db, machine_id)
    stamp = body.observed_at.astimezone(timezone.utc).isoformat()
    values = body.sensors.model_dump()
    if not machine.active:
        prior = db.scalar(select(Reading).where(Reading.machine_id == machine_id, Reading.cycle == body.cycle))
        if prior and prior.observed_at == stamp and prior.sensors == values:
            response.status_code = 200
            return prior
        raise HTTPException(409, "Machine is inactive")
    statement = conflict_insert(db, Reading).values(machine_id=machine_id, cycle=body.cycle,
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
