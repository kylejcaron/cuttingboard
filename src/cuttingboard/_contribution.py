"""Which windows of dates to compare, and how much each driver or group moved a metric."""

from __future__ import annotations

import itertools
import math
import operator
import random
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal
from typing import Final, Literal, cast

from cuttingboard._cube import Span, _month, _months_apart, _weekdays
from cuttingboard._metric import Tree

type Values = Mapping[str, float | None]  # column -> sum

_APPLY: Final[dict[str, Callable[[float, float], float]]] = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
}
_UNITS: Final = ((1, ""), (1e3, "k"), (1e6, "M"), (1e9, "B"), (1e12, "T"))
# Room for every digit of any float, which the default context does not have.
_DIGITS: Final = Context(prec=400)


def work_out(tree: Tree, values: Values) -> float | None:
    """Work out a metric from the sums of its columns; None if a part or the result is a gap."""
    if isinstance(tree, str):
        return values[tree]
    if not isinstance(tree, list):
        return tree
    symbol, left, right = tree
    x, y = work_out(left, values), work_out(right, values)
    if x is None or y is None or (symbol == "/" and y == 0):
        return None
    result = _APPLY[cast(str, symbol)](x, y)
    return result if math.isfinite(result) else None


def _number(tree: Tree, values: Values) -> float:
    """Work out a tree that has no gap: all its columns are summed and no divisor is zero."""
    return cast(float, work_out(tree, values))


def _months_earlier(span: Span, months: int) -> Span:
    """Move a span of whole months that many months earlier."""

    def earlier(day: date) -> date:
        year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
        return date(year, month + 1, 1)

    return earlier(span[0]), _month(earlier(span[1]))[1]


