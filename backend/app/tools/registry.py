"""Deny-by-default tool registry. A tool name that is not listed here cannot be executed."""

from . import calculator, flaky_service, notify, policy_lookup
from .base import ToolSpec

TOOLS: dict[str, ToolSpec] = {
    spec.name: spec for spec in (policy_lookup.SPEC, calculator.SPEC, flaky_service.SPEC, notify.SPEC)
}


def get_tool(name: str) -> ToolSpec | None:
    return TOOLS.get(name)
