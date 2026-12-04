import { useEffect, useState } from "react";
import { Download, ShieldCheck, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import type { AuditIntegrityResult, AuditReportRow } from "../types";
import { RiskBadge, ValidationBadge } from "../components/Badges";

interface AuditLogEntry {
  seq_id: number;
  audit_id: string;
  event_type: string;
  call_id: string | null;
  agent_id: string | null;
  prev_hash: string;
  record_hash: string;
  created_at: string;
}

export function AuditReports() {
  const [reports, setReports] = useState<AuditReportRow[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [integrity, setIntegrity] = useState<AuditIntegrityResult | null>(null);
  const [agentFilter, setAgentFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadReports = async () => {
    setLoading(true);
    setError(null);
    try {
      const [repRes, logRes] = await Promise.all([
        api.getAuditReports({
          agent_id: agentFilter || undefined,
          risk_level: riskFilter || undefined,
          validation_status: statusFilter || undefined,
        }),
        api.getAuditLogs(30),
      ]);
      setReports(repRes.items);
      setAuditLogs(logRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit reports");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyIntegrity = async () => {
    setError(null);
    try {
      const res = await api.verifyAuditIntegrity();
      setIntegrity(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Integrity verification failed");
    }
  };

  useEffect(() => {
    loadReports();
    handleVerifyIntegrity();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentFilter, riskFilter, statusFilter]);

  const filterParams = {
    agent_id: agentFilter || undefined,
    risk_level: riskFilter || undefined,
    validation_status: statusFilter || undefined,
  };

  return (
    <>
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Audit Reports & Cryptographic Integrity</h3>
            <p className="card-subtitle">
              Append-only SHA-256 hash-chained audit ledger with verifiable integrity and CSV / JSON report exports.
            </p>
          </div>
          <div className="filter-bar">
            <button className="btn btn-highlight" onClick={handleVerifyIntegrity}>
              <ShieldCheck size={14} /> Verify Hash Chain
            </button>
            <a className="btn btn-primary" href={api.getAuditExportUrl("csv", filterParams)} download>
              <Download size={14} /> Export CSV
            </a>
            <a className="btn btn-primary" href={api.getAuditExportUrl("json", filterParams)} download>
              <Download size={14} /> Export JSON
            </a>
          </div>
        </div>

        {integrity && (
          <div
            className={`alert ${integrity.integrity_valid ? "alert-success" : "alert-error"}`}
            style={{ marginBottom: 14, wordBreak: "break-word" }}
          >
            {integrity.integrity_valid ? (
              <>
                <ShieldCheck size={15} style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
                <strong>Audit Chain Integrity Verified:</strong> {integrity.total_records.toLocaleString()} append-only records verified. Head hash:{" "}
                <span className="mono" style={{ wordBreak: "break-all" }}>{integrity.head_hash.slice(0, 24)}...</span>
              </>
            ) : (
              <>
                <ShieldAlert size={15} style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
                <strong>Integrity Breach Detected!</strong> Corrupted seq_ids: {integrity.corrupted_seq_ids.join(", ")}
              </>
            )}
          </div>
        )}

        <div className="filter-bar">
          <input
            className="input"
            style={{ minWidth: 230 }}
            placeholder="Agent ID (e.g. AGENT-FIN-01)"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
          />
          <select className="select" value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)}>
            <option value="">All Risk Levels</option>
            <option value="LOW">LOW</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="HIGH">HIGH</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>
          <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All Validation Statuses</option>
            <option value="VALIDATED_PASS">VALIDATED_PASS</option>
            <option value="VALIDATED_FAIL">VALIDATED_FAIL</option>
            <option value="NEEDS_HUMAN_REVIEW">NEEDS_HUMAN_REVIEW</option>
            <option value="VALIDATION_ERROR">VALIDATION_ERROR</option>
          </select>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Audit Report Summary</h3>
            <p className="card-subtitle">Structured per-call audit outcomes matching active filters</p>
          </div>
          <span className="badge badge-neutral">{reports.length} rows</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Call ID</th>
                <th>Agent ID</th>
                <th>Validation Status</th>
                <th>Risk</th>
                <th>Violations</th>
                <th>Failed Invariants</th>
                <th>Reviewer Decision</th>
                <th>Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: 24, color: "var(--warm-grey)" }}>
                    Loading audit reports...
                  </td>
                </tr>
              ) : reports.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: 24, color: "var(--warm-grey)" }}>
                    No audit records match current filters.
                  </td>
                </tr>
              ) : (
                reports.map((r) => (
                  <tr key={r.call_id}>
                    <td className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{r.call_id}</td>
                    <td>{r.agent_id}</td>
                    <td><ValidationBadge status={r.validation_status} /></td>
                    <td>
                      <RiskBadge level={r.risk_level} />{" "}
                      <span className="mono">{r.risk_score.toFixed(1)}</span>
                    </td>
                    <td style={{ maxWidth: 220 }}>
                      {r.violations.length === 0
                        ? "None"
                        : r.violations.map((v) => `${v.rule_id} (${v.severity})`).join(", ")}
                    </td>
                    <td className="mono" style={{ color: r.failed_invariants.length ? "var(--fail-fg)" : "var(--pass-fg)" }}>
                      {r.failed_invariants.length ? r.failed_invariants.join(", ") : "ALL PASS"}
                    </td>
                    <td>
                      <span className="badge badge-neutral">{r.reviewer_decision}</span>
                    </td>
                    <td style={{ fontSize: 12, color: "var(--text-card-sub)" }}>{new Date(r.timestamp).toLocaleString()}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Immutable Append-Only Audit Log Viewer</h3>
            <p className="card-subtitle">
              Latest cryptographic SHA-256 ledger events showing hash linkage (prev_hash → record_hash).
            </p>
          </div>
          <span className="badge badge-neutral">Latest {auditLogs.length} events</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Seq #</th>
                <th>Audit ID</th>
                <th>Event Type</th>
                <th>Call / Agent</th>
                <th>Prev Hash</th>
                <th>Record Hash</th>
                <th>Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {auditLogs.map((log) => (
                <tr key={log.seq_id}>
                  <td className="mono">{log.seq_id}</td>
                  <td className="mono" style={{ color: "var(--soft-beige)" }}>{log.audit_id}</td>
                  <td><span className="badge badge-neutral">{log.event_type}</span></td>
                  <td className="mono">
                    {log.call_id ?? "—"} <br />
                    <span style={{ color: "var(--warm-grey)" }}>{log.agent_id ?? ""}</span>
                  </td>
                  <td className="mono" style={{ color: "var(--warm-grey)" }}>{log.prev_hash.slice(0, 14)}…</td>
                  <td className="mono" style={{ color: "var(--pass-fg)" }}>{log.record_hash.slice(0, 14)}…</td>
                  <td style={{ fontSize: 12, color: "var(--text-card-sub)" }}>
                    {new Date(log.created_at).toLocaleString()}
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
