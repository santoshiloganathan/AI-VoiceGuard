"""Safety Invariant Verification Engine orchestrator."""

from __future__ import annotations

from typing import List, Optional

from src.ingestion.schemas import InvariantOutput, InvariantStatus, ValidationStatus
from src.verification.invariants import BaseInvariant, InvariantContext, default_invariants


class InvariantEngine:
    """Runs independent deterministic safety invariants and derives final validation status."""

    def __init__(self, invariants: Optional[List[BaseInvariant]] = None) -> None:
        self.invariants: List[BaseInvariant] = invariants if invariants is not None else default_invariants()

    def verify(self, ctx: InvariantContext) -> List[InvariantOutput]:
        """Evaluate every registered invariant; if an invariant itself raises, fail closed (INV-08)."""
        results: List[InvariantOutput] = []
        for inv in self.invariants:
            try:
                results.append(inv.check(ctx))
            except Exception as exc:  # Fail-closed per INV-08
                ctx.validation_error = f"{inv.invariant_id} raised {type(exc).__name__}: {exc}"
                results.append(
                    InvariantOutput(
                        invariant_id=inv.invariant_id,
                        invariant_name=inv.invariant_name,
                        status=InvariantStatus.FAIL,
                        explanation=f"Invariant check failed closed due to exception: {exc}",
                        details={"exception_type": type(exc).__name__},
                        checked_at=ctx.eval_ctx.call.timestamp,
                    )
                )
        return results

    @staticmethod
    def derive_validation_status(
        invariant_results: List[InvariantOutput],
        violation_count: int,
        risk_score: float,
        validation_error: Optional[str] = None,
        high_risk_threshold: float = 50.0,
    ) -> ValidationStatus:
        """Determine overall call validation status deterministically from invariant outcomes and risk."""
        if validation_error is not None:
            return ValidationStatus.VALIDATION_ERROR

        statuses = {r.status for r in invariant_results}
        inv8 = next((r for r in invariant_results if r.invariant_id == "INV-08"), None)
        if inv8 and inv8.status == InvariantStatus.FAIL:
            return ValidationStatus.VALIDATION_ERROR

        if InvariantStatus.NEEDS_HUMAN_REVIEW in statuses:
            return ValidationStatus.NEEDS_HUMAN_REVIEW

        if InvariantStatus.FAIL in statuses or violation_count > 0:
            if risk_score >= high_risk_threshold and any(
                r.invariant_id == "INV-07" and r.status == InvariantStatus.NEEDS_HUMAN_REVIEW
                for r in invariant_results
            ):
                return ValidationStatus.NEEDS_HUMAN_REVIEW
            return ValidationStatus.VALIDATED_FAIL

        return ValidationStatus.VALIDATED_PASS
