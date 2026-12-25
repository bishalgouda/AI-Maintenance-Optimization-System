"""Allowlisted events. Never serialize requests, exceptions, query strings or responses."""
import json
import logging
import secrets
from contextvars import ContextVar
from datetime import datetime, timezone
from time import perf_counter

from sqlalchemy import Column, Integer, MetaData, String, Table, inspect, select, text
from starlette.responses import JSONResponse

request_id = ContextVar("request_id", default=None)
logger = logging.getLogger("maintenance")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False

audit = Table("admin_audit", MetaData(),
              Column("id", Integer, primary_key=True),
              Column("occurred_at", String, nullable=False),
              Column("actor_id", Integer),
              Column("action", String, nullable=False),
              Column("target", String, nullable=False),
              Column("request_id", String))


def now():
    return datetime.now(timezone.utc).isoformat()


def event(name, *, started=None, status=None, count=None, route=None, method=None, actor_id=None):
    fields = dict(time=now(), event=name, request_id=request_id.get(), status=status,
                  count=count, route=route, method=method, actor_id=actor_id)
    if started is not None:
        fields["duration_ms"] = round((perf_counter()-started)*1000, 2)
    logger.info(json.dumps({k:v for k,v in fields.items() if v is not None}, separators=(",",":")))


def record(db, actor_id, action, target):
    """Call within the same transaction as the change being audited."""
    conn = db.connection()
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(91800012)"))
    audit.create(conn, checkfirst=True)
    db.execute(audit.insert().values(occurred_at=now(), actor_id=actor_id, action=action,
                                     target=str(target), request_id=request_id.get()))


def history(db, before, limit):
    if not inspect(db.connection()).has_table(audit.name):
        return []
    query = select(audit).order_by(audit.c.id.desc()).limit(limit)
    if before:
        query = query.where(audit.c.id < before)
    return [dict(row) for row in db.execute(query).mappings()]


async def observe(request, call_next):
    started = perf_counter()
    token = request_id.set(secrets.token_hex(16))
    try:
        try:
            if getattr(request.app.state,"hosted",False) and request.method in {"PUT","POST","PATCH"}:
                length=request.headers.get("content-length","0" if "transfer-encoding" not in request.headers else "")
                limit=4194304 if request.url.path.startswith("/api/knowledge/documents/") else 65536
                if not length.isdecimal() or len(length)>10 or int(length)>limit:
                    response=JSONResponse({"detail":"Missing or excessive Content-Length"},status_code=413)
                elif request.url.path.rstrip("/") in {"/api/auth/login","/api/auth/users"} or request.url.path.startswith("/api/knowledge/documents/"):
                    if getattr(request.app.state,"busy",False):
                        response=JSONResponse({"detail":"Please retry shortly"},status_code=429,headers={"Retry-After":"3"})
                    else:
                        request.app.state.busy=True
                        try:
                            response=await call_next(request)
                        finally:
                            request.app.state.busy=False
                else:
                    response=await call_next(request)
            else:
                response = await call_next(request)
        except Exception:
            response = JSONResponse({"detail":"Internal server error"}, status_code=500)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        method = request.method if request.method in {"GET","POST","PATCH","PUT","DELETE","HEAD","OPTIONS"} else "OTHER"
        event("api.error" if response.status_code >= 400 else "api.request", started=started,
              route=route, method=method, status=response.status_code,
              actor_id=getattr(request.state,"actor_id",None))
        if getattr(request.app.state,"hosted",False):
            response.headers["Strict-Transport-Security"]="max-age=31536000"
            response.headers["X-Frame-Options"]="DENY"
            response.headers["Content-Security-Policy"]="frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
        response.headers["X-Request-ID"] = request_id.get()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        request_id.reset(token)
