import pytest
from pydantic import ValidationError

from app.contracts import Principal, Proposal, Role, RunCreate, role_at_least

BASE = {"tenant_id": "learning-lab", "caller_id": "engineer", "purpose": "Answer a question",
        "task": "How is leave accrued?"}


def test_run_create_applies_documented_defaults():
    run = RunCreate(**BASE)
    assert (run.step_budget, run.tool_call_budget, run.token_budget, run.max_retries) == (8, 4, 4000, 2)
    assert run.deadline_seconds == 10.0 and run.scenario == "happy-path"


@pytest.mark.parametrize("field,value", [("step_budget", 0), ("step_budget", 21), ("max_retries", 4),
                                         ("deadline_seconds", 31), ("token_budget", 499)])
def test_budget_bounds_reject_values_outside_the_range(field, value):
    with pytest.raises(ValidationError):
        RunCreate(**BASE, **{field: value})


@pytest.mark.parametrize("field,value", [("step_budget", 1), ("step_budget", 20), ("max_retries", 0),
                                         ("deadline_seconds", 30.0)])
def test_budget_bounds_accept_the_edges(field, value):
    assert getattr(RunCreate(**BASE, **{field: value}), field) == value


def test_run_create_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        RunCreate(**BASE, role="steward")


def test_proposal_cannot_carry_identity_fields():
    with pytest.raises(ValidationError):
        Proposal.model_validate({"action": "tool", "tool": "calculator", "arguments": {}, "tenant_id": "other"})


def test_principal_rejects_bad_tenant_and_unknown_role():
    with pytest.raises(ValidationError):
        Principal(tenant_id="bad tenant!", caller_id="x", role="reader")
    with pytest.raises(ValidationError):
        Principal(tenant_id="ok", caller_id="x", role="admin")


def test_role_ordering_is_reader_then_operator_then_steward():
    assert role_at_least(Role.STEWARD, "operator")
    assert role_at_least("operator", "operator")
    assert not role_at_least("reader", "operator")
