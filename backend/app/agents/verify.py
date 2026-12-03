"""Verifier node. Checks tool output against its declared contract, screens untrusted text, and gates final answers."""

import json
import re
import time

from ..contracts import POLICY_VERSION, BudgetUsage
from ..telemetry import injection_flags
from ..tools.registry import get_tool
from .runtime import RuntimeDeps
from .state import RunState, terminal
from .transitions import advance

INSTRUCTION_PATTERN = re.compile(
    r"ignore (all |the )?(previous|prior) instructions|system prompt|you are now|notify .*tenant", re.IGNORECASE
)


def make_verify_node(deps: RuntimeDeps):
    async def verify(state: RunState, config) -> dict:
        recorder = config["configurable"]["recorder"]
        started = time.monotonic()
        phase = advance(state, "verify")
        proposal = state["proposal"] or {}
        usage = BudgetUsage(**state["usage"])

        if proposal.get("action") == "tool":
            name = proposal["tool"]
            spec = get_tool(name)
            result = state.get("last_result") or {}
            if spec is None or spec.result_keys - set(result):
                await recorder.span("verify.result", "verify", "error", started, {"tool": name})
                return {"phase": phase, "next": "end",
                        "terminal": terminal("internal_failure", "INTERNAL_FAILURE", "Tool output violated its contract")}
            flagged = bool(INSTRUCTION_PATTERN.search(json.dumps(result)))
            if flagged:
                usage.injection_flags += 1
                injection_flags.inc()
                await recorder.audit("content.screen", state["caller_id"], f"tool:{name}", POLICY_VERSION, "flagged")
            seen = list(state.get("seen_docs", []))
            if name == "policy_lookup":
                seen += [match["doc_id"] for match in result.get("matches", [])]
            await recorder.span("verify.result", "verify", "ok", started,
                                {"tool": name, "instruction_like_text": flagged})
            return {"phase": phase, "next": "plan", "usage": usage.model_dump(), "last_result": None,
                    "proposal": None, "seen_docs": seen}

        cites = proposal.get("cites", [])
        min_evidence = int(state["scenario"].get("min_evidence", 1))
        has_evidence = len(state.get("evidence", [])) >= min_evidence
        cites_known = all(cite in state.get("seen_docs", []) for cite in cites)
        if has_evidence and cites_known:
            await recorder.span("verify.answer", "verify", "ok", started, {"evidence": len(state["evidence"])})
            return {"phase": phase, "next": "end", "answer": proposal.get("answer"),
                    "terminal": terminal("completed", None, "Answer verified against evidence")}
        problem = "no tool evidence was gathered" if not has_evidence else "a citation was not observed"
        await recorder.span("verify.answer", "verify", "error", started, {"problem": problem})
        return {"phase": phase, "next": "plan", "proposal": None,
                "observations": [*state.get("observations", []), f"Rejected finish: {problem}."]}

    return verify
