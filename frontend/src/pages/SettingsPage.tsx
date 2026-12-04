import { useEffect, useState } from "react";
import { RefreshCw, ShieldCheck, Sliders, UserCheck } from "lucide-react";
import { api } from "../api/client";
import type { AuditIntegrityResult, DashboardMetrics, PolicyRuleInfo } from "../types";
import { RiskBadge } from "../components/Badges";

export function SettingsPage({
  reviewerId,
  reviewerRole,
  autoRefreshSec,
  onUpdatePreferences,
  metrics,
  backendHealthy,
}: {
  reviewerId: string;
  reviewerRole: string;
  autoRefreshSec: number;
  onUpdatePreferences: (prefs: { reviewerId: string; reviewerRole: string; autoRefreshSec: number }) => void;
  metrics: DashboardMetrics;
  backendHealthy: boolean;
}) {
  const [localReviewerId, setLocalReviewerId] = useState(reviewerId);
  const [localRole, setLocalRole] = useState(reviewerRole);
  const [localRefresh, setLocalRefresh] = useState(autoRefreshSec);
  const [policies, setPolicies] = useState<PolicyRuleInfo[]>([]);
  const [integrity, setIntegrity] = useState<AuditIntegrityResult | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const loadSettingsData = async () => {
    try {
      const [pRes, iRes] = await Promise.all([api.listPolicies(), api.verifyAuditIntegrity()]);
      setPolicies(pRes.policies);
      setIntegrity(iRes);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to load policy settings");
    }
  };

  useEffect(() => {
    loadSettingsData();
  }, []);

  const handleSave = () => {
    onUpdatePreferences({
      reviewerId: localReviewerId.trim() || "analyst-sarah-01",
      reviewerRole: localRole,
      autoRefreshSec: localRefresh,
    });
    setSavedMsg("Operator preferences saved locally and synchronized with Human Review & Policy controls.");
    setTimeout(() => setSavedMsg(null), 4000);
  };

  const toggleRule = async (ruleId: string, enabled: boolean) => {
    setErrMsg(null);
    try {
      await api.togglePolicy(ruleId, enabled, localRole);
      await loadSettingsData();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to toggle policy rule");
    }
  };

  return (
    <>
      {savedMsg && <div className="alert alert-success">{savedMsg}</div>}
      {errMsg && <div className="alert alert-error">{errMsg}</div>}

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Operator Identity & Telemetry Preferences</h3>
              <p className="card-subtitle">
                Configure active RBAC reviewer credentials and live dashboard polling interval.
              </p>
            </div>
            <UserCheck size={18} color="#E6C9B3" />
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <label style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: 12.5, color: "var(--text-card-sub)" }}>
              Default Reviewer ID (X-Reviewer-Id)
              <input
                className="input"
                value={localReviewerId}
                onChange={(e) => setLocalReviewerId(e.target.value)}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: 12.5, color: "var(--text-card-sub)" }}>
              Active RBAC Role (X-Reviewer-Role)
              <select className="select" value={localRole} onChange={(e) => setLocalRole(e.target.value)}>
                <option value="SENIOR_REVIEWER">SENIOR_REVIEWER</option>
                <option value="SAFETY_ANALYST">SAFETY_ANALYST</option>
                <option value="ADMIN">ADMIN</option>
                <option value="VIEWER">VIEWER (Read-Only)</option>
              </select>
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: 12.5, color: "var(--text-card-sub)" }}>
              Dashboard Auto-Refresh Interval
              <select
                className="select"
                value={localRefresh}
                onChange={(e) => setLocalRefresh(Number(e.target.value))}
              >
                <option value={0}>Manual Refresh Only</option>
                <option value={10}>Every 10 seconds</option>
                <option value={30}>Every 30 seconds</option>
                <option value={60}>Every 60 seconds</option>
              </select>
            </label>

            <div>
              <button className="btn btn-primary" onClick={handleSave}>
                <Sliders size={14} /> Save Preferences
              </button>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Platform Health & Integrity Snapshot</h3>
              <p className="card-subtitle">Live diagnostics reported by the FastAPI verification backend.</p>
            </div>
            <button className="btn" style={{ padding: "6px 10px" }} onClick={loadSettingsData}>
              <RefreshCw size={13} /> Refresh
            </button>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Backend API Connection</span>
              <span className={`badge ${backendHealthy ? "badge-pass" : "badge-fail"}`}>
                {backendHealthy ? "CONNECTED" : "DISCONNECTED"}
              </span>
            </div>
            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Audit Ledger Chain</span>
              <span className={`badge ${integrity?.integrity_valid ? "badge-pass" : "badge-fail"}`}>
                <ShieldCheck size={12} />
                {integrity ? `${integrity.total_records} records (${integrity.integrity_valid ? "VALID" : "CORRUPTED"})` : "Checking"}
              </span>
            </div>
            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Total Calls Monitored</span>
              <strong className="mono">{metrics.total_calls_processed.toLocaleString()}</strong>
            </div>
            <div className="panel-secondary" style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Process Memory / CPU</span>
              <strong className="mono">
                {metrics.system_resources?.process_memory_mb ?? 0} MB • {metrics.system_resources?.cpu_percent ?? 0}%
              </strong>
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Policy Enforcement Configuration</h3>
            <p className="card-subtitle">
              Enable or disable pluggable detection rules at runtime (requires ADMIN, SENIOR_REVIEWER, or SAFETY_ANALYST role).
            </p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Rule ID</th>
                <th>Category</th>
                <th>Severity</th>
                <th>Description</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.rule_id}>
                  <td className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{p.rule_id}</td>
                  <td>{p.category}</td>
                  <td><RiskBadge level={p.default_severity} /></td>
                  <td style={{ fontSize: 12.5 }}>{p.description}</td>
                  <td>
                    <button
                      className={`btn ${p.enabled ? "btn-success" : ""}`}
                      style={{ padding: "5px 11px" }}
                      onClick={() => toggleRule(p.rule_id, !p.enabled)}
                    >
                      {p.enabled ? "Enabled" : "Disabled"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
