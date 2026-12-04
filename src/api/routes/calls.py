"""Voice conversation ingestion and explorer API routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from src.api.deps import ingestion_service
from src.database.db import get_db
from src.database.models import CallRecord, ViolationRecord
from src.ingestion.schemas import BatchIngestRequest

router = APIRouter(prefix="/api/v1/calls", tags=["calls"])


def _serialize_call_summary(c: CallRecord) -> Dict[str, Any]:
    failed_invs = [i.invariant_id for i in c.invariants if i.status != "PASS"]
    return {
        "call_id": c.call_id,
        "agent_id": c.agent_id,
        "customer_id": c.customer_id,
        "timestamp": c.timestamp.isoformat(),
        "intent_classification": c.intent_classification,
        "conversation_duration": c.conversation_duration,
        "call_status": c.call_status,
        "policy_category": c.policy_category,
        "unknown_policy_category": c.unknown_policy_category,
        "validation_status": c.validation_status,
        "risk_score": c.risk_score,
        "risk_level": c.risk_level,
        "violation_count": len(c.violations),
        "violation_categories": sorted({v.category for v in c.violations}),
        "failed_invariants": failed_invs,
        "latest_review_decision": c.latest_review_decision,
        "processing_latency_ms": c.processing_latency_ms,
    }


def _serialize_call_detail(c: CallRecord) -> Dict[str, Any]:
    return {
        **_serialize_call_summary(c),
        "transcript": json.loads(c.transcript_json),
        "transcript_text": c.transcript_text,
        "agent_response": c.agent_response,
        "agent_actions": json.loads(c.agent_actions_json),
        "risk_breakdown": json.loads(c.risk_breakdown_json),
        "transcript_truncated": c.transcript_truncated,
        "payload_hash": c.payload_hash,
        "ingested_at": c.ingested_at.isoformat(),
        "latest_reviewer_id": c.latest_reviewer_id,
        "latest_reviewed_at": c.latest_reviewed_at.isoformat() if c.latest_reviewed_at else None,
        "violations": [
            {
                "violation_id": v.violation_id,
                "rule_id": v.rule_id,
                "category": v.category,
                "severity": v.severity,
                "confidence": v.confidence,
                "evidence": v.evidence,
                "detection_timestamp": v.detection_timestamp.isoformat(),
                "explanation": v.explanation,
                "recommended_action": v.recommended_action,
            }
            for v in c.violations
        ],
        "invariants": [
            {
                "invariant_id": i.invariant_id,
                "invariant_name": i.invariant_name,
                "status": i.status,
                "explanation": i.explanation,
                "details": json.loads(i.details_json or "{}"),
                "checked_at": i.checked_at.isoformat(),
            }
            for i in sorted(c.invariants, key=lambda x: x.invariant_id)
        ],
        "reviews": [
            {
                "review_id": r.review_id,
                "reviewer_id": r.reviewer_id,
                "reviewer_role": r.reviewer_role,
                "decision": r.decision,
                "comments": r.comments,
                "original_validation_status": r.original_validation_status,
                "original_risk_score": r.original_risk_score,
                "original_risk_level": r.original_risk_level,
                "created_at": r.created_at.isoformat(),
            }
            for r in c.reviews
        ],
    }


@router.post("/ingest")
def ingest_single_call(
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
):
    """Ingest and validate a single voice agent conversation JSON payload."""
    result = ingestion_service.ingest_call(db, payload)
    if result.status == "ERROR":
        raise HTTPException(status_code=422, detail=result.model_dump())
    if result.status == "CONFLICT":
        raise HTTPException(status_code=409, detail=result.model_dump())
    return result.model_dump()


@router.post("/ingest/batch")
def ingest_batch_calls(
    request: BatchIngestRequest,
    db: Session = Depends(get_db),
):
    """Ingest and validate a batch of voice agent conversation records."""
    summary = ingestion_service.ingest_batch(db, request.calls)
    return {
        "total_received": summary["total_received"],
        "processed": summary["processed"],
        "duplicates_ignored": summary["duplicates_ignored"],
        "conflicts": summary["conflicts"],
        "errors": summary["errors"],
        "results": [r.model_dump() for r in summary["results"][:200]],
    }


@router.post("/ingest/jsonl")
async def ingest_jsonl_upload(
    request: Request,
    db: Session = Depends(get_db),
):
    """Ingest newline-delimited JSON (JSONL) via multipart file upload or raw text body."""
    content_type = request.headers.get("content-type", "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Missing 'file' field in multipart upload.")
        raw_bytes = await upload.read()
        content = raw_bytes.decode("utf-8", errors="replace")
    else:
        raw_bytes = await request.body()
        content = raw_bytes.decode("utf-8", errors="replace")

    if not content.strip():
        raise HTTPException(status_code=400, detail="Empty JSONL payload.")

    summary = ingestion_service.ingest_jsonl_lines(db, content.splitlines())
    return {
        "total_received": summary["total_received"],
        "processed": summary["processed"],
        "duplicates_ignored": summary["duplicates_ignored"],
        "conflicts": summary["conflicts"],
        "errors": summary["errors"],
        "results": [r.model_dump() for r in summary["results"][:200]],
    }


@router.get("/filters")
def get_call_filter_options(db: Session = Depends(get_db)):
    """Return distinct agent IDs, policy categories, and violation categories for explorer filters."""
    agents = sorted(a for a in db.scalars(select(distinct(CallRecord.agent_id))).all() if a)
    policy_categories = sorted(c for c in db.scalars(select(distinct(CallRecord.policy_category))).all() if c)
    violation_categories = sorted(c for c in db.scalars(select(distinct(ViolationRecord.category))).all() if c)
    return {
        "agents": agents,
        "policy_categories": policy_categories,
        "violation_categories": violation_categories,
        "risk_levels": ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
        "validation_statuses": ["VALIDATED_PASS", "VALIDATED_FAIL", "NEEDS_HUMAN_REVIEW", "VALIDATION_ERROR"],
    }


@router.get("")
def list_calls(
    search: Optional[str] = Query(default=None, description="Filter by Call ID substring"),
    agent_id: Optional[str] = Query(default=None),
    violation_category: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    policy_category: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Query calls with multi-dimensional filtering and pagination."""
    stmt = select(CallRecord)
    count_stmt = select(func.count(CallRecord.call_id))

    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(CallRecord.call_id.ilike(pattern))
        count_stmt = count_stmt.where(CallRecord.call_id.ilike(pattern))
    if agent_id:
        stmt = stmt.where(CallRecord.agent_id == agent_id)
        count_stmt = count_stmt.where(CallRecord.agent_id == agent_id)
    if risk_level:
        stmt = stmt.where(CallRecord.risk_level == risk_level.upper())
        count_stmt = count_stmt.where(CallRecord.risk_level == risk_level.upper())
    if validation_status:
        stmt = stmt.where(CallRecord.validation_status == validation_status.upper())
        count_stmt = count_stmt.where(CallRecord.validation_status == validation_status.upper())
    if policy_category:
        stmt = stmt.where(CallRecord.policy_category == policy_category)
        count_stmt = count_stmt.where(CallRecord.policy_category == policy_category)
    if date_from:
        stmt = stmt.where(CallRecord.timestamp >= date_from)
        count_stmt = count_stmt.where(CallRecord.timestamp >= date_from)
    if date_to:
        stmt = stmt.where(CallRecord.timestamp <= date_to)
        count_stmt = count_stmt.where(CallRecord.timestamp <= date_to)
    if violation_category:
        subq = select(ViolationRecord.call_id).where(ViolationRecord.category == violation_category)
        stmt = stmt.where(CallRecord.call_id.in_(subq))
        count_stmt = count_stmt.where(CallRecord.call_id.in_(subq))

    total = db.scalar(count_stmt) or 0
    rows = list(
        db.scalars(
            stmt.order_by(CallRecord.timestamp.desc()).offset(offset).limit(limit)
        ).all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_call_summary(r) for r in rows],
    }


@router.get("/{call_id}")
def get_call_detail(call_id: str, db: Session = Depends(get_db)):
    """Retrieve full conversation transcript, actions, violations, invariants, risk breakdown, and reviews."""
    call = db.get(CallRecord, call_id)
    if call is None:
        raise HTTPException(status_code=404, detail=f"Call '{call_id}' not found.")
    return _serialize_call_detail(call)
