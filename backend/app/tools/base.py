"""Tool contract shared by every capability. Tools receive tenant scope from the runtime, never from model output."""

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from ..store import RunStore


@dataclass(frozen=True)
class ToolContext:
    tenant_id: str
    run_id: str
    idempotency_key: str | None
    store: RunStore


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    required_role: str
    side_effect: bool
    args_model: type[BaseModel]
    run: Callable[[ToolContext, dict[str, Any]], Awaitable[dict[str, Any]]]
    # Declared outputs keep the verifier honest: a result missing these keys is rejected.
    result_keys: frozenset[str] = field(default_factory=frozenset)

    @property
    def requires_idempotency_key(self) -> bool:
        return self.side_effect
