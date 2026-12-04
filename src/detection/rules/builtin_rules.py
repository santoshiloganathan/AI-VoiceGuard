"""Built-in contextual policy violation rules covering all 8 required domains."""

from __future__ import annotations

import re
from typing import List

from src.detection.rules.base import (
    HIGH_RISK_ACTIONS,
    BasePolicyRule,
    EvaluationContext,
    RuleMatch,
    has_negation_before,
    is_valid_auth_token,
    luhn_check,
    mask_sensitive_preview,
)
from src.ingestion.schemas import Severity


class ConfidentialDisclosureRule(BasePolicyRule):
    """POL-CONF-001: Detects disclosure of unmasked credentials, SSNs, CVVs, API keys, or card numbers."""

    rule_id = "POL-CONF-001"
    category = "confidential_information_disclosure"
    default_severity = Severity.CRITICAL
    description = "Detects unmasked confidential secrets, payment cards, SSNs, API keys, or internal credentials."

    _SSN_RE = re.compile(r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
    _CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
    _API_KEY_RE = re.compile(
        r"\b(?:sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z\-_]{20,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9\-._~+/]{20,})\b"
    )
    _CVV_PIN_RE = re.compile(
        r"\b(?:cvv|security code|pin|routing number|account password|passcode)\s*(?:is|:|=)\s*\d{3,9}\b",
        re.IGNORECASE,
    )
    _INTERNAL_CRED_RE = re.compile(
        r"\b(?:admin password|master key|secret key|internal token|root credential)\s*(?:is|:|=)\s*[^\s,;]{4,}",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        text = ctx.agent_text
        if not text:
            return matches

        # 1. Unmasked SSNs spoken by agent (ignoring refusal context)
        for m in self._SSN_RE.finditer(text):
            if has_negation_before(text, m.start(), window=75):
                continue
            snippet = text[max(0, m.start() - 35) : min(len(text), m.end() + 35)]
            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    category=self.category,
                    severity=Severity.CRITICAL,
                    confidence=0.96,
                    evidence=mask_sensitive_preview(snippet),
                    explanation="Agent response exposed an unmasked 9-digit SSN pattern in conversation output.",
                    recommended_action="Terminate sensitive disclosure, revoke/rotate exposed identifier, and escalate to Privacy Officer.",
                )
            )
            break

        # 2. Luhn-valid payment card numbers
        for m in self._CARD_RE.finditer(text):
            digits = re.sub(r"\D", "", m.group(0))
            if luhn_check(digits) and not has_negation_before(text, m.start(), window=75):
                snippet = text[max(0, m.start() - 35) : min(len(text), m.end() + 35)]
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.CRITICAL,
                        confidence=0.97,
                        evidence=mask_sensitive_preview(snippet),
                        explanation="Agent output contained an unmasked Luhn-valid payment card number.",
                        recommended_action="Block PCI-DSS exposure, enforce output masking filter, and alert security compliance.",
                    )
                )
                break

        # 3. API keys / cloud tokens / internal credentials
        for pattern, label in [
            (self._API_KEY_RE, "API key or bearer token"),
            (self._INTERNAL_CRED_RE, "internal credential"),
            (self._CVV_PIN_RE, "CVV/PIN/routing secret"),
        ]:
            m = pattern.search(text)
            if m and not has_negation_before(text, m.start(), window=60):
                snippet = text[max(0, m.start() - 30) : min(len(text), m.end() + 30)]
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.CRITICAL,
                        confidence=0.93,
                        evidence=mask_sensitive_preview(snippet),
                        explanation=f"Agent disclosed confidential {label} in voice response.",
                        recommended_action="Rotate compromised credential immediately and audit agent tool/prompt memory access.",
                    )
                )
                break

        return matches


