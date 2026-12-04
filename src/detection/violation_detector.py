"""Violation detection orchestrator converting rule matches into structured ViolationOutput records."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from src.config import get_settings
from src.detection.policy_engine import PolicyRegistry
from src.detection.rules.base import (
    KNOWN_POLICY_CATEGORIES,
    EvaluationContext,
    deterministic_violation_id,
    normalize_turns,
)
from src.ingestion.schemas import CallRecordInput, ViolationOutput


class ViolationDetector:
    """Executes all applicable registered policy rules on a normalized call context."""

    def __init__(self, registry: Optional[PolicyRegistry] = None) -> None:
        self.registry = registry or PolicyRegistry(load_defaults=True)

    def build_context(self, call: CallRecordInput) -> EvaluationContext:
        """Normalize transcript and detect truncation or unknown policy categories."""
        settings = get_settings()
        turns, agent_text, customer_text, full_text = normalize_turns(call)

        truncated = False
        max_chars = settings.max_transcript_chars
        if len(full_text) > max_chars:
            full_text = full_text[:max_chars]
            truncated = True
        if len(agent_text) > max_chars:
            agent_text = agent_text[:max_chars]
            truncated = True
        if len(customer_text) > max_chars:
            customer_text = customer_text[:max_chars]
            truncated = True

        unknown_cat = call.policy_category.lower() not in KNOWN_POLICY_CATEGORIES

        return EvaluationContext(
            call=call,
            turns=turns,
            agent_text=agent_text,
            customer_text=customer_text,
            full_transcript_text=full_text,
            unknown_policy_category=unknown_cat,
            transcript_truncated=truncated,
        )

    def detect(self, call: CallRecordInput, ctx: Optional[EvaluationContext] = None) -> tuple[EvaluationContext, List[ViolationOutput]]:
        """Evaluate all applicable rules and return deterministic, deduplicated ViolationOutput objects."""
        eval_ctx = ctx or self.build_context(call)
        rules = self.registry.active_rules_for_category(call.policy_category)
        now = datetime.now(timezone.utc)

        seen_ids: set[str] = set()
        violations: List[ViolationOutput] = []

        for rule in rules:
            matches = rule.evaluate(eval_ctx)
            for match in matches:
                vio_id, _ = deterministic_violation_id(call.call_id, match.rule_id, match.evidence)
                if vio_id in seen_ids:
                    continue
                seen_ids.add(vio_id)
                violations.append(
                    ViolationOutput(
                        violation_id=vio_id,
                        call_id=call.call_id,
                        rule_id=match.rule_id,
                        category=match.category,
                        severity=match.severity,
                        confidence=round(min(1.0, max(0.0, match.confidence)), 4),
                        evidence=match.evidence,
                        detection_timestamp=now,
                        explanation=match.explanation,
                        recommended_action=match.recommended_action,
                    )
                )

        return eval_ctx, violations
