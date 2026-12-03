# Architecture

```text
client ──X-API-Key──> FastAPI (main.py)
                        │  auth -> principal (tenant, caller, role) ; body identity must match
                        │  idempotency (fingerprint), capacity (429)
                        ▼
                  RunRunner (agents/runner.py)  ── asyncio task per run, hard deadline guard
                        │  graph.astream(updates) -> persists usage and evidence after each node
                        ▼
  ┌───────────── LangGraph (agents/graph.py) ─────────────┐
  │ plan ──> validate ──> authorize ──> act ──> verify ──┐│
  │  ▲          │ invalid        │ denied     │ retry    ││
  │  └──────────┴────────────────┘            │          ││
  │  every edge: terminal decision -> END                  ││
  └────────────────────────────────────────────────────────┘
        │ planner: providers/ (fixture or Azure)   │ tools: tools/registry.py (one file per tool)
        ▼                                          ▼
  run_spans_v1 / run_audit_v1 / runs_v1      side_effects_v1 (tenant + key + tool)
```

## Node responsibilities

| Node | File | Owns |
|---|---|---|
| plan | `agents/plan.py` | Guards (cancel, deadline, budgets) before the model call; planner timeout |
| validate | `agents/validate.py` | Schema, identity-field rejection, tool argument contracts, invalid-proposal count |
| authorize | `agents/policy.py` | Deny by default, role, idempotency-key rule, tool-call budget (`decide()` is pure) |
| act | `agents/act.py` | Per-attempt timeout, bounded retries with backoff, unknown-outcome rule |
| verify | `agents/verify.py` | Tool output contract, instruction screening, evidence and citation gate for finish |

## Lifecycle

- Run: `queued → running → completed | failed` (`state_machine.py`, illegal moves raise).
- Phase: `plan → validate → authorize → act → verify → plan | finish` (transition table, asserted by `advance()`).
- Termination reason → status and error code: `REASON_STATUS`, `REASON_ERROR_CODE` (one table, unit tested).

## Data

- `runs_v1`: tenant, caller, role, purpose, scenario, task **hash and 120-character redacted preview** (not the full task),
  limits, usage, evidence references, reason, idempotency key and fingerprint.
- `run_spans_v1`: one row per node or tool span, with safe attributes only (hashes, counts, codes).
- `run_audit_v1`: policy decisions and content screens, with policy version.
- `side_effects_v1`: side-effect results keyed by (tenant, idempotency key, tool) for deduplication.

## Observability

- Spans: persisted per run (`GET /api/v1/runs/{id}/trace`) and emitted to OpenTelemetry when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (Jaeger in Compose).
- Metrics: Prometheus at `/metrics` (`p03_runs_total`, `p03_tool_attempts`, `p03_policy_denials`, `p03_run_seconds`, `p03_model_tokens`, `p03_injection_flags`). Tenant summary at `/api/v1/ops/summary`.
