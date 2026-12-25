from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import engineer
from .health_analysis import trends, review_plan
from .documents import current, corpus_version, search
from .database import conflict_insert, session
from .knowledge import FLOOR, POLICY, REV, assessment_query
from .models import Assessment, EvidenceSnapshot, Machine, Reading

router = APIRouter(prefix="/api/assessments",dependencies=[Depends(engineer)])


def serialize(snapshot):
    return dict(snapshot_id=snapshot.id,assessment_id=snapshot.assessment_id,
                index_version=snapshot.index_version,top_k=snapshot.top_k,
                created_at=snapshot.created_at,**snapshot.payload)


@router.post("/{assessment_id}/evidence",status_code=201,responses={200:{"description":"Existing snapshot"}})
def retrieve(assessment_id: int, request: Request, response: Response,
             top_k: int = Query(3,ge=1,le=5), db: Session = Depends(session)):
    assessment = db.get(Assessment,assessment_id)
    if assessment is None:
        raise HTTPException(404,"Assessment not found")
    engine = request.app.state.retriever
    if engine is None:
        raise HTTPException(503,"Evidence index or CPU encoder unavailable. Restore files and restart.")
    entries = current(db)
    key = dict(assessment_id=assessment_id,index_version=corpus_version(engine, entries),top_k=top_k)
    statement = select(EvidenceSnapshot).filter_by(**key)
    prior = db.scalar(statement)
    if prior:
        response.status_code = 200
        return serialize(prior)
    reading = db.get(Reading,assessment.reading_id)
    machine = db.get(Machine,reading.machine_id)
    try:
        query, sensors, flags = assessment_query(machine.family,assessment)
    except (KeyError,IndexError,TypeError,ValueError) as error:
        raise HTTPException(422,"Assessment lacks supported deviation metadata") from error
    evidence = search(db,engine,entries,query,machine.family,top_k,sensors,flags)
    previous = select(Assessment, Reading.cycle).join(Reading).where(
        Reading.machine_id == machine.id, Reading.cycle <= reading.cycle
    ).order_by(Reading.cycle.desc()).limit(10)
    trend = trends(list(reversed(db.execute(previous).all())))
    payload = dict(review_policy="review-plan-v1", review_plan=review_plan(assessment, trend, evidence),reading_id=reading.id,machine_id=machine.id,cycle=reading.cycle,family=machine.family,
                   assessment_model=assessment.model_version,model_revision=REV,policy=POLICY,
                   query=query,minimum_cosine=FLOOR,status="matched" if evidence else "insufficient_evidence",
                   evidence=evidence)
    new = db.scalar(conflict_insert(db, EvidenceSnapshot).values(**key,created_at=datetime.now(timezone.utc).isoformat(),
                    payload=payload).on_conflict_do_nothing(index_elements=list(key)).returning(EvidenceSnapshot.id))
    db.commit()
    if new is None:
        response.status_code = 200
    return serialize(db.scalar(statement))


@router.get("/{assessment_id}/evidence")
def history(assessment_id: int, db: Session = Depends(session)):
    if db.get(Assessment,assessment_id) is None:
        raise HTTPException(404,"Assessment not found")
    rows = db.scalars(select(EvidenceSnapshot).filter_by(assessment_id=assessment_id).order_by(EvidenceSnapshot.id))
    return [serialize(row) for row in rows]
