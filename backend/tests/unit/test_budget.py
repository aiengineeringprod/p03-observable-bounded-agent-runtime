from app.budget import approximate_tokens, can_retry, estimate_cost_usd, exhausted_budget
from app.contracts import BudgetLimits, BudgetUsage

LIMITS = BudgetLimits(step_budget=3, tool_call_budget=2, token_budget=1000, deadline_seconds=10, max_retries=2)


def test_no_budget_is_spent_at_start():
    assert exhausted_budget(LIMITS, BudgetUsage(), reserve_tokens=600) is None


def test_step_budget_boundary_is_exclusive_of_the_next_step():
    assert exhausted_budget(LIMITS, BudgetUsage(steps=2), 0) is None
    assert exhausted_budget(LIMITS, BudgetUsage(steps=3), 0) == "steps"


def test_tool_call_budget_boundary():
    assert exhausted_budget(LIMITS, BudgetUsage(tool_calls=1), 0) is None
    assert exhausted_budget(LIMITS, BudgetUsage(tool_calls=2), 0) == "tool_calls"


def test_token_budget_counts_the_reserve_for_the_next_call():
    assert exhausted_budget(LIMITS, BudgetUsage(tokens_in=200, tokens_out=100), 700) is None
    assert exhausted_budget(LIMITS, BudgetUsage(tokens_in=200, tokens_out=100), 701) == "tokens"


def test_retry_limit_boundary():
    assert can_retry(LIMITS, 0) is True
    assert can_retry(LIMITS, 1) is True
    assert can_retry(LIMITS, 2) is False


def test_cost_estimate_and_token_approximation():
    assert estimate_cost_usd(1000, 500, 0.002) == 0.003
    assert estimate_cost_usd(0, 0, 0.002) == 0.0
    assert approximate_tokens("") == 1
    assert approximate_tokens("abcdefgh") == 2
