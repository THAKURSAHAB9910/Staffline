import logging

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.logging_config import configure_logging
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
    schedules,
    staff,
    timesheets,
)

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


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}
