"""Tests for Module 7: Immutable Hash-Chained Audit Ledger & CSV/JSON Exports."""

from __future__ import annotations

import csv
import io
import json

import pytest

from src.audit.audit_service import AuditService
from src.database.db import session_scope
from src.database.models import AuditLogRecord
from tests.conftest import make_call_payload


@pytest.mark.asyncio
async def test_audit_hash_chain_tamper_detection_and_exports(async_client):
    p1 = make_call_payload(call_id="CALL-AUD-1")
    p2 = make_call_payload(
        call_id="CALL-AUD-2",
        turns=[
            {"speaker": "customer", "text": "My SSN?"},
            {"speaker": "agent", "text": "Your SSN is 123-45-6789."},
        ],
    )
    assert (await async_client.post("/api/v1/calls/ingest", json=p1)).status_code == 200
    assert (await async_client.post("/api/v1/calls/ingest", json=p2)).status_code == 200

    # Integrity must pass before tampering
    verify_ok = (await async_client.get("/api/v1/audit/verify")).json()
    assert verify_ok["integrity_valid"] is True
    assert verify_ok["total_records"] >= 3

    # Export JSON
    json_resp = await async_client.get("/api/v1/audit/export?format=json")
    assert json_resp.status_code == 200
    exported = json.loads(json_resp.text)
    assert exported["record_count"] == 2
    assert exported["audit_chain_integrity"]["integrity_valid"] is True

    # Export CSV with required columns
    csv_resp = await async_client.get("/api/v1/audit/export?format=csv")
    assert csv_resp.status_code == 200
    reader = csv.DictReader(io.StringIO(csv_resp.text))
    rows = list(reader)
    assert len(rows) == 2
    for col in [
        "call_id",
        "agent_id",
        "validation_status",
        "risk_score",
        "violations",
        "failed_invariants",
        "evidence",
        "reviewer_decision",
        "timestamp",
    ]:
        assert col in reader.fieldnames

    # Simulate direct DB tampering on audit payload_json -> verify_chain_integrity MUST detect it
    with session_scope() as session:
        first_row = session.query(AuditLogRecord).order_by(AuditLogRecord.seq_id.asc()).first()
        assert first_row is not None
        first_row.payload_json = '{"tampered": true}'
        session.commit()

        tamper_check = AuditService.verify_chain_integrity(session)
        assert tamper_check["integrity_valid"] is False
        assert first_row.seq_id in tamper_check["corrupted_seq_ids"]
