"""Dependencies shared by every node of one graph. Built once at startup and reused."""

from dataclasses import dataclass

from ..config import Settings
from ..providers.base import Planner
from ..store import RunStore


@dataclass(frozen=True)
class RuntimeDeps:
    settings: Settings
    store: RunStore
    planner: Planner
    tool_names: frozenset[str]
