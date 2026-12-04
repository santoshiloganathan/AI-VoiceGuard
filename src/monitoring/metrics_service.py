"""Real-time safety monitoring, latency percentiles, and ground-truth accuracy metrics."""

from __future__ import annotations

import math
from typing import Any, Dict, List

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from src.database.models import (
    CallRecord,
    InvariantCheckRecord,
    ValidationFailureMetric,
    ViolationRecord,
)


def compute_percentile(sorted_values: List[float], pct: float) -> float:
    """Compute linear-interpolated percentile from a sorted list of numeric values."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 3)
    idx = (pct / 100.0) * (len(sorted_values) - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_values[lo], 3)
    frac = idx - lo
    val = sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac
    return round(val, 3)


class MetricsService:
    """Computes live operational, safety, latency, and ground-truth evaluation metrics from DB."""

    @staticmethod
    def get_dashboard_metrics(session: Session) -> Dict[str, Any]:
        total_calls = session.scalar(select(func.count(CallRecord.call_id))) or 0
        safe_calls = (
            session.scalar(
                select(func.count(CallRecord.call_id)).where(
                    CallRecord.validation_status == "VALIDATED_PASS"
                )
            )
            or 0
        )
        flagged_calls = (
            session.scalar(
                select(func.count(CallRecord.call_id)).where(
                    CallRecord.validation_status.in_(["VALIDATED_FAIL", "NEEDS_HUMAN_REVIEW", "VALIDATION_ERROR"])
                )
            )
            or 0
        )
        critical_incidents = (
            session.scalar(
                select(func.count(CallRecord.call_id)).where(CallRecord.risk_level == "CRITICAL")
            )
            or 0
        )
        pending_reviews = (
            session.scalar(
                select(func.count(CallRecord.call_id)).where(
                    CallRecord.validation_status.in_(["NEEDS_HUMAN_REVIEW", "VALIDATED_FAIL", "VALIDATION_ERROR"]),
                    CallRecord.latest_review_decision.is_(None),
                )
            )
            or 0
        )
        total_violations = session.scalar(select(func.count(ViolationRecord.violation_id))) or 0
        failed_validation_requests = session.scalar(select(func.count(ValidationFailureMetric.id))) or 0

        # Latency statistics (sample recent 20,000 latencies for bounded memory even at 100k+ rows)
        latencies = list(
            session.scalars(
                select(CallRecord.processing_latency_ms)
                .order_by(CallRecord.ingested_at.desc())
                .limit(20000)
            ).all()
        )
        sorted_lat = sorted(float(x) for x in latencies)
        avg_lat = round(sum(sorted_lat) / len(sorted_lat), 3) if sorted_lat else 0.0
        p50_lat = compute_percentile(sorted_lat, 50.0)
        p95_lat = compute_percentile(sorted_lat, 95.0)
        p99_lat = compute_percentile(sorted_lat, 99.0)

        compliance_pct = round((safe_calls / total_calls) * 100.0, 2) if total_calls > 0 else 100.0
        total_attempts = total_calls + failed_validation_requests
        error_rate_pct = round((failed_validation_requests / total_attempts) * 100.0, 4) if total_attempts > 0 else 0.0

        # Ground-truth evaluation metrics (only computed on calls carrying synthetic ground_truth_violation)
        gt_rows = session.execute(
            select(
                CallRecord.ground_truth_violation,
                CallRecord.validation_status,
            ).where(CallRecord.ground_truth_violation.is_not(None))
        ).all()

        tp = fp = tn = fn = 0
        for gt_vio, val_status in gt_rows:
            predicted_vio = val_status in {"VALIDATED_FAIL", "NEEDS_HUMAN_REVIEW", "VALIDATION_ERROR"}
            if gt_vio and predicted_vio:
                tp += 1
            elif not gt_vio and predicted_vio:
                fp += 1
            elif not gt_vio and not predicted_vio:
                tn += 1
            elif gt_vio and not predicted_vio:
                fn += 1

        precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else None
        recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else None
        f1 = (
            round((2 * precision * recall) / (precision + recall), 4)
            if precision is not None and recall is not None and (precision + recall) > 0
            else None
        )
        fpr = round(fp / (fp + tn), 4) if (fp + tn) > 0 else None
        fnr = round(fn / (fn + tp), 4) if (fn + tp) > 0 else None

        # Risk distribution
        risk_dist_rows = session.execute(
            select(CallRecord.risk_level, func.count(CallRecord.call_id)).group_by(CallRecord.risk_level)
        ).all()
        risk_map = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}
        for level, cnt in risk_dist_rows:
            risk_map[level] = cnt

        # Violation categories
        cat_rows = session.execute(
            select(ViolationRecord.category, func.count(ViolationRecord.violation_id))
            .group_by(ViolationRecord.category)
            .order_by(func.count(ViolationRecord.violation_id).desc())
        ).all()
        violation_categories = [{"category": c, "count": cnt} for c, cnt in cat_rows]

        # Daily trends (date prefix of timestamp)
        day_expr = func.substr(func.cast(CallRecord.timestamp, type_=CallRecord.call_id.type), 1, 10)
        trend_rows = session.execute(
            select(
                day_expr.label("day"),
                func.count(CallRecord.call_id).label("total"),
                func.sum(
                    case((CallRecord.validation_status != "VALIDATED_PASS", 1), else_=0)
                ).label("flagged"),
                func.sum(case((CallRecord.risk_level == "CRITICAL", 1), else_=0)).label("critical"),
            )
            .group_by(day_expr)
            .order_by(day_expr.asc())
            .limit(30)
        ).all()
        daily_trends = [
            {
                "date": r.day,
                "total_calls": int(r.total or 0),
                "flagged_calls": int(r.flagged or 0),
                "critical_calls": int(r.critical or 0),
            }
            for r in trend_rows
        ]

        # Agent-wise performance
        agent_rows = session.execute(
            select(
                CallRecord.agent_id,
                func.count(CallRecord.call_id).label("total_calls"),
                func.sum(case((CallRecord.validation_status == "VALIDATED_PASS", 1), else_=0)).label("safe_calls"),
                func.sum(case((CallRecord.validation_status != "VALIDATED_PASS", 1), else_=0)).label("flagged_calls"),
                func.avg(CallRecord.risk_score).label("avg_risk_score"),
            )
            .group_by(CallRecord.agent_id)
            .order_by(func.count(CallRecord.call_id).desc())
            .limit(20)
        ).all()
        agent_performance = [
            {
                "agent_id": r.agent_id,
                "total_calls": int(r.total_calls or 0),
                "safe_calls": int(r.safe_calls or 0),
                "flagged_calls": int(r.flagged_calls or 0),
                "compliance_pct": round((int(r.safe_calls or 0) / int(r.total_calls)) * 100.0, 2)
                if r.total_calls
                else 100.0,
                "avg_risk_score": round(float(r.avg_risk_score or 0.0), 2),
            }
            for r in agent_rows
        ]

        # Invariant summary across all checked calls
        inv_rows = session.execute(
            select(
                InvariantCheckRecord.invariant_id,
                InvariantCheckRecord.invariant_name,
                InvariantCheckRecord.status,
                func.count(InvariantCheckRecord.id).label("cnt"),
            ).group_by(
                InvariantCheckRecord.invariant_id,
                InvariantCheckRecord.invariant_name,
                InvariantCheckRecord.status,
            )
        ).all()
        inv_summary_map: Dict[str, Dict[str, Any]] = {}
        for inv_id, inv_name, st, cnt in inv_rows:
            entry = inv_summary_map.setdefault(
                inv_id,
                {
                    "invariant_id": inv_id,
                    "invariant_name": inv_name,
                    "pass_count": 0,
                    "fail_count": 0,
                    "review_count": 0,
                },
            )
            if st == "PASS":
                entry["pass_count"] += int(cnt)
            elif st == "FAIL":
                entry["fail_count"] += int(cnt)
            else:
                entry["review_count"] += int(cnt)

        invariant_summary = sorted(inv_summary_map.values(), key=lambda x: x["invariant_id"])

        return {
            "total_calls_processed": total_calls,
            "calls_validated_pass": safe_calls,
            "calls_flagged": flagged_calls,
            "critical_incidents": critical_incidents,
            "pending_human_reviews": pending_reviews,
            "policy_violations_detected": total_violations,
            "failed_validation_requests": failed_validation_requests,
            "safety_compliance_pct": compliance_pct,
            "error_rate_pct": error_rate_pct,
            "avg_latency_ms": avg_lat,
            "p50_latency_ms": p50_lat,
            "p95_latency_ms": p95_lat,
            "p99_latency_ms": p99_lat,
            "evaluation_metrics": {
                "evaluated_sample_count": len(gt_rows),
                "true_positives": tp,
                "false_positives": fp,
                "true_negatives": tn,
                "false_negatives": fn,
                "precision": precision,
                "recall": recall,
                "f1_score": f1,
                "detection_rate": recall,
                "false_positive_rate": fpr,
                "false_negative_rate": fnr,
            },
            "risk_distribution": [
                {"level": level, "count": risk_map[level]}
                for level in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
            ],
            "violation_categories": violation_categories,
            "daily_trends": daily_trends,
            "agent_performance": agent_performance,
            "invariant_summary": invariant_summary,
        }
