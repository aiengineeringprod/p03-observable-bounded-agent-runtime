import { describe, expect, test } from "vitest";
import {
  budgetMeters, describeOutcome, formatMs, formatReason, inRange, layoutSpans, meterRatio, meterTone,
  shortId, validatePurpose, validateTask,
} from "./logic";
import type { Run, Span } from "./types";

const run = (overrides: Partial<Run> = {}): Run => ({
  id: "1b4e28ba-2fa1-11d2-883f-0016d3cca427", tenant_id: "learning-lab", caller_id: "c", purpose: "purpose here",
  scenario: "happy-path", task_preview: "How is leave accrued?", status: "completed", termination_reason: "completed",
  error_code: null, error_message: null, answer: "Yes.", evidence: [], estimated_cost_usd: 0.001,
  limits: { step_budget: 8, tool_call_budget: 4, token_budget: 4000, deadline_seconds: 10, max_retries: 2 },
  usage: { steps: 2, tool_calls: 1, retries: 0, tokens_in: 100, tokens_out: 50, invalid_proposals: 0,
    injection_flags: 0, elapsed_ms: 1500 },
  idempotency_key: null, correlation_id: "corr", trace_id: "a".repeat(32), cancel_requested: false,
  created_at: "2026-12-03T10:00:00Z", started_at: null, finished_at: null, policy_version: "policy-2026.12-v1",
  ...overrides,
});

const span = (overrides: Partial<Span>): Span => ({
  span_id: "s", parent_span_id: null, seq: 1, name: "x", kind: "model", status: "ok", offset_ms: 0,
  duration_ms: 10, attributes: {}, ...overrides,
});

describe("budget meters", () => {
  test("ratio is clamped and zero when the limit is zero", () => {
    expect(meterRatio(2, 4)).toBe(0.5);
    expect(meterRatio(9, 4)).toBe(1);
    expect(meterRatio(1, 0)).toBe(0);
  });

  test("tone warns at three quarters and is danger when spent", () => {
    expect(meterTone(0.5, true)).toBe("ok");
    expect(meterTone(0.75, true)).toBe("warn");
    expect(meterTone(1, true)).toBe("danger");
    expect(meterTone(0.1, false)).toBe("idle");
  });

  test("meters combine input and output tokens and convert the deadline to milliseconds", () => {
    const meters = budgetMeters(run(), true);
    const tokens = meters.find((meter) => meter.key === "tokens");
    const deadline = meters.find((meter) => meter.key === "deadline");
    expect(tokens?.used).toBe(150);
    expect(tokens?.limit).toBe(4000);
    expect(deadline?.limit).toBe(10000);
    expect(deadline?.used).toBe(1500);
  });

  test("a spent step budget shows danger tone", () => {
    const meters = budgetMeters(run({ usage: { ...run().usage, steps: 8 } }), false);
    expect(meters.find((meter) => meter.key === "steps")?.tone).toBe("danger");
  });
});

describe("timeline layout", () => {
  test("spans are placed on one axis and never overflow it", () => {
    const laid = layoutSpans([span({ offset_ms: 0, duration_ms: 50 }), span({ span_id: "t", offset_ms: 50, duration_ms: 50 })]);
    expect(laid[0].leftPct).toBe(0);
    expect(laid[1].leftPct).toBe(50);
    expect(laid[1].leftPct + laid[1].widthPct).toBeLessThanOrEqual(100.01);
  });

  test("zero-length spans keep a visible minimum width", () => {
    const [only] = layoutSpans([span({ duration_ms: 0 })]);
    expect(only.widthPct).toBeGreaterThan(0);
  });

  test("an empty trace lays out nothing", () => {
    expect(layoutSpans([])).toEqual([]);
  });
});

describe("outcome text and labels", () => {
  test("completed runs say so and mention evidence", () => {
    expect(describeOutcome(run())).toContain("Completed");
  });

  test("failed runs name the reason and the code", () => {
    const text = describeOutcome(run({ status: "failed", termination_reason: "unknown_outcome", error_code: "UNKNOWN_REMOTE_OUTCOME", answer: null }));
    expect(text).toContain("Unknown remote outcome");
    expect(text).toContain("UNKNOWN_REMOTE_OUTCOME");
  }); 

  test("active runs describe progress instead of an outcome", () => {
    expect(describeOutcome(run({ status: "running", termination_reason: null }))).toContain("Running");
    expect(formatReason(null)).toBe("In progress");
    expect(formatReason("policy_denied")).toBe("Policy denied");
  });

  test("durations are shown in milliseconds below one second and seconds above", () => {
    expect(formatMs(420)).toBe("420 ms");
    expect(formatMs(2500)).toBe("2.50 s");
    expect(formatMs(12000)).toBe("12.0 s");
  });
});

describe("input validation mirrors the API contract", () => {
  test("task length is 3 to 500 characters", () => {
    expect(validateTask("ab")).not.toBeNull();
    expect(validateTask("abc")).toBeNull();
    expect(validateTask("x".repeat(501))).not.toBeNull();
  });

  test("purpose length is 5 to 200 characters", () => {
    expect(validatePurpose("abcd")).not.toBeNull();
    expect(validatePurpose("abcde")).toBeNull();
  });

  test("budget ranges are inclusive at both edges", () => {
    expect(inRange(1, 1, 20)).toBe(true);
    expect(inRange(20, 1, 20)).toBe(true);
    expect(inRange(21, 1, 20)).toBe(false);
    expect(inRange(Number.NaN, 1, 20)).toBe(false);
  });

  test("short ids are eight characters", () => {
    expect(shortId("1b4e28ba-2fa1")).toBe("1b4e28ba");
  });
});
