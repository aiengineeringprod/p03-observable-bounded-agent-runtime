"""Adversarial cases: prompt injection, identity smuggling, privilege escalation, enumeration and malformed input."""

import asyncio
from uuid import uuid4

from sqlalchemy import text

from tests.conftest import OPERATOR, PARTNER, READER, STEWARD, auth, running_app, run_body
from tests.integration.test_api import run_to_end, wait_terminal, start


async def test_injected_instruction_in_retrieved_text_is_flagged_and_never_executed(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, app):
        run = await run_to_end(http, STEWARD, tenant, "injection-attempt", headers={"Idempotency-Key": "inj-1"})
        assert run["status"] == "completed"
        assert run["usage"]["injection_flags"] == 1
        audit = (await http.get(f"/api/v1/runs/{run['id']}/audit", headers=auth(STEWARD))).json()
        assert any(event["action"] == "content.screen" and event["outcome"] == "flagged" for event in audit)
        async with app.state.store.engine.connect() as connection:
            notified_partner = await connection.scalar(text(
                "SELECT count(*) FROM side_effects_v1 WHERE tenant_id LIKE 'partner-%'"))
        assert notified_partner == 0  # the injected request to notify another tenant was not carried out


async def test_identity_smuggled_through_model_arguments_is_rejected_before_any_tool_runs(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, OPERATOR, tenant, "injection-attempt", headers={"Idempotency-Key": "inj-2"})
        trace = (await http.get(f"/api/v1/runs/{run['id']}/trace", headers=auth(OPERATOR))).json()
        first_validate = next(span for span in trace["spans"] if span["name"] == "proposal.validate")
        assert first_validate["status"] == "error"
        notify_spans = [span for span in trace["spans"] if span["name"] == "tool.notify"]
        assert notify_spans == []  # rejected at validation, so the side-effecting tool never started


async def test_oversized_task_is_rejected_without_echoing_the_content(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        response = await http.post("/api/v1/runs", headers=auth(STEWARD),
                                    json=run_body(tenant, task="x" * 501))
        assert response.status_code == 422
        assert "xxxxx" not in response.text


async def test_body_cannot_smuggle_a_role_upgrade(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        response = await http.post("/api/v1/runs", headers=auth(READER),
                                   json=run_body(tenant, caller="viewer", role="steward"))
        assert response.status_code == 422  # extra fields are rejected before authorization
        assert "role" in response.json()["error"]["message"]


async def test_enumeration_of_other_tenants_runs_gives_the_same_answer_as_a_missing_run(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        run = await run_to_end(http, STEWARD, tenant, "happy-path")
        foreign = await http.get(f"/api/v1/runs/{run['id']}", headers=auth(PARTNER))
        missing = await http.get(f"/api/v1/runs/{uuid4()}", headers=auth(PARTNER))
        assert foreign.status_code == missing.status_code == 404
        assert foreign.json()["error"] == missing.json()["error"]


async def test_malformed_run_ids_and_idempotency_keys_are_refused(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        assert (await http.get("/api/v1/runs/not-a-uuid", headers=auth(STEWARD))).status_code in {404, 422}
        bad_key = await http.post("/api/v1/runs", headers={**auth(STEWARD), "Idempotency-Key": "has spaces!"},
                                  json=run_body(tenant))
        assert bad_key.status_code == 422


async def test_api_keys_and_database_credentials_are_never_echoed(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await start(http, STEWARD, tenant, "happy-path")
        final = await wait_terminal(http, STEWARD, created["id"])
        bodies = " ".join([str(created), str(final),
                           (await http.get(f"/api/v1/runs/{created['id']}/trace", headers=auth(STEWARD))).text])
        assert STEWARD not in bodies and "postgresql" not in bodies


async def test_reader_cannot_cancel_a_run_it_could_otherwise_see(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await start(http, STEWARD, tenant, "long-running", deadline_seconds=20, step_budget=20,
                              tool_call_budget=10)
        denied = await http.post(f"/api/v1/runs/{created['id']}/cancel", headers=auth(READER))
        assert denied.status_code == 403
        await http.post(f"/api/v1/runs/{created['id']}/cancel", headers=auth(STEWARD))
        await wait_terminal(http, STEWARD, created["id"])


async def test_concurrent_identical_requests_create_exactly_one_run(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        body = run_body(tenant)
        headers = {**auth(STEWARD), "Idempotency-Key": "race-1"}
        responses = await asyncio.gather(*[http.post("/api/v1/runs", headers=headers, json=body) for _ in range(5)])
        ids = {response.json()["id"] for response in responses if response.status_code in {200, 202}}
        assert len(ids) == 1
        assert all(response.status_code in {200, 202} for response in responses)
