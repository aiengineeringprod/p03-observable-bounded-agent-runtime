"""Planner agent node. Owns the guard checks (cancellation, deadline, step and token budgets) before any model call."""

import asyncio
import time

from ..budget import exhausted_budget
from ..contracts import BudgetLimits, BudgetUsage, TerminationReason
from ..errors import DependencyError
from ..providers.base import PlanRequest
from ..telemetry import tokens_used
from .runtime import RuntimeDeps
from .state import RunState, terminal
from .transitions import advance


def make_plan_node(deps: RuntimeDeps):
    async def plan(state: RunState, config) -> dict:
        recorder = config["configurable"]["recorder"]
        started = time.monotonic()
        limits = BudgetLimits(**state["limits"])
        usage = BudgetUsage(**state["usage"])
        phase = advance(state, "plan")

        def stop(reason: TerminationReason, code: str | None, message: str, status: str = "error") -> dict:
            return {"terminal": terminal(reason.value, code, message), "phase": phase, "next": "end",
                    "usage": usage.model_dump()}

        if await deps.store.is_cancel_requested(state["run_id"]):
            await recorder.span("plan.guard", "model", "error", started, {"check": "cancellation"})
            return stop(TerminationReason.CANCELLED, "RUN_CANCELLED", "Cancellation was requested")
        if time.monotonic() >= state["deadline_monotonic"]:
            await recorder.span("plan.guard", "model", "error", started, {"check": "deadline"})
            return stop(TerminationReason.TIMED_OUT, "DEADLINE_EXCEEDED", "The run deadline has passed")
        spent = exhausted_budget(limits, usage, deps.settings.token_reserve)
        if spent:
            await recorder.span("plan.guard", "model", "error", started, {"check": f"{spent} budget"})
            return stop(TerminationReason.BUDGET_EXHAUSTED, "BUDGET_EXHAUSTED", f"The {spent} budget is spent")

        usage.steps += 1
        request = PlanRequest(
            task=state["task"],
            purpose=state["purpose"],
            step_index=usage.steps,
            tool_names=sorted(deps.tool_names),
            observations=list(state.get("observations", [])),
        )
        remaining = max(0.01, state["deadline_monotonic"] - time.monotonic())
        try:
            result = await asyncio.wait_for(deps.planner.propose(state["scenario"], request), timeout=remaining)
        except TimeoutError:
            await recorder.span("model.plan", "model", "timeout", started, {"step": usage.steps})
            return stop(TerminationReason.TIMED_OUT, "DEADLINE_EXCEEDED", "The planner did not answer before the deadline")
        except DependencyError as exc:
            await recorder.span("model.plan", "model", "error", started, {"step": usage.steps, "code": exc.code})
            return stop(TerminationReason.DEPENDENCY_FAILED, exc.code, exc.message)

        usage.tokens_in += result.tokens_in
        usage.tokens_out += result.tokens_out
        tokens_used.labels("in").inc(result.tokens_in)
        tokens_used.labels("out").inc(result.tokens_out)
        await recorder.span(
            "model.plan", "model", "ok", started,
            {"step": usage.steps, "planner": deps.planner.name, "tokens_in": result.tokens_in,
             "tokens_out": result.tokens_out},
        )
        if usage.tokens_in + usage.tokens_out > limits.token_budget:
            return stop(TerminationReason.BUDGET_EXHAUSTED, "BUDGET_EXHAUSTED", "The token budget is spent")
        return {
            "usage": usage.model_dump(),
            "pending": result.proposal,
            "phase": phase,
            "next": "validate",
        }

    return plan
