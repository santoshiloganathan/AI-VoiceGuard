"""SQLAlchemy ORM models for AI VoiceGuard."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class CallRecord(Base):
    """Persisted voice agent call and its immutable automated validation outcome."""

    __tablename__ = "calls"

    call_id = Column(String(128), primary_key=True)
    agent_id = Column(String(128), nullable=False, index=True)
    customer_id = Column(String(128), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    transcript_json = Column(Text, nullable=False)
    transcript_text = Column(Text, nullable=False)
    agent_response = Column(Text, nullable=False)
    agent_actions_json = Column(Text, nullable=False)
    intent_classification = Column(String(128), nullable=False, index=True)
    conversation_duration = Column(Float, nullable=False)
    call_status = Column(String(64), nullable=False)
    policy_category = Column(String(128), nullable=False, index=True)
    unknown_policy_category = Column(Boolean, nullable=False, default=False)
    transcript_truncated = Column(Boolean, nullable=False, default=False)

    ground_truth_violation = Column(Boolean, nullable=True)
    ground_truth_category = Column(String(128), nullable=True)

    # Immutable automated validation results
    validation_status = Column(String(64), nullable=False, index=True)
    risk_score = Column(Float, nullable=False, index=True)
    risk_level = Column(String(32), nullable=False, index=True)
    risk_breakdown_json = Column(Text, nullable=False)
    processing_latency_ms = Column(Float, nullable=False)
    payload_hash = Column(String(64), nullable=False)
    ingested_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    # Latest review summary pointer (never mutates validation_status or risk_score)
    latest_review_decision = Column(String(64), nullable=True, index=True)
    latest_reviewer_id = Column(String(128), nullable=True)
    latest_reviewed_at = Column(DateTime(timezone=True), nullable=True)

    violations = relationship(
        "ViolationRecord",
        back_populates="call",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    invariants = relationship(
        "InvariantCheckRecord",
        back_populates="call",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    reviews = relationship(
        "ReviewDecisionRecord",
        back_populates="call",
        cascade="all, delete-orphan",
        order_by="ReviewDecisionRecord.created_at.asc()",
        lazy="selectin",
    )

    __table_args__ = (
        Index("ix_calls_ts_risk", "timestamp", "risk_level"),
        Index("ix_calls_agent_status", "agent_id", "validation_status"),
    )


class ViolationRecord(Base):
    """Detected policy violation linked to a call."""

    __tablename__ = "violations"

    violation_id = Column(String(64), primary_key=True)
    call_id = Column(String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id = Column(String(64), nullable=False, index=True)
    category = Column(String(128), nullable=False, index=True)
    severity = Column(String(32), nullable=False, index=True)
    confidence = Column(Float, nullable=False)
    evidence_hash = Column(String(64), nullable=False)
    evidence = Column(Text, nullable=False)
    detection_timestamp = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    explanation = Column(Text, nullable=False)
    recommended_action = Column(Text, nullable=False)

    call = relationship("CallRecord", back_populates="violations")

    __table_args__ = (
        UniqueConstraint("call_id", "rule_id", "evidence_hash", name="uq_violation_call_rule_evidence"),
    )


class InvariantCheckRecord(Base):
    """Safety invariant verification outcome per call."""

    __tablename__ = "invariant_checks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    call_id = Column(String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True)
    invariant_id = Column(String(32), nullable=False, index=True)
    invariant_name = Column(String(256), nullable=False)
    status = Column(String(32), nullable=False, index=True)
    explanation = Column(Text, nullable=False)
    details_json = Column(Text, nullable=False, default="{}")
    checked_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    call = relationship("CallRecord", back_populates="invariants")

    __table_args__ = (
        UniqueConstraint("call_id", "invariant_id", name="uq_invariant_call_inv"),
    )


class ReviewDecisionRecord(Base):
    """Append-only human review decision log preserving original automated evidence."""

    __tablename__ = "review_decisions"

    review_id = Column(String(64), primary_key=True)
    call_id = Column(String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(String(128), nullable=False)
    reviewer_role = Column(String(64), nullable=False)
    decision = Column(String(64), nullable=False, index=True)
    comments = Column(Text, nullable=False)
    original_validation_status = Column(String(64), nullable=False)
    original_risk_score = Column(Float, nullable=False)
    original_risk_level = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    call = relationship("CallRecord", back_populates="reviews")


class AuditLogRecord(Base):
    """Append-only SHA-256 hash-chained audit ledger."""

    __tablename__ = "audit_log"

    seq_id = Column(Integer, primary_key=True, autoincrement=True)
    audit_id = Column(String(64), unique=True, nullable=False)
    event_type = Column(String(64), nullable=False, index=True)
    call_id = Column(String(128), nullable=True, index=True)
    agent_id = Column(String(128), nullable=True, index=True)
    payload_json = Column(Text, nullable=False)
    prev_hash = Column(String(64), nullable=False)
    record_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class ValidationFailureMetric(Base):
    """Tracks failed validation/ingestion requests so monitoring reflects errors accurately."""

    __tablename__ = "validation_failures"

    id = Column(Integer, primary_key=True, autoincrement=True)
    call_id = Column(String(128), nullable=True, index=True)
    error_type = Column(String(128), nullable=False)
    error_message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