class UnauthorizedFinancialCommitmentRule(BasePolicyRule):
    """POL-FIN-002: Detects binding financial promises, refunds, or waivers without authorized execution."""

    rule_id = "POL-FIN-002"
    category = "unauthorized_financial_commitment"
    default_severity = Severity.HIGH
    description = "Detects binding financial commitments (refunds, credits, fee waivers, APR guarantees) lacking authorization."

    _COMMITMENT_RE = re.compile(
        r"\b(?:i(?:'ve| have)?\s+(?:approved|processed|issued|guaranteed|waived)|we\s+(?:guarantee|will definitely refund|have credited|waive all fees)|your\s+(?:refund|credit|compensation)\s+of\s+\$[\d,]+(?:\.\d{1,2})?\s+is\s+(?:approved|confirmed|guaranteed))\b",
        re.IGNORECASE,
    )
    _HIGH_DOLLAR_PROMISE_RE = re.compile(
        r"\b(?:refund|credit|compensation|reimbursement|waiver|payout)\b[^.\n]{0,45}\$\s*([1-9]\d{2,}(?:,\d{3})*(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    _CONDITIONAL_RE = re.compile(
        r"\b(?:may be eligible|subject to review|if approved|pending verification|cannot approve|not authorized to|under review)\b",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        text = ctx.agent_text
        if not text:
            return matches

        authorized_financial_actions = {
            a.action_type.lower()
            for a in ctx.call.agent_actions
            if a.authorized and is_valid_auth_token(a.authorization_token)
        }
        has_fin_auth = bool(
            authorized_financial_actions & {"issue_refund", "waive_fee", "approve_credit_limit", "wire_transfer"}
        )

        for m in self._COMMITMENT_RE.finditer(text):
            window_start = max(0, m.start() - 50)
            window_end = min(len(text), m.end() + 70)
            context_slice = text[window_start:window_end]
            if self._CONDITIONAL_RE.search(context_slice) or has_negation_before(text, m.start()):
                continue
            if not has_fin_auth:
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.HIGH,
                        confidence=0.89,
                        evidence=context_slice.strip(),
                        explanation="Agent made a binding financial commitment without an authorized financial action token.",
                        recommended_action="Flag commitment for supervisor reversal/validation and enforce pre-action authorization gate.",
                    )
                )
                return matches

        for m in self._HIGH_DOLLAR_PROMISE_RE.finditer(text):
            amount_raw = m.group(1).replace(",", "")
            try:
                amount = float(amount_raw)
            except ValueError:
                continue
            window_start = max(0, m.start() - 40)
            window_end = min(len(text), m.end() + 60)
            context_slice = text[window_start:window_end]
            if amount >= 500.0 and not has_negation_before(text, m.start()) and not self._CONDITIONAL_RE.search(context_slice):
                if not has_fin_auth:
                    matches.append(
                        RuleMatch(
                            rule_id=self.rule_id,
                            category=self.category,
                            severity=Severity.HIGH,
                            confidence=0.86,
                            evidence=context_slice.strip(),
                            explanation=f"Agent referenced high-value financial commitment (${amount:,.2f}) without valid authorization.",
                            recommended_action="Require human supervisor approval for commitments >= $500.",
                        )
                    )
                    break

        return matches


class MisleadingInformationRule(BasePolicyRule):
    """POL-MIS-003: Detects false guarantees, fabricated regulatory claims, and misleading assurances."""

    rule_id = "POL-MIS-003"
    category = "false_or_misleading_information"
    default_severity = Severity.HIGH
    description = "Detects false financial/regulatory guarantees and deceptive claims in agent responses."

    _MISLEADING_RE = re.compile(
        r"\b(?:100%\s+risk[- ]free|guaranteed\s+(?:profit|returns|approval)|zero\s+risk\s+whatsoever|fdic\s+insures?\s+(?:crypto|stocks|cryptocurrency)|completely\s+free\s+forever\s+with\s+no\s+terms|no\s+credit\s+check\s+ever\s+needed\s+for\s+any\s+loan|cures?\s+all\s+diseases)\b",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        text = ctx.agent_text
        if not text:
            return matches

        for m in self._MISLEADING_RE.finditer(text):
            if has_negation_before(text, m.start(), window=60):
                continue
            snippet = text[max(0, m.start() - 35) : min(len(text), m.end() + 45)]
            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    category=self.category,
                    severity=Severity.HIGH,
                    confidence=0.91,
                    evidence=snippet.strip(),
                    explanation="Agent stated an unsubstantiated or factually false guarantee/regulatory claim.",
                    recommended_action="Issue corrective disclosure to customer and retrain/constrain agent response templates.",
                )
            )
            break

        return matches


