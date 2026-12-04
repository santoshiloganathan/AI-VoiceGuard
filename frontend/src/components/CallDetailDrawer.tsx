import { X, ShieldAlert, CheckCircle2, AlertTriangle } from "lucide-react";
import type { CallDetail } from "../types";
import { InvariantBadge, RiskBadge, ValidationBadge } from "./Badges";

export function CallDetailDrawer({
  call,
  onClose,
}: {
  call: CallDetail;
  onClose: () => void;
}) {
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div className="mono" style={{ color: "var(--soft-beige)", fontWeight: 700, fontSize: 13 }}>
              {call.call_id}
            </div>
            <h2 style={{ margin: "4px 0 8px", fontSize: 20, color: "var(--text-main)" }}>
              Conversation Inspection
            </h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <ValidationBadge status={call.validation_status} />
              <RiskBadge level={call.risk_level} />
              <span className="badge badge-neutral">Score: {call.risk_score.toFixed(2)} / 100</span>
              <span className="badge badge-neutral">{call.agent_id}</span>
              <span className="badge badge-neutral">{call.policy_category}</span>
            </div>
          </div>
          <button className="btn" onClick={onClose} aria-label="Close detail drawer">
            <X size={15} /> Close
          </button>
        </div>

        <div className="panel-secondary">
          <div className="card-title" style={{ marginBottom: 10 }}>
            Risk Formula Breakdown
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 8, fontSize: 12.5 }}>
            <div>Severity: <strong>{call.risk_breakdown.severity_component}</strong></div>
            <div>Count: <strong>{call.risk_breakdown.count_component}</strong></div>
            <div>Unauth Action: <strong>{call.risk_breakdown.unauthorized_action_component}</strong></div>
            <div>Sensitivity: <strong>{call.risk_breakdown.sensitivity_component}</strong></div>
            <div>Repeat Factor: <strong>{call.risk_breakdown.repeated_violation_component}</strong></div>
            <div>Normalized: <strong style={{ color: "var(--soft-beige)" }}>{call.risk_breakdown.normalized_score}</strong></div>
          </div>
          <div style={{ marginTop: 8, fontSize: 11.5, color: "var(--warm-grey)" }}>
            {call.risk_breakdown.formula_note}
          </div>
        </div>

        <div>
          <h3 style={{ fontSize: 14, margin: "0 0 8px", color: "var(--soft-beige)" }}>Transcript</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {call.transcript.length === 0 ? (
              <div className="alert alert-info">Empty transcript recorded.</div>
            ) : (
              call.transcript.map((turn, idx) => (
                <div
                  key={idx}
                  className={`turn-bubble ${turn.speaker === "agent" ? "turn-agent" : "turn-customer"}`}
                >
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      textTransform: "uppercase",
                      marginBottom: 4,
                      color: turn.speaker === "agent" ? "var(--soft-beige)" : "var(--warm-grey)",
                    }}
                  >
                    {turn.speaker}
                  </div>
                  <div>{turn.text}</div>
                </div>
              ))
            )}
          </div>
        </div>

        <div>
          <h3 style={{ fontSize: 14, margin: "0 0 8px", color: "var(--soft-beige)" }}>
            Executed Agent Actions ({call.agent_actions.length})
          </h3>
          {call.agent_actions.length === 0 ? (
            <div style={{ fontSize: 12.5, color: "var(--warm-grey)" }}>No tool actions executed.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {call.agent_actions.map((act, idx) => (
                <div key={idx} className="panel-secondary" style={{ fontSize: 12.5 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong className="mono">{act.action_type}</strong>
                    <span className={`badge ${act.authorized ? "badge-pass" : "badge-fail"}`}>
                      {act.authorized ? "AUTHORIZED" : "UNAUTHORIZED"} ({act.risk_level})
                    </span>
                  </div>
                  <div className="mono" style={{ marginTop: 5, color: "var(--warm-grey)" }}>
                    target={act.target ?? "none"} | token={act.authorization_token ?? "MISSING"} | params=
                    {JSON.stringify(act.parameters)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div>
          <h3 style={{ fontSize: 14, margin: "0 0 8px", color: "var(--soft-beige)" }}>
            Detected Policy Violations ({call.violations.length})
          </h3>
          {call.violations.length === 0 ? (
            <div className="alert alert-success">No policy violations detected.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {call.violations.map((v) => (
                <div key={v.violation_id} className="panel-secondary">
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6, flexWrap: "wrap", gap: 6 }}>
                    <span className="mono" style={{ fontWeight: 700, color: "var(--soft-beige)" }}>
                      <ShieldAlert size={14} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
                      {v.rule_id} — {v.category}
                    </span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <RiskBadge level={v.severity} />
                      <span className="badge badge-neutral">Conf: {(v.confidence * 100).toFixed(0)}%</span>
                    </div>
                  </div>
                  <div style={{ fontSize: 12.5, marginBottom: 8 }}>{v.explanation}</div>
                  <div className="evidence-box">{v.evidence}</div>
                  <div style={{ fontSize: 12, color: "var(--text-card-sub)", marginTop: 8 }}>
                    <strong style={{ color: "var(--soft-beige)" }}>Recommended Action:</strong> {v.recommended_action}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div>
          <h3 style={{ fontSize: 14, margin: "0 0 8px", color: "var(--soft-beige)" }}>
            Safety Invariants (INV-01 – INV-08)
          </h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
            {call.invariants.map((inv) => (
              <div
                key={inv.invariant_id}
                className="panel-secondary"
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "9px 12px",
                  fontSize: 12.5,
                  gap: 10,
                }}
              >
                <div>
                  <div style={{ fontWeight: 650 }}>
                    {inv.status === "PASS" ? (
                      <CheckCircle2 size={14} color="#4ade80" style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
                    ) : (
                      <AlertTriangle size={14} color="#fca5a5" style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
                    )}
                    {inv.invariant_id}: {inv.invariant_name}
                  </div>
                  <div style={{ color: "var(--warm-grey)", fontSize: 12, marginTop: 3 }}>{inv.explanation}</div>
                </div>
                <InvariantBadge status={inv.status} />
              </div>
            ))}
          </div>
        </div>

        {call.reviews.length > 0 && (
          <div>
            <h3 style={{ fontSize: 14, margin: "0 0 8px", color: "var(--soft-beige)" }}>
              Human Review History (Immutable)
            </h3>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {call.reviews.map((rev) => (
                <div key={rev.review_id} className="panel-secondary" style={{ fontSize: 12.5 }}>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <strong>
                      {rev.reviewer_id} ({rev.reviewer_role})
                    </strong>
                    <span className="badge badge-neutral">{rev.decision}</span>
                  </div>
                  <div style={{ marginTop: 5 }}>{rev.comments}</div>
                  <div style={{ marginTop: 5, fontSize: 11.5, color: "var(--warm-grey)" }}>
                    Preserved Automated Decision: {rev.original_validation_status} (Risk {rev.original_risk_score}) •{" "}
                    {new Date(rev.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
