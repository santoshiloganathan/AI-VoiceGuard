"""Environment-based configuration and structured logging for AI VoiceGuard."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_prefix="VOICEGUARD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    db_url: str = "sqlite:///./data/voiceguard.db"
    log_level: str = "INFO"
    max_transcript_chars: int = 50_000
    confidence_escalation_threshold: float = 0.75
    default_high_risk_threshold: float = 50.0
    auto_load_sample_data: bool = True
    sample_data_path: str = "sample_data/sample_calls.jsonl"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def base_dir(self) -> Path:
        return Path(__file__).resolve().parent.parent


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as structured single-line JSON for observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "extra_fields") and isinstance(record.extra_fields, dict):
            payload.update(record.extra_fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root structured JSON logging."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setFormatter(StructuredJsonFormatter())


def log_event(logger: logging.Logger, level: int, message: str, **fields: object) -> None:
    """Emit a structured log message with contextual key-value fields."""
    logger.log(level, message, extra={"extra_fields": fields})


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance (clear cache in tests when env changes)."""
    return Settings()


def ensure_data_dir(db_url: str) -> None:
    """Ensure SQLite parent directory exists if using a file-backed SQLite database."""
    if db_url.startswith("sqlite:///") and ":memory:" not in db_url:
        raw_path = db_url.replace("sqlite:///", "", 1)
        db_path = Path(raw_path)
        if not db_path.is_absolute():
            db_path = Path(os.getcwd()) / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
