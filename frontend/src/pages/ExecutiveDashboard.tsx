import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, Eye, Play, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import type { AuditIntegrityResult, CallDetail, CallSummary, DashboardMetrics } from "../types";
import { RiskBadge } from "../components/Badges";
import { CallDetailDrawer } from "../components/CallDetailDrawer";

const RISK_COLORS: Record<string, string> = {
  LOW: "#4ade80",
  MEDIUM: "#fbbf24",
  HIGH: "#d97706",
  CRITICAL: "#ef4444",
};

const CHART_TOOLTIP_STYLE = {
  backgroundColor: "#13242C",
  border: "1px solid rgba(230, 201, 179, 0.28)",
  borderRadius: "8px",
  color: "#F5F5F2",
  fontSize: "12px",
};

export function ExecutiveDashboard({
  metrics,
  backendHealthy,
  onSimulate,
  simulating,
}: {
  metrics: DashboardMetrics;
  backendHealthy: boolean;
  onSimulate: (count: number, violationRate: number) => Promise<void>;
  simulating: boolean;
}) {
  const [simCount, setSimCount] = useState(100);
  const [simRate, setSimRate] = useState(0.22);
  const [recentIncidents, setRecentIncidents] = useState<CallSummary[]>([]);
  const [auditIntegrity, setAuditIntegrity] = useState<AuditIntegrityResult | null>(null);
  const [selectedCall, setSelectedCall] = useState<CallDetail | null>(null);

  useEffect(() => {
    // Load actual flagged / critical incidents and audit chain health from backend APIs
    api
      .listCalls({ risk_level: "CRITICAL", limit: 5 })
      .then((res) => {
        if (res.items.length > 0) {
          setRecentIncidents(res.items);
        } else {
          return api.listCalls({ validation_status: "VALIDATED_FAIL", limit: 5 }).then((r2) => {
            setRecentIncidents(r2.items);
          });
        }
      })
      .catch(() => {});

    api
      .verifyAuditIntegrity()
      .then((res) => setAuditIntegrity(res))
      .catch(() => {});
  }, [metrics.total_calls_processed]);

  const totalInvChecks = metrics.invariant_summary.reduce(
    (acc, item) => acc + item.pass_count + item.fail_count + item.review_count,
    0
  );
  const totalInvPass = metrics.invariant_summary.reduce((acc, item) => acc + item.pass_count, 0);
  const invariantPassRate = totalInvChecks > 0 ? (totalInvPass / totalInvChecks) * 100.0 : 100.0;

  const inspectCall = async (callId: string) => {
    try {
      const detail = await api.getCallDetail(callId);
      setSelectedCall(detail);
    } catch {
      // ignore
    }
  };

  return (
    <>
      <div
        className="card"
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 14,
        }}
      >
        <div>
          <div className="card-title">Live Continuous Voice Safety Telemetry</div>
          <div className="card-subtitle">
            Real-time metrics computed from ingested voice conversations, policy rules, invariants, and hash-chained audit logs.
          </div>
        </div>
        <div className="filter-bar">
          <label style={{ fontSize: 12.5, color: "var(--text-card-sub)" }}>
            Batch:
            <select
              className="select"
              style={{ marginLeft: 7 }}
              value={simCount}
              onChange={(e) => setSimCount(Number(e.target.value))}
            >
              <option value={50}>50 calls</option>
              <option value={200}>200 calls</option>
              <option value={500}>500 calls</option>
              <option value={1000}>1,000 calls</option>
            </select>
          </label>
          <label style={{ fontSize: 12.5, color: "var(--text-card-sub)" }}>
            Violation Rate:
            <select
              className="select"
              style={{ marginLeft: 7 }}
              value={simRate}
              onChange={(e) => setSimRate(Number(e.target.value))}
            >
              <option value={0.1}>10%</option>
              <option value={0.22}>22%</option>
              <option value={0.35}>35%</option>
            </select>
          </label>
          <button
            className="btn btn-primary"
            disabled={simulating}
            onClick={() => onSimulate(simCount, simRate)}
          >
            <Play size={14} /> {simulating ? "Simulating..." : "Simulate Live Calls"}
          </button>
        </div>
      </div>

      {/* 6 Required Executive KPI Cards */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Total Calls Processed</div>
          <div className="kpi-value">{metrics.total_calls_processed.toLocaleString()}</div>
          <div className="kpi-meta">{metrics.pending_human_reviews} pending human reviews</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Safe Calls</div>
          <div className="kpi-value" style={{ color: "var(--pass-fg)" }}>
            {metrics.calls_validated_pass.toLocaleString()}
          </div>
          <div className="kpi-meta">{metrics.safety_compliance_pct.toFixed(1)}% compliance rate</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Policy Violations</div>
          <div className="kpi-value" style={{ color: "var(--review-fg)" }}>
            {metrics.policy_violations_detected.toLocaleString()}
          </div>
          <div className="kpi-meta">{metrics.calls_flagged.toLocaleString()} flagged calls</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Critical Risk Calls</div>
          <div className="kpi-value" style={{ color: "#f87171" }}>
            {metrics.critical_incidents.toLocaleString()}
          </div>
          <div className="kpi-meta">Risk index 80–100</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Invariant Pass Rate</div>
          <div className="kpi-value" style={{ color: "var(--soft-beige)" }}>
            {invariantPassRate.toFixed(2)}%
          </div>
          <div className="kpi-meta">
            {totalInvPass.toLocaleString()} / {totalInvChecks.toLocaleString()} checks passed
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Avg Processing Latency</div>
          <div className="kpi-value">{metrics.avg_latency_ms.toFixed(2)} ms</div>
          <div className="kpi-meta">
            P95 {metrics.p95_latency_ms.toFixed(2)} ms • P99 {metrics.p99_latency_ms.toFixed(2)} ms
          </div>
        </div>
      </div>

      {/* Charts Row 1: Call Activity & Risk Distribution */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Call Activity Overview</h3>
              <p className="card-subtitle">Total monitored calls vs. flagged interactions by date</p>
            </div>
          </div>
          <div style={{ width: "100%", height: 255 }}>
            <ResponsiveContainer>
              <AreaChart data={metrics.daily_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(163, 163, 154, 0.16)" />
                <XAxis dataKey="date" stroke="#a3a39a" fontSize={11} />
                <YAxis stroke="#a3a39a" fontSize={11} />
                <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                <Area
                  type="monotone"
                  dataKey="total_calls"
                  name="Total Calls"
                  stroke="#E6C9B3"
                  fill="rgba(230, 201, 179, 0.22)"
                  strokeWidth={2}
                />
                <Area
                  type="monotone"
                  dataKey="flagged_calls"
                  name="Flagged Calls"
                  stroke="#fbbf24"
                  fill="rgba(251, 191, 36, 0.16)"
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Risk Distribution</h3>
              <p className="card-subtitle">Calls segmented by deterministic 0–100 heuristic risk tier</p>
            </div>
          </div>
          <div style={{ width: "100%", height: 255 }}>
            <ResponsiveContainer>
              <PieChart>
                <Pie
                  data={metrics.risk_distribution}
                  dataKey="count"
                  nameKey="level"
                  cx="50%"
                  cy="50%"
                  innerRadius={56}
                  outerRadius={92}
                  paddingAngle={3}
                  label={({ level, count }) => `${level}: ${count}`}
                >
                  {metrics.risk_distribution.map((entry) => (
                    <Cell key={entry.level} fill={RISK_COLORS[entry.level] || "#a3a39a"} />
                  ))}
                </Pie>
                <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Charts Row 2: Policy Violation Trend & Categories */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Policy Violation Trend</h3>
              <p className="card-subtitle">Daily flagged & critical violation volume over time</p>
            </div>
          </div>
          <div style={{ width: "100%", height: 255 }}>
            <ResponsiveContainer>
              <LineChart data={metrics.daily_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(163, 163, 154, 0.16)" />
                <XAxis dataKey="date" stroke="#a3a39a" fontSize={11} />
                <YAxis stroke="#a3a39a" fontSize={11} />
                <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                <Line
                  type="monotone"
                  dataKey="flagged_calls"
                  name="Flagged Calls"
                  stroke="#E6C9B3"
                  strokeWidth={2.2}
                  dot={{ r: 3 }}
                />
                <Line
                  type="monotone"
                  dataKey="critical_calls"
                  name="Critical Calls"
                  stroke="#ef4444"
                  strokeWidth={2.2}
                  dot={{ r: 3 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Violations by Category</h3>
              <p className="card-subtitle">Frequency of detected rule categories across calls</p>
            </div>
          </div>
          <div style={{ width: "100%", height: 255 }}>
            <ResponsiveContainer>
              <BarChart data={metrics.violation_categories} layout="vertical" margin={{ left: 26, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(163, 163, 154, 0.16)" />
                <XAxis type="number" stroke="#a3a39a" fontSize={11} />
                <YAxis type="category" dataKey="category" width={170} stroke="#d2d1ca" fontSize={11} />
                <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                <Bar dataKey="count" name="Violations" fill="#E6C9B3" radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Bottom Row: Recent Security Incidents & System Health Status */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Recent Security Incidents</h3>
              <p className="card-subtitle">Latest critical/flagged voice agent calls requiring attention</p>
            </div>
            <ShieldAlert size={18} color="#f87171" />
          </div>
          {recentIncidents.length === 0 ? (
            <div className="alert alert-success">No critical or failed incidents recorded.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Call ID</th>
                    <th>Agent</th>
                    <th>Risk</th>
                    <th>Invariants</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {recentIncidents.map((inc) => (
                    <tr key={inc.call_id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>
                          {inc.call_id}
                        </div>
                        <div style={{ fontSize: 11.5, color: "var(--warm-grey)" }}>
                          {new Date(inc.timestamp).toLocaleString()}
                        </div>
                      </td>
                      <td>{inc.agent_id}</td>
                      <td>
                        <RiskBadge level={inc.risk_level} />{" "}
                        <span className="mono">{inc.risk_score.toFixed(1)}</span>
                      </td>
                      <td className="mono" style={{ color: "#fca5a5" }}>
                        {inc.failed_invariants.length ? inc.failed_invariants.join(", ") : "—"}
                      </td>
                      <td>
                        <button
                          className="btn"
                          style={{ padding: "5px 9px", fontSize: 12 }}
                          onClick={() => inspectCall(inc.call_id)}
                        >
                          <Eye size={13} /> View
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">System Health Status</h3>
              <p className="card-subtitle">Live API connectivity, fail-closed status, and resource telemetry</p>
            </div>
            <Activity size={18} color={backendHealthy ? "#4ade80" : "#f87171"} />
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>Verification API Engine</span>
              <span className={`badge ${backendHealthy ? "badge-pass" : "badge-fail"}`}>
                {backendHealthy ? "ONLINE / HEALTHY" : "OFFLINE"}
              </span>
            </div>

            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>Audit Ledger Hash Chain</span>
              {auditIntegrity ? (
                <span className={`badge ${auditIntegrity.integrity_valid ? "badge-pass" : "badge-critical"}`}>
                  <ShieldCheck size={12} />
                  {auditIntegrity.integrity_valid
                    ? `VERIFIED (${auditIntegrity.total_records} records)`
                    : "INTEGRITY BREACH"}
                </span>
              ) : (
                <span className="badge badge-neutral">Checking...</span>
              )}
            </div>

            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>Validation Error Rate (INV-08 Fail-Closed)</span>
              <span className="mono" style={{ color: "var(--soft-beige)", fontWeight: 700 }}>
                {metrics.error_rate_pct.toFixed(3)}% ({metrics.failed_validation_requests} errors)
              </span>
            </div>

            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>Process Memory / CPU</span>
              <span className="mono" style={{ color: "var(--soft-beige)" }}>
                {metrics.system_resources?.process_memory_mb ?? 0} MB RSS •{" "}
                {metrics.system_resources?.cpu_percent ?? 0}% CPU
              </span>
            </div>
          </div>
        </div>
      </div>

      {selectedCall && <CallDetailDrawer call={selectedCall} onClose={() => setSelectedCall(null)} />}
    </>
  );
}
