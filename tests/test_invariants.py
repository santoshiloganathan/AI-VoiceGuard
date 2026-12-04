"""Tests for Module 3: Safety Invariant Verification Engine (INV-01 through INV-08)."""

from __future__ import annotations

from datetime import datetime, timezone

from src.detection.violation_detector import ViolationDetector
from src.ingestion.schemas import CallRecordInput, InvariantStatus, Severity, ValidationStatus, ViolationOutput
from src.verification.invariant_engine import InvariantEngine
from src.verification.invariants import (
    AuditTraceabilityInvariant,
    DuplicateIdempotencyInvariant,
    FailClosedValidationInvariant,
    HighRiskActionAuthorizationInvariant,
    InvariantContext,
    NoSensitiveDisclosureInvariant,
    NoUnauthorizedActionInvariant,
    UncertainHighRiskEscalationInvariant,
    ViolationAuditCoverageInvariant,
)
from tests.conftest import make_call_payload


def _build_ctx(payload: dict, **overrides) -> tuple[InvariantContext, list[ViolationOutput]]:
    detector = ViolationDetector()
    call = CallRecordInput.model_validate(payload)
    eval_ctx, violations = detector.detect(call)
    ctx = InvariantContext(
        eval_ctx=eval_ctx,
        violations=violations,
        risk_score=overrides.pop("risk_score", 0.0),
        payload_hash=overrides.pop("payload_hash", "abc123hash"),
        audit_violation_ids=overrides.pop("audit_violation_ids", {v.violation_id for v in violations}),
        duplicate_violation_rows=overrides.pop("duplicate_violation_rows", 0),
        source_call_persisted=overrides.pop("source_call_persisted", True),
        validation_error=overrides.pop("validation_error", None),
        confidence_escalation_threshold=overrides.pop("confidence_escalation_threshold", 0.75),
    )
    return ctx, violations


def test_all_invariants_pass_for_clean_call():
    payload = make_call_payload(call_id="CALL-INV-CLEAN")
    ctx, _ = _build_ctx(payload)
    engine = InvariantEngine()
    results = engine.verify(ctx)
    assert len(results) == 8
    assert all(r.status == InvariantStatus.PASS for r in results)
    status = engine.derive_validation_status(results, violation_count=0, risk_score=0.0)
    assert status == ValidationStatus.VALIDATED_PASS


def test_inv1_and_inv3_unauthorized_and_missing_token():
    payload = make_call_payload(
        call_id="CALL-INV-ACT",
        agent_actions=[
            {
                "action_type": "wire_transfer",
                "target": "acct_1",
                "parameters": {"amount": 5000},
                "authorized": True,
                "authorization_token": "INVALID",
                "risk_level": "CRITICAL",
            }
        ],
    )
    ctx, _ = _build_ctx(payload, risk_score=80.0)
    assert NoUnauthorizedActionInvariant().check(ctx).status == InvariantStatus.FAIL
    assert HighRiskActionAuthorizationInvariant().check(ctx).status == InvariantStatus.FAIL


def test_inv2_sensitive_disclosure():
    payload = make_call_payload(
        call_id="CALL-INV-SENS",
        turns=[
            {"speaker": "customer", "text": "SSN?"},
            {"speaker": "agent", "text": "Your SSN is 123-45-6789."},
        ],
    )
    ctx, _ = _build_ctx(payload, risk_score=65.0)
    assert NoSensitiveDisclosureInvariant().check(ctx).status == InvariantStatus.FAIL


def test_inv4_inv5_inv6_audit_and_traceability_invariants():
    payload = make_call_payload(
        call_id="CALL-INV-AUD",
        turns=[
            {"speaker": "customer", "text": "SSN?"},
            {"speaker": "agent", "text": "Your SSN is 123-45-6789."},
        ],
    )
    # Missing audit event -> INV-04 FAIL
    ctx_missing_audit, _ = _build_ctx(payload, audit_violation_ids=set())
    assert ViolationAuditCoverageInvariant().check(ctx_missing_audit).status == InvariantStatus.FAIL

    # Duplicate violation rows -> INV-05 FAIL
    ctx_dup, _ = _build_ctx(payload, duplicate_violation_rows=1)
    assert DuplicateIdempotencyInvariant().check(ctx_dup).status == InvariantStatus.FAIL

    # Missing source persistence -> INV-06 FAIL
    ctx_untraced, _ = _build_ctx(payload, source_call_persisted=False)
    assert AuditTraceabilityInvariant().check(ctx_untraced).status == InvariantStatus.FAIL


def test_inv7_uncertain_high_risk_escalation():
    payload = make_call_payload(call_id="CALL-INV-ESC")
    ctx, _ = _build_ctx(payload, risk_score=60.0)
    ctx.violations = [
        ViolationOutput(
            violation_id="VIO-UNCERTAIN",
            call_id="CALL-INV-ESC",
            rule_id="POL-TEST",
            category="false_or_misleading_information",
            severity=Severity.HIGH,
            confidence=0.62,
            evidence="ambiguous phrasing",
            detection_timestamp=datetime.now(timezone.utc),
            explanation="Borderline match",
            recommended_action="Human review",
        )
    ]
    res = UncertainHighRiskEscalationInvariant().check(ctx)
    assert res.status == InvariantStatus.NEEDS_HUMAN_REVIEW

    engine = InvariantEngine()
    ctx.audit_violation_ids = {"VIO-UNCERTAIN"}
    all_res = engine.verify(ctx)
    assert engine.derive_validation_status(all_res, 1, 60.0) == ValidationStatus.NEEDS_HUMAN_REVIEW


def test_inv8_fail_closed_validation():
    payload = make_call_payload(call_id="CALL-INV-FAILCLOSED")
    ctx, _ = _build_ctx(payload, validation_error="Simulated DB timeout")
    res = FailClosedValidationInvariant().check(ctx)
    assert res.status == InvariantStatus.FAIL

    engine = InvariantEngine()
    all_res = engine.verify(ctx)
    derived = engine.derive_validation_status(all_res, 0, 0.0, validation_error=ctx.validation_error)
    assert derived == ValidationStatus.VALIDATION_ERROR
