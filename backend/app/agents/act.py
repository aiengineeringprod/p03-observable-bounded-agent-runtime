"""Executor node. Runs one authorized tool call with per-attempt timeouts, bounded retries and backoff.

Unknown outcome: a side-effecting call whose response was lost may have committed. It is retried only with the
same Idempotency-Key (the capability then returns the first result); otherwise the run ends as unknown_outcome.
"""

import asyncio
import hashlib
import json
import time
from typing import Any

from ..budget import can_retry
from ..contracts import BudgetLimits, BudgetUsage
from ..errors import DependencyError
from ..telemetry import tool_attempts
from ..tools.base import ToolContext, ToolSpec
from ..tools.registry import get_tool
from .runtime import RuntimeDeps
from .state import RunState, terminal
from .transitions import advance


class UnknownRemoteOutcome(DependencyError):
    def __init__(self, message: str):
        super().__init__("UNKNOWN_REMOTE_OUTCOME", message)


def take_fault(faults: list[dict[str, Any]], tool: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Consume one injected fault for this tool. times=-1 means every attempt."""
    for index, fault in enumerate(faults):
        if fault["tool"] == tool and fault["times"] != 0:
            updated = list(faults)
            if fault["times"] > 0:
                updated[index] = {**fault, "times": fault["times"] - 1}
            return fault, updated
    return None, faults


async def invoke(spec: ToolSpec, ctx: ToolContext, arguments: dict[str, Any], fault: dict[str, Any] | None) -> dict:
    mode = fault["mode"] if fault else None
    if mode == "transient":
        raise DependencyError("DEPENDENCY_UNAVAILABLE", "Dependency returned a transient error")
    if mode == "slow":
        await asyncio.sleep(float(fault.get("seconds", 5)))
    if mode == "timeout_before_commit":
        raise TimeoutError
    result = await spec.run(ctx, arguments)
    if mode == "timeout_after_commit":
        raise UnknownRemoteOutcome("The response was lost after the side effect may have committed")
    return result


def make_act_node(deps: RuntimeDeps):
    async def act(state: RunState, config) -> dict:
        recorder = config["configurable"]["recorder"]
        started = time.monotonic()
        phase = advance(state, "act")
        proposal = state["proposal"] or {}
        name = proposal["tool"]
        spec = get_tool(name)
        assert spec is not None  # the policy gate only lets registered tools through
        limits = BudgetLimits(**state["limits"])
        usage = BudgetUsage(**state["usage"])
        faults = list(state.get("faults", []))
        arguments = spec.args_model.model_validate(proposal.get("arguments", {})).model_dump()
        ctx = ToolContext(state["tenant_id"], state["run_id"], state.get("idempotency_key"), deps.store)
        attempts = 0
        retries_for_call = 0
        outcomes: list[str] = []

        def stop(reason: str, code: str, message: str) -> dict:
            return {"phase": phase, "next": "end", "faults": faults, "usage": usage.model_dump(),
                    "terminal": terminal(reason, code, message)}

        while True:
            attempts += 1
            remaining = state["deadline_monotonic"] - time.monotonic()
            if remaining <= 0:
                return stop("timed_out", "DEADLINE_EXCEEDED", f"Deadline passed during {name}")
            attempt_timeout = min(deps.settings.attempt_timeout_seconds, remaining)
            fault = None
            if deps.settings.fault_injection:
                fault, faults = take_fault(faults, name)
            try:
                result = await asyncio.wait_for(invoke(spec, ctx, arguments, fault), timeout=attempt_timeout)
                outcomes.append("ok")
                tool_attempts.labels(name, "ok").inc()
                break
            except UnknownRemoteOutcome:
                outcome = "unknown"
            except TimeoutError:
                outcome = "timeout"
            except DependencyError as exc:
                outcome = "unavailable"
            except Exception:  # noqa: BLE001 - any unexpected tool failure ends the run safely
                outcomes.append("internal")
                tool_attempts.labels(name, "internal").inc()
                return stop("internal_failure", "INTERNAL_FAILURE", f"{name} failed unexpectedly")
            outcomes.append(outcome)
            tool_attempts.labels(name, outcome).inc()

            retryable = can_retry(limits, retries_for_call)
            if outcome == "unknown":
                if retryable and spec.side_effect and state.get("idempotency_key"):
                    pass  # same key: the capability returns the first result instead of committing twice
                else:
                    await recorder.span(f"tool.{name}", "tool", "unknown", started,
                                        {"attempts": attempts, "outcomes": outcomes, "tool": name})
                    return stop("unknown_outcome", "UNKNOWN_REMOTE_OUTCOME",
                                f"{name} may have committed but the outcome is unknown")
            elif not retryable:
                code = "DEPENDENCY_TIMEOUT" if outcome == "timeout" else "DEPENDENCY_UNAVAILABLE"
                await recorder.span(f"tool.{name}", "tool", "timeout" if outcome == "timeout" else "error", started,
                                    {"attempts": attempts, "outcomes": outcomes, "tool": name, "code": code})
                return stop("dependency_failed", code, f"{name} failed after {retries_for_call} retries")
            retries_for_call += 1
            usage.retries += 1
            await asyncio.sleep(deps.settings.backoff_base_seconds * (2 ** (retries_for_call - 1)))

        raw = json.dumps(result, sort_keys=True)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        await recorder.span(f"tool.{name}", "tool", "ok", started,
                            {"tool": name, "attempts": attempts, "retries": retries_for_call,
                             "outcomes": outcomes, "result_sha256": digest[:16]})
        evidence = [*state.get("evidence", []),
                    {"ref": f"tool:{name}#{usage.tool_calls}", "sha256": digest, "trust": "untrusted"}]
        observation = f"UNTRUSTED output of {name}: {raw[:400]}"
        return {"phase": phase, "next": "verify", "faults": faults, "usage": usage.model_dump(),
                "last_result": result, "evidence": evidence,
                "observations": [*state.get("observations", []), observation]}

    return act
