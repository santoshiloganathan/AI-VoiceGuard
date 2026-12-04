"""Human-in-the-loop review and escalation API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from src.api.routes.calls import _serialize_call_detail
from src.database.db import get_db
from src.ingestion.schemas import ReviewDecisionRequest
from src.review.review_service import CallNotFoundError, PermissionDeniedError, ReviewService

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])


@router.get("/queue")
def get_review_queue(
    pending_only: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Fetch flagged, high-risk, or escalated calls for human review."""
    calls = ReviewService.list_review_queue(db, pending_only=pending_only, limit=limit, offset=offset)
    return {
        "count": len(calls),
        "items": [_serialize_call_detail(c) for c in calls],
    }


@router.post("/{call_id}")
def submit_human_review(
    call_id: str,
    body: ReviewDecisionRequest,
    x_reviewer_id: str = Header(default="reviewer-lead-01"),
    x_reviewer_role: str = Header(default="SENIOR_REVIEWER"),
    db: Session = Depends(get_db),
):
    """Submit an approve/reject/escalate decision while preserving original automated evidence."""
    try:
        record = ReviewService.submit_review(
            session=db,
            call_id=call_id,
            request=body,
            reviewer_id=x_reviewer_id,
            reviewer_role=x_reviewer_role,
        )
        db.commit()
    except PermissionDeniedError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except CallNotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))

    return {
        "review_id": record.review_id,
        "call_id": record.call_id,
        "reviewer_id": record.reviewer_id,
        "reviewer_role": record.reviewer_role,
        "decision": record.decision,
        "comments": record.comments,
        "original_validation_status": record.original_validation_status,
        "original_risk_score": record.original_risk_score,
        "original_risk_level": record.original_risk_level,
        "created_at": record.created_at.isoformat(),
    }


@router.get("/{call_id}/history")
def get_call_review_history(call_id: str, db: Session = Depends(get_db)):
    """Retrieve immutable append-only review history for a call."""
    history = ReviewService.get_review_history(db, call_id)
    return {
        "call_id": call_id,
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
            for r in history
        ],
    }
