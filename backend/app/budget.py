"""Budget arithmetic. Pure functions so the limits can be tested without a database or model."""

from .contracts import BudgetLimits, BudgetUsage


def exhausted_budget(limits: BudgetLimits, usage: BudgetUsage, reserve_tokens: int) -> str | None:
    """Name of the first budget that is spent (or would be spent by the next model call), else None."""
    if usage.steps >= limits.step_budget:
        return "steps"
    if usage.tool_calls >= limits.tool_call_budget:
        return "tool_calls"
    if usage.tokens_in + usage.tokens_out + reserve_tokens > limits.token_budget:
        return "tokens"
    return None


def can_retry(limits: BudgetLimits, retries_used_for_call: int) -> bool:
    return retries_used_for_call < limits.max_retries


def estimate_cost_usd(tokens_in: int, tokens_out: int, price_per_1k: float) -> float:
    return round((tokens_in + tokens_out) / 1000 * price_per_1k, 6)


def approximate_tokens(text: str) -> int:
    """Rough character-based estimate used by the fixture provider (about four characters per token)."""
    return max(1, len(text) // 4)
