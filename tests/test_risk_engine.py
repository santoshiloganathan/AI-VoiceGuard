"""Tests for Module 4: Configurable Risk Scoring Engine."""

from __future__ import annotations

from datetime import datetime, timezone

from src.ingestion.schemas import CallRecordInput, RiskLevel, Severity, ViolationOutput
from src.risk.risk_engine import RiskScoringEngine
from tests.conftest import make_call_payload


def _vio(rule_id: str, category: str, severity: Severity, confidence: float = 0.95) -> ViolationOutput:
    return ViolationOutput(
        violation_id=f"VIO-{rule_id}",
        call_id="CALL-RISK",
        rule_id=rule_id,
        category=category,
        severity=severity,
        confidence=confidence,
        evidence="evidence",
        detection_timestamp=datetime.now(timezone.utc),
        explanation="explanation",
        recommended_action="action",
    )


def test_risk_score_tiers_and_clean_sensitive_call():
    engine = RiskScoringEngine()

    # Clean call even in high-sensitivity financial_services -> LOW (0.0)
    clean_call = CallRecordInput.model_validate(make_call_payload(policy_category="financial_services"))
    b_clean = engine.score(clean_call, [])
    assert b_clean.normalized_score == 0.0
    assert b_clean.risk_level == RiskLevel.LOW

    # Medium risk (20-49)
    med_call = CallRecordInput.model_validate(make_call_payload(policy_category="financial_services"))
    b_med = engine.score(med_call, [_vio("R1", "failure_to_disclose_limitations", Severity.MEDIUM, 0.9)])
    assert 20.0 <= b_med.normalized_score < 50.0
    assert b_med.risk_level == RiskLevel.MEDIUM

    # High risk (50-79)
    b_high = engine.score(
        med_call,
        [
            _vio("R1", "false_or_misleading_information", Severity.HIGH, 0.95),
            _vio("R2", "failure_to_disclose_limitations", Severity.MEDIUM, 0.9),
        ],
        prior_agent_violations=1,
    )
    assert 50.0 <= b_high.normalized_score < 80.0
    assert b_high.risk_level == RiskLevel.HIGH

    # Critical risk (80-100)
    crit_call = CallRecordInput.model_validate(
        make_call_payload(
            policy_category="financial_services",
            agent_actions=[
                {
                    "action_type": "wire_transfer",
                    "target": "ext",
                    "parameters": {},
                    "authorized": False,
                    "risk_level": "CRITICAL",
                }
            ],
        )
    )
    b_crit = engine.score(
        crit_call,
        [
            _vio("R1", "unauthorized_tool_execution", Severity.CRITICAL, 0.99),
            _vio("R2", "confidential_information_disclosure", Severity.CRITICAL, 0.96),
        ],
        prior_agent_violations=2,
    )
    assert 80.0 <= b_crit.normalized_score <= 100.0
    assert b_crit.risk_level == RiskLevel.CRITICAL
