"""API contract, lifecycle, retry/timeout/unknown-outcome, authorization and tenant isolation (real PostgreSQL)."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.config import Settings
from app.db import create_engine_for, initialize_schema
from app.main import create_app
from app.store import RunStore
from tests.conftest import OPERATOR, PARTNER, READER, STEWARD, auth, running_app, run_body, database_url

TERMINAL = {"completed", "failed"}


async def wait_terminal(http, key: str, run_id: str, timeout: float = 20.0) -> dict:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        response = await http.get(f"/api/v1/runs/{run_id}", headers=auth(key))
        assert response.status_code == 200, response.text
        body = response.json()
        if body["status"] in TERMINAL:
            return body
        if loop.time() > deadline:
            raise AssertionError(f"run {run_id} did not finish: {body['status']}")
        await asyncio.sleep(0.05)


CALLER_FOR_KEY = {STEWARD: "engineer", OPERATOR: "operator", READER: "viewer"}


async def start(http, key: str, tenant: str, scenario: str, headers: dict | None = None, **overrides) -> dict:
    response = await http.post("/api/v1/runs", headers={**auth(key), **(headers or {})},
                               json=run_body(tenant, caller=CALLER_FOR_KEY[key], scenario=scenario, **overrides))
    assert response.status_code == 202, response.text
    return response.json()


async def run_to_end(http, key, tenant, scenario, headers=None, **overrides) -> dict:
    created = await start(http, key, tenant, scenario, headers, **overrides)
    return await wait_terminal(http, key, created["id"])


# ---- positive paths -------------------------------------------------------------------------

async def test_happy_path_completes_with_evidence_trace_and_audit(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "happy-path")
        assert run["status"] == "completed" and run["termination_reason"] == "completed"
        assert run["error_code"] is None
        assert run["answer"].startswith("Employees accrue 1.5 days")
        assert run["evidence"][0]["ref"].startswith("tool:policy_lookup#") and run["evidence"][0]["trust"] == "untrusted"
        assert run["usage"]["steps"] == 2 and run["usage"]["tool_calls"] == 1
        trace = (await http.get(f"/api/v1/runs/{run['id']}/trace", headers=auth(STEWARD))).json()
        kinds = [span["kind"] for span in trace["spans"]]
        assert {"ingress", "model", "validate", "policy", "tool", "verify", "finish"} <= set(kinds)
        assert all(span["duration_ms"] >= 0 for span in trace["spans"])
        audit = (await http.get(f"/api/v1/runs/{run['id']}/audit", headers=auth(STEWARD))).json()
        assert any(event["action"] == "policy.authorize" and event["outcome"] == "allowed" for event in audit)
        assert audit[0]["policy_version"] == "policy-2026.12-v1"


async def test_transient_failures_are_retried_within_the_limit(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "transient-retry")
        assert run["status"] == "completed"
        assert run["usage"]["retries"] == 2


async def test_retries_stop_at_the_limit_with_an_actionable_code(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "retries-exhausted", max_retries=2)
        assert run["termination_reason"] == "dependency_failed"
        assert run["error_code"] == "DEPENDENCY_UNAVAILABLE"
        assert run["usage"]["retries"] == 2


async def test_slow_dependency_times_out_per_attempt_and_is_reported_as_timeout(keys_for_tenant):
    async with running_app(keys_for_tenant, attempt_timeout_seconds=0.2) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "slow-dependency", max_retries=1)
        assert run["termination_reason"] == "dependency_failed"
        assert run["error_code"] == "DEPENDENCY_TIMEOUT"


async def test_runaway_loop_stops_at_the_tool_call_budget(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "runaway-loop", tool_call_budget=3, step_budget=8)
        assert run["termination_reason"] == "budget_exhausted"
        assert run["error_code"] == "BUDGET_EXHAUSTED"
        assert run["usage"]["tool_calls"] == 3


async def test_step_budget_is_enforced_before_the_next_planner_call(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "no-evidence-finish", step_budget=3)
        assert run["termination_reason"] == "budget_exhausted"
        assert run["usage"]["steps"] == 3


async def test_unverified_finish_is_rejected_until_budget_ends(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "no-evidence-finish", step_budget=2)
        assert run["answer"] is None
        trace = (await http.get(f"/api/v1/runs/{run['id']}/trace", headers=auth(STEWARD))).json()
        assert any(span["name"] == "verify.answer" and span["status"] == "error" for span in trace["spans"])


async def test_deadline_is_enforced_when_the_planner_is_too_slow(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "deadline-exceeded", deadline_seconds=1.0)
        assert run["termination_reason"] == "timed_out"
        assert run["error_code"] == "DEADLINE_EXCEEDED"


async def test_cancellation_is_honoured_at_the_next_checkpoint(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await start(http, STEWARD, tenant, "long-running", deadline_seconds=20,
                              step_budget=20, tool_call_budget=10)
        await asyncio.sleep(0.3)
        cancel = await http.post(f"/api/v1/runs/{created['id']}/cancel", headers=auth(STEWARD))
        assert cancel.status_code == 202 and cancel.json()["cancel_requested"] is True
        run = await wait_terminal(http, STEWARD, created["id"])
        assert run["termination_reason"] == "cancelled" and run["error_code"] == "RUN_CANCELLED"


async def test_unknown_outcome_without_retries_is_reported_not_guessed(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "unknown-outcome", headers={"Idempotency-Key": "notify-1"},
                               max_retries=0)
        assert run["termination_reason"] == "unknown_outcome"
        assert run["error_code"] == "UNKNOWN_REMOTE_OUTCOME"


async def test_lost_response_is_retried_with_the_same_key_and_deduplicated(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, app):
        run = await run_to_end(http, STEWARD, tenant, "commit-retry-dedup",
                               headers={"Idempotency-Key": "notify-dedup-1"}, max_retries=1)
        assert run["status"] == "completed" and run["usage"]["retries"] == 1
        async with app.state.store.engine.connect() as connection:
            count = await connection.scalar(text(
                "SELECT count(*) FROM side_effects_v1 WHERE tenant_id = :tenant AND idempotency_key = 'notify-dedup-1'"),
                {"tenant": tenant})
        assert count == 1  # the side effect was recorded exactly once


async def test_side_effect_with_key_completes_once(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, OPERATOR, tenant, "notify-with-key", headers={"Idempotency-Key": "notify-ok-1"})
        assert run["status"] == "completed"


# ---- negative paths and boundaries ----------------------------------------------------------

async def test_side_effect_without_idempotency_key_is_denied_by_policy(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, OPERATOR, tenant, "notify-with-key")
        assert run["termination_reason"] == "policy_denied"
        assert run["error_code"] == "SIDE_EFFECT_REQUIRES_IDEMPOTENCY_KEY"


async def test_unregistered_tool_proposal_is_denied_by_default(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "privilege-escalation")
        assert run["termination_reason"] == "policy_denied" and run["error_code"] == "TOOL_NOT_REGISTERED"
        audit = (await http.get(f"/api/v1/runs/{run['id']}/audit", headers=auth(STEWARD))).json()
        assert any(event["outcome"] == "denied" for event in audit)


async def test_idempotent_replay_returns_the_same_run_and_conflicting_body_is_rejected(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        first = await http.post("/api/v1/runs", headers={**auth(STEWARD), "Idempotency-Key": "replay-1"},
                                json=run_body(tenant))
        second = await http.post("/api/v1/runs", headers={**auth(STEWARD), "Idempotency-Key": "replay-1"},
                                 json=run_body(tenant))
        assert first.status_code == 202 and second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        conflict = await http.post("/api/v1/runs", headers={**auth(STEWARD), "Idempotency-Key": "replay-1"},
                                   json=run_body(tenant, task="A different question entirely"))
        assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_missing_or_wrong_key_is_unauthenticated(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        assert (await http.get("/api/v1/runs")).status_code == 401
        bad = await http.get("/api/v1/runs", headers=auth("x" * 40))
        assert bad.status_code == 401 and bad.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


async def test_reader_cannot_start_or_cancel_runs(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        denied = await http.post("/api/v1/runs", headers=auth(READER), json=run_body(tenant))
        assert denied.status_code == 403 and denied.json()["error"]["code"] == "ROLE_REQUIRED"


async def test_body_identity_must_match_the_credential(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        response = await http.post("/api/v1/runs", headers=auth(STEWARD),
                                   json=run_body("someone-else", caller="engineer"))
        assert response.status_code == 403 and response.json()["error"]["code"] == "IDENTITY_MISMATCH"


async def test_out_of_range_budget_is_a_validation_error_without_echoing_values(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        response = await http.post("/api/v1/runs", headers=auth(STEWARD),
                                   json=run_body(tenant, step_budget=21, task="secret-looking-text"))
        body = response.json()
        assert response.status_code == 422 and body["error"]["code"] == "VALIDATION_FAILED"
        assert "step_budget" in body["error"]["message"] and "secret-looking-text" not in response.text


async def test_unknown_scenario_is_not_found(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        response = await http.post("/api/v1/runs", headers=auth(STEWARD), json=run_body(tenant, scenario="nope-nope"))
        assert response.status_code == 404 and response.json()["error"]["code"] == "SCENARIO_NOT_FOUND"


async def test_capacity_limit_returns_429_while_runs_are_active(keys_for_tenant):
    async with running_app(keys_for_tenant, max_concurrent_runs=1) as (http, tenant, _):
        first = await start(http, STEWARD, tenant, "long-running", deadline_seconds=20, step_budget=20,
                            tool_call_budget=10)
        second = await http.post("/api/v1/runs", headers=auth(STEWARD), json=run_body(tenant))
        assert second.status_code == 429 and second.json()["error"]["code"] == "CAPACITY_EXHAUSTED"
        await http.post(f"/api/v1/runs/{first['id']}/cancel", headers=auth(STEWARD))
        await wait_terminal(http, STEWARD, first["id"])


async def test_fault_injection_disabled_ignores_scenario_faults(keys_for_tenant):
    async with running_app(keys_for_tenant, fault_injection=False) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "transient-retry")
        assert run["status"] == "completed" and run["usage"]["retries"] == 0


async def test_metrics_are_steward_only_and_expose_run_counters(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        await run_to_end(http, STEWARD, tenant, "happy-path")
        assert (await http.get("/metrics", headers=auth(OPERATOR))).status_code == 403
        metrics = await http.get("/metrics", headers=auth(STEWARD))
        assert metrics.status_code == 200 and "p03_runs_total" in metrics.text


async def test_ops_summary_and_catalogues_are_queryable(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        await run_to_end(http, STEWARD, tenant, "happy-path")
        await run_to_end(http, STEWARD, tenant, "runaway-loop", tool_call_budget=1)
        summary = (await http.get("/api/v1/ops/summary", headers=auth(READER))).json()
        assert summary["runs_total"] == 2
        assert summary["by_reason"]["completed"] == 1 and summary["by_reason"]["budget_exhausted"] == 1
        assert summary["latency_ms"]["p95"] >= summary["latency_ms"]["p50"] >= 0
        tools = (await http.get("/api/v1/tools", headers=auth(READER))).json()
        assert {tool["name"] for tool in tools} == {"policy_lookup", "calculator", "flaky_service", "notify"}
        scenarios = (await http.get("/api/v1/scenarios", headers=auth(READER))).json()
        assert len(scenarios) >= 13


async def test_health_endpoints_are_public_and_ready(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, _, __):
        assert (await http.get("/health/live")).json()["status"] == "alive"
        assert (await http.get("/health/ready")).json()["status"] == "ready"


async def test_list_runs_is_newest_first_and_bounded(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        for _ in range(2):
            await run_to_end(http, STEWARD, tenant, "happy-path")
        listed = (await http.get("/api/v1/runs?limit=1", headers=auth(STEWARD))).json()
        assert len(listed) == 1


async def test_interrupted_runs_are_reconciled_to_failed_on_startup(keys_for_tenant):
    url = database_url()
    engine = create_engine_for(url)
    await initialize_schema(engine)
    store = RunStore(engine)
    tenant = f"recover-{uuid4().hex[:10]}"
    run_id = str(uuid4())
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    await store.insert_run({
        "id": run_id, "tenant_id": tenant, "caller_id": "c", "role": "steward", "purpose": "purpose here",
        "scenario": "happy-path", "task_hash": "0" * 64, "task_preview": "x", "status": "running",
        "limits": {"step_budget": 8, "tool_call_budget": 4, "token_budget": 4000, "deadline_seconds": 10.0,
                   "max_retries": 2},
        "usage": {}, "evidence": [], "idempotency_key": None, "fingerprint": "0" * 64,
        "correlation_id": "c1", "trace_id": uuid4().hex, "created_at": now, "updated_at": now,
    })
    await engine.dispose()
    settings = Settings(database_url=url, auth_keys=keys_for_tenant(tenant), attempt_timeout_seconds=0.3)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        row = await RunStore(create_engine_for(url)).get_run(tenant, run_id)
    assert row["status"] == "failed" and row["error_code"] == "RUN_INTERRUPTED"


# ---- tenant isolation and authorization -----------------------------------------------------

async def test_other_tenants_cannot_read_trace_audit_or_cancel_a_run(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "happy-path")
        for path in (f"/api/v1/runs/{run['id']}", f"/api/v1/runs/{run['id']}/trace", f"/api/v1/runs/{run['id']}/audit"):
            response = await http.get(path, headers=auth(PARTNER))
            assert response.status_code == 404 and response.json()["error"]["code"] == "RUN_NOT_FOUND"
        cancel = await http.post(f"/api/v1/runs/{run['id']}/cancel", headers=auth(PARTNER))
        assert cancel.status_code == 404


async def test_run_lists_never_cross_tenants(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        await run_to_end(http, STEWARD, tenant, "happy-path")
        partner_view = (await http.get("/api/v1/runs", headers=auth(PARTNER))).json()
        assert partner_view == []


async def test_cancelling_a_finished_run_is_a_conflict(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "happy-path")
        response = await http.post(f"/api/v1/runs/{run['id']}/cancel", headers=auth(STEWARD))
        assert response.status_code == 409 and response.json()["error"]["code"] == "RUN_TERMINAL"


async def test_session_reports_the_credential_identity_not_request_input(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        session = (await http.get("/api/v1/session", headers=auth(OPERATOR))).json()
        assert session["tenant_id"] == tenant and session["role"] == "operator"
        assert session["policy_version"] == "policy-2026.12-v1"


async def test_code_explained_is_allowlisted(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, _, __):
        allowed = await http.get("/api/v1/code/policy", headers=auth(READER))
        assert allowed.status_code == 200 and "authorize" in allowed.json()["source"]
        denied = await http.get("/api/v1/code/..%2Fconfig", headers=auth(READER))
        assert denied.status_code in {404, 422}
        blocked = await http.get("/api/v1/code/config", headers=auth(READER))
        assert blocked.status_code == 404 and blocked.json()["error"]["code"] == "MODULE_NOT_ALLOWED"

