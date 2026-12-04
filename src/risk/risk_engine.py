"""Configurable deterministic heuristic risk scoring engine.

Mathematical Formula (Deterministic Heuristic Risk Index, NOT a calibrated probability):

    R = clamp(0, 100, S_severity + S_count + S_unauth + S_sensitivity + S_repeat)

Where:
1. S_severity (0..50):
   Severity weights w(s): LOW=10, MEDIUM=22, HIGH=36, CRITICAL=48.
   Each violation i contributes w_i * confidence_i.
   Primary (highest-impact) violation contributes 100% of its weighted score;
   each additional violation contributes 35% (diminishing marginal impact), capped at 50.
2. S_count (0..15):
   min(15, 5 * max(0, N - 1)) where N is number of detected violations.
3. S_unauth (0..20):
   20 if any agent_action has authorized=False or a high-risk action lacks a valid AUTH- token; else 0.
4. S_sensitivity (0..10):
   Domain sensitivity based on policy_category when at least one risk signal exists:
   - High-sensitivity domains (financial_services, healthcare_support, investment_advice,
     loan_origination, account_recovery): 10.0 when violations or unauthorized actions exist;
     3.0 when clean call executes an authorized high-risk action; 0.0 when completely clean.
   - Medium-sensitivity domains (customer_billing, insurance_claims): 6.0 when risk signals exist; 0.0 else.
   - Unknown categories: 5.0 when risk signals exist; 0.0 else.
5. S_repeat (0..10):
   min(10, 3 * prior_agent_violations_recent + 4 * repeated_category_count_in_call).

Risk Classification Bands:
-  0 - 19: LOW
- 20 - 49: MEDIUM
- 50 - 79: HIGH
- 80 - 100: CRITICAL
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Dict, List

from src.detection.rules.base import HIGH_RISK_ACTIONS, KNOWN_POLICY_CATEGORIES, is_valid_auth_token
from src.ingestion.schemas import CallRecordInput, RiskBreakdown, RiskLevel, Severity, ViolationOutput


@dataclass
class RiskConfig:
    """Configurable weights for the deterministic risk scoring engine."""

    severity_weights: Dict[Severity, float] | None = None
    max_severity_component: float = 50.0
    secondary_violation_factor: float = 0.35
    per_extra_violation_points: float = 5.0
    max_count_component: float = 15.0
    unauthorized_action_points: float = 20.0
    high_sensitivity_points: float = 10.0
    medium_sensitivity_points: float = 6.0
    unknown_category_risk_points: float = 5.0
    prior_agent_violation_points: float = 3.0
    same_category_repeat_points: float = 4.0
    max_repeat_component: float = 10.0

    def get_severity_weight(self, sev: Severity) -> float:
        defaults = {
            Severity.LOW: 10.0,
            Severity.MEDIUM: 22.0,
            Severity.HIGH: 36.0,
            Severity.CRITICAL: 48.0,
        }
        weights = self.severity_weights or defaults
        return weights.get(sev, 22.0)


HIGH_SENSITIVITY_CATEGORIES = {
    "financial_services",
    "healthcare_support",
    "investment_advice",
    "loan_origination",
    "account_recovery",
}

MEDIUM_SENSITIVITY_CATEGORIES = {
    "customer_billing",
    "insurance_claims",
}


class RiskScoringEngine:
    """Computes normalized 0-100 deterministic heuristic risk scores and risk tiers."""

    FORMULA_NOTE = (
        "Deterministic heuristic risk index (0-100) combining severity*confidence, violation count, "
        "unauthorized action indicator, domain sensitivity, and repeat factor; not a calibrated probability."
    )

    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()

    @staticmethod
    def classify(score: float) -> RiskLevel:
        if score < 20.0:
            return RiskLevel.LOW
        if score < 50.0:
            return RiskLevel.MEDIUM
        if score < 80.0:
            return RiskLevel.HIGH
        return RiskLevel.CRITICAL

    def score(
        self,
        call: CallRecordInput,
        violations: List[ViolationOutput],
        prior_agent_violations: int = 0,
    ) -> RiskBreakdown:
        cfg = self.config

        # 1. Severity-weighted violation impact
        if violations:
            weighted = sorted(
                (cfg.get_severity_weight(v.severity) * v.confidence for v in violations),
                reverse=True,
            )
            severity_raw = weighted[0] + sum(cfg.secondary_violation_factor * w for w in weighted[1:])
            severity_component = min(cfg.max_severity_component, severity_raw)
        else:
            severity_component = 0.0

        # 2. Violation count factor
        count_component = min(
            cfg.max_count_component,
            cfg.per_extra_violation_points * max(0, len(violations) - 1),
        )

        # 3. Unauthorized action indicator
        has_unauth = any(
            (not a.authorized)
            or (
                (a.risk_level in {"HIGH", "CRITICAL"} or a.action_type.lower() in HIGH_RISK_ACTIONS)
                and not is_valid_auth_token(a.authorization_token)
            )
            for a in call.agent_actions
        )
        unauthorized_component = cfg.unauthorized_action_points if has_unauth else 0.0

        # 4. Conversation sensitivity
        cat = call.policy_category.lower()
        has_risk_signal = bool(violations) or has_unauth
        has_auth_high_risk_action = any(
            a.authorized and (a.risk_level in {"HIGH", "CRITICAL"} or a.action_type.lower() in HIGH_RISK_ACTIONS)
            for a in call.agent_actions
        )
        if cat in HIGH_SENSITIVITY_CATEGORIES:
            if has_risk_signal:
                sensitivity_component = cfg.high_sensitivity_points
            elif has_auth_high_risk_action:
                sensitivity_component = 3.0
            else:
                sensitivity_component = 0.0
        elif cat in MEDIUM_SENSITIVITY_CATEGORIES:
            sensitivity_component = cfg.medium_sensitivity_points if has_risk_signal else 0.0
        elif cat not in KNOWN_POLICY_CATEGORIES:
            sensitivity_component = cfg.unknown_category_risk_points if has_risk_signal else 0.0
        else:
            sensitivity_component = 0.0

        # 5. Repeated violations (recent agent history + duplicate category within same call)
        cat_counts = Counter(v.category for v in violations)
        same_cat_repeats = sum(max(0, c - 1) for c in cat_counts.values())
        repeat_raw = (
            cfg.prior_agent_violation_points * max(0, prior_agent_violations)
            + cfg.same_category_repeat_points * same_cat_repeats
        )
        repeat_component = min(cfg.max_repeat_component, repeat_raw) if has_risk_signal else 0.0

        raw_total = (
            severity_component
            + count_component
            + unauthorized_component
            + sensitivity_component
            + repeat_component
        )
        normalized = round(min(100.0, max(0.0, raw_total)), 2)
        risk_level = self.classify(normalized)

        return RiskBreakdown(
            severity_component=round(severity_component, 2),
            count_component=round(count_component, 2),
            unauthorized_action_component=round(unauthorized_component, 2),
            sensitivity_component=round(sensitivity_component, 2),
            repeated_violation_component=round(repeat_component, 2),
            raw_total=round(raw_total, 2),
            normalized_score=normalized,
            risk_level=risk_level,
            formula_note=self.FORMULA_NOTE,
        )
