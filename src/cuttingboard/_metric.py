"""Metrics: a column, or a formula over columns, parsed to a small tree."""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Final

type Tree = str | int | float | list[Tree]

FORMATS: Final = ("number", "percent", "currency")

_OPERATORS: Final[dict[type[ast.operator], str]] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
}


class _Refused(Exception):
    """A node of a formula that is not one of the allowed kinds."""


def _is_allowed_number(value: int | float) -> bool:
    """Whether a constant is a finite number; booleans are not numbers here."""
    if isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _convert(node: ast.expr, columns: list[str]) -> Tree:
    """Turn one node of a parsed formula into a tree, collecting columns in order of use."""
    match node:
        case ast.BinOp(left=left, op=op, right=right) if type(op) in _OPERATORS:
            return [_OPERATORS[type(op)], _convert(left, columns), _convert(right, columns)]
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return ["-", 0, _convert(operand, columns)]
        case ast.Constant(value=(int() | float()) as value) if _is_allowed_number(value):
            return value
        case ast.Name(id=name):
            if name not in columns:
                columns.append(name)
            return name
        case _:
            raise _Refused


def _parse(formula: str) -> tuple[Tree, list[str]]:
    """Parse a formula into its tree and the columns it uses, refusing anything else."""
    allowed = "use + - * /, brackets, numbers and column names"
    try:
        expression = ast.parse(formula.strip(), mode="eval").body
        columns: list[str] = []
        tree = _convert(expression, columns)
    except (SyntaxError, RecursionError, _Refused):
        raise ValueError(f"formula {formula!r} is not allowed: {allowed}") from None
    if not columns:
        raise ValueError(f"formula {formula!r} must use at least one column name")
    return tree, columns


@dataclass(frozen=True)
class Metric:
    """A measure to draw: a column as it is, or a formula over columns.

    Parameters
    ----------
    name
        The column for a plain metric, or the name the formula is shown under.
    formula
        Optional. ``+ - * /``, a leading minus, brackets, numbers and column names,
        for example ``"orders / sessions"``. Read as text and never evaluated.
    format
        ``"number"``, ``"percent"`` or ``"currency"`` (dollars).
    """

    name: str
    formula: str | None = None
    format: str = "number"

    def __post_init__(self) -> None:
        if self.format not in FORMATS:
            allowed = ", ".join(repr(option) for option in FORMATS)
            raise ValueError(f"format must be one of {allowed}; got {self.format!r}")
        if self.formula is not None:
            _parse(self.formula)

    @property
    def tree(self) -> Tree:
        """The metric as a tree: a column name, or ``[op, left, right]`` for a formula."""
        if self.formula is None:
            return self.name
        return _parse(self.formula)[0]

    @property
    def components(self) -> list[str]:
        """The columns the metric reads, in order of first use."""
        if self.formula is None:
            return [self.name]
        return _parse(self.formula)[1]
