"""Continuous monitoring, live workload simulation, and benchmark API routes."""

from __future__ import annotations

import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.api.deps import ingestion_service
from src.config import get_settings
from src.database.db import get_db
from src.ingestion.data_generator import generate_synthetic_call
from src.monitoring.metrics_service import MetricsService

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class SimulateWorkloadRequest(BaseModel):
    count: int = Field(default=50, ge=1, le=5000)
    violation_rate: float = Field(default=0.22, ge=0.0, le=1.0)


@router.get("/metrics")
def get_live_metrics(db: Session = Depends(get_db)):
    """Return real-time operational, safety, latency, and ground-truth metrics."""
    data = MetricsService.get_dashboard_metrics(db)
    proc = psutil.Process()
    mem_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    cpu_pct = psutil.cpu_percent(interval=None)
    data["system_resources"] = {
        "process_memory_mb": mem_mb,
        "cpu_percent": cpu_pct,
    }
    return data


@router.post("/simulate")
def simulate_live_ingestion(
    body: SimulateWorkloadRequest,
    db: Session = Depends(get_db),
):
    """Generate and process a live batch of synthetic voice calls through the full safety pipeline."""
    seed = int(time.time() * 1000) % 1_000_000
    rng = random.Random(seed)
    base_time = datetime.now(timezone.utc)
    offset_base = int(time.time() * 100) % 10_000_000

    calls = [
        generate_synthetic_call(
            index=offset_base + i,
            rng=rng,
            base_time=base_time,
            violation_rate=body.violation_rate,
            include_ground_truth=True,
        )
        for i in range(body.count)
    ]

    t0 = time.perf_counter()
    summary = ingestion_service.ingest_batch(db, calls, chunk_size=500)
    elapsed_sec = max(1e-6, time.perf_counter() - t0)
    throughput = round(summary["processed"] / elapsed_sec, 2)

    return {
        "simulated_count": body.count,
        "processed": summary["processed"],
        "duplicates_ignored": summary["duplicates_ignored"],
        "errors": summary["errors"],
        "elapsed_seconds": round(elapsed_sec, 4),
        "throughput_calls_per_sec": throughput,
    }


@router.get("/benchmark")
def get_latest_benchmark_report():
    """Return the latest persisted empirical benchmark report if available."""
    settings = get_settings()
    report_path = Path(settings.base_dir) / "benchmarks" / "latest_benchmark.json"
    if not report_path.exists():
        return {"available": False, "report": None}
    with report_path.open("r", encoding="utf-8") as fh:
        return {"available": True, "report": json.load(fh)}


@router.post("/benchmark/run")
def run_on_demand_benchmark(
    call_count: int = Query(default=1000, ge=100, le=20000),
):
    """Execute an empirical in-memory pipeline benchmark on `call_count` synthetic calls."""
    from benchmarks.benchmark_runner import run_benchmark

    report = run_benchmark(call_count=call_count, persist_report=True, use_temp_db=True)
    return {"available": True, "report": report}
