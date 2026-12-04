"""Structured request logging and fail-closed exception middleware."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.config import log_event

logger = logging.getLogger("voiceguard.api")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Assigns a correlation request ID, measures HTTP latency, and catches unhandled exceptions."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-Id", uuid.uuid4().hex[:12])
        start = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            response.headers["X-Request-Id"] = request_id
            response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
            log_event(
                logger,
                logging.INFO,
                "HTTP request",
                request_id=request_id,
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                latency_ms=elapsed_ms,
            )
            return response
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            log_event(
                logger,
                logging.ERROR,
                "Unhandled API exception",
                request_id=request_id,
                method=request.method,
                path=request.url.path,
                error=str(exc),
                latency_ms=elapsed_ms,
            )
            return JSONResponse(
                status_code=500,
                content={
                    "error": "INTERNAL_VALIDATION_ERROR",
                    "detail": "Request failed closed due to an internal error.",
                    "request_id": request_id,
                },
            )
