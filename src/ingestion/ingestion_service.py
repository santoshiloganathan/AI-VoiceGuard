"""Voice Conversation Ingestion Service orchestrating validation, invariants, risk, and audit."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.audit.audit_service import AuditService
from src.config import get_settings, log_event
from src.database.models import (
    CallRecord,
    InvariantCheckRecord,
    ValidationFailureMetric,
    ViolationRecord,
)
from src.detection.rules.base import EvaluationContext
from src.detection.violation_detector import ViolationDetector
from src.ingestion.schemas import (
    CallRecordInput,
    IngestResult,
    InvariantStatus,
    RiskLevel,
    ValidationStatus,
)
from src.risk.risk_engine import RiskScoringEngine
from src.verification.invariant_engine import InvariantEngine
from src.verification.invariants import InvariantContext

logger = logging.getLogger("voiceguard.ingestion")
_INGEST_LOCK = threading.Lock()


def canonical_payload_hash(payload: Dict[str, Any]) -> str:
    """Compute SHA-256 hash of canonicalized input payload for idempotency checks."""
    encoded = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class IngestionService:
    """End-to-end voice call ingestion and safety verification pipeline."""

    def __init__(
        self,
        detector: Optional[ViolationDetector] = None,
        risk_engine: Optional[RiskScoringEngine] = None,
        invariant_engine: Optional[InvariantEngine] = None,
    ) -> None:
        self.detector = detector or ViolationDetector()
        self.risk_engine = risk_engine or RiskScoringEngine()
        self.invariant_engine = invariant_engine or InvariantEngine()

    @staticmethod
    def _record_failure(
        session: Session,
        call_id: Optional[str],
        error_type: str,
        error_message: str,
    ) -> None:
        try:
            session.add(
                ValidationFailureMetric(
                    call_id=call_id,
                    error_type=error_type,
                    error_message=error_message[:1000],
                )
            )
            session.flush()
        except Exception as log_exc:
            logger.error("Failed to persist validation failure metric: %s", log_exc)

    def _get_prior_agent_violations(self, session: Session, agent_id: str) -> int:
        count = session.scalar(
            select(func.count(CallRecord.call_id)).where(
                CallRecord.agent_id == agent_id,
                CallRecord.validation_status != ValidationStatus.VALIDATED_PASS.value,
            )
        )
        return int(count or 0)

    def _evaluate_call(
        self,
        call_input: CallRecordInput,
        payload_hash: str,
        prior_agent_violations: int,
    ) -> Dict[str, Any]:
        """Run detection, risk scoring, and invariant verification for a validated CallRecordInput."""
        settings = get_settings()
        eval_ctx, violations = self.detector.detect(call_input)
        risk = self.risk_engine.score(
            call_input,
            violations,
            prior_agent_violations=prior_agent_violations,
        )

        # Prepare audit events so INV-04 checks real planned/persisted violation audit coverage
        audit_events: List[Dict[str, Any]] = []
        audit_violation_ids: set[str] = set()
        for v in violations:
            audit_violation_ids.add(v.violation_id)
            audit_events.append(
                {
                    "event_type": "VIOLATION_DETECTED",
                    "call_id": call_input.call_id,
                    "agent_id": call_input.agent_id,
                    "payload": {
                        "violation_id": v.violation_id,
                        "rule_id": v.rule_id,
                        "category": v.category,
                        "severity": v.severity.value,
                        "confidence": v.confidence,
                    },
                }
            )

        inv_ctx = InvariantContext(
            eval_ctx=eval_ctx,
            violations=violations,
            risk_score=risk.normalized_score,
            payload_hash=payload_hash,
            audit_violation_ids=audit_violation_ids,
            duplicate_violation_rows=0,
            source_call_persisted=True,
            validation_error=None,
            confidence_escalation_threshold=settings.confidence_escalation_threshold,
        )
        invariant_results = self.invariant_engine.verify(inv_ctx)

        val_status = self.invariant_engine.derive_validation_status(
            invariant_results=invariant_results,
            violation_count=len(violations),
            risk_score=risk.normalized_score,
            validation_error=inv_ctx.validation_error,
            high_risk_threshold=settings.default_high_risk_threshold,
        )

        failed_invs = [r.invariant_id for r in invariant_results if r.status != InvariantStatus.PASS]
        if failed_invs:
            audit_events.append(
                {
                    "event_type": "INVARIANT_FAILED",
                    "call_id": call_input.call_id,
                    "agent_id": call_input.agent_id,
                    "payload": {
                        "failed_invariants": failed_invs,
                        "validation_status": val_status.value,
                    },
                }
            )

        audit_events.append(
            {
                "event_type": "CALL_VALIDATED",
                "call_id": call_input.call_id,
                "agent_id": call_input.agent_id,
                "payload": {
                    "validation_status": val_status.value,
                    "risk_score": risk.normalized_score,
                    "risk_level": risk.risk_level.value,
                    "violation_count": len(violations),
                    "payload_hash": payload_hash,
                },
            }
        )

        return {
            "eval_ctx": eval_ctx,
            "violations": violations,
            "risk": risk,
            "invariants": invariant_results,
            "validation_status": val_status,
            "failed_invariants": failed_invs,
            "audit_events": audit_events,
        }

    def ingest_call(self, session: Session, raw_payload: Dict[str, Any], commit: bool = True) -> IngestResult:
        """Ingest, validate, verify, score, and persist a single voice conversation record."""
        t0 = time.perf_counter()
        raw_call_id = str(raw_payload.get("call_id", "")) if isinstance(raw_payload, dict) else ""

        if not isinstance(raw_payload, dict):
            self._record_failure(session, None, "INVALID_PAYLOAD", "Payload must be a JSON object")
            if commit:
                session.commit()
            return IngestResult(
                call_id="UNKNOWN",
                status="ERROR",
                validation_status=ValidationStatus.VALIDATION_ERROR,
                error="Payload must be a JSON object",
            )

        try:
            call_input = CallRecordInput.model_validate(raw_payload)
        except ValidationError as exc:
            err_msg = str(exc)
            self._record_failure(session, raw_call_id or None, "SCHEMA_VALIDATION_ERROR", err_msg)
            if commit:
                session.commit()
            return IngestResult(
                call_id=raw_call_id or "UNKNOWN",
                status="ERROR",
                validation_status=ValidationStatus.VALIDATION_ERROR,
                error=err_msg,
                processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        payload_hash = canonical_payload_hash(raw_payload)

        with _INGEST_LOCK:
            existing = session.get(CallRecord, call_input.call_id)
            if existing is not None:
                if existing.payload_hash == payload_hash:
                    return IngestResult(
                        call_id=existing.call_id,
                        status="DUPLICATE_IGNORED",
                        validation_status=ValidationStatus(existing.validation_status),
                        risk_score=existing.risk_score,
                        risk_level=RiskLevel(existing.risk_level),
                        violation_count=len(existing.violations),
                        failed_invariants=[
                            i.invariant_id for i in existing.invariants if i.status != InvariantStatus.PASS.value
                        ],
                        processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                        duplicate=True,
                    )
                self._record_failure(
                    session,
                    call_input.call_id,
                    "IDEMPOTENCY_CONFLICT",
                    "Duplicate call_id received with differing payload content",
                )
                if commit:
                    session.commit()
                return IngestResult(
                    call_id=call_input.call_id,
                    status="CONFLICT",
                    validation_status=ValidationStatus.VALIDATION_ERROR,
                    duplicate=True,
                    error="Duplicate call_id received with differing payload hash; original record preserved.",
                    processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )

            try:
                prior_vios = self._get_prior_agent_violations(session, call_input.agent_id)
                outcome = self._evaluate_call(call_input, payload_hash, prior_vios)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

                eval_ctx: EvaluationContext = outcome["eval_ctx"]
                risk = outcome["risk"]
                val_status: ValidationStatus = outcome["validation_status"]

                call_row = CallRecord(
                    call_id=call_input.call_id,
                    agent_id=call_input.agent_id,
                    customer_id=call_input.customer_id,
                    timestamp=call_input.timestamp,
                    transcript_json=json.dumps([t.model_dump() for t in eval_ctx.turns]),
                    transcript_text=eval_ctx.full_transcript_text,
                    agent_response=call_input.agent_response,
                    agent_actions_json=json.dumps([a.model_dump() for a in call_input.agent_actions]),
                    intent_classification=call_input.intent_classification,
                    conversation_duration=call_input.conversation_duration,
                    call_status=call_input.call_status.value,
                    policy_category=call_input.policy_category,
                    unknown_policy_category=eval_ctx.unknown_policy_category,
                    transcript_truncated=eval_ctx.transcript_truncated,
                    ground_truth_violation=call_input.ground_truth_violation,
                    ground_truth_category=call_input.ground_truth_category,
                    validation_status=val_status.value,
                    risk_score=risk.normalized_score,
                    risk_level=risk.risk_level.value,
                    risk_breakdown_json=risk.model_dump_json(),
                    processing_latency_ms=latency_ms,
                    payload_hash=payload_hash,
                    ingested_at=datetime.now(timezone.utc),
                )
                session.add(call_row)
                session.flush()

                for v in outcome["violations"]:
                    evidence_hash = hashlib.sha256(v.evidence.encode("utf-8")).hexdigest()
                    session.add(
                        ViolationRecord(
                            violation_id=v.violation_id,
                            call_id=v.call_id,
                            rule_id=v.rule_id,
                            category=v.category,
                            severity=v.severity.value,
                            confidence=v.confidence,
                            evidence_hash=evidence_hash,
                            evidence=v.evidence,
                            detection_timestamp=v.detection_timestamp,
                            explanation=v.explanation,
                            recommended_action=v.recommended_action,
                        )
                    )

                for inv in outcome["invariants"]:
                    session.add(
                        InvariantCheckRecord(
                            call_id=call_input.call_id,
                            invariant_id=inv.invariant_id,
                            invariant_name=inv.invariant_name,
                            status=inv.status.value,
                            explanation=inv.explanation,
                            details_json=json.dumps(inv.details, default=str),
                            checked_at=inv.checked_at,
                        )
                    )

                AuditService.append_batch_events(session, outcome["audit_events"])
                if commit:
                    session.commit()

                log_event(
                    logger,
                    logging.INFO,
                    "Call validated",
                    call_id=call_input.call_id,
                    agent_id=call_input.agent_id,
                    validation_status=val_status.value,
                    risk_score=risk.normalized_score,
                    violations=len(outcome["violations"]),
                )
                return IngestResult(
                    call_id=call_input.call_id,
                    status="PROCESSED",
                    validation_status=val_status,
                    risk_score=risk.normalized_score,
                    risk_level=risk.risk_level,
                    violation_count=len(outcome["violations"]),
                    failed_invariants=outcome["failed_invariants"],
                    processing_latency_ms=latency_ms,
                    duplicate=False,
                )
            except IntegrityError:
                session.rollback()
                existing_after = session.get(CallRecord, call_input.call_id)
                if existing_after is not None and existing_after.payload_hash == payload_hash:
                    return IngestResult(
                        call_id=existing_after.call_id,
                        status="DUPLICATE_IGNORED",
                        validation_status=ValidationStatus(existing_after.validation_status),
                        risk_score=existing_after.risk_score,
                        risk_level=RiskLevel(existing_after.risk_level),
                        duplicate=True,
                        processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                    )
                self._record_failure(session, call_input.call_id, "DB_INTEGRITY_ERROR", "Database integrity failure")
                if commit:
                    session.commit()
                return IngestResult(
                    call_id=call_input.call_id,
                    status="ERROR",
                    validation_status=ValidationStatus.VALIDATION_ERROR,
                    error="Database integrity failure; failed closed per INV-08.",
                    processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )
            except Exception as exc:
                session.rollback()
                # INV-08: Failure of validation service must NEVER be interpreted as PASS
                self._record_failure(session, call_input.call_id, type(exc).__name__, str(exc))
                try:
                    AuditService.append_event(
                        session,
                        event_type="VALIDATION_ERROR",
                        call_id=call_input.call_id,
                        agent_id=call_input.agent_id,
                        payload={"error": str(exc), "error_type": type(exc).__name__},
                    )
                    if commit:
                        session.commit()
                except Exception:
                    session.rollback()
                log_event(
                    logger,
                    logging.ERROR,
                    "Validation service failed closed",
                    call_id=call_input.call_id,
                    error=str(exc),
                )
                return IngestResult(
                    call_id=call_input.call_id,
                    status="ERROR",
                    validation_status=ValidationStatus.VALIDATION_ERROR,
                    failed_invariants=["INV-08"],
                    error=f"Validation failed closed: {exc}",
                    processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )

    def ingest_batch(
        self,
        session: Session,
        raw_payloads: Iterable[Dict[str, Any]],
        chunk_size: int = 500,
    ) -> Dict[str, Any]:
        """High-throughput batch ingestion with in-batch deduplication and chunked commits."""
        results: List[IngestResult] = []
        processed = 0
        duplicates = 0
        conflicts = 0
        errors = 0

        batch_list = list(raw_payloads)
        for start in range(0, len(batch_list), chunk_size):
            chunk = batch_list[start : start + chunk_size]
            candidate_ids = [
                str(item.get("call_id", "")).strip()
                for item in chunk
                if isinstance(item, dict) and item.get("call_id")
            ]

            existing_hashes: Dict[str, tuple[str, str, float, str]] = {}
            if candidate_ids:
                rows = session.execute(
                    select(
                        CallRecord.call_id,
                        CallRecord.payload_hash,
                        CallRecord.validation_status,
                        CallRecord.risk_score,
                        CallRecord.risk_level,
                    ).where(CallRecord.call_id.in_(candidate_ids))
                ).all()
                for cid, phash, vstat, rscore, rlevel in rows:
                    existing_hashes[cid] = (phash, vstat, rscore, rlevel)

            # Also track agent prior violation counts in-memory within chunk
            agent_ids = {
                str(item.get("agent_id", "")).strip()
                for item in chunk
                if isinstance(item, dict) and item.get("agent_id")
            }
            agent_prior_map: Dict[str, int] = {}
            if agent_ids:
                prior_rows = session.execute(
                    select(CallRecord.agent_id, func.count(CallRecord.call_id))
                    .where(
                        CallRecord.agent_id.in_(agent_ids),
                        CallRecord.validation_status != ValidationStatus.VALIDATED_PASS.value,
                    )
                    .group_by(CallRecord.agent_id)
                ).all()
                agent_prior_map = {aid: int(cnt) for aid, cnt in prior_rows}

            new_calls: List[CallRecord] = []
            new_violations: List[ViolationRecord] = []
            new_invariants: List[InvariantCheckRecord] = []
            pending_audit_events: List[Dict[str, Any]] = []
            seen_in_chunk: Dict[str, str] = {}

            for raw_item in chunk:
                t0 = time.perf_counter()
                if not isinstance(raw_item, dict):
                    errors += 1
                    self._record_failure(session, None, "INVALID_PAYLOAD", "Item is not a JSON object")
                    results.append(
                        IngestResult(
                            call_id="UNKNOWN",
                            status="ERROR",
                            validation_status=ValidationStatus.VALIDATION_ERROR,
                            error="Item is not a JSON object",
                        )
                    )
                    continue

                raw_cid = str(raw_item.get("call_id", ""))
                try:
                    call_input = CallRecordInput.model_validate(raw_item)
                except ValidationError as exc:
                    errors += 1
                    self._record_failure(session, raw_cid or None, "SCHEMA_VALIDATION_ERROR", str(exc))
                    results.append(
                        IngestResult(
                            call_id=raw_cid or "UNKNOWN",
                            status="ERROR",
                            validation_status=ValidationStatus.VALIDATION_ERROR,
                            error=str(exc),
                            processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                        )
                    )
                    continue

                phash = canonical_payload_hash(raw_item)
                if call_input.call_id in existing_hashes:
                    prev_hash, prev_stat, prev_score, prev_lvl = existing_hashes[call_input.call_id]
                    if prev_hash == phash:
                        duplicates += 1
                        results.append(
                            IngestResult(
                                call_id=call_input.call_id,
                                status="DUPLICATE_IGNORED",
                                validation_status=ValidationStatus(prev_stat),
                                risk_score=prev_score,
                                risk_level=RiskLevel(prev_lvl),
                                duplicate=True,
                                processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                            )
                        )
                    else:
                        conflicts += 1
                        self._record_failure(session, call_input.call_id, "IDEMPOTENCY_CONFLICT", "Conflicting duplicate call_id")
                        results.append(
                            IngestResult(
                                call_id=call_input.call_id,
                                status="CONFLICT",
                                validation_status=ValidationStatus.VALIDATION_ERROR,
                                duplicate=True,
                                error="Duplicate call_id with different payload",
                                processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                            )
                        )
                    continue

                if call_input.call_id in seen_in_chunk:
                    if seen_in_chunk[call_input.call_id] == phash:
                        duplicates += 1
                        results.append(
                            IngestResult(
                                call_id=call_input.call_id,
                                status="DUPLICATE_IGNORED",
                                duplicate=True,
                                processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                            )
                        )
                    else:
                        conflicts += 1
                        results.append(
                            IngestResult(
                                call_id=call_input.call_id,
                                status="CONFLICT",
                                validation_status=ValidationStatus.VALIDATION_ERROR,
                                duplicate=True,
                                error="Conflicting duplicate call_id in batch",
                            )
                        )
                    continue

                try:
                    prior_cnt = agent_prior_map.get(call_input.agent_id, 0)
                    outcome = self._evaluate_call(call_input, phash, prior_cnt)
                    lat_ms = round((time.perf_counter() - t0) * 1000.0, 3)

                    eval_ctx: EvaluationContext = outcome["eval_ctx"]
                    risk = outcome["risk"]
                    val_status: ValidationStatus = outcome["validation_status"]

                    if val_status != ValidationStatus.VALIDATED_PASS:
                        agent_prior_map[call_input.agent_id] = prior_cnt + 1

                    seen_in_chunk[call_input.call_id] = phash
                    existing_hashes[call_input.call_id] = (
                        phash,
                        val_status.value,
                        risk.normalized_score,
                        risk.risk_level.value,
                    )

                    new_calls.append(
                        CallRecord(
                            call_id=call_input.call_id,
                            agent_id=call_input.agent_id,
                            customer_id=call_input.customer_id,
                            timestamp=call_input.timestamp,
                            transcript_json=json.dumps([t.model_dump() for t in eval_ctx.turns]),
                            transcript_text=eval_ctx.full_transcript_text,
                            agent_response=call_input.agent_response,
                            agent_actions_json=json.dumps([a.model_dump() for a in call_input.agent_actions]),
                            intent_classification=call_input.intent_classification,
                            conversation_duration=call_input.conversation_duration,
                            call_status=call_input.call_status.value,
                            policy_category=call_input.policy_category,
                            unknown_policy_category=eval_ctx.unknown_policy_category,
                            transcript_truncated=eval_ctx.transcript_truncated,
                            ground_truth_violation=call_input.ground_truth_violation,
                            ground_truth_category=call_input.ground_truth_category,
                            validation_status=val_status.value,
                            risk_score=risk.normalized_score,
                            risk_level=risk.risk_level.value,
                            risk_breakdown_json=risk.model_dump_json(),
                            processing_latency_ms=lat_ms,
                            payload_hash=phash,
                            ingested_at=datetime.now(timezone.utc),
                        )
                    )
                    for v in outcome["violations"]:
                        ev_hash = hashlib.sha256(v.evidence.encode("utf-8")).hexdigest()
                        new_violations.append(
                            ViolationRecord(
                                violation_id=v.violation_id,
                                call_id=v.call_id,
                                rule_id=v.rule_id,
                                category=v.category,
                                severity=v.severity.value,
                                confidence=v.confidence,
                                evidence_hash=ev_hash,
                                evidence=v.evidence,
                                detection_timestamp=v.detection_timestamp,
                                explanation=v.explanation,
                                recommended_action=v.recommended_action,
                            )
                        )
                    for inv in outcome["invariants"]:
                        new_invariants.append(
                            InvariantCheckRecord(
                                call_id=call_input.call_id,
                                invariant_id=inv.invariant_id,
                                invariant_name=inv.invariant_name,
                                status=inv.status.value,
                                explanation=inv.explanation,
                                details_json=json.dumps(inv.details, default=str),
                                checked_at=inv.checked_at,
                            )
                        )
                    pending_audit_events.extend(outcome["audit_events"])
                    processed += 1
                    results.append(
                        IngestResult(
                            call_id=call_input.call_id,
                            status="PROCESSED",
                            validation_status=val_status,
                            risk_score=risk.normalized_score,
                            risk_level=risk.risk_level,
                            violation_count=len(outcome["violations"]),
                            failed_invariants=outcome["failed_invariants"],
                            processing_latency_ms=lat_ms,
                            duplicate=False,
                        )
                    )
                except Exception as exc:
                    errors += 1
                    self._record_failure(session, call_input.call_id, type(exc).__name__, str(exc))
                    results.append(
                        IngestResult(
                            call_id=call_input.call_id,
                            status="ERROR",
                            validation_status=ValidationStatus.VALIDATION_ERROR,
                            failed_invariants=["INV-08"],
                            error=str(exc),
                            processing_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                        )
                    )

            if new_calls:
                session.add_all(new_calls)
                session.flush()
            if new_violations:
                session.add_all(new_violations)
            if new_invariants:
                session.add_all(new_invariants)
            if pending_audit_events:
                AuditService.append_batch_events(session, pending_audit_events)
            session.commit()

        return {
            "total_received": len(batch_list),
            "processed": processed,
            "duplicates_ignored": duplicates,
            "conflicts": conflicts,
            "errors": errors,
            "results": results,
        }

    def ingest_jsonl_lines(self, session: Session, lines: Iterable[str], chunk_size: int = 500) -> Dict[str, Any]:
        """Parse and ingest JSONL lines, isolating invalid JSON lines without aborting valid records."""
        parsed_payloads: List[Dict[str, Any]] = []
        parse_errors: List[IngestResult] = []

        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
                if not isinstance(obj, dict):
                    raise ValueError("JSONL line is not a JSON object")
                parsed_payloads.append(obj)
            except Exception as exc:
                self._record_failure(session, None, "INVALID_JSONL_LINE", f"Line {idx}: {exc}")
                parse_errors.append(
                    IngestResult(
                        call_id=f"LINE-{idx}",
                        status="ERROR",
                        validation_status=ValidationStatus.VALIDATION_ERROR,
                        error=f"Invalid JSON at line {idx}: {exc}",
                    )
                )

        if parse_errors:
            session.commit()

        summary = self.ingest_batch(session, parsed_payloads, chunk_size=chunk_size) if parsed_payloads else {
            "total_received": 0,
            "processed": 0,
            "duplicates_ignored": 0,
            "conflicts": 0,
            "errors": 0,
            "results": [],
        }
        summary["total_received"] += len(parse_errors)
        summary["errors"] += len(parse_errors)
        summary["results"] = parse_errors + summary["results"]
        return summary

    def ingest_jsonl_file(self, session: Session, path: str | Path, chunk_size: int = 500) -> Dict[str, Any]:
        """Load and ingest a JSONL file from disk."""
        file_path = Path(path)
        with file_path.open("r", encoding="utf-8") as fh:
            return self.ingest_jsonl_lines(session, fh, chunk_size=chunk_size)
