"""Safety invariant monitoring API routes."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.database.db import get_db
from src.database.models import CallRecord, InvariantCheckRecord
from src.verification.invariants import default_invariants

router = APIRouter(prefix="/api/v1/invariants", tags=["invariants"])


@router.get("")
def get_invariant_monitoring(
    status: Optional[str] = Query(default=None),
    invariant_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Return aggregate pass/fail/review counts for INV-01..INV-08 and recent non-PASS findings."""
    agg_rows = db.execute(
        select(
            InvariantCheckRecord.invariant_id,
            InvariantCheckRecord.status,
            func.count(InvariantCheckRecord.id),
        ).group_by(InvariantCheckRecord.invariant_id, InvariantCheckRecord.status)
    ).all()

    counts: Dict[str, Dict[str, int]] = {}
    for inv_id, st, cnt in agg_rows:
        bucket = counts.setdefault(inv_id, {"PASS": 0, "FAIL": 0, "NEEDS_HUMAN_REVIEW": 0})
        bucket[st] = int(cnt)

    catalog = default_invariants()
    summary: List[Dict[str, Any]] = []
    for inv in catalog:
        c = counts.get(inv.invariant_id, {"PASS": 0, "FAIL": 0, "NEEDS_HUMAN_REVIEW": 0})
        total = c["PASS"] + c["FAIL"] + c["NEEDS_HUMAN_REVIEW"]
        if c["FAIL"] > 0:
            current_health = "FAILING"
        elif c["NEEDS_HUMAN_REVIEW"] > 0:
            current_health = "ATTENTION"
        else:
            current_health = "HEALTHY"
        summary.append(
            {
                "invariant_id": inv.invariant_id,
                "invariant_name": inv.invariant_name,
                "description": inv.__doc__.strip() if inv.__doc__ else "",
                "pass_count": c["PASS"],
                "fail_count": c["FAIL"],
                "needs_review_count": c["NEEDS_HUMAN_REVIEW"],
                "total_checks": total,
                "pass_rate_pct": round((c["PASS"] / total) * 100.0, 2) if total > 0 else 100.0,
                "current_health": current_health,
            }
        )

    stmt = select(InvariantCheckRecord, CallRecord.agent_id, CallRecord.risk_score).join(
        CallRecord, InvariantCheckRecord.call_id == CallRecord.call_id
    )
    if status:
        stmt = stmt.where(InvariantCheckRecord.status == status.upper())
    else:
        stmt = stmt.where(InvariantCheckRecord.status != "PASS")
    if invariant_id:
        stmt = stmt.where(InvariantCheckRecord.invariant_id == invariant_id.upper())

    findings = db.execute(
        stmt.order_by(InvariantCheckRecord.checked_at.desc()).limit(limit)
    ).all()

    recent_findings = [
        {
            "call_id": rec.call_id,
            "agent_id": agent_id,
            "risk_score": risk_score,
            "invariant_id": rec.invariant_id,
            "invariant_name": rec.invariant_name,
            "status": rec.status,
            "explanation": rec.explanation,
            "details": json.loads(rec.details_json or "{}"),
            "checked_at": rec.checked_at.isoformat(),
        }
        for rec, agent_id, risk_score in findings
    ]

    return {
        "invariants": summary,
        "recent_findings": recent_findings,
    }
