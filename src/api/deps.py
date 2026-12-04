"""Shared service singletons for FastAPI route handlers."""

from __future__ import annotations

from src.detection.policy_engine import PolicyRegistry
from src.detection.violation_detector import ViolationDetector
from src.ingestion.ingestion_service import IngestionService
from src.risk.risk_engine import RiskScoringEngine
from src.verification.invariant_engine import InvariantEngine

policy_registry = PolicyRegistry(load_defaults=True)
violation_detector = ViolationDetector(registry=policy_registry)
risk_engine = RiskScoringEngine()
invariant_engine = InvariantEngine()
ingestion_service = IngestionService(
    detector=violation_detector,
    risk_engine=risk_engine,
    invariant_engine=invariant_engine,
)
