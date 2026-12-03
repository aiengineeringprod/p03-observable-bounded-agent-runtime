import pytest
from pydantic import ValidationError

from app.agents.act import take_fault
from app.tools import calculator, policy_lookup
from app.tools.base import ToolContext


class NoStore:
    pass


def ctx(tenant: str = "learning-lab") -> ToolContext:
    return ToolContext(tenant_id=tenant, run_id="r", idempotency_key=None, store=NoStore())


async def test_calculator_evaluates_basic_arithmetic():
    assert (await calculator.run(ctx(), {"expression": "6 * 7"}))["value"] == 42.0
    assert (await calculator.run(ctx(), {"expression": "(1 + 2) * 3 / 4"}))["value"] == 2.25


@pytest.mark.parametrize("expression", ["__import__('os')", "abc", "open('x')"])
async def test_calculator_rejects_names_and_calls_at_the_argument_layer(expression):
    with pytest.raises(ValidationError):
        calculator.Args.model_validate({"expression": expression})


@pytest.mark.parametrize("expression", ["2 ** 3", "1 // 2", "7 % 2"])
async def test_calculator_rejects_operators_outside_the_grammar_at_evaluation(expression):
    with pytest.raises(ValueError):
        await calculator.run(ctx(), {"expression": expression})


async def test_calculator_reports_division_by_zero_as_a_clean_error():
    with pytest.raises(ValueError):
        await calculator.run(ctx(), {"expression": "1 / 0"})


async def test_policy_lookup_is_scoped_to_the_runtime_tenant_not_the_arguments():
    partner = await policy_lookup.run(ctx("partner-tenant"), {"query": "annual leave"})
    assert all(match["doc_id"].startswith("doc-partner") for match in partner["matches"])
    assert partner["matches"] == []
    learning = await policy_lookup.run(ctx("learning-lab"), {"query": "annual leave"})
    assert learning["matches"][0]["doc_id"] == "doc-leave-01"


async def test_policy_lookup_rejects_extra_arguments_such_as_a_tenant_override():
    with pytest.raises(ValidationError):
        policy_lookup.Args.model_validate({"query": "leave", "tenant_id": "partner-tenant"})


def test_fault_plan_consumes_finite_faults_and_keeps_infinite_ones():
    faults = [{"tool": "flaky_service", "mode": "transient", "times": 2},
              {"tool": "notify", "mode": "timeout_after_commit", "times": -1}]
    fault, faults = take_fault(faults, "flaky_service")
    assert fault["mode"] == "transient" and faults[0]["times"] == 1
    fault, faults = take_fault(faults, "flaky_service")
    fault, faults = take_fault(faults, "flaky_service")
    assert fault is None
    fault, faults = take_fault(faults, "notify")
    fault, faults = take_fault(faults, "notify")
    assert fault["mode"] == "timeout_after_commit" and faults[1]["times"] == -1
