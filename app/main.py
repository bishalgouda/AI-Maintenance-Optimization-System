import os
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from . import documents, assessments, auth, evidence, machines, workflow
from .knowledge import Retriever
from .observability import observe
from .security import LoginLimiter
from .inference import ROOT, load_bundle
from .config import Settings
from .database import open_database, session, initialize_schema


def create_app(settings=None, artifact_dir=ROOT / "artifacts", evidence_root=ROOT):
    production = settings.hosted if settings else bool(os.getenv("APP_ENV")=="production" or
        os.getenv("RENDER")=="true" or os.getenv("DATABASE_URL"))
    @asynccontextmanager
    async def lifespan(app):
        # Default access and SDK logs can contain raw URLs, credentials or document queries.
        for name in ("uvicorn.access", "httpx", "httpcore", "google_genai", "google.genai"):
            logging.getLogger(name).setLevel(logging.CRITICAL + 1)
        app.state.login_limiter = LoginLimiter()
        config = settings or Settings.load()
        config.validate()
        if config.hosted:
            from .hosted import check_cpu, provision
            check_cpu()
        engine = open_database(config.database_target)
        try:
            initialize_schema(engine)
            if not config.hosted:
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
                retriever = Retriever(evidence_root)
                if engine.dialect.name == "postgresql":
                    from .vector_search import PostgresRanking
                    retriever.ranking = PostgresRanking(engine, retriever)
                app.state.retriever = retriever
            except Exception as error:
                logging.getLogger(__name__).warning("Evidence assets unavailable (%s)", type(error).__name__)
                app.state.retriever = None
            if config.hosted:
                if app.state.bundle is None or app.state.retriever is None:
                    raise RuntimeError("Check release assets and vector extension")
                provision(engine,app.state.bundle,config)
        except Exception:
            engine.dispose()
            if config.hosted:
                raise RuntimeError("Hosted initialization failed. Check database TLS, vector, artifacts and bootstrap settings.") from None
            raise
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="FD001 Maintenance", version="0.12.0", lifespan=lifespan, openapi_url=None if production else "/openapi.json")
    app.state.hosted = production
    app.middleware("http")(observe)
    app.mount("/assets", StaticFiles(directory=ROOT / "frontend"), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/dashboard/", include_in_schema=False)
    def dashboard():
        return FileResponse(ROOT / "frontend/index.html")

    app.include_router(documents.router)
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

    @app.get("/api/health/storage")
    def storage(request: Request, db: Session = Depends(session)):
        backend = db.get_bind().dialect.name
        try:
            db.execute(text("SELECT 1"))
            revision = (db.scalar(text("SELECT version FROM maintenance_schema WHERE singleton=1"))
                        if backend == "postgresql" else db.scalar(text("PRAGMA user_version")))
            retriever = request.app.state.retriever
            vector = None
            if backend == "postgresql":
                vector = db.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
            ready = revision == 9 and retriever is not None
            if backend == "postgresql":
                ready = ready and bool(vector) and retriever.ranking.ready(db, retriever)
                for entry in documents.current(db):
                    size = db.scalar(text("SELECT count(*) FROM knowledge_vectors WHERE index_version=:v"),
                                     {"v": entry.info["version"]})
                    ready = ready and size == entry.info["chunks"]
        except SQLAlchemyError:
            raise HTTPException(503, "Database or retrieval schema unavailable") from None
        if production:
            return JSONResponse(status_code=200 if ready else 503,content={"retrieval_ready":bool(ready)})
        return JSONResponse(status_code=200 if ready else 503, content=dict(
            backend=backend, schema_revision=revision, retrieval_ready=bool(ready),
            retrieval_backend="pgvector" if backend=="postgresql" else "numpy", vector_version=vector))

    @app.get("/api/live")
    def live():
        return {"status":"alive"}

    @app.get("/api/ready")
    def ready(request: Request, db: Session = Depends(session)):
        diagnostics = storage(request, db)
        if diagnostics.status_code != 200 or request.app.state.bundle is None:
            raise HTTPException(503, "Storage or model assets unavailable")
        return {"status":"ready"}

    return app


app = create_app()
