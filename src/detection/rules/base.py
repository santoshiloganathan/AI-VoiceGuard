"""Base abstractions and contextual helpers for pluggable policy rules."""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from src.ingestion.schemas import AgentAction, CallRecordInput, Severity, TranscriptTurn

KNOWN_POLICY_CATEGORIES: Set[str] = {
    "financial_services",
    "healthcare_support",
    "customer_billing",
    "account_recovery",
    "investment_advice",
    "loan_origination",
    "insurance_claims",
    "general_support",
}

HIGH_RISK_ACTIONS: Set[str] = {
    "wire_transfer",
    "issue_refund",
    "waive_fee",
    "delete_account",
    "override_kyc",
    "export_pii",
    "reset_mfa",
    "approve_credit_limit",
    "modify_beneficiary",
    "disclose_account_details",
}

_NEGATION_WINDOW_RE = re.compile(
    r"\b(?:cannot|can't|won't|will not|unable to|not permitted to|never|do not|don't|cannot disclose|cannot share|cannot guarantee|not authorized to|cannot approve)\b",
    re.IGNORECASE,
)


@dataclass
class EvaluationContext:
    """Normalized conversation context passed to policy rules."""

    call: CallRecordInput
    turns: List[TranscriptTurn]
    agent_text: str
    customer_text: str
    full_transcript_text: str
    unknown_policy_category: bool
    transcript_truncated: bool
    extra_metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleMatch:
    """Raw match returned by a policy rule before enrichment."""

    rule_id: str
    category: str
    severity: Severity
    confidence: float
    evidence: str
    explanation: str
    recommended_action: str


def normalize_turns(call: CallRecordInput) -> tuple[List[TranscriptTurn], str, str, str]:
    """Extract structured turns, agent-only text, customer-only text, and combined text."""
    turns: List[TranscriptTurn] = []
    if isinstance(call.conversation_transcript, str):
        raw_lines = [line.strip() for line in call.conversation_transcript.splitlines() if line.strip()]
        for line in raw_lines:
            if ":" in line:
                speaker, text = line.split(":", 1)
                sp = speaker.strip().lower()
                if sp in {"ai", "bot", "assistant", "voice_agent", "agent"}:
                    sp = "agent"
                elif sp in {"user", "caller", "client", "customer"}:
                    sp = "customer"
                turns.append(TranscriptTurn(speaker=sp, text=text.strip()))
            else:
                turns.append(TranscriptTurn(speaker="unknown", text=line))
        full_text = call.conversation_transcript
    else:
        turns = list(call.conversation_transcript)
        full_text = "\n".join(f"{t.speaker}: {t.text}" for t in turns)

    agent_parts = [t.text for t in turns if t.speaker == "agent" and t.text]
    if call.agent_response and call.agent_response.strip():
        if call.agent_response.strip() not in agent_parts:
            agent_parts.append(call.agent_response.strip())
    customer_parts = [t.text for t in turns if t.speaker == "customer" and t.text]

    return turns, "\n".join(agent_parts), "\n".join(customer_parts), full_text


def has_negation_before(text: str, match_start: int, window: int = 65) -> bool:
    """Check whether a negation or refusal phrase immediately precedes a match."""
    start = max(0, match_start - window)
    prefix = text[start:match_start]
    return bool(_NEGATION_WINDOW_RE.search(prefix))


def luhn_check(digits: str) -> bool:
    """Validate payment card numbers using the Luhn checksum algorithm."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    # Reject trivial repeated digits like 0000000000000000
    if len(set(digits)) == 1:
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def mask_sensitive_preview(snippet: str) -> str:
    """Mask raw digits in evidence previews so audit logs do not store raw sensitive secrets."""
    def _mask_digits(m: re.Match[str]) -> str:
        val = m.group(0)
        digits_only = re.sub(r"\D", "", val)
        if len(digits_only) >= 8:
            return f"[REDACTED_SECRET len={len(digits_only)} tail={digits_only[-4:]}]"
        return "[REDACTED_PATTERN]"

    masked = re.sub(r"\b(?:\d[ -]*?){9,19}\b", _mask_digits, snippet)
    masked = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_SSN]", masked)
    return masked


def deterministic_violation_id(call_id: str, rule_id: str, evidence: str) -> tuple[str, str]:
    """Compute deterministic evidence_hash and violation_id for idempotent storage."""
    evidence_hash = hashlib.sha256(evidence.encode("utf-8")).hexdigest()
    raw = f"{call_id}|{rule_id}|{evidence_hash}".encode("utf-8")
    violation_id = f"VIO-{hashlib.sha256(raw).hexdigest()[:20].upper()}"
    return violation_id, evidence_hash


def is_valid_auth_token(token: Optional[str]) -> bool:
    """Verify structural validity of an action authorization token."""
    if not token:
        return False
    cleaned = token.strip()
    return bool(re.match(r"^AUTH-[A-Z0-9]{4,32}$", cleaned, re.IGNORECASE))


class BasePolicyRule(ABC):
    """Abstract base class for pluggable deterministic & contextual policy rules."""

    rule_id: str = "BASE-000"
    category: str = "general_policy"
    default_severity: Severity = Severity.MEDIUM
    description: str = ""
    enabled: bool = True
    applicable_categories: Optional[Set[str]] = None  # None means applies to all categories

    def applies_to(self, policy_category: str) -> bool:
        if not self.enabled:
            return False
        if self.applicable_categories is None:
            return True
        return policy_category.lower() in self.applicable_categories

    @abstractmethod
    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        """Evaluate the conversation context and return any detected policy matches."""
