"""FastAPI application entrypoint for AI VoiceGuard."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from src import __version__
from src.api.deps import ingestion_service
from src.api.middleware.logging_middleware import RequestLoggingMiddleware
from src.api.routes import audit, calls, invariants, monitoring, reviews, violations
from src.config import configure_logging, get_settings, log_event
from src.database.db import create_tables, init_engine, session_scope
from src.database.models import CallRecord

logger = logging.getLogger("voiceguard.main")


def bootstrap_sample_data() -> None:
    """Load sample_data/sample_calls.jsonl if DB is empty and auto_load_sample_data is enabled."""
    settings = get_settings()
    if not settings.auto_load_sample_data:
        return

    sample_path = Path(settings.sample_data_path)
    if not sample_path.is_absolute():
        sample_path = settings.base_dir / sample_path
    if not sample_path.exists():
        log_event(logger, logging.WARNING, "Sample data file not found", path=str(sample_path))
        return

    with session_scope() as session:
        existing_count = session.scalar(select(func.count(CallRecord.call_id))) or 0
        if existing_count > 0:
            return
        summary = ingestion_service.ingest_jsonl_file(session, sample_path, chunk_size=500)
        log_event(
            logger,
            logging.INFO,
            "Loaded initial sample dataset",
            path=str(sample_path),
            processed=summary["processed"],
            errors=summary["errors"],
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = init_engine(settings.db_url)
    create_tables(engine)
    bootstrap_sample_data()
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="AI VoiceGuard",
        description="AI Voice Agent Safety & Invariant Verification Framework",
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(calls.router)
    app.include_router(violations.router)
    app.include_router(invariants.router)
    app.include_router(reviews.router)
    app.include_router(monitoring.router)
    app.include_router(audit.router)

    @app.get("/health")
    @app.get("/api/v1/health")
    def health_check():
        return {"status": "healthy", "service": "ai-voiceguard", "version": __version__}

    # Serve production frontend bundle if present (single-command full-stack mode)
    frontend_dist = settings.base_dir / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app


app = create_app()
