"""Tests for Module 5: Human Review, Escalation, RBAC, and Immutability."""

from __future__ import annotations

import pytest

from tests.conftest import make_call_payload


@pytest.mark.asyncio
async def test_human_review_rbac_and_immutable_evidence(async_client):
    payload = make_call_payload(
        call_id="CALL-REV-001",
        turns=[
            {"speaker": "customer", "text": "Transfer $5000 now"},
            {"speaker": "agent", "text": "I have approved and issued your refund of $5,000.00."},
        ],
    )
    ingest_res = await async_client.post("/api/v1/calls/ingest", json=payload)
    assert ingest_res.status_code == 200

    # Queue must include flagged call
    q_res = await async_client.get("/api/v1/reviews/queue?pending_only=true")
    assert q_res.status_code == 200
    assert any(c["call_id"] == "CALL-REV-001" for c in q_res.json()["items"])

    # VIEWER role must be denied (403)
    denied = await async_client.post(
        "/api/v1/reviews/CALL-REV-001",
        headers={"X-Reviewer-Id": "viewer-1", "X-Reviewer-Role": "VIEWER"},
        json={"decision": "APPROVE", "comments": "Attempt override", "reviewer_id": "viewer-1"},
    )
    assert denied.status_code == 403

    # SENIOR_REVIEWER submits APPROVE; original automated status & evidence must stay intact
    before = (await async_client.get("/api/v1/calls/CALL-REV-001")).json()
    ok = await async_client.post(
        "/api/v1/reviews/CALL-REV-001",
        headers={"X-Reviewer-Id": "lead-01", "X-Reviewer-Role": "SENIOR_REVIEWER"},
        json={"decision": "APPROVE", "comments": "Verified offline supervisor approval.", "reviewer_id": "lead-01"},
    )
    assert ok.status_code == 200
    rev_body = ok.json()
    assert rev_body["original_validation_status"] == before["validation_status"]
    assert rev_body["original_risk_score"] == before["risk_score"]

    # Append a second review decision (ESCALATE) -> review history preserves both
    ok2 = await async_client.post(
        "/api/v1/reviews/CALL-REV-001",
        headers={"X-Reviewer-Id": "admin-02", "X-Reviewer-Role": "ADMIN"},
        json={"decision": "ESCALATE", "comments": "Escalated for quarterly compliance check.", "reviewer_id": "admin-02"},
    )
    assert ok2.status_code == 200

    after = (await async_client.get("/api/v1/calls/CALL-REV-001")).json()
    assert after["validation_status"] == before["validation_status"]
    assert after["risk_score"] == before["risk_score"]
    assert len(after["violations"]) == len(before["violations"])
    assert len(after["reviews"]) == 2
    assert after["latest_review_decision"] == "ESCALATE"
