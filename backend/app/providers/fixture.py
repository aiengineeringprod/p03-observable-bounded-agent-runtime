"""Deterministic planner: replays a versioned scenario script. Offline, free, and repeatable."""

import asyncio
import copy
from typing import Any

from ..budget import approximate_tokens
from .base import PlanRequest, PlanResult


class FixturePlanner:
    name = "fixture-scripted-planner"

    async def propose(self, scenario: dict[str, Any], request: PlanRequest) -> PlanResult:
        delay_ms = int(scenario.get("planner_delay_ms", 0))
        if delay_ms:
            await asyncio.sleep(delay_ms / 1000)
        script: list[dict[str, Any]] = scenario["plan"]
        proposal = copy.deepcopy(script[min(request.step_index - 1, len(script) - 1)])
        prompt_text = request.task + " " + " ".join(request.observations)
        return PlanResult(
            proposal=proposal,
            tokens_in=approximate_tokens(prompt_text),
            tokens_out=approximate_tokens(str(proposal)),
        )
