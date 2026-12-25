"""Append-only uploaded revisions. Files are processed as data and never served."""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import Boolean, Column, Integer, JSON, MetaData, String, Table, inspect, select, text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from time import perf_counter
from .observability import record, event
from .auth import admin, engineer
from .database import session
from .knowledge import FLOOR, REV, canonical, digest
from .vector_search import VectorIndexUnavailable

router = APIRouter(prefix="/api/knowledge")
MAX_BYTES = 4*1024*1024
documents = Table("knowledge_revisions", MetaData(),
    Column("code", String(64), primary_key=True), Column("revision", Integer, primary_key=True),
    Column("active", Boolean, nullable=False), Column("info", JSON, nullable=False),
    Column("passages", JSON, nullable=False), Column("vectors", JSON, nullable=False))


def exists(db):
    return inspect(db.connection()).has_table(documents.name)


def catalog(db):
    if not exists(db):
        return []
    return db.execute(select(documents.c.code, documents.c.revision, documents.c.active,
                             documents.c.info).order_by(documents.c.code, documents.c.revision.desc())).mappings().all()


def current(db):
    latest = {}
    for row in catalog(db):
        latest.setdefault(row["code"], row)
    return [row for row in latest.values() if row["active"]]


def corpus_version(engine, entries):
    return digest(canonical(["review-plan-v1", engine.version, [r["info"]["version"] for r in entries]]))


def store_vectors(conn, info, passages, vectors):
    if conn.dialect.name != "postgresql":
        return
    conn.execute(text("""INSERT INTO knowledge_vectors(index_version,position,evidence_id,embedding)
          VALUES(:version,:position,:eid,CAST(:embedding AS vector))"""),
          [{"version":info["version"],"position":i,"eid":p["evidence_id"],"embedding":json.dumps(vectors[i])}
           for i,p in enumerate(passages)])


def extract(data, filename, mime):
    suffix = Path(filename).suffix.lower()
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, "Select a nonempty file up to 4 MiB")
    try:
        if suffix == ".pdf" and mime == "application/pdf" and data.startswith(b"%PDF-"):
            result = subprocess.run([sys.executable, "-m", "app.pdf_extract"], input=data,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True,
                                    env={k:v for k,v in os.environ.items() if k.upper() in
                                         {"PATH","SYSTEMROOT","WINDIR","TMPDIR","TMP","TEMP","LANG","LD_LIBRARY_PATH"}})
            pages = json.loads(result.stdout)
        elif suffix == ".txt" and mime == "text/plain" and not data.startswith(b"%PDF-"):
            pages = [data.decode("utf-8-sig")]
        else:
            raise HTTPException(415, "Use a PDF or UTF-8 .txt file with matching content type")
    except (UnicodeError, ValueError, subprocess.SubprocessError):
        raise HTTPException(422, "Unreadable, encrypted, oversized or invalid document") from None
    if sum(map(len,pages)) > 180000 or any(re.search(r"[\x00-\x08\x0e-\x1f]",p) for p in pages):
        raise HTTPException(422, "Invalid text or more than 180,000 characters")
    chunks = []
    for number, page in enumerate(pages,1):
        words = page.split()
        for start in range(0,len(words),72):
            excerpt = " ".join(words[start:start+72])
            if len(excerpt)>2000 or len(chunks)>=400:
                raise HTTPException(422, "Document exceeds chunk limits")
            chunks.append((number, excerpt))
    if not chunks:
        raise HTTPException(422, "No extractable text. Supply a text PDF or UTF-8 file.")
    return chunks


def retriever(request):
    value = request.app.state.retriever
    if value is None:
        raise HTTPException(503, "Knowledge encoder unavailable")
    return value


def publish(db, engine, actor_id, code, title, kind, filename, data, mime):
    chunks = extract(data,filename,mime)
    title = title.strip()
    if not title or not title.isprintable() or not re.fullmatch(r"[A-Z0-9_-]{1,48}",code):
        raise HTTPException(422, "Enter a title and an uppercase document code")
    code = "UPLOAD-"+code
    texts = [title+". "+chunk for page,chunk in chunks]
    vectors = np.vstack([engine.encoder.encode(texts[i:i+16]) for i in range(0,len(texts),16)]).tolist()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    else:
        db.execute(text("SELECT pg_advisory_xact_lock(91800011)"))
    documents.create(db.connection(), checkfirst=True)
    prior = db.execute(select(documents.c.revision, documents.c.info, documents.c.active)
                       .where(documents.c.code==code).order_by(documents.c.revision.desc()).limit(1)).first()
    fingerprint = digest(canonical([code,title,kind,filename,digest(data),engine.version]))
    if prior and prior.active and prior.info["fingerprint"] == fingerprint:
        return prior.info
    revision = prior.revision + 1 if prior else 1
    version = digest(canonical([fingerprint,revision]))
    stamp = datetime.now(timezone.utc).isoformat()
    info = dict(id=code, title=title, kind=kind, filename=filename, revision=revision, version=version,
                sha256=digest(data), fingerprint=fingerprint, uploaded_at=stamp, uploaded_by=actor_id,
                encoder=engine.encoder.fingerprint, model_revision=REV, chunks=len(chunks), equipment_family="FD001")
    passages = []
    for index,(page,excerpt) in enumerate(chunks,1):
        passages.append(dict(id=code, title=title, equipment_family="FD001", sensors=[], topic="general",
            revision=str(revision), revised=stamp[:10], authority="Untrusted uploaded reference",
            evidence_id=f"{code}/r{revision}/p{page}.{index}", excerpt=excerpt,
            sources=[dict(title=f"{filename} · page {page} · {kind}",url=f"project:{code}/{revision}")],
            uploaded=True, sha256=info["sha256"]))
    db.execute(documents.insert().values(code=code,revision=revision,active=True,info=info,
                                         passages=passages,vectors=vectors))
    store_vectors(db.connection(),info,passages,vectors)
    record(db, actor_id, "document.publish", version)
    db.commit()
    return info


