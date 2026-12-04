import { useEffect, useState } from "react";
import { CheckCircle, XCircle, AlertOctagon } from "lucide-react";
import { api } from "../api/client";
import type { CallDetail, ReviewDecisionType } from "../types";
import { InvariantBadge, RiskBadge, ValidationBadge } from "../components/Badges";

export function HumanReviewCenter({
  defaultReviewerId,
  defaultReviewerRole,
  onReviewSubmitted,
}: {
  defaultReviewerId: string;
  defaultReviewerRole: string;
  onReviewSubmitted: () => void;
}) {
  const [queue, setQueue] = useState<CallDetail[]>([]);
  const [pendingOnly, setPendingOnly] = useState(true);
  const [selected, setSelected] = useState<CallDetail | null>(null);
  const [reviewerId, setReviewerId] = useState(defaultReviewerId);
  const [reviewerRole, setReviewerRole] = useState(defaultReviewerRole);
  const [comments, setComments] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    setReviewerId(defaultReviewerId);
    setReviewerRole(defaultReviewerRole);
  }, [defaultReviewerId, defaultReviewerRole]);

  const loadQueue = async () => {
    try {
      const res = await api.getReviewQueue(pendingOnly);
      setQueue(res.items);
      if (selected) {
        const refreshed = res.items.find((i) => i.call_id === selected.call_id);
        setSelected(refreshed ?? res.items[0] ?? null);
      } else {
        setSelected(res.items[0] ?? null);
      }
    } catch (err) {
      setFeedback({ type: "error", text: err instanceof Error ? err.message : "Failed to load queue" });
    }
  };

  useEffect(() => {
    loadQueue();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingOnly]);

  const handleDecision = async (decision: ReviewDecisionType) => {
    if (!selected) return;
    if (comments.trim().length < 3) {
      setFeedback({ type: "error", text: "Please enter reviewer justification comments (min 3 chars)." });
      return;
    }
    setSubmitting(true);
    setFeedback(null);
    try {
      await api.submitReview(
        selected.call_id,
        { decision, comments: comments.trim(), reviewer_id: reviewerId.trim() },
        reviewerRole
      );
      setComments("");
      setFeedback({
        type: "success",
        text: `Submitted ${decision} for ${selected.call_id}. Original automated decision preserved in audit trail.`,
      });
      await loadQueue();
      onReviewSubmitted();
    } catch (err) {
      setFeedback({ type: "error", text: err instanceof Error ? err.message : "Review submission failed" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <div
        className="card"
        style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}
      >
        <div>
          <h3 className="card-title">Human Review & Escalation Center</h3>
          <p className="card-subtitle">
            Inspect flagged conversations, risk explanations, and evidence; submit RBAC-protected decisions without overwriting automated audit records.
          </p>
        </div>
        <div className="filter-bar">
          <label style={{ fontSize: 12.5, display: "flex", alignItems: "center", gap: 7, color: "var(--text-card-sub)" }}>
            <input
              type="checkbox"
              checked={pendingOnly}
              onChange={(e) => setPendingOnly(e.target.checked)}
            />
            Pending / Escalated Only
          </label>
          <span className="badge badge-neutral">{queue.length} calls in queue</span>
        </div>
      </div>

      {feedback && (
        <div className={`alert ${feedback.type === "success" ? "alert-success" : "alert-error"}`}>
          {feedback.text}
        </div>
      )}

      <div className="review-split">
        <div className="card" style={{ padding: 14, maxHeight: "76vh", overflowY: "auto" }}>
          <div style={{ fontWeight: 650, fontSize: 13.5, marginBottom: 12, color: "var(--soft-beige)" }}>
            Pending & Flagged Queue
          </div>
          {queue.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--warm-grey)", padding: 12 }}>No calls pending review.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
              {queue.map((item) => {
                const isActive = selected?.call_id === item.call_id;
                return (
                  <button
                    key={item.call_id}
                    onClick={() => setSelected(item)}
                    style={{
                      textAlign: "left",
                      padding: 12,
                      borderRadius: 10,
                      border: isActive ? "1.5px solid var(--soft-beige)" : "1px solid var(--border-subtle)",
                      background: isActive ? "rgba(131, 64, 30, 0.35)" : "rgba(19, 36, 44, 0.55)",
                      color: "var(--text-main)",
                      cursor: "pointer",
                      transition: "all 0.15s ease",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <span className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>{item.call_id}</span>
                      <RiskBadge level={item.risk_level} />
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-card-sub)", marginTop: 5 }}>
                      {item.agent_id} • Risk {item.risk_score.toFixed(1)} • {item.violation_count} violation(s)
                    </div>
                    <div style={{ marginTop: 7, display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <ValidationBadge status={item.validation_status} />
                      {item.latest_review_decision && (
                        <span className="badge badge-neutral">Reviewed: {item.latest_review_decision}</span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="card">
          {!selected ? (
            <div style={{ color: "var(--warm-grey)", padding: 28, textAlign: "center" }}>
              Select a flagged conversation from the queue to inspect and submit a review decision.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
                <div>
                  <div className="mono" style={{ color: "var(--soft-beige)", fontWeight: 700, fontSize: 14 }}>
                    {selected.call_id}
                  </div>
                  <div style={{ fontSize: 13, color: "var(--text-card-sub)", marginTop: 3 }}>
                    Agent: <strong>{selected.agent_id}</strong> • Category: <strong>{selected.policy_category}</strong>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <ValidationBadge status={selected.validation_status} />
                  <RiskBadge level={selected.risk_level} />
                  <span className="badge badge-neutral">Score {selected.risk_score.toFixed(2)}</span>
                </div>
              </div>

              <div className="panel-secondary">
                <h4 style={{ margin: "0 0 8px", fontSize: 13, color: "var(--soft-beige)" }}>Risk Explanation & Score Breakdown</h4>
                <div style={{ display: "flex", gap: 16, flexWrap: "wrap", fontSize: 12.5 }}>
                  <span>Severity: <strong>{selected.risk_breakdown.severity_component}</strong></span>
                  <span>Count: <strong>{selected.risk_breakdown.count_component}</strong></span>
                  <span>Unauth Action: <strong>{selected.risk_breakdown.unauthorized_action_component}</strong></span>
                  <span>Sensitivity: <strong>{selected.risk_breakdown.sensitivity_component}</strong></span>
                  <span>Repeat: <strong>{selected.risk_breakdown.repeated_violation_component}</strong></span>
                </div>
                <div style={{ fontSize: 11.5, color: "var(--warm-grey)", marginTop: 6 }}>
                  {selected.risk_breakdown.formula_note}
                </div>
              </div>

              <div>
                <h4 style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--soft-beige)" }}>Conversation Transcript</h4>
                <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
                  {selected.transcript.map((t, i) => (
                    <div key={i} className={`turn-bubble ${t.speaker === "agent" ? "turn-agent" : "turn-customer"}`}>
                      <strong
                        style={{
                          fontSize: 11,
                          textTransform: "uppercase",
                          color: t.speaker === "agent" ? "var(--soft-beige)" : "var(--warm-grey)",
                        }}
                      >
                        {t.speaker}:{" "}
                      </strong>
                      {t.text}
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h4 style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--soft-beige)" }}>
                  Violation Evidence ({selected.violations.length})
                </h4>
                {selected.violations.map((v) => (
                  <div key={v.violation_id} className="panel-secondary" style={{ marginBottom: 8 }}>
                    <div style={{ fontSize: 12.5, fontWeight: 650, display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
                      <span>{v.rule_id} ({v.category})</span>
                      <RiskBadge level={v.severity} />
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--text-card-sub)", margin: "6px 0" }}>{v.explanation}</div>
                    <div className="evidence-box">{v.evidence}</div>
                  </div>
                ))}
              </div>

              <div>
                <h4 style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--soft-beige)" }}>Invariant Failures / Escalations</h4>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  {selected.invariants
                    .filter((i) => i.status !== "PASS")
                    .map((i) => (
                      <div key={i.invariant_id} className="alert alert-error" style={{ padding: "8px 11px" }}>
                        <strong>{i.invariant_id}</strong> <InvariantBadge status={i.status} />: {i.explanation}
                      </div>
                    ))}
                </div>
              </div>

              <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 14 }}>
                <h4 style={{ margin: "0 0 10px", fontSize: 13.5, color: "var(--soft-beige)" }}>
                  Submit Human Review Decision (RBAC Protected)
                </h4>
                <div className="filter-bar" style={{ marginBottom: 10 }}>
                  <input
                    className="input"
                    value={reviewerId}
                    onChange={(e) => setReviewerId(e.target.value)}
                    placeholder="Reviewer ID"
                  />
                  <select className="select" value={reviewerRole} onChange={(e) => setReviewerRole(e.target.value)}>
                    <option value="SENIOR_REVIEWER">SENIOR_REVIEWER</option>
                    <option value="SAFETY_ANALYST">SAFETY_ANALYST</option>
                    <option value="ADMIN">ADMIN</option>
                    <option value="VIEWER">VIEWER (Read-Only RBAC Test)</option>
                  </select>
                </div>
                <textarea
                  className="textarea"
                  rows={3}
                  style={{ width: "100%", marginBottom: 12 }}
                  placeholder="Document rationale, customer impact assessment, and remediation notes..."
                  value={comments}
                  onChange={(e) => setComments(e.target.value)}
                />
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <button className="btn btn-success" disabled={submitting} onClick={() => handleDecision("APPROVE")}>
                    <CheckCircle size={15} /> Approve (Override Safe)
                  </button>
                  <button className="btn btn-danger" disabled={submitting} onClick={() => handleDecision("REJECT")}>
                    <XCircle size={15} /> Reject (Confirm Unsafe)
                  </button>
                  <button className="btn btn-warn" disabled={submitting} onClick={() => handleDecision("ESCALATE")}>
                    <AlertOctagon size={15} /> Escalate Incident
                  </button>
                </div>
              </div>

              {selected.reviews.length > 0 && (
                <div>
                  <h4 style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--soft-beige)" }}>
                    Append-Only Review History
                  </h4>
                  {selected.reviews.map((rev) => (
                    <div key={rev.review_id} className="panel-secondary" style={{ marginBottom: 8, fontSize: 12.5 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <strong>{rev.reviewer_id} ({rev.reviewer_role})</strong>
                        <span className="badge badge-neutral">{rev.decision}</span>
                      </div>
                      <div style={{ marginTop: 5 }}>{rev.comments}</div>
                      <div style={{ marginTop: 5, color: "var(--warm-grey)", fontSize: 11.5 }}>
                        Original Automated Outcome Preserved: {rev.original_validation_status} (Risk {rev.original_risk_score}) •{" "}
                        {new Date(rev.created_at).toLocaleString()}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
