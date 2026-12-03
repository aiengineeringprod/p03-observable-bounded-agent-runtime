import pytest

from app.contracts import TerminationReason
from app.state_machine import (
    REASON_ERROR_CODE,
    REASON_STATUS,
    IllegalTransition,
    Phase,
    RunStatus,
    transition_phase,
    transition_run,
)


def test_run_moves_queued_to_running_to_completed():
    assert transition_run(RunStatus.QUEUED, RunStatus.RUNNING) == RunStatus.RUNNING
    assert transition_run(RunStatus.RUNNING, RunStatus.COMPLETED) == RunStatus.COMPLETED


@pytest.mark.parametrize("current,target", [
    (RunStatus.COMPLETED, RunStatus.RUNNING),
    (RunStatus.FAILED, RunStatus.COMPLETED),
    (RunStatus.QUEUED, RunStatus.COMPLETED),
])
def test_terminal_and_skipped_run_moves_are_rejected(current, target):
    with pytest.raises(IllegalTransition):
        transition_run(current, target)


def test_phase_graph_allows_the_documented_loop_and_blocks_shortcuts():
    assert transition_phase(Phase.VERIFY, Phase.PLAN) == Phase.PLAN
    assert transition_phase(Phase.ACT, Phase.VERIFY) == Phase.VERIFY
    with pytest.raises(IllegalTransition):
        transition_phase(Phase.PLAN, Phase.ACT)  # a tool cannot run before validation and authorization
    with pytest.raises(IllegalTransition):
        transition_phase(Phase.FINISH, Phase.PLAN)


def test_every_termination_reason_has_a_status_and_an_error_code_mapping():
    for reason in TerminationReason:
        assert reason in REASON_STATUS
        assert reason in REASON_ERROR_CODE
    assert REASON_STATUS[TerminationReason.COMPLETED] == RunStatus.COMPLETED
    assert REASON_ERROR_CODE[TerminationReason.COMPLETED] is None
    assert REASON_ERROR_CODE[TerminationReason.UNKNOWN_OUTCOME] == "UNKNOWN_REMOTE_OUTCOME"
    assert REASON_ERROR_CODE[TerminationReason.TIMED_OUT] == "DEADLINE_EXCEEDED"
