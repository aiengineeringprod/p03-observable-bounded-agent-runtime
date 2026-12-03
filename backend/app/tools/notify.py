"""Side-effecting capability. Idempotent per (tenant, idempotency key): a retry returns the first result."""

import hashlib
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .base import ToolContext, ToolSpec


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_ref: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$")
    message: str = Field(min_length=1, max_length=200)


async def run(ctx: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    args = Args.model_validate(arguments)
    if not ctx.idempotency_key:  # defence in depth; the policy gate already denies this case
        raise PermissionError("side effect without idempotency key")
    notification_id = hashlib.sha256(f"{ctx.tenant_id}:{ctx.idempotency_key}".encode()).hexdigest()[:16]
    candidate = {"notification_id": notification_id, "recipient_ref": args.recipient_ref, "status": "sent"}
    stored, created = await ctx.store.record_side_effect(ctx.tenant_id, ctx.idempotency_key, "notify", candidate)
    return {**stored, "deduplicated": not created}


SPEC = ToolSpec(
    name="notify",
    description="Send a notification. Side effect: requires an Idempotency-Key on the run.",
    required_role="operator",
    side_effect=True,
    args_model=Args,
    run=run,
    result_keys=frozenset({"notification_id", "status", "deduplicated"}),
)
