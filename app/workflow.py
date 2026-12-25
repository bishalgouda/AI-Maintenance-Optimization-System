import json
from datetime import datetime, timezone
from threading import Lock
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import ConfigDict, Field
from .schemas import Payload
from sqlalchemy import select,update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import engineer
from .database import session
from .generation import PROMPT_VERSION,compose
from .machines import lookup
from .models import (ActionRequest,Assessment,EvidenceSnapshot,Machine,MaintenanceRecord,Reading,
                     Recommendation,RecommendationReview,User)

router=APIRouter(prefix="/api",dependencies=[Depends(engineer)])
generation_lock=Lock()  # Single-process demo; DB constraint also covers other workers.


class Input(Payload):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)


class Review(Input):
    decision: Literal["approved","rejected"]
    comment: str=Field(min_length=1,max_length=1500)


class Action(Input):
    kind: Literal["inspection","preventive","corrective"]
    action: str=Field(min_length=1,max_length=1500)


def now():
    return datetime.now(timezone.utc).isoformat()


def get(db,model,key):
    value=db.get(model,key)
    if value is None:
        raise HTTPException(404,"Record not found")
    return value


def view(db,review):
    rec=get(db,Recommendation,review.recommendation_id)
    return dict(id=rec.id,assessment_id=rec.assessment_id,snapshot_id=review.snapshot_id,mode=rec.mode,
                requested_model=review.requested_model,provider_version=review.provider_version,
                prompt_version=review.prompt_version,created_at=review.created_at,status=review.status,
                reviewer_id=review.reviewer_id,review_comment=review.comment,reviewed_at=review.reviewed_at,
                report=json.loads(rec.body))


@router.post("/assessments/{aid}/evidence/{sid}/recommendation",status_code=201)
def create(aid:int,sid:int,request:Request,response:Response,db:Session=Depends(session)):
    with generation_lock:
        snapshot=get(db,EvidenceSnapshot,sid)
        if snapshot.assessment_id!=aid:
            raise HTTPException(404,"Snapshot does not belong to this assessment")
        stmt=select(RecommendationReview).filter_by(snapshot_id=sid)
        existing=db.scalar(stmt)
        if existing:
            response.status_code=200
            return view(db,existing)
        assessment=get(db,Assessment,aid)
        reading=get(db,Reading,assessment.reading_id)
        machine=get(db,Machine,reading.machine_id)
        config=request.app.state.config
        mode,version,result=compose(config,machine,reading,assessment,snapshot)
        rec=Recommendation(assessment_id=aid,mode=mode,evidence=result["supporting_evidence_ids"],
                           body=json.dumps(result))
        db.add(rec)
        db.flush()
        review=RecommendationReview(recommendation_id=rec.id,snapshot_id=sid,created_at=now(),
            prompt_version=PROMPT_VERSION,requested_model=config.gemini_model,provider_version=version)
        db.add(review)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            review=db.scalar(stmt)
            if review is None:
                raise
            response.status_code=200
        return view(db,review)


@router.get("/recommendations/{rid}")
def retrieve(rid:int,db:Session=Depends(session)):
    return view(db,get(db,RecommendationReview,rid))


@router.get("/machines/{mid}/recommendations")
def recommendations(mid:int,after_id:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=500),db:Session=Depends(session)):
    lookup(db,mid)
    stmt=(select(RecommendationReview).join(Recommendation).join(Assessment).join(Reading)
          .where(Reading.machine_id==mid,Recommendation.id>after_id).order_by(Recommendation.id).limit(limit))
    return [view(db,r) for r in db.scalars(stmt)]


@router.put("/recommendations/{rid}/review")
def review_case(rid:int,body:Review,user:User=Depends(engineer),db:Session=Depends(session)):
    result=db.execute(update(RecommendationReview).where(RecommendationReview.recommendation_id==rid,
        RecommendationReview.status=="pending").values(status=body.decision,reviewer_id=user.id,
        reviewed_at=now(),comment=body.comment))
    db.commit()
    review=get(db,RecommendationReview,rid)
    if not result.rowcount and (review.status,review.comment,review.reviewer_id)!=(body.decision,body.comment,user.id):
        raise HTTPException(409,"A final review already exists")
    return view(db,review)


def action_view(record):
    return {key:getattr(record,key) for key in ("id","recommendation_id","technician_id","kind","action","status","recorded_at")}


@router.put("/recommendations/{rid}/actions/{request_id}",status_code=201)
def record_action(rid:int,request_id:UUID,body:Action,response:Response,user:User=Depends(engineer),db:Session=Depends(session)):
    review=get(db,RecommendationReview,rid)
    if review.status!="approved":
        raise HTTPException(409,"An approved educational review is required")
    key=str(request_id)
    receipt=db.get(ActionRequest,key)
    if receipt is None:
        record=MaintenanceRecord(recommendation_id=rid,technician_id=user.id,action=body.action,kind=body.kind,
                                 status="recorded",recorded_at=now())
        db.add(record)
        db.flush()
        db.add(ActionRequest(request_id=key,record_id=record.id))
        try:
            db.commit()
            return action_view(record)
        except IntegrityError:
            db.rollback()
            receipt=get(db,ActionRequest,key)
    record=get(db,MaintenanceRecord,receipt.record_id)
    if (record.recommendation_id,record.technician_id,record.action,record.kind)!=(rid,user.id,body.action,body.kind):
        raise HTTPException(409,"Request ID already used with different action data")
    response.status_code=200
    return action_view(record)


@router.get("/machines/{mid}/maintenance")
def maintenance(mid:int,after_id:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=500),db:Session=Depends(session)):
    lookup(db,mid)
    stmt=(select(MaintenanceRecord).join(Recommendation).join(Assessment).join(Reading)
          .where(Reading.machine_id==mid,MaintenanceRecord.id>after_id).order_by(MaintenanceRecord.id).limit(limit))
    return [action_view(r) for r in db.scalars(stmt)]
