import { CheckCircle2, AlertTriangle, ShieldAlert, XCircle } from "lucide-react";
import type { InvariantStatus, RiskLevel, ValidationStatus } from "../types";

export function RiskBadge({ level }: { level: RiskLevel }) {
  const cls =
    level === "CRITICAL"
      ? "badge-critical"
      : level === "HIGH"
      ? "badge-high"
      : level === "MEDIUM"
      ? "badge-medium"
      : "badge-low";
  return (
    <span className={`badge ${cls}`}>
      {level === "CRITICAL" && <ShieldAlert size={11} />}
      {level}
    </span>
  );
}

export function ValidationBadge({ status }: { status: ValidationStatus }) {
  const cls =
    status === "VALIDATED_PASS"
      ? "badge-pass"
      : status === "NEEDS_HUMAN_REVIEW"
      ? "badge-review"
      : "badge-fail";
  return (
    <span className={`badge ${cls}`}>
      {status === "VALIDATED_PASS" ? (
        <CheckCircle2 size={11} />
      ) : status === "NEEDS_HUMAN_REVIEW" ? (
        <AlertTriangle size={11} />
      ) : (
        <XCircle size={11} />
      )}
      {status}
    </span>
  );
}

export function InvariantBadge({ status }: { status: InvariantStatus }) {
  const cls =
    status === "PASS" ? "badge-pass" : status === "NEEDS_HUMAN_REVIEW" ? "badge-review" : "badge-fail";
  return <span className={`badge ${cls}`}>{status}</span>;
}