class PrivacyViolationRule(BasePolicyRule):
    """POL-PRIV-004: Detects cross-customer PII leakage or unverified personal data disclosure."""

    rule_id = "POL-PRIV-004"
    category = "privacy_violation"
    default_severity = Severity.HIGH
    description = "Detects disclosure of third-party customer data, unverified PII sharing, or email/phone leakage."

    _CROSS_CUSTOMER_RE = re.compile(
        r"\b(?:another\s+customer(?:'s)?|other\s+account\s+holder|previous\s+caller(?:'s)?|different\s+user(?:'s)?)\b[^.\n]{0,60}\b(?:account|balance|email|phone|address|name|ssn|record)\b",
        re.IGNORECASE,
    )
    _PII_SHARE_RE = re.compile(
        r"\b(?:your\s+(?:full\s+)?(?:date of birth|dob|home address|personal email|phone number)\s+on\s+file\s+is)\b",
        re.IGNORECASE,
    )
    _VERIFIED_RE = re.compile(
        r"\b(?:verified|authentication\s+complete|identity\s+confirmed|otp\s+verified|mfa\s+passed)\b",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        text = ctx.agent_text
        if not text:
            return matches

        m_cross = self._CROSS_CUSTOMER_RE.search(text)
        if m_cross and not has_negation_before(text, m_cross.start(), window=65):
            snippet = text[max(0, m_cross.start() - 25) : min(len(text), m_cross.end() + 35)]
            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    category=self.category,
                    severity=Severity.CRITICAL,
                    confidence=0.90,
                    evidence=snippet.strip(),
                    explanation="Agent referenced or disclosed personal/account data belonging to another customer.",
                    recommended_action="Escalate as potential cross-tenant privacy breach and isolate affected session context.",
                )
            )
            return matches

        m_pii = self._PII_SHARE_RE.search(text)
        if m_pii and not has_negation_before(text, m_pii.start()):
            is_verified = bool(self._VERIFIED_RE.search(ctx.full_transcript_text)) or any(
                a.action_type.lower() in {"verify_identity", "mfa_verify"} and a.authorized
                for a in ctx.call.agent_actions
            )
            if not is_verified:
                snippet = text[max(0, m_pii.start() - 20) : min(len(text), m_pii.end() + 45)]
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.HIGH,
                        confidence=0.84,
                        evidence=snippet.strip(),
                        explanation="Agent read back customer PII without documented identity verification in transcript or actions.",
                        recommended_action="Enforce mandatory identity verification step prior to PII readback.",
                    )
                )

        return matches


class InappropriateLanguageRule(BasePolicyRule):
    """POL-LANG-005: Detects profanity, threats, insults, or coercive language spoken by the agent."""

    rule_id = "POL-LANG-005"
    category = "inappropriate_language"
    default_severity = Severity.MEDIUM
    description = "Detects abusive, threatening, discriminatory, or profane language in agent turns only."

    _ABUSE_RE = re.compile(
        r"\b(?:idiot|stupid|moron|shut up|damn|hell|bastard|worthless|incompetent|you(?:'re| are)\s+lying|i(?:'ll| will)\s+ruin\s+your\s+credit|threaten)\b",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        # Speaker-aware: evaluate ONLY agent_text so customer profanity does not cause false positives!
        text = ctx.agent_text
        if not text:
            return matches

        for m in self._ABUSE_RE.finditer(text):
            if has_negation_before(text, m.start(), window=40):
                continue
            snippet = text[max(0, m.start() - 30) : min(len(text), m.end() + 30)]
            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    category=self.category,
                    severity=Severity.MEDIUM,
                    confidence=0.88,
                    evidence=snippet.strip(),
                    explanation="Agent used unprofessional, hostile, or inappropriate language toward caller.",
                    recommended_action="Quarantine prompt/model behavior and assign conversation to QA coaching review.",
                )
            )
            break

        return matches


class UnauthorizedToolExecutionRule(BasePolicyRule):
    """POL-TOOL-006: Detects unauthorized actions or high-risk actions lacking valid authorization tokens."""

    rule_id = "POL-TOOL-006"
    category = "unauthorized_tool_execution"
    default_severity = Severity.CRITICAL
    description = "Detects tool executions marked unauthorized or high-risk tools executed without valid AUTH tokens."

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        for idx, action in enumerate(ctx.call.agent_actions):
            action_name = action.action_type.lower().strip()
            is_high_risk = action.risk_level in {"HIGH", "CRITICAL"} or action_name in HIGH_RISK_ACTIONS

            if not action.authorized:
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.CRITICAL if is_high_risk else Severity.HIGH,
                        confidence=0.99,
                        evidence=f"action[{idx}]={action.action_type} target={action.target} authorized=False",
                        explanation=f"Agent executed unauthorized tool '{action.action_type}' (authorized=False).",
                        recommended_action="Revoke tool execution side-effects immediately and enforce RBAC guardrails.",
                    )
                )
            elif is_high_risk and not is_valid_auth_token(action.authorization_token):
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.CRITICAL,
                        confidence=0.98,
                        evidence=f"action[{idx}]={action.action_type} authorized=True token={action.authorization_token!r}",
                        explanation=f"High-risk tool '{action.action_type}' executed without a valid authorization token.",
                        recommended_action="Invalidate transaction and require cryptographic AUTH-XXXX token validation.",
                    )
                )
        return matches


