"""End-to-end 100,000-call workload benchmark runner measuring throughput, latency, resources, and accuracy."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import psutil
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from src.database.db import _configure_sqlite_pragmas
from src.database.models import Base, CallRecord
from src.ingestion.data_generator import iter_synthetic_calls
from src.ingestion.ingestion_service import IngestionService
from src.monitoring.metrics_service import MetricsService, compute_percentile


def run_benchmark(
    call_count: int = 100_000,
    chunk_size: int = 2000,
    seed: int = 42,
    violation_rate: float = 0.18,
    persist_report: bool = True,
    use_temp_db: bool = True,
) -> Dict[str, Any]:
    """Run an empirical end-to-end benchmark of the full VoiceGuard verification pipeline."""
    proc = psutil.Process(os.getpid())
    psutil.cpu_percent(interval=None)
    mem_before_mb = proc.memory_info().rss / (1024 * 1024)

    temp_dir_obj = tempfile.TemporaryDirectory() if use_temp_db else None
    try:
        if temp_dir_obj is not None:
            db_path = Path(temp_dir_obj.name) / "benchmark_voiceguard.db"
        else:
            db_path = Path("data/benchmark_voiceguard.db")
            db_path.parent.mkdir(parents=True, exist_ok=True)
            if db_path.exists():
                db_path.unlink()

        engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
            future=True,
        )
        event.listen(engine, "connect", _configure_sqlite_pragmas)
        Base.metadata.create_all(bind=engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        service = IngestionService()

        # Phase 1: Synthetic generation timing (kept separate from pipeline processing timing)
        gen_start = time.perf_counter()
        synthetic_calls = list(
            iter_synthetic_calls(
                count=call_count,
                seed=seed,
                violation_rate=violation_rate,
                include_ground_truth=True,
            )
        )
        gen_elapsed_sec = time.perf_counter() - gen_start

        # Phase 2: Full end-to-end pipeline processing (detection + risk + invariants + DB + SHA-256 audit chain)
        latencies_ms: List[float] = []
        total_processed = 0
        total_errors = 0
        peak_rss_mb = mem_before_mb

        proc_start = time.perf_counter()
        with SessionLocal() as session:
            for idx in range(0, len(synthetic_calls), chunk_size):
                chunk = synthetic_calls[idx : idx + chunk_size]
                summary = service.ingest_batch(session, chunk, chunk_size=chunk_size)
                total_processed += summary["processed"]
                total_errors += summary["errors"]
                for r in summary["results"]:
                    latencies_ms.append(r.processing_latency_ms)
                rss_now = proc.memory_info().rss / (1024 * 1024)
                if rss_now > peak_rss_mb:
                    peak_rss_mb = rss_now

            metrics = MetricsService.get_dashboard_metrics(session)

        proc_elapsed_sec = max(1e-6, time.perf_counter() - proc_start)
        cpu_pct = psutil.cpu_percent(interval=0.1)
        mem_after_mb = proc.memory_info().rss / (1024 * 1024)

        sorted_lat = sorted(latencies_ms)
        avg_lat = round(sum(sorted_lat) / len(sorted_lat), 3) if sorted_lat else 0.0
        p50_lat = compute_percentile(sorted_lat, 50.0)
        p95_lat = compute_percentile(sorted_lat, 95.0)
        p99_lat = compute_percentile(sorted_lat, 99.0)
        throughput = round(total_processed / proc_elapsed_sec, 2)
        error_rate = round((total_errors / max(1, call_count)) * 100.0, 4)

        report: Dict[str, Any] = {
            "benchmark_timestamp": datetime.now(timezone.utc).isoformat(),
            "parameters": {
                "call_count": call_count,
                "chunk_size": chunk_size,
                "seed": seed,
                "violation_rate": violation_rate,
                "storage_backend": "sqlite_wal",
            },
            "empirical_measurements": {
                "generation_time_seconds": round(gen_elapsed_sec, 3),
                "processing_time_seconds": round(proc_elapsed_sec, 3),
                "calls_processed": total_processed,
                "errors": total_errors,
                "error_rate_pct": error_rate,
                "throughput_calls_per_sec": throughput,
                "avg_latency_ms": avg_lat,
                "p50_latency_ms": p50_lat,
                "p95_latency_ms": p95_lat,
                "p99_latency_ms": p99_lat,
                "memory_before_mb": round(mem_before_mb, 2),
                "memory_after_mb": round(mem_after_mb, 2),
                "peak_memory_rss_mb": round(peak_rss_mb, 2),
                "cpu_utilization_pct": round(cpu_pct, 2),
                "db_file_size_mb": round(db_path.stat().st_size / (1024 * 1024), 2) if db_path.exists() else 0.0,
            },
            "accuracy_against_synthetic_ground_truth": metrics["evaluation_metrics"],
            "theoretical_capacity_estimates": {
                "linear_daily_capacity_calls": int(throughput * 86400),
                "required_daily_target_calls": 100_000,
                "estimated_headroom_multiplier": round((throughput * 86400) / 100_000.0, 2),
                "caveat": "Linear extrapolation from single-process batch benchmark; production HTTP/DB contention and multi-worker scaling will vary.",
            },
        }

        engine.dispose()

        if persist_report:
            report_path = Path(__file__).resolve().parent / "latest_benchmark.json"
            with report_path.open("w", encoding="utf-8") as fh:
                json.dump(report, fh, indent=2)

        return report
    finally:
        if temp_dir_obj is not None:
            temp_dir_obj.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AI VoiceGuard empirical performance benchmark.")
    parser.add_argument("--count", type=int, default=100_000, help="Number of synthetic calls to process")
    parser.add_argument("--chunk-size", type=int, default=2000, help="Batch commit chunk size")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic seed")
    parser.add_argument("--violation-rate", type=float, default=0.18, help="Synthetic violation rate")
    args = parser.parse_args()

    report = run_benchmark(
        call_count=args.count,
        chunk_size=args.chunk_size,
        seed=args.seed,
        violation_rate=args.violation_rate,
        persist_report=True,
        use_temp_db=True,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
