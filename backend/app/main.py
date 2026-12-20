import logging
import re
from uuid import uuid4

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.logging_config import configure_logging, request_id_ctx
from app.routers import (
    analytics,
    assistant,
    audit,
    auth,
    catalogue,
    credentials,
    dashboard,
    data_engineering,
    leave,
    notifications,
    policies,
    risk_radar,
    schedules,
    staff,
    timesheets,
)
from app.services.storage import check_storage_readiness

settings = get_settings()
configure_logging(settings.log_level)
settings.validate_runtime_security()
logger = logging.getLogger("staffline.app")

app = FastAPI(
    title="Staffline API",
    description="Workforce operations API for staff profiles, credential catalogue, verification lifecycle, readiness, and audit trail.",
    version="0.1.0",
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled application error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal error occurred."},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    raw_id = request.headers.get("X-Request-ID", "")
    request_id = raw_id if _SAFE_REQ_ID_RE.match(raw_id) else uuid4().hex
    token = request_id_ctx.set(request_id)
    try:
        response = await call_next(request)
        response.headers.setdefault("X-Request-ID", request_id)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=()")
        return response
    finally:
        request_id_ctx.reset(token)


app.include_router(auth.router)
app.include_router(staff.router)
app.include_router(catalogue.router)
app.include_router(credentials.router)
app.include_router(audit.router)
app.include_router(policies.router)
app.include_router(schedules.router)
app.include_router(leave.router)
app.include_router(timesheets.router)
app.include_router(notifications.router)
app.include_router(dashboard.router)
app.include_router(assistant.router)
app.include_router(data_engineering.router)
app.include_router(analytics.router)
app.include_router(risk_radar.router)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", tags=["Health"])
def readiness_check(db: Session = Depends(get_db)) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.warning("Readiness check failed: database unreachable.")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "database": "error"},
        )
    storage_status = check_storage_readiness()
    overall = "ready" if storage_status == "ok" else "degraded"
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": overall,
            "database": "ok",
            "storage_backend": settings.storage_backend,
            "storage": storage_status,
        },
    )
