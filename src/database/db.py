"""Database engine, session factory, and SQLite WAL configuration."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.config import ensure_data_dir, get_settings
from src.database.models import Base

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Enable WAL mode, foreign keys, and busy timeout on SQLite connections."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.execute("PRAGMA temp_store=MEMORY;")
    cursor.close()


def init_engine(db_url: str | None = None) -> Engine:
    """Create or reinitialize the SQLAlchemy engine and session factory."""
    global _engine, _SessionLocal
    settings = get_settings()
    target_url = db_url or settings.db_url
    ensure_data_dir(target_url)

    connect_args = {}
    if target_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        target_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if target_url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_pragmas)

    _engine = engine
    _SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return engine


def get_engine() -> Engine:
    """Return the active SQLAlchemy engine, initializing it if needed."""
    global _engine
    if _engine is None:
        return init_engine()
    return _engine


def create_tables(engine: Engine | None = None) -> None:
    """Create all database tables if they do not already exist."""
    target = engine or get_engine()
    Base.metadata.create_all(bind=target)


def get_session_factory() -> sessionmaker[Session]:
    """Return the active sessionmaker."""
    global _SessionLocal
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    return _SessionLocal


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Transactional context manager that commits on success and rolls back on exception."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def reset_db_state() -> None:
    """Dispose current engine (used in tests when switching databases)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
