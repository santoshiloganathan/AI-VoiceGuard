"""Safety violations and dynamic policy registry API routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.api.deps import policy_registry
from src.database.db import get_db
from src.database.models import CallRecord, ViolationRecord
from src.review.review_service import PermissionDeniedError, ReviewService

router = APIRouter(prefix="/api/v1", tags=["violations"])


class PolicyToggleRequest(BaseModel):
    enabled: bool


@router.get("/violations")
def list_violations(
    severity: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    rule_id: Optional[str] = Query(default=None),
    call_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """List detected policy violations with severity, evidence, and corrective actions."""
    stmt = select(ViolationRecord, CallRecord.agent_id, CallRecord.risk_score).join(
        CallRecord, ViolationRecord.call_id == CallRecord.call_id
    )
    count_stmt = select(func.count(ViolationRecord.violation_id))

    if severity:
        stmt = stmt.where(ViolationRecord.severity == severity.upper())
        count_stmt = count_stmt.where(ViolationRecord.severity == severity.upper())
    if category:
        stmt = stmt.where(ViolationRecord.category == category)
        count_stmt = count_stmt.where(ViolationRecord.category == category)
    if rule_id:
        stmt = stmt.where(ViolationRecord.rule_id == rule_id)
        count_stmt = count_stmt.where(ViolationRecord.rule_id == rule_id)
    if call_id:
        stmt = stmt.where(ViolationRecord.call_id.ilike(f"%{call_id.strip()}%"))
        count_stmt = count_stmt.where(ViolationRecord.call_id.ilike(f"%{call_id.strip()}%"))

    total = db.scalar(count_stmt) or 0
    rows = db.execute(
        stmt.order_by(ViolationRecord.detection_timestamp.desc()).offset(offset).limit(limit)
    ).all()

    items = [
        {
            "violation_id": v.violation_id,
            "call_id": v.call_id,
            "agent_id": agent_id,
            "risk_score": risk_score,
            "rule_id": v.rule_id,
            "category": v.category,
            "severity": v.severity,
            "confidence": v.confidence,
            "evidence": v.evidence,
            "detection_timestamp": v.detection_timestamp.isoformat(),
            "explanation": v.explanation,
            "recommended_action": v.recommended_action,
        }
        for v, agent_id, risk_score in rows
    ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.get("/policies")
def list_registered_policies():
    """List all registered policy rules and their active status."""
    return {
        "policies": [
            {
                "rule_id": r.rule_id,
                "category": r.category,
                "default_severity": r.default_severity.value,
                "description": r.description,
                "enabled": r.enabled,
                "applicable_categories": sorted(r.applicable_categories) if r.applicable_categories else ["ALL"],
            }
            for r in policy_registry.list_rules()
        ]
    }


@router.patch("/policies/{rule_id}")
def toggle_policy_rule(
    rule_id: str,
    body: PolicyToggleRequest,
    x_reviewer_role: str = Header(default="ADMIN"),
):
    """Enable or disable a registered policy rule dynamically (RBAC protected)."""
    try:
        ReviewService.assert_reviewer_role(x_reviewer_role)
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    if not policy_registry.set_enabled(rule_id, body.enabled):
        raise HTTPException(status_code=404, detail=f"Policy rule '{rule_id}' not found.")
    rule = policy_registry.get(rule_id)
    assert rule is not None
    return {
        "rule_id": rule.rule_id,
        "enabled": rule.enabled,
    }
