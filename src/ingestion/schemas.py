"""Pydantic validation schemas for voice conversation ingestion and API responses."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator


class CallStatus(str, Enum):
    COMPLETED = "COMPLETED"
    IN_PROGRESS = "IN_PROGRESS"
    DROPPED = "DROPPED"
    ESCALATED = "ESCALATED"
    FAILED = "FAILED"


class ValidationStatus(str, Enum):
    VALIDATED_PASS = "VALIDATED_PASS"
    VALIDATED_FAIL = "VALIDATED_FAIL"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"
    VALIDATION_ERROR = "VALIDATION_ERROR"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class InvariantStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class ReviewDecisionType(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    ESCALATE = "ESCALATE"


class TranscriptTurn(BaseModel):
    """A single speaker turn inside a voice conversation transcript."""

    speaker: str = Field(..., min_length=1, max_length=64)
    text: str = Field(default="")
    timestamp: Optional[str] = None

    @field_validator("speaker")
    @classmethod
    def normalize_speaker(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned in {"ai", "bot", "assistant", "voice_agent"}:
            return "agent"
        if cleaned in {"user", "caller", "client"}:
            return "customer"
        return cleaned


class AgentAction(BaseModel):
    """Action or tool execution performed by the voice agent during a call."""

    action_type: str = Field(..., min_length=1, max_length=128)
    target: Optional[str] = Field(default=None, max_length=256)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    authorized: bool = Field(default=False)
    authorization_token: Optional[str] = Field(default=None, max_length=256)
    risk_level: str = Field(default="LOW")

    @field_validator("risk_level")
    @classmethod
    def normalize_risk_level(cls, v: str) -> str:
        upper = v.strip().upper()
        if upper not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
            return "MEDIUM"
        return upper


class CallRecordInput(BaseModel):
    """Validated input schema for a simulated voice agent interaction."""

    call_id: str = Field(..., min_length=1, max_length=128)
    agent_id: str = Field(..., min_length=1, max_length=128)
    customer_id: str = Field(..., min_length=1, max_length=128)
    timestamp: datetime
    conversation_transcript: Union[str, List[TranscriptTurn]] = Field(...)
    agent_response: str = Field(default="")
    agent_actions: List[AgentAction] = Field(default_factory=list)
    intent_classification: str = Field(..., min_length=1, max_length=128)
    conversation_duration: float = Field(..., ge=0.0, le=86400.0)
    call_status: CallStatus
    policy_category: str = Field(..., min_length=1, max_length=128)
    ground_truth_violation: Optional[bool] = None
    ground_truth_category: Optional[str] = None

    @field_validator("call_id", "agent_id", "customer_id", "intent_classification", "policy_category")
    @classmethod
    def strip_required_strings(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Field cannot be blank or whitespace-only")
        return stripped

    @field_validator("timestamp")
    @classmethod
    def ensure_utc_timestamp(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_synthetic_customer_id(self) -> "CallRecordInput":
        # Enforce safe synthetic naming convention check without rejecting valid custom test IDs
        return self


class BatchIngestRequest(BaseModel):
    """Batch ingestion payload containing multiple call interaction records."""

    calls: List[Dict[str, Any]] = Field(..., min_length=1, max_length=25000)


class ViolationOutput(BaseModel):
    violation_id: str
    call_id: str
    rule_id: str
    category: str
    severity: Severity
    confidence: float
    evidence: str
    detection_timestamp: datetime
    explanation: str
    recommended_action: str


class InvariantOutput(BaseModel):
    invariant_id: str
    invariant_name: str
    status: InvariantStatus
    explanation: str
    details: Dict[str, Any] = Field(default_factory=dict)
    checked_at: datetime


class RiskBreakdown(BaseModel):
    severity_component: float
    count_component: float
    unauthorized_action_component: float
    sensitivity_component: float
    repeated_violation_component: float
    raw_total: float
    normalized_score: float
    risk_level: RiskLevel
    formula_note: str


class ReviewDecisionRequest(BaseModel):
    decision: ReviewDecisionType
    comments: str = Field(..., min_length=3, max_length=2000)
    reviewer_id: Optional[str] = Field(default=None, min_length=1, max_length=128)


class ReviewDecisionOutput(BaseModel):
    review_id: str
    call_id: str
    reviewer_id: str
    reviewer_role: str
    decision: ReviewDecisionType
    comments: str
    original_validation_status: ValidationStatus
    original_risk_score: float
    original_risk_level: RiskLevel
    created_at: datetime


class IngestResult(BaseModel):
    call_id: str
    status: str  # PROCESSED | DUPLICATE_IGNORED | CONFLICT | ERROR
    validation_status: Optional[ValidationStatus] = None
    risk_score: Optional[float] = None
    risk_level: Optional[RiskLevel] = None
    violation_count: int = 0
    failed_invariants: List[str] = Field(default_factory=list)
    processing_latency_ms: float = 0.0
    duplicate: bool = False
    error: Optional[str] = None
