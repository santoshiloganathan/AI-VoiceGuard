import { useEffect, useState } from "react";
import { Gauge, Play } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import type { BenchmarkReport, DashboardMetrics } from "../types";

const CHART_TOOLTIP_STYLE = {
  backgroundColor: "#13242C",
  border: "1px solid rgba(230, 201, 179, 0.28)",
  borderRadius: "8px",
  color: "#F5F5F2",
  fontSize: "12px",
};

export function PerformanceBenchmarking({ metrics }: { metrics: DashboardMetrics }) {
  const [benchmark, setBenchmark] = useState<BenchmarkReport | null>(null);
  const [running, setRunning] = useState(false);
  const [callCount, setCallCount] = useState(2000);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getLatestBenchmark()
      .then((res) => {
        if (res.available && res.report) setBenchmark(res.report);
      })
      .catch(() => {});
  }, []);

  const handleRunBenchmark = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.runBenchmark(callCount);
      setBenchmark(res.report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark failed");
    } finally {
      setRunning(false);
    }
  };

  const latencyChartData = [
    { metric: "Avg", ms: benchmark ? benchmark.empirical_measurements.avg_latency_ms : metrics.avg_latency_ms },
    { metric: "P50", ms: benchmark ? benchmark.empirical_measurements.p50_latency_ms : metrics.p50_latency_ms },
    { metric: "P95", ms: benchmark ? benchmark.empirical_measurements.p95_latency_ms : metrics.p95_latency_ms },
    { metric: "P99", ms: benchmark ? benchmark.empirical_measurements.p99_latency_ms : metrics.p99_latency_ms },
  ];

  const evalMetrics = benchmark ? benchmark.accuracy_against_synthetic_ground_truth : metrics.evaluation_metrics;

  const totalCallsShown = benchmark
    ? benchmark.empirical_measurements.calls_processed
    : metrics.total_calls_processed;

  return (
    <>
      <div
        className="card"
        style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}
      >
        <div>
          <h3 className="card-title">Performance & Empirical Benchmarking</h3>
          <p className="card-subtitle">
            Measured throughput, P50/P95/P99 latency, CPU/memory footprint, and synthetic ground-truth accuracy (never fabricated).
          </p>
        </div>
        <div className="filter-bar">
          <select className="select" value={callCount} onChange={(e) => setCallCount(Number(e.target.value))}>
            <option value={1000}>1,000 calls (Quick)</option>
            <option value={5000}>5,000 calls (Medium)</option>
            <option value={10000}>10,000 calls (Heavy)</option>
          </select>
          <button className="btn btn-primary" disabled={running} onClick={handleRunBenchmark}>
            <Play size={14} /> {running ? "Running Benchmark..." : "Run Live Benchmark"}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Total Processed Calls</div>
          <div className="kpi-value">{totalCallsShown.toLocaleString()}</div>
          <div className="kpi-meta">
            {benchmark
              ? `Completed in ${benchmark.empirical_measurements.processing_time_seconds}s`
              : "Live ingested store"}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Measured Throughput</div>
          <div className="kpi-value" style={{ color: "var(--soft-beige)" }}>
            {benchmark
              ? `${benchmark.empirical_measurements.throughput_calls_per_sec.toLocaleString()} /s`
              : "Run benchmark"}
          </div>
          <div className="kpi-meta">Error rate: {(benchmark ? benchmark.empirical_measurements.error_rate_pct : metrics.error_rate_pct).toFixed(2)}%</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Average Latency</div>
          <div className="kpi-value">
            {(benchmark ? benchmark.empirical_measurements.avg_latency_ms : metrics.avg_latency_ms).toFixed(3)} ms
          </div>
          <div className="kpi-meta">
            P50: {(benchmark ? benchmark.empirical_measurements.p50_latency_ms : metrics.p50_latency_ms).toFixed(3)} ms
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">P95 / P99 Latency</div>
          <div className="kpi-value">
            {(benchmark ? benchmark.empirical_measurements.p95_latency_ms : metrics.p95_latency_ms).toFixed(3)} ms
          </div>
          <div className="kpi-meta">
            P99: {(benchmark ? benchmark.empirical_measurements.p99_latency_ms : metrics.p99_latency_ms).toFixed(3)} ms
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">CPU & Memory Usage</div>
          <div className="kpi-value">
            {benchmark
              ? `${benchmark.empirical_measurements.peak_memory_rss_mb} MB`
              : `${metrics.system_resources?.process_memory_mb ?? 0} MB`}
          </div>
          <div className="kpi-meta">
            CPU: {benchmark ? benchmark.empirical_measurements.cpu_utilization_pct : metrics.system_resources?.cpu_percent ?? 0}%
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Latency Percentile Profile (ms)</h3>
              <p className="card-subtitle">
                {benchmark
                  ? `Measured on ${benchmark.parameters.call_count.toLocaleString()} synthetic calls`
                  : "Live persisted call store"}
              </p>
            </div>
          </div>
          <div style={{ width: "100%", height: 245 }}>
            <ResponsiveContainer>
              <BarChart data={latencyChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(163, 163, 154, 0.16)" />
                <XAxis dataKey="metric" stroke="#a3a39a" fontSize={12} />
                <YAxis stroke="#a3a39a" fontSize={12} />
                <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                <Bar dataKey="ms" name="Latency (ms)" fill="#E6C9B3" radius={[5, 5, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Detection Quality (Synthetic Ground Truth)</h3>
              <p className="card-subtitle">
                Evaluated on {evalMetrics.evaluated_sample_count.toLocaleString()} labeled synthetic calls
              </p>
            </div>
            <Gauge size={18} color="#E6C9B3" />
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 12, marginTop: 8 }}>
            <div className="panel-secondary">
              <div className="kpi-label">Precision</div>
              <div className="kpi-value" style={{ fontSize: 23, color: "var(--pass-fg)" }}>
                {evalMetrics.precision !== null ? `${(evalMetrics.precision * 100).toFixed(2)}%` : "N/A"}
              </div>
            </div>
            <div className="panel-secondary">
              <div className="kpi-label">Recall</div>
              <div className="kpi-value" style={{ fontSize: 23, color: "var(--pass-fg)" }}>
                {evalMetrics.recall !== null ? `${(evalMetrics.recall * 100).toFixed(2)}%` : "N/A"}
              </div>
            </div>
            <div className="panel-secondary">
              <div className="kpi-label">F1 Score</div>
              <div className="kpi-value" style={{ fontSize: 23, color: "var(--soft-beige)" }}>
                {evalMetrics.f1_score !== null ? `${(evalMetrics.f1_score * 100).toFixed(2)}%` : "N/A"}
              </div>
            </div>
          </div>
          <div
            className="panel-secondary"
            style={{ marginTop: 14, fontSize: 12.5, color: "var(--text-card-sub)", display: "flex", gap: 16, flexWrap: "wrap" }}
          >
            <span>TP: <strong>{evalMetrics.true_positives}</strong></span>
            <span>FP: <strong>{evalMetrics.false_positives}</strong></span>
            <span>TN: <strong>{evalMetrics.true_negatives}</strong></span>
            <span>FN: <strong>{evalMetrics.false_negatives}</strong></span>
            <span>FPR: <strong>{evalMetrics.false_positive_rate !== null ? (evalMetrics.false_positive_rate * 100).toFixed(2) + "%" : "N/A"}</strong></span>
            <span>FNR: <strong>{evalMetrics.false_negative_rate !== null ? (evalMetrics.false_negative_rate * 100).toFixed(2) + "%" : "N/A"}</strong></span>
          </div>
        </div>
      </div>

      {benchmark && (
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Empirical Measurement vs. Theoretical Daily Capacity</h3>
              <p className="card-subtitle">
                Benchmark executed at {new Date(benchmark.benchmark_timestamp).toLocaleString()}
              </p>
            </div>
          </div>
          <div className="alert alert-info">
            <strong>Theoretical Linear Capacity Estimate:</strong>{" "}
            {benchmark.theoretical_capacity_estimates.linear_daily_capacity_calls.toLocaleString()} calls/day (
            {benchmark.theoretical_capacity_estimates.estimated_headroom_multiplier}x the 100,000 daily call target).{" "}
            {benchmark.theoretical_capacity_estimates.caveat}
          </div>
        </div>
      )}
    </>
  );
}