@router.put("/documents/{code}")
async def upload(code: str, request: Request, title: str = Query(min_length=1,max_length=120),
                 filename: str = Query(min_length=1,max_length=160),
                 kind: Literal["manual","sop","troubleshooting"]="manual",
                 actor=Depends(admin), db: Session=Depends(session)):
    if not re.fullmatch(r"[A-Z0-9_-]{1,48}",code) or not title.strip() or not title.isprintable():
        raise HTTPException(422, "Invalid document code or title")
    if "/" in filename or "\\" in filename or not filename.isprintable():
        raise HTTPException(422,"Invalid filename")
    size = request.headers.get("content-length")
    if size and (not size.isdecimal() or len(size)>10 or int(size)>MAX_BYTES):
        raise HTTPException(413, "Invalid or excessive upload length")
    data = bytearray()
    async for part in request.stream():
        if len(data)+len(part)>MAX_BYTES:
            raise HTTPException(413,"Upload exceeds 4 MiB")
        data.extend(part)
    mime = request.headers.get("content-type","").split(";")[0].lower()
    return await run_in_threadpool(publish,db,retriever(request),actor.id,code,title,kind,filename,bytes(data),mime)


@router.get("/documents", dependencies=[Depends(engineer)])
def listing(db: Session=Depends(session)):
    seen = set()
    results = []
    for row in catalog(db):
        state = "superseded" if row.code in seen else "active" if row.active else "archived"
        results.append(dict(**row.info,state=state))
        seen.add(row.code)
    return results


@router.delete("/documents/{code}/{revision}", dependencies=[Depends(admin)])
def archive(code: str, revision: int, db: Session=Depends(session), actor=Depends(admin)):
    if not exists(db):
        raise HTTPException(404,"Document not found")
    result = db.execute(documents.update().where(documents.c.code==code,
                        documents.c.revision==revision).values(active=False))
    if not result.rowcount:
        raise HTTPException(404,"Revision not found")
    info = db.scalar(select(documents.c.info).where(documents.c.code==code, documents.c.revision==revision))
    record(db, actor.id, "document.archive", info["version"])
    db.commit()
    return {"archived":True}


def search(db, engine, entries, query, family="FD001", k=3, sensors=None, flags=None):
    started = perf_counter()
    try:
        hits = engine.search(query,family,k,sensors,flags,db=db)
        if entries and family=="FD001":
            vector = engine.encoder.encode([query])[0]
            for entry in entries:
                info = entry.info
                if info["encoder"]!=engine.encoder.fingerprint or info["model_revision"]!=REV:
                    raise VectorIndexUnavailable()
                columns = [documents.c.passages]
                if not engine.ranking:
                    columns.append(documents.c.vectors)
                row = db.execute(select(*columns).where(documents.c.code==entry.code,
                                 documents.c.revision==entry.revision)).mappings().one()
                if engine.ranking:
                    ranked = engine.ranking.rank(info["version"],list(range(len(row.passages))),vector,db)
                else:
                    ranked = enumerate(np.asarray(row.vectors,dtype=np.float32) @ vector)
                best = min(ranked,key=lambda pair:(-pair[1],row.passages[pair[0]]["evidence_id"]))
                if best[1]>=FLOOR:
                    hits.append(dict(**row.passages[best[0]],similarity=float(best[1])))
        ranked_hits = sorted(hits,key=lambda hit:(-hit["similarity"],hit["evidence_id"]))[:k]
        event("rag.search", started=started, status="matched" if ranked_hits else "insufficient", count=len(ranked_hits))
        return ranked_hits
    except VectorIndexUnavailable:
        event("rag.search",started=started,status="unavailable")
        raise HTTPException(503,"Evidence index unavailable; check storage health") from None


@router.get("/search", dependencies=[Depends(engineer)])
def semantic_search(request: Request, q: str=Query(min_length=2,max_length=500),
                    top_k: int=Query(3,ge=1,le=5), db: Session=Depends(session)):
    if len(q.strip())<2:
        raise HTTPException(422,"Enter search terms")
    engine = retriever(request)
    entries = current(db)
    hits = search(db,engine,entries,q.strip(),k=top_k)
    return dict(query=q.strip(),index_version=corpus_version(engine,entries),minimum_cosine=FLOOR,
                status="matched" if hits else "insufficient_evidence",evidence=hits)
