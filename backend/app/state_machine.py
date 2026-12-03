"""Explicit run lifecycle and phase transitions. Illegal moves raise instead of being silently allowed.

Run status:  queued -> running -> completed | failed   (terminal states never change again)
Phase inside a running run follows the graph: plan, validate, authorize, act, verify, finish.
"""

from enum import StrEnum

from .contracts import TerminationReason


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class IllegalTransition(Exception):
    pass


RUN_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.QUEUED: frozenset({RunStatus.RUNNING, RunStatus.FAILED}),
    RunStatus.RUNNING: frozenset({RunStatus.COMPLETED, RunStatus.FAILED}),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.FAILED: frozenset(),
}


def transition_run(current: RunStatus, target: RunStatus) -> RunStatus:
    if target not in RUN_TRANSITIONS[current]:
        raise IllegalTransition(f"run cannot move from {current} to {target}")
    return target


class Phase(StrEnum):
    PLAN = "plan"
    VALIDATE = "validate"
    AUTHORIZE = "authorize"
    ACT = "act"
    VERIFY = "verify"
    FINISH = "finish"


PHASE_TRANSITIONS: dict[Phase, frozenset[Phase]] = {
    Phase.PLAN: frozenset({Phase.VALIDATE, Phase.FINISH}),
    Phase.VALIDATE: frozenset({Phase.PLAN, Phase.AUTHORIZE, Phase.VERIFY, Phase.FINISH}),
    Phase.AUTHORIZE: frozenset({Phase.ACT, Phase.FINISH}),
    Phase.ACT: frozenset({Phase.VERIFY, Phase.FINISH}),
    Phase.VERIFY: frozenset({Phase.PLAN, Phase.FINISH}),
    Phase.FINISH: frozenset(),
}


def transition_phase(current: Phase, target: Phase) -> Phase:
    if target not in PHASE_TRANSITIONS[current]:
        raise IllegalTransition(f"phase cannot move from {current} to {target}")
    return target


# Every termination reason maps to one terminal status and one stable error code.
REASON_STATUS: dict[TerminationReason, RunStatus] = {
    TerminationReason.COMPLETED: RunStatus.COMPLETED,
    TerminationReason.BUDGET_EXHAUSTED: RunStatus.FAILED,
    TerminationReason.TIMED_OUT: RunStatus.FAILED,
    TerminationReason.CANCELLED: RunStatus.FAILED,
    TerminationReason.POLICY_DENIED: RunStatus.FAILED,
    TerminationReason.DEPENDENCY_FAILED: RunStatus.FAILED,
    TerminationReason.UNKNOWN_OUTCOME: RunStatus.FAILED,
    TerminationReason.VALIDATION_FAILED: RunStatus.FAILED,
    TerminationReason.INTERNAL_FAILURE: RunStatus.FAILED,
}

REASON_ERROR_CODE: dict[TerminationReason, str | None] = {
    TerminationReason.COMPLETED: None,
    TerminationReason.BUDGET_EXHAUSTED: "BUDGET_EXHAUSTED",
    TerminationReason.TIMED_OUT: "DEADLINE_EXCEEDED",
    TerminationReason.CANCELLED: "RUN_CANCELLED",
    TerminationReason.POLICY_DENIED: "POLICY_DENIED",
    TerminationReason.DEPENDENCY_FAILED: "DEPENDENCY_UNAVAILABLE",
    TerminationReason.UNKNOWN_OUTCOME: "UNKNOWN_REMOTE_OUTCOME",
    TerminationReason.VALIDATION_FAILED: "PROPOSAL_INVALID",
    TerminationReason.INTERNAL_FAILURE: "INTERNAL_FAILURE",
}
