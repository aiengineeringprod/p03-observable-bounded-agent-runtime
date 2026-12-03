"""Read-only capability: arithmetic over a restricted grammar (no names, no calls, no attribute access)."""

import ast
import operator
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .base import ToolContext, ToolSpec

_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_SAFE = re.compile(r"^[0-9+\-*/(). ]+$")


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expression: str = Field(min_length=1, max_length=60)

    @field_validator("expression")
    @classmethod
    def only_arithmetic(cls, value: str) -> str:
        if not _SAFE.match(value):
            raise ValueError("expression may contain only digits and + - * / ( ) .")
        return value


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    raise ValueError("unsupported expression")


async def run(ctx: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    args = Args.model_validate(arguments)
    try:
        value = _evaluate(ast.parse(args.expression, mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError) as exc:
        raise ValueError("expression could not be evaluated") from exc
    return {"value": round(value, 6)}


SPEC = ToolSpec(
    name="calculator",
    description="Evaluate arithmetic with + - * / and parentheses.",
    required_role="reader",
    side_effect=False,
    args_model=Args,
    run=run,
    result_keys=frozenset({"value"}),
)
