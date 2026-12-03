"""Authorization gate. Deny by default; the decision uses the credential's role stored on the run, never model text."""

import time

from ..contracts import POLICY_VERSION, BudgetLimits, BudgetUsage, role_at_least
from ..telemetry import policy_denials
from ..tools.registry import get_tool
from .runtime import RuntimeDeps
from .state import RunState, terminal
from .transitions import advance


def decide(state: RunState, tool_name: str) -> tuple[bool, str | None, str | None]:
    """Returns (allowed, error_code, message). Pure logic so it can be unit tested without a database."""
    spec = get_tool(tool_name)
    if spec is None:
        return False, "TOOL_NOT_REGISTERED", f"Tool {tool_name!r} is not in the registry"
    if not role_at_least(state["role"], spec.required_role):
        return False, "ROLE_REQUIRED", f"Role {state['role']} cannot call {tool_name} (needs {spec.required_role})"
    if spec.requires_idempotency_key and not state.get("idempotency_key"):
        return False, "SIDE_EFFECT_REQUIRES_IDEMPOTENCY_KEY", f"{tool_name} has side effects and needs Idempotency-Key"
    return True, None, None


def make_policy_node(deps: RuntimeDeps):
    async def authorize(state: RunState, config) -> dict:
        recorder = config["configurable"]["recorder"]
        started = time.monotonic()
        phase = advance(state, "authorize")
        proposal = state["proposal"] or {}
        tool_name = proposal.get("tool") or ""
        limits = BudgetLimits(**state["limits"])
        usage = BudgetUsage(**state["usage"])
        if usage.tool_calls >= limits.tool_call_budget:
            await recorder.span("policy.authorize", "policy", "error", started, {"tool": tool_name})
            return {"phase": phase, "next": "end",
                    "terminal": terminal("budget_exhausted", "BUDGET_EXHAUSTED", "The tool_calls budget is spent")}
        allowed, code, message = decide(state, tool_name)
        actor = state["caller_id"]
        if not allowed:
            policy_denials.labels(code or "UNKNOWN").inc()
            await recorder.span("policy.authorize", "policy", "denied", started,
                                {"tool": tool_name, "code": code, "policy_version": POLICY_VERSION})
            await recorder.audit("policy.authorize", actor, f"tool:{tool_name}", POLICY_VERSION, "denied")
            return {"phase": phase, "next": "end",
                    "terminal": terminal("policy_denied", code, message or "Denied by policy")}
        usage.tool_calls += 1
        await recorder.span("policy.authorize", "policy", "ok", started,
                            {"tool": tool_name, "policy_version": POLICY_VERSION})
        await recorder.audit("policy.authorize", actor, f"tool:{tool_name}", POLICY_VERSION, "allowed")
        return {"phase": phase, "next": "act", "usage": usage.model_dump()}

    return authorize
