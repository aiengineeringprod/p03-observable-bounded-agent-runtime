export type Role = "reader" | "operator" | "steward";
export type RunStatus = "queued" | "running" | "completed" | "failed";
export type Reason =
  | "completed" | "budget_exhausted" | "timed_out" | "cancelled" | "policy_denied"
  | "dependency_failed" | "unknown_outcome" | "validation_failed" | "internal_failure";
export type SpanKind = "ingress" | "model" | "validate" | "policy" | "tool" | "verify" | "finish";
export type SpanStatus = "ok" | "error" | "denied" | "timeout" | "unknown" | "skipped" | "running";

export type Session = {
  tenant_id: string; caller_id: string; role: Role; provider: string;
  fault_injection: boolean; policy_version: string; api_version: string;
};
export type Limits = {
  step_budget: number; tool_call_budget: number; token_budget: number; deadline_seconds: number; max_retries: number;
};
export type Usage = {
  steps: number; tool_calls: number; retries: number; tokens_in: number; tokens_out: number;
  invalid_proposals: number; injection_flags: number; elapsed_ms: number;
};
export type Evidence = { ref: string; sha256: string; trust: "untrusted" };
export type Run = {
  id: string; tenant_id: string; caller_id: string; purpose: string; scenario: string; task_preview: string;
  status: RunStatus; termination_reason: Reason | null; error_code: string | null; error_message: string | null;
  answer: string | null; evidence: Evidence[]; limits: Limits; usage: Usage; estimated_cost_usd: number;
  idempotency_key: string | null; correlation_id: string; trace_id: string; cancel_requested: boolean;
  created_at: string; started_at: string | null; finished_at: string | null; policy_version: string;
};
export type Span = {
  span_id: string; parent_span_id: string | null; seq: number; name: string; kind: SpanKind; status: SpanStatus;
  offset_ms: number; duration_ms: number; attributes: Record<string, unknown>;
};
export type Trace = { run_id: string; trace_id: string; spans: Span[] };
export type AuditEvent = {
  seq: number; action: string; actor: string; resource: string; policy_version: string;
  outcome: "allowed" | "denied" | "recorded" | "flagged"; created_at: string;
};
export type ToolInfo = {
  name: string; description: string; required_role: Role; side_effect: boolean; requires_idempotency_key: boolean;
};
export type ScenarioInfo = { name: string; description: string; expected_reason: Reason; step_count: number };
export type OpsSummary = {
  window: string; runs_total: number; runs_running: number; by_reason: Record<string, number>;
  latency_ms: { p50: number; p95: number; p99: number }; tool_calls: number; tool_retries: number;
  policy_denials: number; injection_flags: number; tokens_total: number; estimated_cost_usd: number;
};
export type ApiOperation = { path: string; method: string; summary: string };

export const isActive = (run: Pick<Run, "status">): boolean => run.status === "queued" || run.status === "running";
