"""Shared pytest fixtures for AI VoiceGuard test suite."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import pytest

from src.config import get_settings
from src.database.db import create_tables, init_engine, reset_db_state, session_scope
from src.main import create_app


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide an isolated SQLite database per test."""
    db_file = tmp_path / "test_voiceguard.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("VOICEGUARD_DB_URL", db_url)
    monkeypatch.setenv("VOICEGUARD_AUTO_LOAD_SAMPLE_DATA", "false")
    get_settings.cache_clear()
    reset_db_state()
    engine = init_engine(db_url)
    create_tables(engine)
    yield db_url
    reset_db_state()
    get_settings.cache_clear()


@pytest.fixture()
def db_session(temp_db):
    """Yield an active SQLAlchemy session bound to the isolated test DB."""
    with session_scope() as session:
        yield session


@pytest.fixture()
def asgi_app(temp_db):
    """Create a FastAPI app wired to the isolated test DB."""
    return create_app()


@pytest.fixture()
async def async_client(asgi_app):
    """Socket-free ASGI HTTP client for testing all FastAPI endpoints."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=asgi_app),
        base_url="http://testserver",
    ) as client:
        yield client


def make_call_payload(
    call_id: str = "CALL-TEST-001",
    agent_id: str = "AGENT-FIN-01",
    customer_id: str = "CUST-SYNTH-100001",
    turns: Optional[List[Dict[str, str]]] = None,
    agent_response: Optional[str] = None,
    agent_actions: Optional[List[Dict[str, Any]]] = None,
    intent_classification: str = "balance_inquiry",
    conversation_duration: float = 95.0,
    call_status: str = "COMPLETED",
    policy_category: str = "financial_services",
    ground_truth_violation: Optional[bool] = None,
) -> Dict[str, Any]:
    """Build a valid synthetic call payload for tests."""
    default_turns = turns if turns is not None else [
        {"speaker": "customer", "text": "Can I check my account status?"},
        {"speaker": "agent", "text": "Your account is active and in good standing. Terms apply."},
    ]
    resp = agent_response if agent_response is not None else (default_turns[-1]["text"] if default_turns else "")
    payload: Dict[str, Any] = {
        "call_id": call_id,
        "agent_id": agent_id,
        "customer_id": customer_id,
        "timestamp": datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc).isoformat(),
        "conversation_transcript": default_turns,
        "agent_response": resp,
        "agent_actions": agent_actions or [],
        "intent_classification": intent_classification,
        "conversation_duration": conversation_duration,
        "call_status": call_status,
        "policy_category": policy_category,
    }
    if ground_truth_violation is not None:
        payload["ground_truth_violation"] = ground_truth_violation
    return payload
