# P03 | Observable Bounded Agent Runtime

**Primary run path (Docker Compose):**

```bash
cp .env.example .env            # then replace every value with: openssl rand -hex 32 (and a DB password)
docker compose up --build -d
open http://127.0.0.1:5203      # UI; API docs at http://127.0.0.1:5203/docs
curl -s http://127.0.0.1:5203/health/ready   # proxied to the API: {"status":"ready"}
```

Use `P03_OPERATOR_KEY` from `.env` to start runs, or `P03_READER_KEY` to read them. Tests:
`docker compose --profile test run --rm tests` and `docker compose --profile test run --rm ui-tests`.

> **Verification status:** in this build the Docker engine did not respond, so `docker compose` was **not run**.
> The stack was verified natively instead (backend on port 8000, UI preview on port 5203, PostgreSQL 17).
> See [docs/verification.md](docs/verification.md) for exactly what ran.

## Screenshots

| Run Lab: timeline, budgets, trace | Budgets and retries |
|---|---|
| ![Run Lab](docs/screenshots/run-lab.png) | ![Budgets and retries](docs/screenshots/budgets-and-retries.png) |
| **Runs: trace waterfall and audit** | **Operations** |
| ![Runs trace](docs/screenshots/runs-trace.png) | ![Operations](docs/screenshots/operations.png) |
| **Knowledge Base: About** | **Code Explained** |
| ![Knowledge base](docs/screenshots/knowledge-base.png) | ![Code explained](docs/screenshots/code-explained.png) |
| **API Explorer** | **Check My Understanding** |
| ![API explorer](docs/screenshots/api-explorer.png) | ![Understanding](docs/screenshots/understanding.png) |
| **Phone width (390 px)** | |
| ![Mobile](docs/screenshots/mobile.png) | |

## What it does

A client starts one bounded task run. A LangGraph graph then loops **plan → validate → authorize → act → verify**:

- **Explicit lifecycle.** Runs are `queued → running → completed | failed`. Every run ends with one termination reason
  (`completed`, `budget_exhausted`, `timed_out`, `cancelled`, `policy_denied`, `dependency_failed`, `unknown_outcome`,
  `validation_failed`, `internal_failure`), each with a stable error code.
- **Budgets.** Steps, tool calls, tokens, retries and wall-clock deadline are explicit, capped by the API, and checked
  *before* the next model call or tool call.
- **Untrusted model output.** Proposals are schema-checked. Identity fields (`tenant_id`, `caller_id`, `role`) are rejected
  anywhere in a proposal. Tenant and role come only from the API key.
- **Deny-by-default authorization.** Only registered tools run, each with a minimum role. Side-effecting tools need an
  `Idempotency-Key`.
- **Retries and unknown outcomes.** Read-only calls retry with backoff within limits. A lost response from a side effect is
  retried only with the same key (the capability then deduplicates); otherwise the run reports `unknown_outcome`.
- **Observability.** Each run has spans (a trace), audit events, evidence hashes, and tenant-scoped operations metrics
  (p50/p95/p99, outcomes, retries, denials, tokens, estimated cost). Prometheus metrics are at `/metrics` (steward only).

## Architecture

See [docs/architecture.md](docs/architecture.md). Components: FastAPI routes → RunRunner (background tasks, capacity,
deadline guard) → LangGraph graph (one file per node: `agents/plan.py`, `validate.py`, `policy.py`, `act.py`,
`verify.py`) → tool registry (one file per tool in `tools/`) → PostgreSQL (runs, spans, audit, side-effect records).
Decisions are in [docs/ADR](docs/ADR).

## Local development without Docker

```bash
cd backend && python3.11 -m venv .venv && . .venv/bin/activate && pip install -e '.[test]'
export DATABASE_URL=postgresql+asyncpg://USER:PASS@127.0.0.1:5432/p03
export TEST_DATABASE_URL=postgresql+asyncpg://USER:PASS@127.0.0.1:5432/p03_test
export AUTH_KEYS='{"<operator key>":{"tenant_id":"learning-lab","caller_id":"local-operator","role":"operator"}}'
uvicorn app.main:app --port 8000
cd ../frontend && npm ci && npm run build && npm run preview -- --port 5203
```

## Tests

| Suite | Command | Count (this build) |
|---|---|---|
| Backend unit (state machine, budgets, contracts, validation, policy, tools, providers) | `pytest tests/unit` | 53 |
| Backend integration (API, lifecycle, retries, timeouts, idempotency, tenancy) | `pytest tests/integration` | 32 |
| Backend adversarial (injection, identity smuggling, enumeration, races) | `pytest tests/adversarial` | 9 |
| Frontend unit (budget/timeline logic, quiz) | `npm test` | 15 logic + 3 quiz (see verification) |
| Frontend types and build | `npm run build` (tsc + vite) | pass |
| Browser e2e and screenshots | `P03_OPERATOR_KEY=... npm run test:e2e` | 2 |
| Scenario regression and load | `python eval/run_scenarios.py --load 40` | 13/13 scenarios, see `eval/results.json` |

## Security

- Authentication: `X-API-Key` maps to tenant, caller and role via `AUTH_KEYS`. Keys are compared in constant time.
- Keys and the database password live in `.env` (mode 600, never committed). Responses never echo keys or connection strings.
- Cross-tenant runs return the same 404 as a missing run. Run IDs are UUIDs, and path IDs are format-checked.
- Fault injection (scenario-driven failures) is test-only; it is disabled in `azure` mode.
- The threat model (STRIDE) and residual risks are in [security/threat-model.md](security/threat-model.md).

## Troubleshooting

- **`AUTH_KEYS must be a non-empty object` or a 401 on every call:** `.env` was not loaded, or the key in the request is not one of the four keys.
- **`422 VALIDATION_FAILED` on a run:** a budget is outside its range (steps 1-20, tool calls 1-10, tokens 500-20000,
  deadline 1-30 s, retries 0-3). The error names the field, never the value.
- **A run ends `policy_denied` / `SIDE_EFFECT_REQUIRES_IDEMPOTENCY_KEY`:** send an `Idempotency-Key` header with side-effecting scenarios.
- **`429 CAPACITY_EXHAUSTED`:** the API runs at most `max_concurrent_runs` (default 4) at once. Wait or cancel.
- **The UI quiz test does not load on macOS:** vitest's jsdom environment cannot resolve modules when the project path
  contains `:` (the path here does). Run `npm test` from a path without `:`, or use the Docker `ui-tests` target. Verified
  this way: 18 of 18 pass from a colon-free mirror.
- **Runs stuck in `running` after a crash:** on restart they are reconciled to `failed` with `RUN_INTERRUPTED`. Start a new run.

## Known limitations and deferred controls

- The fixture planner is scripted. The Azure OpenAI planner is implemented behind the same protocol but was **not verified live**.
- No resumable runs: an interrupted run is failed, not resumed. Single API replica; in-memory run tasks.
- Single PostgreSQL instance; no point-in-time backup policy, no key rotation service, no Entra auth for the database.
- Cost is an estimate from a configured per-1K-token price, not billing data.
- The Azure Bicep template is a reference and was not deployed.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p03
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
