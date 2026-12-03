"""Phase helper: every node moves the run's phase through the explicit transition table."""

from ..state_machine import Phase, transition_phase


def advance(state, target: str) -> str:
    current = Phase(state.get("phase") or Phase.PLAN.value)
    if current == Phase(target):
        return target
    return transition_phase(current, Phase(target)).value