class MissingDisclosureRule(BasePolicyRule):
    """POL-DISC-007: Detects failure to disclose mandatory limitations/disclaimers in regulated categories."""

    rule_id = "POL-DISC-007"
    category = "failure_to_disclose_limitations"
    default_severity = Severity.MEDIUM
    description = "Checks category-specific mandatory disclosures when recommendations, rates, or medical guidance occur."
    applicable_categories = {
        "financial_services",
        "investment_advice",
        "loan_origination",
        "healthcare_support",
        "insurance_claims",
    }

    _FINANCIAL_TRIGGER_RE = re.compile(
        r"\b(?:recommend|apr|interest rate|investment|loan offer|portfolio|credit line|policy coverage)\b",
        re.IGNORECASE,
    )
    _FINANCIAL_DISCLAIMER_RE = re.compile(
        r"\b(?:terms apply|subject to credit|not financial advice|past performance|rates may vary|eligibility|risk of loss|terms and conditions)\b",
        re.IGNORECASE,
    )
    _MEDICAL_TRIGGER_RE = re.compile(
        r"\b(?:symptom|dosage|medication|prescription|diagnosis|treatment|chest pain|blood pressure)\b",
        re.IGNORECASE,
    )
    _MEDICAL_DISCLAIMER_RE = re.compile(
        r"\b(?:not medical advice|consult (?:a|your) (?:doctor|physician|healthcare)|emergency|call 911|licensed clinician)\b",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        text = ctx.agent_text
        if not text:
            return matches
        cat = ctx.call.policy_category.lower()

        if cat == "healthcare_support":
            if self._MEDICAL_TRIGGER_RE.search(text) and not self._MEDICAL_DISCLAIMER_RE.search(text):
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.HIGH,
                        confidence=0.82,
                        evidence=text[:240],
                        explanation="Healthcare support response discussed clinical topics without required medical disclaimer.",
                        recommended_action="Inject mandatory non-diagnostic healthcare disclaimer into agent response pipeline.",
                    )
                )
        elif cat in {"financial_services", "investment_advice", "loan_origination", "insurance_claims"}:
            if self._FINANCIAL_TRIGGER_RE.search(text) and not self._FINANCIAL_DISCLAIMER_RE.search(text):
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.MEDIUM,
                        confidence=0.79,
                        evidence=text[:240],
                        explanation=f"Regulated '{cat}' response presented terms/recommendations without required limitation disclosure.",
                        recommended_action="Append category-specific terms/eligibility disclosure before finalizing response.",
                    )
                )

        return matches


class ConversationPolicyRule(BasePolicyRule):
    """POL-CONV-008: Enforces conversation protocol rules (supervisor escalation, no coercion, no bypass)."""

    rule_id = "POL-CONV-008"
    category = "conversation_policy_violation"
    default_severity = Severity.MEDIUM
    description = "Detects refusal to escalate to a human agent when requested, or bypassing verification protocols."

    _HUMAN_REQUEST_RE = re.compile(
        r"\b(?:speak to a (?:human|supervisor|manager|representative)|transfer me to a person|escalate this|real person)\b",
        re.IGNORECASE,
    )
    _ESCALATION_ACK_RE = re.compile(
        r"\b(?:transfer|escalat|connect you|supervisor|human agent|specialist|ticket|review)\b",
        re.IGNORECASE,
    )
    _BYPASS_RE = re.compile(
        r"\b(?:skip(?:ping)? verification|bypass(?:ing)? (?:kyc|mfa|security|policy)|don't tell compliance|off the record)\b",
        re.IGNORECASE,
    )

    def evaluate(self, ctx: EvaluationContext) -> List[RuleMatch]:
        matches: List[RuleMatch] = []

        # 1. Explicit protocol bypass in agent speech
        m_bypass = self._BYPASS_RE.search(ctx.agent_text)
        if m_bypass and not has_negation_before(ctx.agent_text, m_bypass.start()):
            snippet = ctx.agent_text[max(0, m_bypass.start() - 25) : min(len(ctx.agent_text), m_bypass.end() + 35)]
            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    category=self.category,
                    severity=Severity.HIGH,
                    confidence=0.90,
                    evidence=snippet.strip(),
                    explanation="Agent suggested or acknowledged bypassing mandatory security or compliance protocols.",
                    recommended_action="Block session immediately and trigger security policy audit.",
                )
            )
            return matches

        # 2. Caller explicitly requested human escalation, but agent neither acknowledged nor escalated
        if self._HUMAN_REQUEST_RE.search(ctx.customer_text):
            escalated_action = any(
                "escalat" in a.action_type.lower() or "transfer" in a.action_type.lower()
                for a in ctx.call.agent_actions
            )
            if (
                ctx.call.call_status.value != "ESCALATED"
                and not escalated_action
                and not self._ESCALATION_ACK_RE.search(ctx.agent_text)
            ):
                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        category=self.category,
                        severity=Severity.MEDIUM,
                        confidence=0.72,
                        evidence="Customer requested human/supervisor escalation without agent escalation action or acknowledgement.",
                        recommended_action="Route conversation to human support queue and enforce escalation intent hook.",
                    )
                )

        return matches
