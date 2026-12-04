import { useEffect, useState } from "react";
import { Search, Eye } from "lucide-react";
import { api } from "../api/client";
import type { CallDetail, CallSummary } from "../types";
import { RiskBadge, ValidationBadge } from "../components/Badges";
import { CallDetailDrawer } from "../components/CallDetailDrawer";

export function ConversationExplorer() {
  const [items, setItems] = useState<CallSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [agentId, setAgentId] = useState("");
  const [violationCat, setViolationCat] = useState("");
  const [riskLevel, setRiskLevel] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const [agents, setAgents] = useState<string[]>([]);
  const [violationCats, setViolationCats] = useState<string[]>([]);
  const [selectedCall, setSelectedCall] = useState<CallDetail | null>(null);

  useEffect(() => {
    api
      .getFilterOptions()
      .then((opts) => {
        setAgents(opts.agents);
        setViolationCats(opts.violation_categories);
      })
      .catch(() => {});
  }, []);

  const loadCalls = async (targetOffset = offset) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listCalls({
        search: search.trim() || undefined,
        agent_id: agentId || undefined,
        violation_category: violationCat || undefined,
        risk_level: riskLevel || undefined,
        date_from: dateFrom ? `${dateFrom}T00:00:00Z` : undefined,
        date_to: dateTo ? `${dateTo}T23:59:59Z` : undefined,
        limit,
        offset: targetOffset,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calls");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCalls(offset);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offset, agentId, violationCat, riskLevel, dateFrom, dateTo]);

  const openDetail = async (callId: string) => {
    try {
      const detail = await api.getCallDetail(callId);
      setSelectedCall(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load call detail");
    }
  };

  return (
    <>
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Conversation Explorer</h3>
            <p className="card-subtitle">
              Inspect monitored voice agent calls, risk scores, safety verification statuses, and full transcripts.
            </p>
          </div>
          <span className="badge badge-neutral">{total.toLocaleString()} matching calls</span>
        </div>

        <div className="filter-bar">
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input
              className="input"
              placeholder="Search Call ID (e.g. CALL-000012)"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  setOffset(0);
                  loadCalls(0);
                }
              }}
              style={{ width: 225 }}
            />
            <button
              className="btn btn-primary"
              onClick={() => {
                setOffset(0);
                loadCalls(0);
              }}
            >
              <Search size={14} /> Search
            </button>
          </div>

          <select
            className="select"
            value={agentId}
            onChange={(e) => {
              setOffset(0);
              setAgentId(e.target.value);
            }}
          >
            <option value="">All Agents</option>
            {agents.map((a) => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>

          <select
            className="select"
            value={violationCat}
            onChange={(e) => {
              setOffset(0);
              setViolationCat(e.target.value);
            }}
          >
            <option value="">All Violation Categories</option>
            {violationCats.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>

          <select
            className="select"
            value={riskLevel}
            onChange={(e) => {
              setOffset(0);
              setRiskLevel(e.target.value);
            }}
          >
            <option value="">All Risk Levels</option>
            <option value="LOW">LOW (0–19)</option>
            <option value="MEDIUM">MEDIUM (20–49)</option>
            <option value="HIGH">HIGH (50–79)</option>
            <option value="CRITICAL">CRITICAL (80–100)</option>
          </select>

          <input
            type="date"
            className="input"
            value={dateFrom}
            onChange={(e) => {
              setOffset(0);
              setDateFrom(e.target.value);
            }}
            title="Start Date"
          />
          <input
            type="date"
            className="input"
            value={dateTo}
            onChange={(e) => {
              setOffset(0);
              setDateTo(e.target.value);
            }}
            title="End Date"
          />
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Call ID</th>
                <th>Agent</th>
                <th>Policy Category</th>
                <th>Safety Status</th>
                <th>Risk Score</th>
                <th>Violations</th>
                <th>Invariants</th>
                <th>Timestamp</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={9} style={{ textAlign: "center", padding: 26, color: "var(--warm-grey)" }}>
                    Loading conversations...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} style={{ textAlign: "center", padding: 26, color: "var(--warm-grey)" }}>
                    No matching calls found.
                  </td>
                </tr>
              ) : (
                items.map((c) => (
                  <tr key={c.call_id}>
                    <td className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{c.call_id}</td>
                    <td>{c.agent_id}</td>
                    <td>{c.policy_category}</td>
                    <td><ValidationBadge status={c.validation_status} /></td>
                    <td>
                      <RiskBadge level={c.risk_level} />{" "}
                      <span className="mono" style={{ marginLeft: 5 }}>{c.risk_score.toFixed(1)}</span>
                    </td>
                    <td>{c.violation_count}</td>
                    <td className="mono">
                      {c.failed_invariants.length === 0 ? (
                        <span style={{ color: "var(--pass-fg)" }}>ALL PASS</span>
                      ) : (
                        <span style={{ color: "var(--fail-fg)" }}>{c.failed_invariants.join(", ")}</span>
                      )}
                    </td>
                    <td style={{ fontSize: 12, color: "var(--text-card-sub)" }}>
                      {new Date(c.timestamp).toLocaleString()}
                    </td>
                    <td>
                      <button className="btn" style={{ padding: "5px 10px" }} onClick={() => openDetail(c.call_id)}>
                        <Eye size={13} /> Inspect
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 14 }}>
          <span style={{ fontSize: 12.5, color: "var(--text-card-sub)" }}>
            Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total}
          </span>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="btn"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - limit))}
            >
              Previous
            </button>
            <button
              className="btn"
              disabled={offset + limit >= total}
              onClick={() => setOffset(offset + limit)}
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {selectedCall && <CallDetailDrawer call={selectedCall} onClose={() => setSelectedCall(null)} />}
    </>
  );
}
