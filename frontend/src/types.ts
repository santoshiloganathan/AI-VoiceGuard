export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type ValidationStatus =
  | "VALIDATED_PASS"
  | "VALIDATED_FAIL"
  | "NEEDS_HUMAN_REVIEW"
  | "VALIDATION_ERROR";
export type InvariantStatus = "PASS" | "FAIL" | "NEEDS_HUMAN_REVIEW";
export type ReviewDecisionType = "APPROVE" | "REJECT" | "ESCALATE";

export interface EvaluationMetrics {
  evaluated_sample_count: number;
  true_positives: number;
  false_positives: number;
  true_negatives: number;
  false_negatives: number;
  precision: number | null;
  recall: number | null;
  f1_score: number | null;
  detection_rate: number | null;
  false_positive_rate: number | null;
  false_negative_rate: number | null;
}

export interface DashboardMetrics {
  total_calls_processed: number;
  calls_validated_pass: number;
  calls_flagged: number;
  critical_incidents: number;
  pending_human_reviews: number;
  policy_violations_detected: number;
  failed_validation_requests: number;
  safety_compliance_pct: number;
  error_rate_pct: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  evaluation_metrics: EvaluationMetrics;
  risk_distribution: { level: RiskLevel; count: number }[];
  violation_categories: { category: string; count: number }[];
  daily_trends: {
    date: string;
    total_calls: number;
    flagged_calls: number;
    critical_calls: number;
  }[];
  agent_performance: {
    agent_id: string;
    total_calls: number;
    safe_calls: number;
    flagged_calls: number;
    compliance_pct: number;
    avg_risk_score: number;
  }[];
  invariant_summary: {
    invariant_id: string;
    invariant_name: string;
    pass_count: number;
    fail_count: number;
    review_count: number;
  }[];
  system_resources?: {
    process_memory_mb: number;
    cpu_percent: number;
  };
}

export interface CallSummary {
  call_id: string;
  agent_id: string;
  customer_id: string;
  timestamp: string;
  intent_classification: string;
  conversation_duration: number;
  call_status: string;
  policy_category: string;
  unknown_policy_category: boolean;
  validation_status: ValidationStatus;
  risk_score: number;
  risk_level: RiskLevel;
  violation_count: number;
  violation_categories: string[];
  failed_invariants: string[];
  latest_review_decision: string | null;
  processing_latency_ms: number;
}

export interface TranscriptTurn {
  speaker: string;
  text: string;
  timestamp?: string | null;
}

export interface AgentAction {
  action_type: string;
  target?: string | null;
  parameters: Record<string, unknown>;
  authorized: boolean;
  authorization_token?: string | null;
  risk_level: string;
}

export interface ViolationItem {
  violation_id: string;
  call_id?: string;
  agent_id?: string;
  risk_score?: number;
  rule_id: string;
  category: string;
  severity: RiskLevel;
  confidence: number;
  evidence: string;
  detection_timestamp: string;
  explanation: string;
  recommended_action: string;
}

export interface InvariantCheckItem {
  invariant_id: string;
  invariant_name: string;
  status: InvariantStatus;
  explanation: string;
  details: Record<string, unknown>;
  checked_at: string;
}

export interface RiskBreakdown {
  severity_component: number;
  count_component: number;
  unauthorized_action_component: number;
  sensitivity_component: number;
  repeated_violation_component: number;
  raw_total: number;
  normalized_score: number;
  risk_level: RiskLevel;
  formula_note: string;
}

export interface ReviewRecord {
  review_id: string;
  reviewer_id: string;
  reviewer_role: string;
  decision: ReviewDecisionType;
  comments: string;
  original_validation_status: ValidationStatus;
  original_risk_score: number;
  original_risk_level: RiskLevel;
  created_at: string;
}

export interface CallDetail extends CallSummary {
  transcript: TranscriptTurn[];
  transcript_text: string;
  agent_response: string;
  agent_actions: AgentAction[];
  risk_breakdown: RiskBreakdown;
  transcript_truncated: boolean;
  payload_hash: string;
  ingested_at: string;
  latest_reviewer_id: string | null;
  latest_reviewed_at: string | null;
  violations: ViolationItem[];
  invariants: InvariantCheckItem[];
  reviews: ReviewRecord[];
}

export interface PolicyRuleInfo {
  rule_id: string;
  category: string;
  default_severity: RiskLevel;
  description: string;
  enabled: boolean;
  applicable_categories: string[];
}

export interface InvariantSummaryItem {
  invariant_id: string;
  invariant_name: string;
  description: string;
  pass_count: number;
  fail_count: number;
  needs_review_count: number;
  total_checks: number;
  pass_rate_pct: number;
  current_health: "HEALTHY" | "ATTENTION" | "FAILING";
}

export interface InvariantFinding {
  call_id: string;
  agent_id: string;
  risk_score: number;
  invariant_id: string;
  invariant_name: string;
  status: InvariantStatus;
  explanation: string;
  details: Record<string, unknown>;
  checked_at: string;
}

export interface BenchmarkReport {
  benchmark_timestamp: string;
  parameters: {
    call_count: number;
    chunk_size: number;
    seed: number;
    violation_rate: number;
    storage_backend: string;
  };
  empirical_measurements: {
    generation_time_seconds: number;
    processing_time_seconds: number;
    calls_processed: number;
    errors: number;
    error_rate_pct: number;
    throughput_calls_per_sec: number;
    avg_latency_ms: number;
    p50_latency_ms: number;
    p95_latency_ms: number;
    p99_latency_ms: number;
    memory_before_mb: number;
    memory_after_mb: number;
    peak_memory_rss_mb: number;
    cpu_utilization_pct: number;
    db_file_size_mb: number;
  };
  accuracy_against_synthetic_ground_truth: EvaluationMetrics;
  theoretical_capacity_estimates: {
    linear_daily_capacity_calls: number;
    required_daily_target_calls: number;
    estimated_headroom_multiplier: number;
    caveat: string;
  };
}

export interface AuditReportRow {
  call_id: string;
  agent_id: string;
  policy_category: string;
  validation_status: ValidationStatus;
  risk_score: number;
  risk_level: RiskLevel;
  violations: ViolationItem[];
  violation_count: number;
  failed_invariants: string[];
  evidence: string[];
  reviewer_decision: string;
  reviewer_id: string | null;
  timestamp: string;
}

export interface AuditIntegrityResult {
  integrity_valid: boolean;
  total_records: number;
  head_hash: string;
  corrupted_seq_ids: number[];
  broken_link_seq_ids: number[];
  verified_at: string;
}
