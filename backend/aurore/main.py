from contextlib import asynccontextmanager
import json
import logging
import os
import time
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import appointments, assessments, discovery, intake, platform_directory, schemas as s
from .db import database_url, make_engine
from .inference import InferenceClient
from .v2_api import auth_router, v2_router
from .voice import ASRClient

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
logger = logging.getLogger("aurore.api")


def _allowed_hosts() -> list[str]:
    extra = os.getenv("AURORE_ALLOWED_HOSTS", "").strip()
    if not extra:
        return list(LOOPBACK_HOSTS)
    parsed = [item.strip() for item in extra.split(",") if item.strip()]
    return list(dict.fromkeys([*LOOPBACK_HOSTS, *parsed]))


def _trusted_proxy_ips() -> set[str]:
    raw = os.getenv("AURORE_TRUSTED_PROXIES", "").strip()
    return {item.strip() for item in raw.split(",") if item.strip()}


def local_demo_only(request: Request, x_aurore_demo: Annotated[str | None, Header()] = None):
    client_host = request.client.host if request.client else None
    trusted_proxies = _trusted_proxy_ips()
    if client_host not in ("127.0.0.1", "::1") and "*" not in trusted_proxies and client_host not in trusted_proxies:
        raise HTTPException(403, "Aurore is a loopback-only demo")
    if x_aurore_demo != "local":
        raise HTTPException(403, "Local demo header required")
    allowed_origins = set(_allowed_hosts())
    if origin := request.headers.get("origin"):
        try:
            origin_url = urlsplit(origin)
            if origin_url.scheme not in ("http", "https") or (
                "*" not in allowed_origins and origin_url.hostname not in allowed_origins
            ):
                raise ValueError
        except ValueError:
            raise HTTPException(403, "Only a local demo origin is allowed") from None


def db_session(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


def get_inference_client(request: Request) -> InferenceClient:
    return request.app.state.inference_client


def get_asr_client(request: Request) -> ASRClient:
    return request.app.state.asr_client


DB = Annotated[Session, Depends(db_session)]
InferenceDep = Annotated[InferenceClient, Depends(get_inference_client)]
ASRDep = Annotated[ASRClient, Depends(get_asr_client)]
Window = Annotated[int | None, Query(ge=1, le=30)]
router = APIRouter(prefix="/api", dependencies=[Depends(local_demo_only)])


@router.get("/ai/status", response_model=s.AiStatus)
def get_ai_status(inference_client: InferenceDep, asr_client: ASRDep):
    return s.AiStatus(
        medgemma_configured=inference_client.configured,
        medgemma_model=inference_client.config.model if inference_client.configured else None,
        medgemma_circuit_open=inference_client.circuit_breaker.is_open(),
        asr_configured=asr_client.configured,
        asr_circuit_open=asr_client.circuit_breaker.is_open(),
    )


@router.get("/ai/probe", response_model=s.AiProbeResponse)
def probe_ai_endpoints(inference_client: InferenceDep, asr_client: ASRDep):
    from datetime import UTC, datetime
    mg_ok, mg_detail = inference_client.probe_health()
    asr_ok, asr_detail = asr_client.probe_health()
    return s.AiProbeResponse(
        medgemma_reachable=mg_ok,
        medgemma_detail=mg_detail,
        asr_reachable=asr_ok,
        asr_detail=asr_detail,
        checked_at=datetime.now(UTC),
    )


@router.post("/voice/transcribe", response_model=s.VoiceTranscribeResponse)
def transcribe_voice(
    asr_client: ASRDep,
    file: Annotated[UploadFile, File(...)],
    language: Annotated[str | None, Form()] = None,
):
    payload = file.file.read(asr_client.config.max_bytes + 1)
    if len(payload) > asr_client.config.max_bytes:
        raise HTTPException(413, f"Audio clip exceeds the {asr_client.config.max_bytes // (1024 * 1024)} MB limit.")
    return asr_client.transcribe(
        audio_bytes=payload,
        filename=file.filename or "recording.webm",
        content_type=file.content_type,
        language=language,
    )


@router.post("/intake/analyze", response_model=s.ClarifyingIntakeResponse | s.CompletedIntakeResponse)
def analyze_symptom_intake(body: s.SymptomIntakeRequest, db: DB, inference_client: InferenceDep):
    with db.begin():
        return intake.analyze_symptoms(db, body, inference_client)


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


@router.post("/appointments", response_model=s.AppointmentView, status_code=201)
def create_appointment(body: s.BookAppointmentRequest, db: DB):
    with db.begin():
        return appointments.reserve_appointment(db, body)


@router.get("/patients/{id}/appointments", response_model=list[s.AppointmentView])
def get_patient_appointments(id: s.Key, db: DB):
    return appointments.list_appointments(db, id)


@router.post("/appointments/{id}/cancel", response_model=s.AppointmentView)
def cancel_patient_appointment(id: UUID, db: DB):
    with db.begin():
        return appointments.cancel_appointment(db, id)


def create_app(
    engine: Engine | None = None,
    *,
    inference_client: InferenceClient | None = None,
    asr_client: ASRClient | None = None,
):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine if engine is not None else make_engine(database_url())
        app.state.inference_client = inference_client if inference_client is not None else InferenceClient()
        app.state.asr_client = asr_client if asr_client is not None else ASRClient()
        try:
            yield
        finally:
            if engine is None:
                app.state.engine.dispose()

    app = FastAPI(title="Aurore v0.1+ · Feature 1 Local Demo", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts())

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(request: Request):
        try:
            with request.app.state.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return {"status": "ok", "database": "reachable"}
        except Exception:
            return JSONResponse({"status": "unavailable", "database": "unreachable"}, status_code=503)

    @app.middleware("http")
    async def request_context_and_headers(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid4())
        started = time.perf_counter()
        response = await call_next(request)
        latency_ms = max(0, round((time.perf_counter() - started) * 1000, 2))
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request_id
        logger.info(
            json.dumps({
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "latency_ms": latency_ms,
            })
        )
        return response

    @app.exception_handler(OperationalError)
    async def database_unavailable(_request, _error):
        return JSONResponse({"detail": "The demo database is unavailable"}, status_code=503)

    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(v2_router)
    return app


app = create_app()
