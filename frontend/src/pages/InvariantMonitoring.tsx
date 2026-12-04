import { useEffect, useState } from "react";
import { ShieldCheck, AlertTriangle, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import type { InvariantFinding, InvariantSummaryItem } from "../types";
import { InvariantBadge, RiskBadge } from "../components/Badges";

export function InvariantMonitoring() {
  const [invariants, setInvariants] = useState<InvariantSummaryItem[]>([]);
  const [findings, setFindings] = useState<InvariantFinding[]>([]);
  const [selectedInv, setSelectedInv] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadInvariants = async () => {
    setError(null);
    try {
      const res = await api.getInvariants({
        invariant_id: selectedInv || undefined,
        status: statusFilter || undefined,
      });
      setInvariants(res.invariants);
      setFindings(res.recent_findings);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load invariants");
    }
  };

  useEffect(() => {
    loadInvariants();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedInv, statusFilter]);

  return (
    <>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="grid-3">
        {invariants.map((inv) => {
          const badgeClass =
            inv.current_health === "HEALTHY"
              ? "badge-healthy"
              : inv.current_health === "ATTENTION"
              ? "badge-attention"
              : "badge-failing";
          return (
            <div key={inv.invariant_id} className="card card-interactive">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                <span className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)", fontSize: 13 }}>
                  {inv.invariant_id}
                </span>
                <span className={`badge ${badgeClass}`}>
                  {inv.current_health === "HEALTHY" ? (
                    <ShieldCheck size={12} />
                  ) : inv.current_health === "ATTENTION" ? (
                    <AlertTriangle size={12} />
                  ) : (
                    <ShieldAlert size={12} />
                  )}
                  {inv.current_health}
                </span>
              </div>
              <div style={{ fontWeight: 650, fontSize: 14.5, marginBottom: 6 }}>{inv.invariant_name}</div>
              <div style={{ fontSize: 12.5, color: "var(--text-card-sub)", minHeight: 38 }}>{inv.description}</div>

              <div
                className="panel-secondary"
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(3, 1fr)",
                  gap: 6,
                  marginTop: 12,
                  padding: "10px 12px",
                  fontSize: 12,
                }}
              >
                <div>
                  <div style={{ color: "var(--warm-grey)", fontSize: 11 }}>PASS</div>
                  <strong style={{ color: "var(--pass-fg)", fontSize: 15 }}>{inv.pass_count}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--warm-grey)", fontSize: 11 }}>FAIL</div>
                  <strong style={{ color: "var(--fail-fg)", fontSize: 15 }}>{inv.fail_count}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--warm-grey)", fontSize: 11 }}>REVIEW</div>
                  <strong style={{ color: "var(--review-fg)", fontSize: 15 }}>{inv.needs_review_count}</strong>
                </div>
              </div>

              <div style={{ marginTop: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, color: "var(--text-card-sub)", marginBottom: 4 }}>
                  <span>Pass Rate</span>
                  <strong>{inv.pass_rate_pct.toFixed(2)}% ({inv.total_checks})</strong>
                </div>
                <div style={{ height: 5, borderRadius: 999, background: "rgba(19, 36, 44, 0.8)", overflow: "hidden" }}>
                  <div
                    style={{
                      height: "100%",
                      width: `${inv.pass_rate_pct}%`,
                      background: inv.fail_count > 0 ? "#ef4444" : inv.needs_review_count > 0 ? "#fbbf24" : "#4ade80",
                    }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Invariant Verification Results</h3>
            <p className="card-subtitle">
              Deterministic explanations for PASS, FAIL, and NEEDS_HUMAN_REVIEW verification checks across INV-01–INV-08.
            </p>
          </div>
          <div className="filter-bar">
            <select className="select" value={selectedInv} onChange={(e) => setSelectedInv(e.target.value)}>
              <option value="">All Invariants</option>
              {invariants.map((i) => (
                <option key={i.invariant_id} value={i.invariant_id}>{i.invariant_id}</option>
              ))}
            </select>
            <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">Non-PASS Only</option>
              <option value="FAIL">FAIL</option>
              <option value="NEEDS_HUMAN_REVIEW">NEEDS_HUMAN_REVIEW</option>
              <option value="PASS">PASS</option>
            </select>
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Invariant</th>
                <th>Call ID</th>
                <th>Agent & Risk</th>
                <th>Outcome</th>
                <th>Explanation</th>
                <th>Checked At</th>
              </tr>
            </thead>
            <tbody>
              {findings.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", padding: 24, color: "var(--warm-grey)" }}>
                    No matching invariant findings.
                  </td>
                </tr>
              ) : (
                findings.map((f, idx) => (
                  <tr key={`${f.call_id}-${f.invariant_id}-${idx}`}>
                    <td>
                      <div className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{f.invariant_id}</div>
                      <div style={{ fontSize: 12, color: "var(--text-card-sub)" }}>{f.invariant_name}</div>
                    </td>
                    <td className="mono" style={{ fontWeight: 650 }}>{f.call_id}</td>
                    <td>
                      <div style={{ marginBottom: 4 }}>{f.agent_id}</div>
                      <RiskBadge level={f.risk_score >= 80 ? "CRITICAL" : f.risk_score >= 50 ? "HIGH" : f.risk_score >= 20 ? "MEDIUM" : "LOW"} />
                    </td>
                    <td><InvariantBadge status={f.status} /></td>
                    <td style={{ maxWidth: 420 }}>{f.explanation}</td>
                    <td style={{ fontSize: 12, color: "var(--text-card-sub)" }}>{new Date(f.checked_at).toLocaleString()}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
