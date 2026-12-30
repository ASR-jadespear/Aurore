from contextlib import asynccontextmanager
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import assessments, discovery, platform_directory, schemas as s
from .db import database_url, make_engine

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")


def local_demo_only(request: Request, x_aurore_demo: Annotated[str | None, Header()] = None):
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Aurore is a loopback-only demo")
    if x_aurore_demo != "local":
        raise HTTPException(403, "Local demo header required")
    if origin := request.headers.get("origin"):
        try:
            origin_url = urlsplit(origin)
            if origin_url.scheme not in ("http", "https") or origin_url.hostname not in LOOPBACK_HOSTS:
                raise ValueError
        except ValueError:
            raise HTTPException(403, "Only a local demo origin is allowed") from None


def db_session(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


DB = Annotated[Session, Depends(db_session)]
Window = Annotated[int | None, Query(ge=1, le=30)]
router = APIRouter(prefix="/api", dependencies=[Depends(local_demo_only)])


@router.post("/assessments", response_model=s.ActiveAssessment, status_code=201)
def create_assessment(body: s.StartAssessment, db: DB):
    with db.begin():
        assessment = assessments.start(db, body.patient_id)
        return assessments.question_view(db, assessment)


@router.get("/assessments/{id}/next-question", response_model=s.ActiveAssessment)
def get_question(id: UUID, db: DB, question_id: s.Key | None = None):
    return assessments.question_view(db, assessments.find_session(db, id), question_id)


@router.post("/assessments/{id}/answers", response_model=s.ActiveAssessment | s.CompletedAssessment)
def save_answer(id: UUID, body: s.SubmitAnswer, db: DB):
    with db.begin():
        return assessments.submit(db, assessments.find_session(db, id, write=True), body)


@router.get("/assessments/{id}/result", response_model=s.CompletedAssessment)
def get_result(id: UUID, db: DB):
    return assessments.completed_view(db, assessments.find_session(db, id))


@router.get("/patients/{id}/history", response_model=list[s.CompletedAssessment])
def get_history(id: s.Key, db: DB):
    return assessments.history(db, id)


@router.post("/patients/{id}/reset-demo", response_model=list[s.CompletedAssessment])
def reset_demo(id: s.Key, db: DB):
    with db.begin():
        return assessments.reset_demo(db, id)


@router.get("/doctors", response_model=s.Directory)
def get_doctors(
    db: DB, category_id: s.Key | None = None, specialty_id: s.Key | None = None,
    district: Annotated[str | None, Query(max_length=80)] = None,
    search: Annotated[str | None, Query(max_length=120)] = None, within_days: Window = None,
):
    return discovery.doctor_directory(db, category_id, specialty_id, district, search, within_days)


@router.get("/doctors/{id}/slots", response_model=list[s.Slot])
def get_slots(id: s.Key, db: DB, within_days: Window = None):
    return discovery.doctor_slots(db, id, within_days)


@router.get("/facilities", response_model=list[s.FacilityDirectoryEntry])
def get_facilities(db: DB, district: Annotated[str | None, Query(max_length=80)] = None):
    return platform_directory.list_facilities(db, district)


@router.get("/library/articles", response_model=list[s.LibraryArticle])
def get_library(
    db: DB, language: Literal["en", "bn"] = "en",
    search: Annotated[str | None, Query(max_length=120)] = None,
):
    return platform_directory.list_articles(db, language, search)


def create_app(engine: Engine | None = None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine if engine is not None else make_engine(database_url())
        try:
            yield
        finally:
            if engine is None:
                app.state.engine.dispose()

    app = FastAPI(title="Aurore v0.1 · Local demo only", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOOPBACK_HOSTS))

    @app.middleware("http")
    async def prevent_caching(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(OperationalError)
    async def database_unavailable(_request, _error):
        return JSONResponse({"detail": "The demo database is unavailable"}, status_code=503)

    app.include_router(router)
    return app


app = create_app()
