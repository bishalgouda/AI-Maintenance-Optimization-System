import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from . import assessments, auth, evidence, machines, workflow
from .knowledge import Retriever
from .inference import ROOT, load_bundle
from .config import Settings
from .database import open_database, session, migrate_management
from .models import Base


def create_app(settings=None, artifact_dir=ROOT / "artifacts", evidence_root=ROOT):
    @asynccontextmanager
    async def lifespan(app):
        config = settings or Settings.load()
        config.validate()
        engine = open_database(config.database)
        try:
            Base.metadata.create_all(engine)
            migrate_management(engine)
            with Session(engine) as db:
                auth.seed(db, config)
            app.state.engine = engine
            app.state.config = config
            app.state.secret = config.secret
            app.state.dummy_hash = auth.hasher.hash(secrets.token_urlsafe(32))
            try:
                app.state.bundle = load_bundle(artifact_dir)
            except ValueError as error:
                logging.getLogger(__name__).warning("%s", error)
                app.state.bundle = None
            try:
                app.state.retriever = Retriever(evidence_root)
            except Exception as error:
                logging.getLogger(__name__).warning("Evidence assets unavailable: %s", error)
                app.state.retriever = None
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="FD001 Maintenance", version="0.5.0", lifespan=lifespan)
    app.mount("/assets", StaticFiles(directory=ROOT / "frontend"), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/dashboard/", include_in_schema=False)
    def dashboard():
        return FileResponse(ROOT / "frontend/index.html")

    app.include_router(auth.router)
    app.include_router(machines.router)
    app.include_router(assessments.router)
    app.include_router(evidence.router)
    app.include_router(workflow.router)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        # Exclude submitted passwords and non-JSON values from error responses.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]})

    @app.exception_handler(OperationalError)
    async def unavailable(request: Request, error: OperationalError):
        return JSONResponse(status_code=503, content={"detail": "Database temporarily unavailable"})

    @app.get("/api/health")
    def health(db: Session = Depends(session)):
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "reachable"}

    return app


app = create_app()
