# Verification

Run date: 2026-12-03. Environment: macOS (Darwin), Python 3.11 venv, Node 26, PostgreSQL 17.11 (native, port 55433).

## What ran and what did not

| Item | Status |
|---|---|
| Docker Compose (`docker compose config`, `up --build -d`, `/health/ready` through compose) | **Not run.** `timeout 15 docker info` did not respond; Docker was not restarted again, per the instruction. |
| Backend pytest (unit, integration, adversarial) | **Passed, 94 of 94**, against native PostgreSQL 17 (database `p03_test`). |
| Frontend `tsc --noEmit` and `npm run build` | **Passed.** |
| Frontend Vitest | **15 of 15 logic tests pass** in the project folder. The quiz suite (3 tests) **does not load** in the project folder because its path contains `:`; **18 of 18 pass** from a colon-free mirror of the same sources. |
| Playwright e2e and screenshots | **Passed, 2 of 2**, against the native API (8000) and UI preview (5203). 9 screenshots captured. |
| Live OpenAPI export | `api/openapi.json`, 13 paths, exported from the running app. |
| Scenario regression and load | **13 of 13** scenarios matched their expected reason. Load: 40 happy-path runs, concurrency 4, p50 116 ms, p95 133 ms, p99 135 ms, about 33 runs/s (fixture planner, local machine). |
| Azure OpenAI live calls | **Not verified.** Azure was not reachable. Fixture mode only. |
| Azure deployment (Bicep) | **Not deployed or validated.** Reference template only. |

## Acceptance criteria mapped to tests

| PRD criterion (section 12) | Evidence |
|---|---|
| Setup and execution from a clean checkout with documented commands | Native path executed (README "Local development"). Compose path **not** executed (see above). |
| API contracts and configuration are versioned | `api/openapi.json`; `API_VERSION` and `POLICY_VERSION` on every run; `scenarios.json` carries `version`. Tests: `tests/integration/test_api.py::test_session_reports_the_credential_identity_not_request_input`. |
| At least 10 positive, negative and boundary tests | Boundaries: `tests/unit/test_contracts.py::test_budget_bounds_*`, `tests/unit/test_budget.py` (exact step, tool and token edges), `test_retry_limit_boundary`. Negative: `test_side_effect_without_idempotency_key_*`, `test_unregistered_tool_*`, `test_out_of_range_budget_*`, `test_oversized_task_*`. Positive: `test_happy_path_completes_*`, `test_side_effect_with_key_completes_once`. (Over 40 in total.) |
| Authorization and tenant isolation tests pass | `test_other_tenants_cannot_read_trace_audit_or_cancel_a_run`, `test_run_lists_never_cross_tenants`, `test_body_identity_must_match_the_credential`, `test_reader_cannot_start_or_cancel_runs`, `test_missing_or_wrong_key_is_unauthenticated`, `tests/adversarial/test_adversarial.py::test_enumeration_*`, `test_reader_cannot_cancel_*`, `tests/unit/test_policy.py`. |
| Timeout, retry and unknown-outcome behaviour demonstrated | `test_transient_failures_are_retried_within_the_limit`, `test_retries_stop_at_the_limit_*`, `test_slow_dependency_times_out_per_attempt_*`, `test_deadline_is_enforced_*`, `test_unknown_outcome_without_retries_*`, `test_lost_response_is_retried_with_the_same_key_and_deduplicated`. |
| Traces and operational metrics are queryable | `test_happy_path_completes_with_evidence_trace_and_audit` (trace), `test_ops_summary_and_catalogues_are_queryable`, `test_metrics_are_steward_only_and_expose_run_counters`. |
| README includes architecture, local run, test, security, troubleshooting | `README.md`, `docs/architecture.md`, `security/threat-model.md`. |
| Known limitations and deferred controls documented | `README.md` "Known limitations"; `security/threat-model.md` residual risks. |

## PRD functional requirements (section 5) quick map

1. Validated request with tenant, caller, purpose, correlation: `RunCreate`, `test_body_identity_*`.
2. Versioned contracts: `contracts.py`, `api/openapi.json`.
3. Validation of model proposals: `test_validation.py`, `test_identity_smuggled_*`.
4. Deadlines, budgets, retry limits, cancellation: integration tests listed above, `test_cancellation_is_honoured_*`, `test_runaway_loop_*`, `test_step_budget_*`.
5. Persisted state for idempotency, recovery and audit: `test_idempotent_replay_*`, `test_interrupted_runs_are_reconciled_*`.
6. Structured result with reason and error codes: `RunView`.
7. Health and metrics: `test_health_endpoints_*`, `test_metrics_*`.
8. Deterministic fixtures and replays: `scenarios.json`, `eval/run_scenarios.py`.

## Evidence files

- `eval/results.json`: scenario regression and load numbers from the native run.
- `docs/screenshots/*.png`: nine captures from the Playwright run.
