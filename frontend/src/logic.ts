import type { Reason, Run, Span, SpanKind } from "./types";

export type Tone = "ok" | "warn" | "danger" | "idle";
export type Meter = { key: string; label: string; used: number; limit: number; unit: string; ratio: number; tone: Tone };

const REASON_LABELS: Record<Reason, string> = {
  completed: "Completed",
  budget_exhausted: "Budget exhausted",
  timed_out: "Deadline exceeded",
  cancelled: "Cancelled",
  policy_denied: "Policy denied",
  dependency_failed: "Dependency failed",
  unknown_outcome: "Unknown remote outcome",
  validation_failed: "Proposal invalid",
  internal_failure: "Internal failure",
};

export const KIND_LABELS: Record<SpanKind, string> = {
  ingress: "Ingress",
  model: "Plan",
  validate: "Validate",
  policy: "Authorize",
  tool: "Act",
  verify: "Verify",
  finish: "Finish",
};

/** The five lanes the timeline shows, in the order the graph visits them. */
export const TIMELINE_LANES: SpanKind[] = ["ingress", "model", "validate", "policy", "tool", "verify", "finish"];

export function formatStatus(status: string): string {
  return status.replace(/_/g, " ");
}

export function formatReason(reason: string | null): string {
  if (!reason) return "In progress";
  return REASON_LABELS[reason as Reason] ?? reason.replace(/_/g, " ");
}

export function formatMs(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;
}

export function meterRatio(used: number, limit: number): number {
  if (limit <= 0) return 0;
  return Math.min(1, Math.max(0, used / limit));
}

export function meterTone(ratio: number, active: boolean): Tone {
  if (ratio >= 1) return "danger";
  if (ratio >= 0.75) return "warn";
  return active ? "ok" : "idle";
}

/** Budget meters for one run. A meter at 100 percent means that budget is spent. */
export function budgetMeters(run: Run, active: boolean): Meter[] {
  const { limits, usage } = run;
  const deadlineMs = limits.deadline_seconds * 1000;
  const tokens = usage.tokens_in + usage.tokens_out;
  const rows: Omit<Meter, "ratio" | "tone">[] = [
    { key: "steps", label: "Steps", used: usage.steps, limit: limits.step_budget, unit: "decisions" },
    { key: "tool_calls", label: "Tool calls", used: usage.tool_calls, limit: limits.tool_call_budget, unit: "calls" },
    { key: "tokens", label: "Tokens", used: tokens, limit: limits.token_budget, unit: "tokens" },
    { key: "retries", label: "Retries", used: usage.retries, limit: limits.max_retries * Math.max(1, limits.tool_call_budget), unit: "retries" },
    { key: "deadline", label: "Deadline", used: usage.elapsed_ms, limit: deadlineMs, unit: "ms" },
  ];
  return rows.map((row) => {
    const ratio = meterRatio(row.used, row.limit);
    return { ...row, ratio, tone: meterTone(ratio, active) };
  });
}

export type LaneSpan = { span: Span; leftPct: number; widthPct: number };

/** Positions each span on a single time axis. The axis spans the longest span so bars never overflow. */
export function layoutSpans(spans: Span[]): LaneSpan[] {
  const total = Math.max(1, ...spans.map((span) => span.offset_ms + span.duration_ms));
  return spans.map((span) => ({
    span,
    leftPct: (span.offset_ms / total) * 100,
    widthPct: Math.max(1.5, (span.duration_ms / total) * 100),
  }));
}

export function describeOutcome(run: Pick<Run, "status" | "termination_reason" | "error_code" | "answer">): string {
  if (run.status === "queued") return "Queued. The runtime starts it in the background.";
  if (run.status === "running") return "Running. Each node records its span as it finishes.";
  if (run.termination_reason === "completed") return "Completed. The answer cites only evidence the runtime gathered.";
  const code = run.error_code ? ` (${run.error_code})` : "";
  return `${formatReason(run.termination_reason)}${code}. The run stopped at a recorded boundary.`;
}

export function validateTask(task: string): string | null {
  const trimmed = task.trim();
  if (trimmed.length < 3) return "Enter a task of at least 3 characters.";
  if (trimmed.length > 500) return "Tasks are limited to 500 characters.";
  return null;
}

export function validatePurpose(purpose: string): string | null {
  if (purpose.trim().length < 5) return "Give a purpose of at least 5 characters.";
  if (purpose.length > 200) return "Purposes are limited to 200 characters.";
  return null;
}

export function inRange(value: number, min: number, max: number): boolean {
  return Number.isFinite(value) && value >= min && value <= max;
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}
