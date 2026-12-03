"""Shared graph state. Nodes return partial updates; every update carries full budget usage."""

from typing import Any, TypedDict


class RunState(TypedDict, total=False):
    run_id: str
    tenant_id: str
    caller_id: str
    role: str
    purpose: str
    task: str
    scenario_name: str
    scenario: dict[str, Any]
    idempotency_key: str | None
    limits: dict[str, Any]
    usage: dict[str, Any]
    deadline_monotonic: float
    phase: str
    next: str
    pending: dict[str, Any] | None
    proposal: dict[str, Any] | None
    last_result: dict[str, Any] | None
    evidence: list[dict[str, Any]]
    observations: list[str]
    seen_docs: list[str]
    faults: list[dict[str, Any]]
    answer: str | None
    terminal: dict[str, Any] | None


def terminal(reason: str, error_code: str | None, message: str) -> dict[str, Any]:
    return {"reason": reason, "error_code": error_code, "message": message}
