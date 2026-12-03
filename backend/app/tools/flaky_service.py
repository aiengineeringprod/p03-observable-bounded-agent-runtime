"""Read-only dependency stand-in. Failures are injected by scenario faults, never by the model."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .base import ToolContext, ToolSpec


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")


async def run(ctx: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    args = Args.model_validate(arguments)
    return {"status": "ok", "echo": args.key}


SPEC = ToolSpec(
    name="flaky_service",
    description="Read-only dependency used to demonstrate retries, timeouts and backoff.",
    required_role="reader",
    side_effect=False,
    args_model=Args,
    run=run,
    result_keys=frozenset({"status", "echo"}),
)
