"""Provider-neutral planner interface. The planner only proposes; it never executes or authorizes anything."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class PlanRequest:
    task: str
    purpose: str
    step_index: int
    tool_names: list[str]
    # Tool outputs are untrusted data. They are passed as quoted observations, never as instructions.
    observations: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PlanResult:
    proposal: dict[str, Any]
    tokens_in: int
    tokens_out: int


class Planner(Protocol):
    name: str

    async def propose(self, scenario: dict[str, Any], request: PlanRequest) -> PlanResult: ...
