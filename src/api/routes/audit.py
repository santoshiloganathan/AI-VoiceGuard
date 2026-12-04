"""Audit reporting, hash-chain verification, and CSV/JSON export API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.audit.audit_service import AuditService
from src.database.db import get_db
from src.database.models import AuditLogRecord

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("/reports")
def get_audit_reports(
    agent_id: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Fetch structured audit report entries matching optional filters."""
    reports = AuditService.query_audit_reports(
        db,
        agent_id=agent_id,
        risk_level=risk_level,
        validation_status=validation_status,
        category=category,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return {"count": len(reports), "items": reports}


@router.get("/verify")
def verify_audit_integrity(db: Session = Depends(get_db)):
    """Verify SHA-256 hash chain integrity across the entire immutable audit log."""
    return AuditService.verify_chain_integrity(db)


@router.get("/logs")
def list_recent_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Inspect recent append-only audit ledger entries with cryptographic hash links."""
    rows = list(
        db.scalars(select(AuditLogRecord).order_by(AuditLogRecord.seq_id.desc()).limit(limit)).all()
    )
    return {
        "count": len(rows),
        "items": [
            {
                "seq_id": r.seq_id,
                "audit_id": r.audit_id,
                "event_type": r.event_type,
                "call_id": r.call_id,
                "agent_id": r.agent_id,
                "prev_hash": r.prev_hash,
                "record_hash": r.record_hash,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/export")
def export_audit_report(
    format: str = Query(default="json", pattern="^(json|csv)$"),
    agent_id: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Export filtered audit reports as downloadable CSV or JSON."""
    filters = dict(
        agent_id=agent_id,
        risk_level=risk_level,
        validation_status=validation_status,
        category=category,
        date_from=date_from,
        date_to=date_to,
    )
    if format == "csv":
        csv_text = AuditService.export_reports_csv(db, **filters)
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="voiceguard_audit_report.csv"'},
        )
    json_text = AuditService.export_reports_json(db, **filters)
    return Response(
        content=json_text,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="voiceguard_audit_report.json"'},
    )
