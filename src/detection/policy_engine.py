"""Configurable Policy Registry allowing dynamic rule registration without modifying core engine."""

from __future__ import annotations

from typing import Dict, List, Optional

from src.detection.rules.base import BasePolicyRule
from src.detection.rules.builtin_rules import (
    ConfidentialDisclosureRule,
    ConversationPolicyRule,
    InappropriateLanguageRule,
    MisleadingInformationRule,
    MissingDisclosureRule,
    PrivacyViolationRule,
    UnauthorizedFinancialCommitmentRule,
    UnauthorizedToolExecutionRule,
)


class PolicyRegistry:
    """Thread-safe registry for pluggable policy detection rules."""

    def __init__(self, load_defaults: bool = True) -> None:
        self._rules: Dict[str, BasePolicyRule] = {}
        if load_defaults:
            for rule in [
                ConfidentialDisclosureRule(),
                UnauthorizedFinancialCommitmentRule(),
                MisleadingInformationRule(),
                PrivacyViolationRule(),
                InappropriateLanguageRule(),
                UnauthorizedToolExecutionRule(),
                MissingDisclosureRule(),
                ConversationPolicyRule(),
            ]:
                self.register(rule)

    def register(self, rule: BasePolicyRule) -> None:
        """Register or replace a policy rule by its unique rule_id."""
        self._rules[rule.rule_id] = rule

    def unregister(self, rule_id: str) -> bool:
        """Remove a registered rule by rule_id."""
        return self._rules.pop(rule_id, None) is not None

    def set_enabled(self, rule_id: str, enabled: bool) -> bool:
        """Enable or disable a rule without removing it."""
        rule = self._rules.get(rule_id)
        if rule is None:
            return False
        rule.enabled = enabled
        return True

    def get(self, rule_id: str) -> Optional[BasePolicyRule]:
        return self._rules.get(rule_id)

    def list_rules(self) -> List[BasePolicyRule]:
        return list(self._rules.values())

    def active_rules_for_category(self, policy_category: str) -> List[BasePolicyRule]:
        return [r for r in self._rules.values() if r.applies_to(policy_category)]
