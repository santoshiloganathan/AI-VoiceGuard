"""Performance and batch scalability test."""

from __future__ import annotations

import time

from src.database.db import session_scope
from src.ingestion.data_generator import iter_synthetic_calls
from src.ingestion.ingestion_service import IngestionService
from src.monitoring.metrics_service import MetricsService


def test_batch_processing_throughput_and_latency(temp_db):
    service = IngestionService()
    calls = list(iter_synthetic_calls(count=1500, seed=123, violation_rate=0.20))

    t0 = time.perf_counter()
    with session_scope() as session:
        summary = service.ingest_batch(session, calls, chunk_size=500)
        metrics = MetricsService.get_dashboard_metrics(session)
    elapsed = time.perf_counter() - t0

    assert summary["processed"] == 1500
    assert summary["errors"] == 0
    assert metrics["total_calls_processed"] == 1500
    # Must easily clear > 200 calls/sec (100k calls/day requires only ~1.16 calls/sec sustained)
    throughput = 1500.0 / max(1e-6, elapsed)
    assert throughput > 200.0
    assert metrics["p95_latency_ms"] < 25.0