def windows(
    periods: list[Span], grain: str, span: Span | None, compare: str
) -> tuple[Span, Span] | None:
    """Find the two windows of dates to compare, as ``(before, after)``.

    Without a span, `after` is the last 28 days, the last 4 dates of a weekly table or the last 3
    periods of a monthly one, or half the table if that is shorter. A daily table ends a span
    that runs past its last day there, unless it would have had no rows on those days. In a
    daily table whole calendar months are compared with whole months: the ones before, if the
    table holds them, else the same number of days before; or the same ones a year earlier.

    None if `before` would start before the table does, if `span` overlaps no period of the
    table, or, in a weekly or monthly table, if `before` is not whole periods, as many as
    `after` holds. A daily table's `before` may start early if it reaches into the table and
    the days it misses fall on weekdays the table does not usually have rows on.
    """
    first, last = periods[0][0], periods[-1][1]
    if grain == "day":
        if span is not None and not first < span[0] <= last:
            return None  # no day is before it or in it; arithmetic could leave the calendar
        if span is None:
            days = min(28, ((last - first).days + 1) // 2)
            span = (last - timedelta(days - 1), last)
        start, end = span
        if last < end and not _no_rows_missing(periods, last + timedelta(1), end):
            span = start, end = start, last
        whole_months = start == _month(start)[0] and end == _month(end)[1]
        shift = end - start + timedelta(1)
        before = (start - shift, end - shift)
        if whole_months:
            months = _months_earlier(span, _months_apart(start, end) + 1)
            before = months if _holds(periods, months) else before
    else:
        if span is None:
            count = min(4 if grain == "week" else 3, len(periods) // 2)
            i, j = len(periods) - count, len(periods)
        else:
            overlapped = [k for k, (a, b) in enumerate(periods) if a <= span[1] and b >= span[0]]
            if not overlapped:
                return None
            i, j = overlapped[0], overlapped[-1] + 1
        start, end = span = (periods[i][0], periods[j - 1][1])
        whole_months = grain == "month"
        if compare == "previous" and i < j - i:
            return None
        before = (periods[i - (j - i)][0], periods[i - 1][1])
    if compare == "year":
        year = timedelta(364)
        before = _months_earlier(span, 12) if whole_months else (start - year, end - year)
    if grain == "day":
        fits = _holds(periods, before)
    else:
        # A year earlier can fall inside periods, as with a step of three weeks or five years.
        held = [(a, b) for a, b in periods if before[0] <= a and b <= before[1]]
        fits = len(held) == j - i and (held[0][0], held[-1][1]) == before
    return (before, span) if fits else None


def _holds(periods: list[Span], span: Span) -> bool:
    """Check that the table reaches back far enough to be summed over `span`."""
    first = periods[0][0]
    return span[0] >= first or (
        span[1] >= first and _no_rows_missing(periods, span[0], first - timedelta(1))
    )


def _no_rows_missing(periods: list[Span], start: date, end: date) -> bool:
    """Check that a daily table would have no row on any day from `start` to `end`."""
    _, used = _weekdays([day for day, _ in periods])
    # Seven days hold every weekday, so no more of them need a look.
    days = min((end - start).days + 1, 7)
    return all((start + timedelta(i)).weekday() not in used for i in range(days))


def _draws(count: int) -> list[defaultdict[str, float]]:
    """Make sets of positive numbers, one per column when first read, the same on every call."""
    numbers = random.Random(0)  # noqa: S311 - a fixed draw, nothing secret
    return [defaultdict(lambda: numbers.uniform(1, 100)) for _ in range(count)]


def _close(x: float | None, y: float | None) -> bool:
    return x is not None and y is not None and math.isclose(x, y, rel_tol=1e-9)


def _adds_up(tree: Tree) -> bool:
    """Whether the tree of a sum of two tables is the sum of the tree of each."""
    a, b = _draws(2)
    x, y = work_out(tree, a), work_out(tree, b)
    both = work_out(tree, {column: a[column] + b[column] for column in a})
    return x is not None and y is not None and _close(both, x + y)


def _fraction(tree: Tree) -> tuple[Tree, Tree]:
    """Rewrite a tree as one top over one bottom."""
    if not isinstance(tree, list):
        return tree, 1
    symbol, left, right = tree
    (top, bottom), (other_top, other_bottom) = _fraction(left), _fraction(right)
    if symbol == "*":
        return ["*", top, other_top], ["*", bottom, other_bottom]
    if symbol == "/":
        return ["*", top, other_bottom], ["*", bottom, other_top]
    crossed = [symbol, ["*", top, other_bottom], ["*", other_top, bottom]]
    return crossed, ["*", bottom, other_bottom]


def group_kind(tree: Tree) -> Literal["sum", "ratio"] | None:
    """How a breakout splits a metric: as a sum, or as a fraction of two sums; else None."""
    if _adds_up(tree):
        return "sum"
    return "ratio" if all(map(_adds_up, _fraction(tree))) else None


def _solve(rows: list[list[float]]) -> list[float] | None:
    """Solve linear equations, each row its coefficients then its result, by elimination."""
    for column in range(len(rows)):
        pivot = max(rows[column:], key=lambda row: abs(row[column]))
        if pivot[column] == 0:
            return None
        rows.remove(pivot)
        top = [x / pivot[column] for x in pivot]
        rows = [[x - row[column] * y for x, y in zip(row, top, strict=True)] for row in rows]
        rows.insert(column, top)
    return [row[-1] for row in rows]


def _signs(parent: Tree, drivers: Sequence[Tree], multiply: bool) -> tuple[int, ...] | None:
    """Find the 1 or -1 of each driver that makes them add, or multiply, to the parent."""
    rows = []  # what adds up: the values, or to multiply the logarithms of their sizes
    for values in _draws(len(drivers) + 2):
        found = [work_out(tree, values) for tree in (*drivers, parent)]
        row = [x for x in found if x is not None and (x != 0 or not multiply)]
        # Sizes alone do not tell a product from its negative.
        if len(row) < len(found) or (multiply and math.prod(math.copysign(1, x) for x in row) < 0):
            return None
        rows.append([math.log(abs(x)) for x in row] if multiply else row)
    signs = tuple(round(x) for x in _solve(rows[:-2]) or [0])
    fits = all(_close(math.fsum(map(operator.mul, signs, row)), row[-1]) for row in rows[-2:])
    return signs if fits and all(abs(sign) == 1 for sign in signs) else None


def driver_kind(
    parent: Tree, drivers: Sequence[Tree]
) -> tuple[Literal["add", "multiply", "parts"], tuple[int, ...]] | None:
    """How drivers combine to their parent, decided from the formulas alone.

    Gives the kind and a 1 or -1 for each driver: ``"add"`` or ``"multiply"`` if they fit
    exactly, ``"parts"`` if the parent and every driver add up across groups. None if they
    do not combine.
    """
    if signs := _signs(parent, drivers, multiply=False):
        return "add", signs
    if signs := _signs(parent, drivers, multiply=True):
        return "multiply", signs
    if all(map(_adds_up, (parent, *drivers))):
        return "parts", (1,) * len(drivers)
    return None


def driver_contributions(
    kind: Literal["add", "multiply", "parts"],
    signs: Sequence[int],
    parent: tuple[float | None, float | None],
    drivers: list[tuple[float | None, float | None]],
) -> list[float | None]:
    """How much of the parent's change each driver accounts for, in the parent's units.

    Values come as (before, after). None where it cannot be worked out; a part's gap counts
    as 0, as it adds nothing to the total. What parts leave over is not included.
    """
    before, after = parent
    if before is None or after is None:
        return [None] * len(drivers)
    if kind == "parts":
        return [(y or 0) - (x or 0) for x, y in drivers]
    if kind == "add":
        return [
            None if x is None or y is None else sign * (y - x)
            for sign, (x, y) in zip(signs, drivers, strict=True)
        ]
    numbers = (before, after, *itertools.chain(*drivers))
    logs = [math.log(x) for x in numbers if x is not None and x > 0]
    if len(logs) != len(numbers):
        return [None] * len(drivers)
    log_before, log_after, *logs = logs
    # The ratio of the differences is all rounding error when the parent barely moves.
    if math.isclose(before, after, rel_tol=1e-9):
        scale = (before + after) / 2
    else:
        scale = (after - before) / (log_after - log_before)
    return [
        sign * scale * (new - old)
        for sign, old, new in zip(signs, logs[::2], logs[1::2], strict=True)
    ]


def group_contributions(
    tree: Tree, total: tuple[Values, Values], groups: list[tuple[Values, Values]]
) -> list[float | None]:
    """How much of a metric's change each group of a breakout accounts for, in its units.

    Sums come as (before, after); a gap counts as nothing summed. All None if the metric is a
    gap before or after. None for a group of a sum that has no result of its own, as when its
    formula divides by a column the group has nothing of.
    """
    before, after = (work_out(tree, values) for values in total)
    if before is None or after is None:
        return [None] * len(groups)
    filled: list[list[Values]] = [
        [{column: value or 0 for column, value in side.items()} for side in group]
        for group in groups
    ]
    if group_kind(tree) == "sum":
        pairs = [[work_out(tree, values) for values in group] for group in filled]
        return [None if old is None or new is None else new - old for old, new in pairs]
    top, bottom = _fraction(tree)
    over = [_number(bottom, values) for values in total]
    middle = (before + after) / 2
    found: list[float | None] = []
    for group in filled:
        (n0, d0), (n1, d1) = (
            (_number(top, values) / whole, _number(bottom, values) / whole)
            for values, whole in zip(group, over, strict=True)
        )
        found.append((n1 - n0) - middle * (d1 - d0))
    return found


def _fixed(value: float, digits: int) -> str:
    """`value` to that many decimals, ties away from zero, as `toFixed` writes it."""
    step = Decimal(1).scaleb(-digits)
    return f"{Decimal(value).quantize(step, ROUND_HALF_UP, _DIGITS):f}"


def _two_digits(value: float) -> str:
    """`value` to two significant digits, as `toLocaleString` writes a small number."""
    # The browser rounds the shortest decimal that reads back as the float, not its exact value.
    number = Decimal(repr(value))
    step = Decimal(1).scaleb(number.adjusted() - 1)
    return f"{number.quantize(step, ROUND_HALF_UP).normalize():f}"


def format_value(value: float | None, format: str) -> str:
    """Write a value short, as the browser does; one that is not zero never reads as zero."""
    if value is None:
        return "–"
    if abs(value) < 1e-12:  # what is left of a difference that is really zero
        value = 0
    if format == "percent":
        percent = value * 100
        small = percent != 0 and abs(percent) < 0.05
        return (_two_digits(percent) if small else _fixed(percent, 1)) + "%"
    sign = "-" if value < 0 else ""
    money = "$" if format == "currency" else ""
    size = abs(value)
    if 0 < size < (0.01 if money else 1):
        return sign + money + _two_digits(size)
    # The first unit that the value, once rounded, stays under 1000 of: 999,960 is 1.0M.
    for unit, suffix in _UNITS:  # noqa: B007 - the last suffix is used after the loop
        if unit > 1:
            digits = 1
        elif money:
            digits = 2
        else:
            digits = 1 if size < 10 and size % 1 else 0
        text = _fixed(size / unit, digits)
        if float(text) < 1000:
            break
    return sign + money + text + suffix


def format_contribution(value: float, format: str) -> str:
    """Write a contribution to a change, with its sign unless it reads as zero.

    A percent contribution is a change in points: a fraction of 0.0051 reads as "+0.51 pt".
    """
    if format == "percent":
        text = _fixed(abs(value) * 100, 2) + " pt"
    else:
        text = format_value(abs(value), format)
    if not any(digit in text for digit in "123456789"):
        return text
    return ("+" if value > 0 else "-") + text
