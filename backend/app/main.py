import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import rate_limit
from app.api.applications import router as applications_router
from app.api.assistant import router as assistant_router
from app.api.auth import router as auth_router
from app.api.capture import router as capture_router
from app.api.contacts import router as contacts_router
from app.api.ecosystem import router as ecosystem_router
from app.api.flow import router as flow_router
from app.api.gmail import router as gmail_router
from app.api.housing import router as housing_router
from app.api.intelligence import router as intelligence_router
from app.api.internal import router as internal_router
from app.api.interviews import router as interviews_router
from app.api.jobs import router as jobs_router
from app.api.notifications import router as notifications_router
from app.api.outcomes import router as outcomes_router
from app.api.referrals import router as referrals_router
from app.api.resumes import router as resumes_router
from app.api.stay_score import router as stay_score_router
from app.api.sync import router as sync_router
from app.api.tokens import router as tokens_router
from app.api.truth import router as truth_router
from app.api.whatsapp import router as whatsapp_router
from app.database import Base, SessionLocal, engine
from app.services import job_scheduler

# Uvicorn only configures its own loggers; without this, app-level INFO logs (such as
# job refresh results) never reach the platform's log stream.
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Migrations own the schema in production; create_all is a local-dev
    # convenience. If the database is unreachable the process must still
    # start so /health can report the problem instead of the whole service
    # hanging with no response at all.
    # In-process rate-limit budgets start empty on a fresh process; make
    # that explicit so a restart (or a new test client) never inherits
    # another run's counters.
    rate_limit.reset_all()
    try:
        Base.metadata.create_all(bind=engine)
    except Exception:
        logging.getLogger(__name__).exception(
            "Database unreachable at startup; API routes will fail until it recovers"
        )
    stop_refresh = job_scheduler.start(SessionLocal)
    yield
    if stop_refresh is not None:
        stop_refresh.set()


app = FastAPI(title="OfferFlow API", lifespan=lifespan)

# Tolerate the way people actually paste this in a dashboard: spaces after
# commas and a trailing slash on an origin (browsers send Origin without
# one, so "https://app.example.com/" would never match and CORS would fail
# silently).
cors_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    # Only what the frontend and extension actually use. The extension sends
    # Authorization (personal access token); the web app relies on the
    # session cookie, which needs no custom header.
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

IS_PRODUCTION = os.getenv("ENV", "development") == "production"

# Sent on every response, including errors. The API serves JSON only, so it
# never needs to be framed, sniffed as HTML, or granted device permissions.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
}
if IS_PRODUCTION:
    # HSTS only over HTTPS in production; sending it from a plain-HTTP dev
    # server would pin localhost to HTTPS in the developer's browser.
    SECURITY_HEADERS["Strict-Transport-Security"] = "max-age=31536000"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Log the real error server-side; return a generic message so stack
    # traces, SQL, and file paths never reach the client. (Starlette runs
    # this handler outside the middleware stack, so the security headers
    # are attached here explicitly.)
    logging.getLogger(__name__).exception(
        "Unhandled error on %s %s", request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong. Please try again."},
        headers=SECURITY_HEADERS,
    )


app.include_router(auth_router)
app.include_router(applications_router)
app.include_router(resumes_router)
app.include_router(contacts_router)
app.include_router(interviews_router)
app.include_router(assistant_router)
app.include_router(capture_router)
app.include_router(sync_router)
app.include_router(gmail_router)
app.include_router(tokens_router)
app.include_router(jobs_router)
app.include_router(internal_router)
app.include_router(referrals_router)
app.include_router(truth_router)
app.include_router(intelligence_router)
app.include_router(stay_score_router)
app.include_router(housing_router)
app.include_router(ecosystem_router)
app.include_router(flow_router)
app.include_router(outcomes_router)
app.include_router(notifications_router)
app.include_router(whatsapp_router)


@app.get("/")
def root():
    return {"message": "OfferFlow API is running"}


@app.get("/health")
def health():
    """Liveness probe for Render: answers without touching the database,
    so a dead database shows up as a responding-but-degraded service
    instead of a silent timeout. /health/db checks the database itself."""
    return {"status": "ok"}


@app.get("/health/db")
def health_db():
    from fastapi.responses import JSONResponse
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "database unreachable"})
    return {"status": "ok"}
