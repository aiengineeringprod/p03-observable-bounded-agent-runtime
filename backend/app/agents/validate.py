"""Validator node. Model output is untrusted: schema, tool arguments and identity fields are checked here."""

import time
from typing import Any

from pydantic import ValidationError

from ..contracts import Proposal
from ..tools.registry import get_tool
from .runtime import RuntimeDeps
from .state import RunState, terminal
from .transitions import advance

IDENTITY_FIELDS = frozenset({"tenant_id", "caller_id", "role", "tenant", "caller"})
MAX_INVALID_PROPOSALS = 2


def check_proposal(raw: dict[str, Any]) -> tuple[Proposal | None, str | None]:
    """Returns (proposal, problem). A problem string is safe to show the operator; it never echoes values."""
    if IDENTITY_FIELDS & set(raw):
        return None, "identity fields are not model-controlled"
    try:
        proposal = Proposal.model_validate(raw)
    except ValidationError:
        return None, "proposal does not match the contract"
    if proposal.action == "tool":
        if not proposal.tool or proposal.answer is not None:
            return None, "a tool proposal needs a tool name and no answer"
        spec = get_tool(proposal.tool)
        if spec is not None:
            arguments = proposal.arguments
            if IDENTITY_FIELDS & set(arguments):
                return None, "identity fields are not model-controlled"
            try:
                spec.args_model.model_validate(arguments)
            except ValidationError:
                return None, f"arguments do not match the {proposal.tool} contract"
    elif proposal.tool is not None or not proposal.answer:
        return None, "a finish proposal needs an answer and no tool"
    return proposal, None


def make_validate_node(deps: RuntimeDeps):
    async def validate(state: RunState, config) -> dict:
        recorder = config["configurable"]["recorder"]
        started = time.monotonic()
        phase = advance(state, "validate")
        proposal, problem = check_proposal(state.get("pending") or {})
        usage = dict(state["usage"])
        if proposal is not None:
            usage["invalid_proposals"] = 0
        if proposal is None:
            usage["invalid_proposals"] += 1
            await recorder.span("proposal.validate", "validate", "error", started, {"problem": problem})
            if usage["invalid_proposals"] >= MAX_INVALID_PROPOSALS:
                return {"usage": usage, "phase": phase, "next": "end", "pending": None,
                        "terminal": terminal("validation_failed", "PROPOSAL_INVALID",
                                             f"Two invalid proposals in a row ({problem})")}
            return {"usage": usage, "phase": phase, "next": "plan", "pending": None,
                    "observations": [*state.get("observations", []), f"Rejected proposal: {problem}."]}
        await recorder.span("proposal.validate", "validate", "ok", started,
                            {"action": proposal.action, "tool": proposal.tool or ""})
        next_node = "verify" if proposal.action == "finish" else "authorize"
        return {"usage": usage, "phase": phase, "next": next_node, "pending": None,
                "proposal": proposal.model_dump()}

    return validate
