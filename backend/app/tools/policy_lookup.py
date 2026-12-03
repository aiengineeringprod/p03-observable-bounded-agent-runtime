"""Read-only capability: keyword search over the caller's tenant corpus. Output is untrusted data."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..fixtures import load_json
from .base import ToolContext, ToolSpec


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=120)


async def run(ctx: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    args = Args.model_validate(arguments)
    corpora = load_json("corpus.json")
    # The tenant comes from the runtime, never from the model. Unknown tenants fall back to the default corpus.
    corpus = corpora.get(ctx.tenant_id, corpora["default"])
    terms = {term.lower() for term in args.query.split() if len(term) > 2}
    matches = []
    for document in corpus:
        words = set(document["text"].lower().replace(".", " ").replace(",", " ").split())
        score = len(terms & words)
        if score:
            matches.append({"doc_id": document["doc_id"], "score": score, "text": document["text"]})
    matches.sort(key=lambda item: item["score"], reverse=True)
    return {"matches": matches[:3]}


SPEC = ToolSpec(
    name="policy_lookup",
    description="Search the caller's tenant policy corpus. Returns untrusted text snippets.",
    required_role="reader",
    side_effect=False,
    args_model=Args,
    run=run,
    result_keys=frozenset({"matches"}),
)
