"""Run execution: background tasks, capacity limits, the hard deadline guard and final persistence."""

import asyncio
import hashlib
import logging
import time
from datetime import UTC, datetime
from typing import Any

from ..contracts import POLICY_VERSION, BudgetLimits, BudgetUsage, TerminationReason
from ..budget import estimate_cost_usd
from ..errors import DomainError
from ..state_machine import REASON_ERROR_CODE, REASON_STATUS, RunStatus, transition_run
from ..telemetry import run_seconds, runs_finished
from ..tools.registry import TOOLS
from .graph import RECURSION_LIMIT, build_graph
from .recorder import RunRecorder
from .runtime import RuntimeDeps
from .state import terminal

logger = logging.getLogger("p03")
HARD_GUARD_GRACE_SECONDS = 1.0


class RunRunner:
    def __init__(self, deps: RuntimeDeps, max_concurrent: int):
        self.deps = deps
        self.max_concurrent = max_concurrent
        self.graph = build_graph(deps)
        self._tasks: set[asyncio.Task] = set()

    @property
    def active(self) -> int:
        return len(self._tasks)

    def submit(self, run: dict[str, Any], task_text: str, scenario: dict[str, Any], faults: list[dict[str, Any]]) -> None:
        if self.active >= self.max_concurrent:
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry after a run finishes.")
        task = asyncio.create_task(self._execute(run, task_text, scenario, faults))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def cancel_all(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _execute(self, run: dict[str, Any], task_text: str, scenario: dict[str, Any], faults: list[dict]) -> None:
        store = self.deps.store
        run_id = run["id"]
        started_monotonic = time.monotonic()
        limits = BudgetLimits(**run["limits"])
        recorder = RunRecorder(store, run_id, run["trace_id"])
        await store.update_run(run_id, status=transition_run(RunStatus.QUEUED, RunStatus.RUNNING).value,
                               started_at=datetime.now(UTC))
        recorder.root_span_id = await recorder.span(
            "run.ingress", "ingress", "ok", started_monotonic,
            {"tenant": run["tenant_id"], "caller": run["caller_id"], "scenario": run["scenario"],
             "correlation_id": run["correlation_id"], "policy_version": POLICY_VERSION},
        )
        state: dict[str, Any] = {
            "run_id": run_id, "tenant_id": run["tenant_id"], "caller_id": run["caller_id"],
            "role": run["role"], "purpose": run["purpose"], "task": task_text, "scenario_name": run["scenario"],
            "scenario": scenario, "idempotency_key": run["idempotency_key"], "limits": limits.model_dump(),
            "usage": BudgetUsage().model_dump(), "phase": "plan", "next": "plan", "pending": None,
            "proposal": None, "last_result": None, "evidence": [], "observations": [], "seen_docs": [],
            "faults": faults, "answer": None, "terminal": None,
            "deadline_monotonic": started_monotonic + limits.deadline_seconds,
        }
        config = {"configurable": {"recorder": recorder}, "recursion_limit": RECURSION_LIMIT}
        try:
            async with asyncio.timeout(limits.deadline_seconds + HARD_GUARD_GRACE_SECONDS):
                async for chunk in self.graph.astream(state, config, stream_mode="updates"):
                    for update in chunk.values():
                        if update:
                            state.update(update)
                        await self._persist_progress(run_id, state, started_monotonic)
            final = state.get("terminal") or terminal("internal_failure", "INTERNAL_FAILURE", "Graph ended early")
        except TimeoutError:
            final = terminal("timed_out", "DEADLINE_EXCEEDED", "The run exceeded its hard deadline guard")
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - the run must end in a recorded state, never hang
            logger.exception("run_failed run_id=%s", run_id)
            final = terminal("internal_failure", "INTERNAL_FAILURE", "The runtime failed unexpectedly")

        reason = TerminationReason(final["reason"])
        status = REASON_STATUS[reason]
        error_code = None if reason == TerminationReason.COMPLETED else (final.get("error_code") or REASON_ERROR_CODE[reason])
        usage = BudgetUsage(**state["usage"])
        elapsed = time.monotonic() - started_monotonic
        await recorder.span("run.finish", "finish", "ok" if status == RunStatus.COMPLETED else "error",
                            started_monotonic, {"reason": reason.value, "error_code": error_code or ""})
        await store.update_run(
            run_id,
            status=status.value,
            termination_reason=reason.value,
            error_code=error_code,
            error_message=None if reason == TerminationReason.COMPLETED else final["message"][:300],
            answer=state.get("answer") if reason == TerminationReason.COMPLETED else None,
            evidence=state.get("evidence", []),
            usage=usage.model_dump(),
            estimated_cost_usd=estimate_cost_usd(usage.tokens_in, usage.tokens_out, self.deps.settings.cost_per_1k_tokens_usd),
            finished_at=datetime.now(UTC),
        )
        runs_finished.labels(reason.value).inc()
        run_seconds.observe(elapsed)
        logger.info("run_finished run_id_hash=%s reason=%s", hashlib.sha256(run_id.encode()).hexdigest()[:10], reason.value)

    async def _persist_progress(self, run_id: str, state: dict[str, Any], started: float) -> None:
        usage = BudgetUsage(**state["usage"]).model_copy(update={"elapsed_ms": int((time.monotonic() - started) * 1000)})
        await self.deps.store.update_run(run_id, usage=usage.model_dump(), evidence=state.get("evidence", []))


def tool_catalogue() -> list[dict[str, Any]]:
    return [{"name": spec.name, "description": spec.description, "required_role": spec.required_role,
             "side_effect": spec.side_effect, "requires_idempotency_key": spec.requires_idempotency_key}
            for spec in TOOLS.values()]
