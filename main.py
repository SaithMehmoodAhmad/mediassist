# main.py — MediAssist FastAPI application

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import (
    FastAPI,
    Depends,
    Request,
    WebSocket,
    WebSocketDisconnect,
    Query,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import text
from sqlalchemy.orm import Session

from database import engine, get_db
import models

from routers import admin_router, patients, records, auth, ai

from middleware.logging import RequestLoggingMiddleware
from middleware.validation import RequestValidationMiddleware

from auth.jwt import decode_access_token
from config import get_settings

# --------------------------------------------------
# Settings and logging
# --------------------------------------------------

settings = get_settings()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger("mediassist")


# --------------------------------------------------
# Application lifespan
# --------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application startup and shutdown.

    In development/testing, create missing database tables.
    In production, use Alembic migrations instead.
    """

    environment = getattr(settings, "environment", "development")

    if environment != "production":
        models.Base.metadata.create_all(bind=engine)
        logger.info("Database tables checked/created for %s", environment)

    logger.info(
        "Starting %s %s (%s)",
        settings.app_name,
        settings.version,
        environment,
    )

    yield

    logger.info("MediAssist API shutting down")


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

enable_docs = getattr(settings, "enable_docs", True)

app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    debug=settings.debug,
    lifespan=lifespan,
    docs_url="/docs" if enable_docs else None,
    openapi_url="/openapi.json" if enable_docs else None,
    redoc_url=None,
)


# --------------------------------------------------
# Middleware
# --------------------------------------------------

app.add_middleware(RequestLoggingMiddleware)

app.add_middleware(RequestValidationMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
    ],
    allow_headers=[
        "Authorization",
        "Content-Type",
    ],
)


# --------------------------------------------------
# Static files
# --------------------------------------------------

# Ensure the uploads directory exists before mounting it.
os.makedirs("uploads", exist_ok=True)

app.mount(
    "/files",
    StaticFiles(directory="uploads"),
    name="static_files",
)


# --------------------------------------------------
# API routers
# --------------------------------------------------

API = "/api/v1"

app.include_router(ai.router, prefix=API)
app.include_router(admin_router.admin_router, prefix=API)
app.include_router(patients.router, prefix=API)
app.include_router(records.router, prefix=API)
app.include_router(auth.router, prefix=API)


# --------------------------------------------------
# Global exception handler
# --------------------------------------------------


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    """
    Log full exception details internally.
    Return a generic error message to the client.
    """

    logger.exception(
        "Unhandled error on %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


# --------------------------------------------------
# Root endpoint
# --------------------------------------------------


@app.get("/", tags=["root"])
def root():
    return {
        "app": settings.app_name,
        "version": settings.version,
        "status": "running",
        "docs": "/docs" if enable_docs else "disabled",
        "api_prefix": API,
        "auth": f"POST {API}/auth/login",
    }


# --------------------------------------------------
# Health checks
# --------------------------------------------------


@app.get(f"{API}/health/live", tags=["health"])
def live():
    """
    Liveness check:
    Confirms that the API process is running.
    Does not access the database.
    """

    return {"status": "alive"}


@app.get(f"{API}/health/ready", tags=["health"])
def ready(db: Session = Depends(get_db)):
    """
    Readiness check:
    Confirms that the API can communicate with PostgreSQL.
    """

    try:
        db.execute(text("SELECT 1"))

        return {
            "status": "ready",
            "database": "ok",
        }

    except Exception:
        logger.exception("Readiness check failed: database")

        return JSONResponse(
            status_code=503,
            content={
                "status": "not ready",
                "database": "fail",
            },
        )


# Keep your old health endpoint working.
@app.get("/health/", tags=["health"])
def health_check(db: Session = Depends(get_db)):
    """
    Legacy health endpoint.
    """

    try:
        db.execute(text("SELECT 1"))

        return {
            "status": "healthy",
            "database": "connected",
        }

    except Exception:
        logger.exception("Legacy health check failed")

        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": "error",
            },
        )


# --------------------------------------------------
# WebSocket notifications
# --------------------------------------------------


@app.websocket("/ws/notifications/")
async def websocket_notifications(
    websocket: WebSocket,
    token: str = Query(...),
):
    """
    WebSocket notifications.
    Authentication token is passed as a query parameter.
    """

    # Validate access token before accepting the connection.
    payload = decode_access_token(token)

    if not payload:
        await websocket.close(code=4001)
        return

    username = payload.get("sub")

    await websocket.accept()

    try:
        await websocket.send_json(
            {
                "type": "connected",
                "message": f"Welcome, {username}!",
            }
        )

        while True:
            data = await websocket.receive_text()

            # Add your notification/message handling here.
            logger.info("WebSocket message received from %s", username)

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected: %s", username)
