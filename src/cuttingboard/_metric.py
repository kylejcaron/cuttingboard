"""Metrics: a column, or a formula over columns, parsed to a small tree."""

from __future__ import annotations

import ast
import math
import re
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


def _convert(node: ast.expr, quoted: list[str], columns: list[str]) -> Tree:
    """Turn one node of a parsed formula into a tree, collecting columns in order of use.

    ``_[i]`` stands for ``quoted[i]``, the i-th name between backticks.
    """
    match node:
        case ast.BinOp(left=left, op=op, right=right) if type(op) in _OPERATORS:
            return [
                _OPERATORS[type(op)],
                _convert(left, quoted, columns),
                _convert(right, quoted, columns),
            ]
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return ["-", 0, _convert(operand, quoted, columns)]
        case ast.Constant(value=bool()):
            raise ValueError
        case ast.Constant(value=(int() | float()) as value) if math.isfinite(value):
            return value
        case ast.Name(id=name):
            pass
        case ast.Subscript(value=ast.Name(id="_"), slice=ast.Constant(value=int() as index)):
            name = quoted[index]
        case _:
            raise ValueError
    if name not in columns:
        columns.append(name)
    return name


def _parse(formula: str) -> tuple[Tree, list[str]]:
    """Parse a formula into its tree and the columns it uses, refusing anything else."""
    allowed = (
        "use + - * /, brackets, numbers and column names, "
        "with backticks around a name that is not a plain word"
    )
    try:
        # Text and the names between backticks, by turns.
        parts = re.split(r"`([^`]+)`", formula)
        # A "[" of the caller's could pass for a stand-in; a "`" left over has no pair.
        if any("[" in text or "`" in text for text in parts[::2]):
            raise ValueError
        quoted = parts[1::2]
        parts[1::2] = [f" _[{i}] " for i in range(len(quoted))]
        expression = ast.parse("".join(parts).strip(), mode="eval").body
        columns: list[str] = []
        tree = _convert(expression, quoted, columns)
    except (SyntaxError, RecursionError, MemoryError, OverflowError, ValueError):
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
        for example ``"orders / sessions"``. A name that is not a plain word goes between
        backticks, as in ``"`orders.count` / sessions"``. Read as text and never evaluated.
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
            if not isinstance(self.formula, str):
                raise ValueError(f"formula must be text; got {self.formula!r}")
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
