"""Human-in-the-loop review and escalation service with RBAC and immutable audit preservation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from src.audit.audit_service import AuditService
from src.database.models import CallRecord, InvariantCheckRecord, ReviewDecisionRecord
from src.ingestion.schemas import ReviewDecisionRequest

ALLOWED_REVIEW_ROLES: Set[str] = {"ADMIN", "SENIOR_REVIEWER", "SAFETY_ANALYST", "REVIEWER"}


class PermissionDeniedError(Exception):
    """Raised when caller lacks RBAC permission for human review operations."""


class CallNotFoundError(Exception):
    """Raised when the referenced call_id does not exist."""


class ReviewService:
    """Manages flagged call review queues and append-only human review decisions."""

    @staticmethod
    def assert_reviewer_role(role: str) -> str:
        normalized = (role or "").strip().upper()
        if normalized not in ALLOWED_REVIEW_ROLES:
            raise PermissionDeniedError(
                f"Role '{role}' is not authorized to submit review decisions. Allowed: {sorted(ALLOWED_REVIEW_ROLES)}"
            )
        return normalized

    @staticmethod
    def list_review_queue(
        session: Session,
        pending_only: bool = True,
        limit: int = 100,
        offset: int = 0,
    ) -> List[CallRecord]:
        """List flagged, high-risk, or NEEDS_HUMAN_REVIEW calls requiring human attention."""
        failed_inv_call_ids = select(InvariantCheckRecord.call_id).where(
            InvariantCheckRecord.status.in_(["FAIL", "NEEDS_HUMAN_REVIEW"])
        )
        stmt = select(CallRecord).where(
            or_(
                CallRecord.validation_status.in_(["NEEDS_HUMAN_REVIEW", "VALIDATED_FAIL", "VALIDATION_ERROR"]),
                CallRecord.risk_level.in_(["HIGH", "CRITICAL"]),
                CallRecord.call_id.in_(failed_inv_call_ids),
            )
        )
        if pending_only:
            stmt = stmt.where(
                or_(
                    CallRecord.latest_review_decision.is_(None),
                    CallRecord.latest_review_decision == "ESCALATE",
                )
            )
        stmt = stmt.order_by(CallRecord.risk_score.desc(), CallRecord.timestamp.desc()).offset(offset).limit(limit)
        return list(session.scalars(stmt).all())

    @classmethod
    def submit_review(
        cls,
        session: Session,
        call_id: str,
        request: ReviewDecisionRequest,
        reviewer_id: str,
        reviewer_role: str,
    ) -> ReviewDecisionRecord:
        """Record an append-only human review decision while preserving original automated evidence."""
        normalized_role = cls.assert_reviewer_role(reviewer_role)
        effective_reviewer_id = (request.reviewer_id or reviewer_id or "").strip()
        if not effective_reviewer_id:
            raise PermissionDeniedError("Reviewer ID is required for audit attribution.")

        call = session.get(CallRecord, call_id)
        if call is None:
            raise CallNotFoundError(f"Call '{call_id}' not found.")

        now = datetime.now(timezone.utc)
        review_id = f"REV-{uuid.uuid4().hex[:18].upper()}"

        # Append-only review record preserving the original automated validation_status & risk_score
        record = ReviewDecisionRecord(
            review_id=review_id,
            call_id=call_id,
            reviewer_id=effective_reviewer_id,
            reviewer_role=normalized_role,
            decision=request.decision.value,
            comments=request.comments.strip(),
            original_validation_status=call.validation_status,
            original_risk_score=call.risk_score,
            original_risk_level=call.risk_level,
            created_at=now,
        )
        session.add(record)

        # Update only the summary pointer fields; NEVER overwrite validation_status, risk_score, or violations!
        call.latest_review_decision = request.decision.value
        call.latest_reviewer_id = effective_reviewer_id
        call.latest_reviewed_at = now
        session.flush()

        AuditService.append_event(
            session=session,
            event_type="HUMAN_REVIEW_SUBMITTED",
            call_id=call_id,
            agent_id=call.agent_id,
            payload={
                "review_id": review_id,
                "reviewer_id": effective_reviewer_id,
                "reviewer_role": normalized_role,
                "decision": request.decision.value,
                "comments": request.comments.strip(),
                "preserved_original_validation_status": call.validation_status,
                "preserved_original_risk_score": call.risk_score,
            },
        )
        return record

    @staticmethod
    def get_review_history(session: Session, call_id: str) -> List[ReviewDecisionRecord]:
        stmt = (
            select(ReviewDecisionRecord)
            .where(ReviewDecisionRecord.call_id == call_id)
            .order_by(ReviewDecisionRecord.created_at.asc())
        )
        return list(session.scalars(stmt).all())
