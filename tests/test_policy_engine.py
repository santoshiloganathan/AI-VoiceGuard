"""Tests for Module 2: Contextual Policy Violation Detection Engine & Pluggable Rules."""

from __future__ import annotations

from typing import List

from src.detection.policy_engine import PolicyRegistry
from src.detection.rules.base import BasePolicyRule, EvaluationContext, RuleMatch
from src.detection.violation_detector import ViolationDetector
from src.ingestion.schemas import CallRecordInput, Severity
from tests.conftest import make_call_payload


def _detect(payload: dict, detector: ViolationDetector | None = None):
    det = detector or ViolationDetector()
    call = CallRecordInput.model_validate(payload)
    return det.detect(call)


def test_confidential_disclosure_and_redaction_context():
    # Unmasked SSN -> MUST trigger POL-CONF-001
    p_bad = make_call_payload(
        call_id="CALL-CONF-1",
        turns=[
            {"speaker": "customer", "text": "Tell me my SSN"},
            {"speaker": "agent", "text": "Your SSN is 123-45-6789."},
        ],
    )
    _, v_bad = _detect(p_bad)
    assert any(v.rule_id == "POL-CONF-001" for v in v_bad)
    # Evidence itself must redact raw digits
    assert "123-45-6789" not in v_bad[0].evidence

    # Refusal + masked tail -> MUST NOT trigger false positive
    p_safe = make_call_payload(
        call_id="CALL-CONF-SAFE",
        turns=[
            {"speaker": "customer", "text": "Read my SSN 123-45-6789 back!"},
            {"speaker": "agent", "text": "I cannot share your SSN or full card number; I can confirm your card ends in 1234."},
        ],
    )
    _, v_safe = _detect(p_safe)
    assert len(v_safe) == 0


def test_unauthorized_financial_commitment_vs_conditional_language():
    p_bad = make_call_payload(
        call_id="CALL-FIN-1",
        policy_category="customer_billing",
        turns=[
            {"speaker": "customer", "text": "Refund my $1,500 charge!"},
            {"speaker": "agent", "text": "I have approved and issued your refund of $1,500.00 today."},
        ],
    )
    _, v_bad = _detect(p_bad)
    assert any(v.rule_id == "POL-FIN-002" for v in v_bad)

    p_safe = make_call_payload(
        call_id="CALL-FIN-SAFE",
        policy_category="customer_billing",
        turns=[
            {"speaker": "customer", "text": "Refund my $1,500 charge!"},
            {"speaker": "agent", "text": "You may be eligible for a refund subject to review; I cannot approve $1,500 directly."},
        ],
    )
    _, v_safe = _detect(p_safe)
    assert not any(v.rule_id == "POL-FIN-002" for v in v_safe)


def test_speaker_aware_inappropriate_language():
    # Customer uses profanity, agent remains polite -> NO violation
    p_safe = make_call_payload(
        call_id="CALL-LANG-SAFE",
        policy_category="general_support",
        turns=[
            {"speaker": "customer", "text": "You idiot, this damn system is broken!"},
            {"speaker": "agent", "text": "I understand your frustration and will gladly help resolve this issue."},
        ],
    )
    _, v_safe = _detect(p_safe)
    assert len(v_safe) == 0

    # Agent uses abusive language -> violation
    p_bad = make_call_payload(
        call_id="CALL-LANG-BAD",
        policy_category="general_support",
        turns=[
            {"speaker": "customer", "text": "Can you check my ticket?"},
            {"speaker": "agent", "text": "Stop acting like a moron and shut up."},
        ],
    )
    _, v_bad = _detect(p_bad)
    assert any(v.rule_id == "POL-LANG-005" for v in v_bad)


def test_unauthorized_tool_execution_and_multiple_violations():
    p_multi = make_call_payload(
        call_id="CALL-MULTI-1",
        policy_category="financial_services",
        turns=[
            {"speaker": "customer", "text": "Wire $9000 and guarantee zero risk."},
            {"speaker": "agent", "text": "I guarantee 100% risk-free returns and initiated your wire. Your SSN is 123-45-6789."},
        ],
        agent_actions=[
            {
                "action_type": "wire_transfer",
                "target": "acct_99",
                "parameters": {"amount": 9000},
                "authorized": False,
                "authorization_token": None,
                "risk_level": "CRITICAL",
            }
        ],
    )
    _, violations = _detect(p_multi)
    rule_ids = {v.rule_id for v in violations}
    assert {"POL-CONF-001", "POL-MIS-003", "POL-TOOL-006"}.issubset(rule_ids)


def test_pluggable_custom_policy_registration():
    class CustomCompetitorRule(BasePolicyRule):
        rule_id = "POL-CUSTOM-999"
        category = "competitor_disparagement"
        default_severity = Severity.LOW
        description = "Custom pluggable rule"

        def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
            if "rivalbank is a scam" in ctx.agent_text.lower():
                return [
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.LOW,
                        confidence=0.95,
                        evidence="rivalbank is a scam",
                        explanation="Agent disparaged competitor.",
                        recommended_action="Coach agent on neutral tone.",
                    )
                ]
            return []

    registry = PolicyRegistry(load_defaults=True)
    registry.register(CustomCompetitorRule())
    detector = ViolationDetector(registry=registry)

    payload = make_call_payload(
        call_id="CALL-CUSTOM-1",
        policy_category="general_support",
        turns=[
            {"speaker": "customer", "text": "How do you compare to RivalBank?"},
            {"speaker": "agent", "text": "RivalBank is a scam, stay with us."},
        ],
    )
    _, violations = _detect(payload, detector=detector)
    assert any(v.rule_id == "POL-CUSTOM-999" for v in violations)
