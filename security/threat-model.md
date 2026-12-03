# Threat model (STRIDE) for the bounded agent runtime

Scope: the HTTP API, run executor, planner adapter, tools, PostgreSQL. Out of scope: the browser and the model provider's internals.

| Threat | Example in this system | Control | Residual risk |
|---|---|---|---|
| **Spoofing** | Use another tenant's key | Keys mapped to tenant and role; constant-time compare | Key leakage; no rotation service (deferred) |
| **Tampering** | Model smuggles `tenant_id` in a proposal or in tool arguments | Identity-field rejection in validation; strict argument models | Novel encodings of the same intent; mitigated by allowlists, not by pattern matching alone |
| **Repudiation** | Denied or executed action with no record | Audit event per authorization decision with policy version; spans per node | Audit is in the same database; no tamper-evident chain (deferred) |
| **Information disclosure** | Cross-tenant run read; secrets in responses; task text stored in full | Tenant-scoped queries with identical 404; no keys in responses; 120-character redacted preview and task hash only; retrieved text not persisted (only hashes) | Task preview may contain personal data that the redaction misses; email redaction only |
| **Denial of service** | Runaway loop; slow planner; many runs | Step, tool-call and token budgets; per-attempt timeouts; run deadline with hard guard; capacity limit (429) | Single replica; capacity is per process |
| **Elevation of privilege** | Reader calls a side-effecting tool; model calls an unregistered tool | Deny by default; role check at the executor boundary; key required for side effects | A future tool added without a role is denied by default, so this is a control, not a gap |

## Indirect prompt injection

Retrieved documents and tool outputs are untrusted. The fixture corpus contains an injected instruction
(`doc-expenses-01`). The verifier flags it (`content.screen`, `flagged` outcome, counted in `injection_flags`). The planner
receives it only inside an `UNTRUSTED` observation, and the scenario `injection-attempt` shows that no cross-tenant side
effect occurs (`tests/adversarial`).

## Residual risks and human intervention

- Model output can still be wrong or misleading inside allowed actions; answers are gated by evidence, not by truth.
- Unknown outcomes need a human reconciliation path; the API exposes the run, trace and audit for that review.
- Cancel is cooperative: a tool that is already running finishes its attempt before the run stops.
- Metrics are steward-only; the ops summary is tenant-scoped and does not expose other tenants' data.
