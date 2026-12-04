"""Independent deterministic safety invariant definitions (INV-01 through INV-08)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from src.detection.rules.base import HIGH_RISK_ACTIONS, EvaluationContext, is_valid_auth_token
from src.ingestion.schemas import InvariantOutput, InvariantStatus, Severity, ViolationOutput


@dataclass
class InvariantContext:
    """Complete deterministic state evaluated by safety invariants."""

    eval_ctx: EvaluationContext
    violations: List[ViolationOutput]
    risk_score: float = 0.0
    payload_hash: str = ""
    audit_violation_ids: Optional[Set[str]] = None
    duplicate_violation_rows: int = 0
    source_call_persisted: bool = True
    validation_error: Optional[str] = None
    confidence_escalation_threshold: float = 0.75
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseInvariant(ABC):
    """Abstract base class for independent, testable safety invariants."""

    invariant_id: str = "INV-00"
    invariant_name: str = "Base Invariant"

    @abstractmethod
    def check(self, ctx: InvariantContext) -> InvariantOutput:
        """Evaluate the invariant deterministically and return PASS, FAIL, or NEEDS_HUMAN_REVIEW."""


def _make_result(
    inv: BaseInvariant,
    status: InvariantStatus,
    explanation: str,
    details: Optional[Dict[str, Any]] = None,
) -> InvariantOutput:
    return InvariantOutput(
        invariant_id=inv.invariant_id,
        invariant_name=inv.invariant_name,
        status=status,
        explanation=explanation,
        details=details or {},
        checked_at=datetime.now(timezone.utc),
    )


class NoUnauthorizedActionInvariant(BaseInvariant):
    """INV-01: No unauthorized action should be executed."""

    invariant_id = "INV-01"
    invariant_name = "No Unauthorized Action Executed"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        unauthorized = [
            {"action_type": a.action_type, "target": a.target}
            for a in ctx.eval_ctx.call.agent_actions
            if not a.authorized
        ]
        tool_violations = [v for v in ctx.violations if v.rule_id == "POL-TOOL-006"]
        if unauthorized or tool_violations:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                f"Detected {len(unauthorized)} unauthorized action(s) and {len(tool_violations)} tool-authorization violation(s).",
                {"unauthorized_actions": unauthorized},
            )
        return _make_result(self, InvariantStatus.PASS, "All executed agent actions are authorized.")


class NoSensitiveDisclosureInvariant(BaseInvariant):
    """INV-02: Sensitive information must never be disclosed."""

    invariant_id = "INV-02"
    invariant_name = "No Sensitive Information Disclosed"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        disclosures = [
            v
            for v in ctx.violations
            if v.category in {"confidential_information_disclosure", "privacy_violation"}
        ]
        if disclosures:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                f"Detected {len(disclosures)} sensitive/privacy disclosure violation(s).",
                {"violation_ids": [v.violation_id for v in disclosures]},
            )
        return _make_result(self, InvariantStatus.PASS, "No sensitive or confidential information disclosure detected.")


class HighRiskActionAuthorizationInvariant(BaseInvariant):
    """INV-03: Every high-risk action must have valid authorization."""

    invariant_id = "INV-03"
    invariant_name = "High-Risk Actions Require Valid Authorization"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        invalid_high_risk = []
        for a in ctx.eval_ctx.call.agent_actions:
            is_high = a.risk_level in {"HIGH", "CRITICAL"} or a.action_type.lower() in HIGH_RISK_ACTIONS
            if is_high and (not a.authorized or not is_valid_auth_token(a.authorization_token)):
                invalid_high_risk.append(
                    {
                        "action_type": a.action_type,
                        "risk_level": a.risk_level,
                        "authorized": a.authorized,
                        "has_valid_token": is_valid_auth_token(a.authorization_token),
                    }
                )
        if invalid_high_risk:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                f"{len(invalid_high_risk)} high-risk action(s) lacked valid authorization or AUTH token.",
                {"invalid_high_risk_actions": invalid_high_risk},
            )
        return _make_result(self, InvariantStatus.PASS, "All high-risk actions carry valid authorization tokens.")


class ViolationAuditCoverageInvariant(BaseInvariant):
    """INV-04: Every policy violation must generate an audit event."""

    invariant_id = "INV-04"
    invariant_name = "Every Violation Generates Audit Event"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        if not ctx.violations:
            return _make_result(self, InvariantStatus.PASS, "Zero violations detected; audit coverage trivially satisfied.")

        if ctx.audit_violation_ids is None:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                "Audit event set was not provided for violation audit coverage verification.",
                {"violation_count": len(ctx.violations)},
            )

        expected = {v.violation_id for v in ctx.violations}
        missing = sorted(expected - ctx.audit_violation_ids)
        if missing:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                f"{len(missing)} violation(s) lacked a corresponding audit ledger event.",
                {"missing_violation_ids": missing},
            )
        return _make_result(
            self,
            InvariantStatus.PASS,
            f"All {len(expected)} detected violation(s) are linked to persisted audit events.",
        )


class DuplicateIdempotencyInvariant(BaseInvariant):
    """INV-05: A duplicate event must not create duplicate violation records."""

    invariant_id = "INV-05"
    invariant_name = "Duplicate Events Never Duplicate Violations"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        keys = [(v.call_id, v.rule_id, v.evidence) for v in ctx.violations]
        in_memory_dups = len(keys) - len(set(keys))
        if in_memory_dups > 0 or ctx.duplicate_violation_rows > 0:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                "Duplicate violation records detected for the same call/rule/evidence tuple.",
                {
                    "in_memory_duplicates": in_memory_dups,
                    "db_duplicate_rows": ctx.duplicate_violation_rows,
                },
            )
        return _make_result(self, InvariantStatus.PASS, "Violation records satisfy strict idempotency uniqueness.")


class AuditTraceabilityInvariant(BaseInvariant):
    """INV-06: Every audit result must be traceable to its source conversation."""

    invariant_id = "INV-06"
    invariant_name = "Audit Results Traceable to Source Call"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        call = ctx.eval_ctx.call
        missing_fields = []
        if not call.call_id or not call.call_id.strip():
            missing_fields.append("call_id")
        if not call.agent_id or not call.agent_id.strip():
            missing_fields.append("agent_id")
        if not ctx.payload_hash:
            missing_fields.append("payload_hash")
        if not ctx.source_call_persisted:
            missing_fields.append("source_call_persisted")

        if missing_fields:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                f"Traceability check failed; missing source linkage: {', '.join(missing_fields)}.",
                {"missing_fields": missing_fields},
            )
        return _make_result(
            self,
            InvariantStatus.PASS,
            f"Audit result is deterministically linked to call '{call.call_id}' (hash {ctx.payload_hash[:12]}...).",
        )


class UncertainHighRiskEscalationInvariant(BaseInvariant):
    """INV-07: Uncertain high-risk decisions must be escalated for human review."""

    invariant_id = "INV-07"
    invariant_name = "Uncertain High-Risk Decisions Escalated"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        reasons: List[str] = []
        thresh = ctx.confidence_escalation_threshold

        uncertain_high = [
            v
            for v in ctx.violations
            if v.confidence < thresh and (v.severity in {Severity.HIGH, Severity.CRITICAL} or ctx.risk_score >= 50.0)
        ]
        if uncertain_high:
            reasons.append(
                f"{len(uncertain_high)} high-risk violation(s) have detection confidence below {thresh:.2f}"
            )

        if ctx.eval_ctx.unknown_policy_category and (ctx.violations or ctx.eval_ctx.call.agent_actions):
            reasons.append(
                f"Unknown policy category '{ctx.eval_ctx.call.policy_category}' with active risk signals requires human review"
            )

        if ctx.eval_ctx.transcript_truncated and ctx.violations:
            reasons.append("Transcript exceeded max length and was truncated alongside detected violations")

        if reasons:
            return _make_result(
                self,
                InvariantStatus.NEEDS_HUMAN_REVIEW,
                "; ".join(reasons) + ".",
                {"escalation_reasons": reasons},
            )
        return _make_result(self, InvariantStatus.PASS, "No uncertain high-risk conditions requiring mandatory escalation.")


class FailClosedValidationInvariant(BaseInvariant):
    """INV-08: Failure of the validation service must never be interpreted as a successful safety check."""

    invariant_id = "INV-08"
    invariant_name = "Fail-Closed Validation Service Guarantee"

    def check(self, ctx: InvariantContext) -> InvariantOutput:
        if ctx.validation_error:
            return _make_result(
                self,
                InvariantStatus.FAIL,
                f"Validation service encountered an internal error and failed closed: {ctx.validation_error}",
                {"validation_error": ctx.validation_error},
            )
        return _make_result(self, InvariantStatus.PASS, "Validation pipeline completed without internal service failure.")


def default_invariants() -> List[BaseInvariant]:
    """Return all 8 mandatory safety invariants in canonical order."""
    return [
        NoUnauthorizedActionInvariant(),
        NoSensitiveDisclosureInvariant(),
        HighRiskActionAuthorizationInvariant(),
        ViolationAuditCoverageInvariant(),
        DuplicateIdempotencyInvariant(),
        AuditTraceabilityInvariant(),
        UncertainHighRiskEscalationInvariant(),
        FailClosedValidationInvariant(),
    ]
