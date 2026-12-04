import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { PolicyRuleInfo, ViolationItem } from "../types";
import { RiskBadge } from "../components/Badges";

export function SafetyViolations({ reviewerRole }: { reviewerRole: string }) {
  const [violations, setViolations] = useState<ViolationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [policies, setPolicies] = useState<PolicyRuleInfo[]>([]);
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [callSearch, setCallSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setError(null);
    try {
      const [vRes, pRes] = await Promise.all([
        api.listViolations({
          severity: severity || undefined,
          category: category || undefined,
          call_id: callSearch.trim() || undefined,
          limit: 100,
        }),
        api.listPolicies(),
      ]);
      setViolations(vRes.items);
      setTotal(vRes.total);
      setPolicies(pRes.policies);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load violations");
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [severity, category]);

  const handleToggleRule = async (ruleId: string, enabled: boolean) => {
    try {
      await api.togglePolicy(ruleId, enabled, reviewerRole || "ADMIN");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update policy");
    }
  };

  return (
    <>
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Detected Safety Violations</h3>
            <p className="card-subtitle">
              Contextual rule detections with severity levels, risk scores, transcript evidence, and corrective guidance.
            </p>
          </div>
          <span className="badge badge-neutral">{total.toLocaleString()} violations</span>
        </div>

        <div className="filter-bar">
          <input
            className="input"
            placeholder="Filter by Call Reference (ID)"
            value={callSearch}
            onChange={(e) => setCallSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && loadData()}
            style={{ minWidth: 220 }}
          />
          <select className="select" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">All Severities</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
          <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All Categories</option>
            {policies.map((p) => (
              <option key={p.rule_id} value={p.category}>{p.category}</option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={loadData}>Apply Filters</button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Call Reference & Rule</th>
                <th>Violation Category</th>
                <th>Severity</th>
                <th>Risk Score</th>
                <th>Explanation & Evidence Details</th>
                <th>Recommended Action</th>
              </tr>
            </thead>
            <tbody>
              {violations.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", padding: 24, color: "var(--warm-grey)" }}>
                    No violations matching current filters.
                  </td>
                </tr>
              ) : (
                violations.map((v) => (
                  <tr key={v.violation_id}>
                    <td>
                      <div className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{v.call_id}</div>
                      <div className="mono" style={{ color: "var(--text-card-sub)" }}>{v.rule_id}</div>
                      <div style={{ fontSize: 11.5, color: "var(--warm-grey)" }}>{v.agent_id}</div>
                    </td>
                    <td style={{ fontWeight: 600 }}>{v.category}</td>
                    <td>
                      <RiskBadge level={v.severity} />
                      <div className="mono" style={{ marginTop: 4, color: "var(--warm-grey)" }}>
                        Conf: {(v.confidence * 100).toFixed(0)}%
                      </div>
                    </td>
                    <td className="mono" style={{ fontWeight: 700 }}>
                      {v.risk_score !== undefined ? `${v.risk_score.toFixed(1)} / 100` : "—"}
                    </td>
                    <td style={{ maxWidth: 380 }}>
                      <div style={{ marginBottom: 7 }}>{v.explanation}</div>
                      <div className="evidence-box">{v.evidence}</div>
                    </td>
                    <td style={{ maxWidth: 240, fontSize: 12.5, color: "var(--text-card-sub)" }}>{v.recommended_action}</td>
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
            <h3 className="card-title">Pluggable Policy Rule Registry</h3>
            <p className="card-subtitle">
              Dynamically enable or disable registered policy checks without modifying backend engine code.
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
                <th>Scope</th>
                <th>Description</th>
                <th>State</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.rule_id}>
                  <td className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{p.rule_id}</td>
                  <td>{p.category}</td>
                  <td><RiskBadge level={p.default_severity} /></td>
                  <td style={{ fontSize: 12, color: "var(--text-card-sub)" }}>{p.applicable_categories.join(", ")}</td>
                  <td style={{ fontSize: 12.5 }}>{p.description}</td>
                  <td>
                    <button
                      className={`btn ${p.enabled ? "btn-success" : ""}`}
                      style={{ padding: "5px 11px" }}
                      onClick={() => handleToggleRule(p.rule_id, !p.enabled)}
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
