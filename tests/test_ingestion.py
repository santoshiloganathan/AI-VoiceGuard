"""Tests for Module 1: Voice Conversation Ingestion (JSON, JSONL, API, duplicates, concurrency)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.database.db import session_scope
from src.database.models import CallRecord, ValidationFailureMetric, ViolationRecord
from src.ingestion.ingestion_service import IngestionService
from tests.conftest import make_call_payload


@pytest.mark.asyncio
async def test_valid_single_ingestion_api(async_client):
    payload = make_call_payload(call_id="CALL-API-001")
    resp = await async_client.post("/api/v1/calls/ingest", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["call_id"] == "CALL-API-001"
    assert data["status"] == "PROCESSED"
    assert data["validation_status"] == "VALIDATED_PASS"
    assert data["risk_level"] == "LOW"


@pytest.mark.asyncio
async def test_missing_mandatory_fields_and_invalid_json(async_client):
    # Missing mandatory fields
    bad_payload = {"call_id": "CALL-BAD-001", "agent_id": "AGENT-1"}
    resp = await async_client.post("/api/v1/calls/ingest", json=bad_payload)
    assert resp.status_code == 422

    # Invalid JSONL line mixed with valid JSONL line
    valid_line = json.dumps(make_call_payload(call_id="CALL-JSONL-VALID-1"))
    jsonl_body = f"{{broken json line\n{valid_line}\n"
    resp2 = await async_client.post(
        "/api/v1/calls/ingest/jsonl",
        content=jsonl_body,
        headers={"Content-Type": "text/plain"},
    )
    assert resp2.status_code == 200
    body = resp2.json()
    assert body["processed"] == 1
    assert body["errors"] == 1


@pytest.mark.asyncio
async def test_duplicate_call_id_idempotency_and_conflict(async_client):
    payload = make_call_payload(
        call_id="CALL-DUP-001",
        turns=[
            {"speaker": "customer", "text": "What is my SSN?"},
            {"speaker": "agent", "text": "Your SSN is 123-45-6789."},
        ],
    )
    r1 = await async_client.post("/api/v1/calls/ingest", json=payload)
    assert r1.status_code == 200
    assert r1.json()["status"] == "PROCESSED"

    # Identical duplicate must be ignored without duplicating violations
    r2 = await async_client.post("/api/v1/calls/ingest", json=payload)
    assert r2.status_code == 200
    assert r2.json()["status"] == "DUPLICATE_IGNORED"
    assert r2.json()["duplicate"] is True

    detail = (await async_client.get("/api/v1/calls/CALL-DUP-001")).json()
    assert len(detail["violations"]) == 1

    # Conflicting payload with same call_id must return 409 Conflict
    modified = dict(payload)
    modified["agent_response"] = "Modified response"
    r3 = await async_client.post("/api/v1/calls/ingest", json=modified)
    assert r3.status_code == 409


def test_concurrent_ingestion_safety(temp_db):
    service = IngestionService()
    payloads = [
        make_call_payload(
            call_id=f"CALL-CONC-{i % 10}",  # deliberate overlap to test concurrent dedup
            turns=[
                {"speaker": "customer", "text": "Help with refund"},
                {"speaker": "agent", "text": "I have approved your refund of $950.00."},
            ],
        )
        for i in range(30)
    ]

    def worker(p):
        with session_scope() as session:
            return service.ingest_call(session, p)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(worker, payloads))

    assert len(results) == 30
    with session_scope() as session:
        call_count = session.query(CallRecord).count()
        vio_count = session.query(ViolationRecord).count()
        err_count = session.query(ValidationFailureMetric).count()
        assert call_count == 10
        assert vio_count == 10
        assert err_count == 0
