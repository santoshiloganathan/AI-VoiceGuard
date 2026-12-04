"""Append-only SHA-256 hash-chained audit service and CSV/JSON report generator."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.database.models import AuditLogRecord, CallRecord, InvariantCheckRecord, ViolationRecord

GENESIS_HASH = "0" * 64
_AUDIT_CHAIN_LOCK = threading.Lock()


def compute_audit_record_hash(
    audit_id: str,
    event_type: str,
    call_id: Optional[str],
    agent_id: Optional[str],
    payload_json: str,
    prev_hash: str,
    created_at_iso: str,
) -> str:
    """Compute canonical SHA-256 digest binding an audit record to its predecessor."""
    canonical = "|".join(
        [
            audit_id,
            event_type,
            call_id or "",
            agent_id or "",
            payload_json,
            prev_hash,
            created_at_iso,
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditService:
    """Manages immutable hash-chained audit logs, integrity checks, and report exports."""

    @staticmethod
    def get_tail_hash(session: Session) -> str:
        last = session.execute(
            select(AuditLogRecord.record_hash).order_by(desc(AuditLogRecord.seq_id)).limit(1)
        ).scalar_one_or_none()
        return last or GENESIS_HASH

    @staticmethod
    def build_entry(
        event_type: str,
        call_id: Optional[str],
        agent_id: Optional[str],
        payload: Dict[str, Any],
        prev_hash: str,
        created_at: Optional[datetime] = None,
    ) -> AuditLogRecord:
        """Create an AuditLogRecord linked to prev_hash without flushing."""
        ts = (created_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        ts_iso = ts.isoformat()
        audit_id = f"AUD-{uuid.uuid4().hex[:20].upper()}"
        payload_json = json.dumps(payload, sort_keys=True, default=str)
        record_hash = compute_audit_record_hash(
            audit_id=audit_id,
            event_type=event_type,
            call_id=call_id,
            agent_id=agent_id,
            payload_json=payload_json,
            prev_hash=prev_hash,
            created_at_iso=ts_iso,
        )
        return AuditLogRecord(
            audit_id=audit_id,
            event_type=event_type,
            call_id=call_id,
            agent_id=agent_id,
            payload_json=payload_json,
            prev_hash=prev_hash,
            record_hash=record_hash,
            created_at=ts,
        )

    @classmethod
    def append_event(
        cls,
        session: Session,
        event_type: str,
        call_id: Optional[str],
        agent_id: Optional[str],
        payload: Dict[str, Any],
    ) -> AuditLogRecord:
        """Append a single tamper-evident audit entry safely under lock."""
        with _AUDIT_CHAIN_LOCK:
            prev_hash = cls.get_tail_hash(session)
            record = cls.build_entry(
                event_type=event_type,
                call_id=call_id,
                agent_id=agent_id,
                payload=payload,
                prev_hash=prev_hash,
            )
            session.add(record)
            session.flush()
            return record

    @classmethod
    def append_batch_events(
        cls,
        session: Session,
        events: List[Dict[str, Any]],
    ) -> List[AuditLogRecord]:
        """Append a batch of hash-chained audit records atomically in one transaction."""
        if not events:
            return []
        with _AUDIT_CHAIN_LOCK:
            prev_hash = cls.get_tail_hash(session)
            records: List[AuditLogRecord] = []
            for ev in events:
                rec = cls.build_entry(
                    event_type=ev["event_type"],
                    call_id=ev.get("call_id"),
                    agent_id=ev.get("agent_id"),
                    payload=ev.get("payload", {}),
                    prev_hash=prev_hash,
                )
                prev_hash = rec.record_hash
                records.append(rec)
            session.add_all(records)
            session.flush()
            return records

    @staticmethod
    def verify_chain_integrity(session: Session) -> Dict[str, Any]:
        """Recompute and verify every hash link across the entire append-only audit ledger."""
        stmt = select(AuditLogRecord).order_by(AuditLogRecord.seq_id.asc()).execution_options(yield_per=2000)
        expected_prev = GENESIS_HASH
        total_checked = 0
        corrupted_seq_ids: List[int] = []
        broken_links: List[int] = []

        for rec in session.scalars(stmt):
            total_checked += 1
            if rec.prev_hash != expected_prev:
                broken_links.append(rec.seq_id)

            ts = rec.created_at
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            else:
                ts = ts.astimezone(timezone.utc)

            recomputed = compute_audit_record_hash(
                audit_id=rec.audit_id,
                event_type=rec.event_type,
                call_id=rec.call_id,
                agent_id=rec.agent_id,
                payload_json=rec.payload_json,
                prev_hash=rec.prev_hash,
                created_at_iso=ts.isoformat(),
            )
            if recomputed != rec.record_hash:
                corrupted_seq_ids.append(rec.seq_id)

            expected_prev = rec.record_hash

        valid = len(corrupted_seq_ids) == 0 and len(broken_links) == 0
        return {
            "integrity_valid": valid,
            "total_records": total_checked,
            "head_hash": expected_prev,
            "corrupted_seq_ids": corrupted_seq_ids,
            "broken_link_seq_ids": broken_links,
            "verified_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def query_audit_reports(
        session: Session,
        agent_id: Optional[str] = None,
        risk_level: Optional[str] = None,
        validation_status: Optional[str] = None,
        category: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Build structured audit reports joining call, violation, invariant, and review metadata."""
        stmt = select(CallRecord).order_by(CallRecord.timestamp.desc())
        if agent_id:
            stmt = stmt.where(CallRecord.agent_id == agent_id)
        if risk_level:
            stmt = stmt.where(CallRecord.risk_level == risk_level.upper())
        if validation_status:
            stmt = stmt.where(CallRecord.validation_status == validation_status.upper())
        if date_from:
            stmt = stmt.where(CallRecord.timestamp >= date_from)
        if date_to:
            stmt = stmt.where(CallRecord.timestamp <= date_to)
        if category:
            subq = select(ViolationRecord.call_id).where(ViolationRecord.category == category)
            stmt = stmt.where(CallRecord.call_id.in_(subq))

        stmt = stmt.offset(offset).limit(limit)
        calls = list(session.scalars(stmt).all())

        reports: List[Dict[str, Any]] = []
        for call in calls:
            failed_invs = [
                f"{inv.invariant_id} ({inv.status})"
                for inv in call.invariants
                if inv.status != "PASS"
            ]
            evidence_items = [
                f"[{v.rule_id}/{v.severity}] {v.evidence}"
                for v in call.violations
            ]
            violation_summaries = [
                {
                    "violation_id": v.violation_id,
                    "rule_id": v.rule_id,
                    "category": v.category,
                    "severity": v.severity,
                    "confidence": v.confidence,
                    "evidence": v.evidence,
                    "explanation": v.explanation,
                }
                for v in call.violations
            ]
            reports.append(
                {
                    "call_id": call.call_id,
                    "agent_id": call.agent_id,
                    "policy_category": call.policy_category,
                    "validation_status": call.validation_status,
                    "risk_score": call.risk_score,
                    "risk_level": call.risk_level,
                    "violations": violation_summaries,
                    "violation_count": len(call.violations),
                    "failed_invariants": failed_invs,
                    "evidence": evidence_items,
                    "reviewer_decision": call.latest_review_decision or "PENDING",
                    "reviewer_id": call.latest_reviewer_id,
                    "timestamp": call.timestamp.isoformat(),
                }
            )
        return reports

    @classmethod
    def export_reports_csv(cls, session: Session, **filters: Any) -> str:
        """Render filtered audit reports as RFC-4180 CSV."""
        reports = cls.query_audit_reports(session, limit=filters.pop("limit", 10000), **filters)
        output = io.StringIO()
        fieldnames = [
            "call_id",
            "agent_id",
            "policy_category",
            "validation_status",
            "risk_score",
            "risk_level",
            "violation_count",
            "violations",
            "failed_invariants",
            "evidence",
            "reviewer_decision",
            "reviewer_id",
            "timestamp",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for row in reports:
            writer.writerow(
                {
                    **row,
                    "violations": "; ".join(f"{v['rule_id']}:{v['category']}({v['severity']})" for v in row["violations"]),
                    "failed_invariants": "; ".join(row["failed_invariants"]),
                    "evidence": " | ".join(row["evidence"]),
                }
            )
        return output.getvalue()

    @classmethod
    def export_reports_json(cls, session: Session, **filters: Any) -> str:
        """Render filtered audit reports as formatted JSON with integrity metadata."""
        reports = cls.query_audit_reports(session, limit=filters.pop("limit", 10000), **filters)
        integrity = cls.verify_chain_integrity(session)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "record_count": len(reports),
            "audit_chain_integrity": integrity,
            "reports": reports,
        }
        return json.dumps(payload, indent=2, default=str)
