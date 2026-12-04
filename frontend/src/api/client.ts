import type {
  AuditIntegrityResult,
  AuditReportRow,
  BenchmarkReport,
  CallDetail,
  CallSummary,
  DashboardMetrics,
  InvariantFinding,
  InvariantSummaryItem,
  PolicyRuleInfo,
  ReviewDecisionType,
  ViolationItem,
} from "../types";

const API_BASE = "/api/v1";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      detail = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail || errBody);
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<{ status: string; service: string; version: string }>("/health"),

  getMetrics: () => requestJson<DashboardMetrics>(`${API_BASE}/monitoring/metrics`),

  simulateTraffic: (count: number, violationRate: number) =>
    requestJson<{
      simulated_count: number;
      processed: number;
      duplicates_ignored: number;
      errors: number;
      elapsed_seconds: number;
      throughput_calls_per_sec: number;
    }>(`${API_BASE}/monitoring/simulate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ count, violation_rate: violationRate }),
    }),

  getFilterOptions: () =>
    requestJson<{
      agents: string[];
      policy_categories: string[];
      violation_categories: string[];
      risk_levels: string[];
      validation_statuses: string[];
    }>(`${API_BASE}/calls/filters`),

  listCalls: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return requestJson<{ total: number; limit: number; offset: number; items: CallSummary[] }>(
      `${API_BASE}/calls?${qs.toString()}`
    );
  },

  getCallDetail: (callId: string) => requestJson<CallDetail>(`${API_BASE}/calls/${encodeURIComponent(callId)}`),

  listViolations: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return requestJson<{ total: number; limit: number; offset: number; items: ViolationItem[] }>(
      `${API_BASE}/violations?${qs.toString()}`
    );
  },

  listPolicies: () => requestJson<{ policies: PolicyRuleInfo[] }>(`${API_BASE}/policies`),

  togglePolicy: (ruleId: string, enabled: boolean, role = "ADMIN") =>
    requestJson<{ rule_id: string; enabled: boolean }>(`${API_BASE}/policies/${encodeURIComponent(ruleId)}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-Reviewer-Role": role,
      },
      body: JSON.stringify({ enabled }),
    }),

  getInvariants: (params: Record<string, string | number | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return requestJson<{ invariants: InvariantSummaryItem[]; recent_findings: InvariantFinding[] }>(
      `${API_BASE}/invariants?${qs.toString()}`
    );
  },

  getReviewQueue: (pendingOnly: boolean) =>
    requestJson<{ count: number; items: CallDetail[] }>(
      `${API_BASE}/reviews/queue?pending_only=${pendingOnly ? "true" : "false"}&limit=100`
    ),

  submitReview: (
    callId: string,
    payload: { decision: ReviewDecisionType; comments: string; reviewer_id: string },
    role: string
  ) =>
    requestJson(`${API_BASE}/reviews/${encodeURIComponent(callId)}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Reviewer-Id": payload.reviewer_id,
        "X-Reviewer-Role": role,
      },
      body: JSON.stringify(payload),
    }),

  getLatestBenchmark: () =>
    requestJson<{ available: boolean; report: BenchmarkReport | null }>(`${API_BASE}/monitoring/benchmark`),

  runBenchmark: (callCount = 1000) =>
    requestJson<{ available: boolean; report: BenchmarkReport }>(
      `${API_BASE}/monitoring/benchmark/run?call_count=${callCount}`,
      { method: "POST" }
    ),

  getAuditReports: (params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, v);
    });
    return requestJson<{ count: number; items: AuditReportRow[] }>(`${API_BASE}/audit/reports?${qs.toString()}`);
  },

  verifyAuditIntegrity: () => requestJson<AuditIntegrityResult>(`${API_BASE}/audit/verify`),

  getAuditLogs: (limit = 50) =>
    requestJson<{
      count: number;
      items: {
        seq_id: number;
        audit_id: string;
        event_type: string;
        call_id: string | null;
        agent_id: string | null;
        prev_hash: string;
        record_hash: string;
        created_at: string;
      }[];
    }>(`${API_BASE}/audit/logs?limit=${limit}`),

  getAuditExportUrl: (format: "csv" | "json", params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams({ format });
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, v);
    });
    return `${API_BASE}/audit/export?${qs.toString()}`;
  },
};
