from app.providers import build_planner
from app.providers.base import PlanRequest
from app.providers.fixture import FixturePlanner
from app.config import Settings
from app.contracts import Principal

SCENARIO = {"planner_delay_ms": 0, "plan": [{"action": "tool", "tool": "calculator", "arguments": {"expression": "1+1"}},
                                            {"action": "finish", "answer": "done", "cites": []}]}


def request(step: int) -> PlanRequest:
    return PlanRequest(task="task", purpose="purpose", step_index=step, tool_names=["calculator"])


async def test_fixture_planner_replays_the_script_and_repeats_the_last_step():
    planner = FixturePlanner()
    assert (await planner.propose(SCENARIO, request(1))).proposal["tool"] == "calculator"
    assert (await planner.propose(SCENARIO, request(2))).proposal["action"] == "finish"
    assert (await planner.propose(SCENARIO, request(9))).proposal["action"] == "finish"


async def test_fixture_planner_returns_copies_so_callers_cannot_mutate_the_script():
    planner = FixturePlanner()
    result = await planner.propose(SCENARIO, request(1))
    result.proposal["arguments"]["expression"] = "tampered"
    assert SCENARIO["plan"][0]["arguments"]["expression"] == "1+1"


async def test_fixture_planner_reports_token_counts():
    result = await FixturePlanner().propose(SCENARIO, request(1))
    assert result.tokens_in >= 1 and result.tokens_out >= 1


def test_factory_defaults_to_the_offline_fixture_planner():
    settings = Settings(database_url="postgresql+asyncpg://x", auth_keys={"k" * 32: Principal(
        tenant_id="t", caller_id="c", role="reader")})
    assert build_planner(settings).name == "fixture-scripted-planner"
