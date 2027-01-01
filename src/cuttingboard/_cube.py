"""A long table of measures by date and breakout, summed to any cut of the breakouts."""

from __future__ import annotations

import calendar
import itertools
import math
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Final

import narwhals as nw

_MISSING: Final = "(missing)"
_BREAKOUT_TYPES: Final = (nw.String, nw.Categorical, nw.Enum, nw.Boolean)

type Span = tuple[date, date]  # first and last day, both included


def _week(day: date) -> tuple[date, date]:
    start = day - timedelta(day.weekday())
    return start, start + timedelta(6)


def _month(day: date) -> tuple[date, date]:
    return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _is_yes_no(column: nw.Series) -> bool:
    """Whether a column of Python objects holds only True, False and nulls."""
    values = column.drop_nulls().to_list()
    return bool(values) and all(isinstance(value, bool) for value in values)


def _date(value: object, column: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ValueError(
            f"column {column!r} must hold dates, timestamps or text that starts YYYY-MM-DD; "
            f"got {value!r}"
        ) from None


def _total(total: float, count: int) -> float | None:
    """Give a sum as it is shown: a gap (None) if nothing went into it or it is not finite."""
    return total if count and math.isfinite(total) else None


def _months_apart(first: date, last: date) -> int:
    return (last.year - first.year) * 12 + last.month - first.month


def _spans(period: Callable[[date], tuple[date, date]], first: date, last: date) -> list:
    """Every week or month from `first` to `last`, as its first and last day."""
    spans = [period(first)]
    while spans[-1][1] < last:
        spans.append(period(spans[-1][1] + timedelta(1)))
    return spans


def _weekdays(days: list[date]) -> tuple[set[int], set[int]]:
    """Find the weekdays with rows in half the weeks that have any, and those to expect rows on.

    The second set is the first, or every weekday used if none is that common.
    """
    used = Counter(day.weekday() for day in days)
    weeks = len({_week(day)[0] for day in days})
    usual = {weekday for weekday, count in used.items() if 2 * count >= weeks}
    return usual, usual or set(used)


def _grains(days: list[date]) -> dict[str, dict[str, tuple[str, bool]]]:
    """Find the grains on offer for the distinct dates of a table, given in order.

    Each grain maps the first day of every period, with or without rows, to its last day
    (itself in a weekly table) and whether it is whole: the table does not stop short of it.
    """
    first, last = days[0], days[-1]
    # Two days or two weekly dates can also sit in different months, but closer together.
    if len(days) > 1 and all(
        _months_apart(a, b) and (b - a).days >= 28 for a, b in itertools.pairwise(days)
    ):
        step = math.gcd(*(_months_apart(first, day) for day in days))
        months = _spans(_month, first, last)[::step]
        return {"month": {str(start): (str(end), True) for start, end in months}}

    step = math.gcd(*((day - first).days for day in days)) or 1
    steps = [first + timedelta(i) for i in range(0, (last - first).days + 1, step)]
    if len(days) > 1 and step % 7 == 0:
        return {"week": {str(day): (str(day), True) for day in steps}}

    # A day with no rows is missing only on a weekday that has rows in half the weeks with any.
    usual, expected = _weekdays(days)
    present = set(days)
    drawn = [str(day) for day in steps if day in present or day.weekday() in usual]
    grains = {"day": {day: (day, True) for day in drawn}}
    for grain, period in (("week", _week), ("month", _month)):
        periods = {}
        for start, end in _spans(period, first, last):
            # Cut short if the table stops short of a day it would have had a row for.
            short = any(
                day.weekday() in expected and not first <= day <= last
                for day in (start + timedelta(i) for i in range((end - start).days + 1))
            )
            periods[str(start)] = (str(end), not short)
        if sum(whole for _, whole in periods.values()) >= 2:
            grains[grain] = periods
    return grains


class Cube:
    """A table reduced once to sums by date and breakouts.

    Parameters
    ----------
    data
        A pandas, polars or pyarrow table with one column per date, breakout and measure.
    time
        The date column.
    breakouts
        The dimension columns on offer. None takes every text, category and yes/no
        column that is neither the date nor a measure.
    components
        The measure columns to sum. The first one orders the breakout values.

    Attributes
    ----------
    breakouts
        Each breakout with its values as text, largest first.
    grains
        The grains on offer, finest first.
    dates
        The first and last day covered at the table's own grain: whole months for a
        monthly table, else its first and last date.
    periods
        The table's own periods, in order, each as its first and last day. A weekly
        table's period is its own date, first and last alike.
    """

    def __init__(
        self,
        data: Any,
        *,
        time: str,
        breakouts: Sequence[str] | None,
        components: Sequence[str],
    ) -> None:
        try:
            table = nw.from_native(data, eager_only=True)
        except TypeError:
            raise ValueError(
                f"data must be a pandas, polars or pyarrow table; got {type(data).__name__}"
            ) from None
        self._components = list(components)
        if breakouts is None:
            names = [
                name
                for name, dtype in table.schema.items()
                if name != time
                and name not in self._components
                and (
                    isinstance(dtype, _BREAKOUT_TYPES)
                    or (dtype == nw.Object and _is_yes_no(table[name]))
                )
            ]
        else:
            names = list(dict.fromkeys(breakouts))
        self._check(table, time, names)

        dimensions = [f"b{i}" for i in range(len(names))]
        measures = range(len(self._components))
        frame = (
            table.select(
                nw.col(time).alias("t"),
                *[nw.col(name).alias(f"b{i}") for i, name in enumerate(names)],
                *[
                    nw.col(name).cast(nw.Float64).fill_nan(None).alias(f"m{j}")
                    for j, name in enumerate(self._components)
                ],
            )
            .group_by(["t", *dimensions])
            .agg(
                *[nw.col(f"m{j}").sum() for j in measures],
                *[nw.col(f"m{j}").count().alias(f"n{j}") for j in measures],
            )
        )
        backend = nw.get_native_namespace(frame)

        stamps = frame["t"].to_list()
        days = {stamp: _date(stamp, time) for stamp in set(stamps)}
        distinct = sorted(set(days.values()))
        # A week or month around a date this late would end after the last date Python has.
        if distinct[-1] > date.max - timedelta(31):
            raise ValueError(
                f"column {time!r} has a date too far out to work with: {distinct[-1]}"
            )
        self._periods = _grains(distinct)
        self.grains = list(self._periods)
        own = self._periods[self.grains[0]]
        self.dates = [next(iter(own)), next(reversed(own.values()))[0]]
        self.periods: list[Span] = [
            (date.fromisoformat(start), date.fromisoformat(end)) for start, (end, _) in own.items()
        ]

        text = [
            nw.new_series(
                column,
                [
                    _MISSING if null else str(value)
                    for value, null in zip(
                        frame[column].to_list(), frame[column].is_null().to_list(), strict=True
                    )
                ],
                nw.String,
                backend=backend,
            )
            for column in dimensions
        ]
        periods = []
        for grain, found in self._periods.items():
            starts = list(found)
            # A date falls in the last period that starts on or before it.
            labels = {t: starts[bisect_right(starts, str(day)) - 1] for t, day in days.items()}
            periods.append(
                nw.new_series(grain, [labels[t] for t in stamps], nw.String, backend=backend)
            )
        self._frame = frame.with_columns(*text, *periods)

        self.breakouts: dict[str, list[str]] = {}
        for name, column in zip(names, dimensions, strict=True):
            totals = self._frame.group_by(column).agg(nw.col("m0").sum())
            size = {
                value: total if total is not None and math.isfinite(total) else 0
                for value, total in zip(
                    totals[column].to_list(), totals["m0"].to_list(), strict=True
                )
            }
            self.breakouts[name] = sorted(size, key=lambda value: (-size[value], value))

    def _check(self, table: nw.DataFrame, time: str, breakouts: list[str]) -> None:
        """Refuse a table that cannot be summed, naming what is wrong."""
        wanted = dict.fromkeys([time, *breakouts, *self._components])
        missing = [name for name in wanted if name not in table.columns]
        if missing:
            index = nw.maybe_get_index(table)
            hint = (
                f"; {time!r} is the index: call reset_index() first"
                if index is not None and time in missing and time in index.names
                else ""
            )
            raise ValueError(f"the table has no column {missing}; it has {table.columns}{hint}")
        if "measures" in breakouts:
            raise ValueError(
                "a breakout cannot be named 'measures': rename the column or leave it "
                "out of `breakouts=`"
            )
        if len(table) == 0:
            raise ValueError("the table has no rows")
        wrong = [
            f"{name!r} is {table.schema[name]}"
            for name in self._components
            if not table.schema[name].is_numeric()
        ]
        if wrong:
            raise ValueError(
                f"measure columns must hold numbers; {', '.join(wrong)}: cast to a number first"
            )
        if table[time].is_null().any():
            raise ValueError(f"column {time!r} has rows with no date")

    def view(self, by: Sequence[str], columns: Sequence[str]) -> dict[str, Any]:
        """Sum the table to the given breakouts, at every grain.

        Parameters
        ----------
        by
            Breakouts to keep apart, in any order.
        columns
            Measure columns to send.

        Returns
        -------
        dict
            ``{by, columns, grains}``, where each grain holds the first and last day of
            its periods as ``dates`` and ``ends``
            (both the table's own dates for a weekly table), ``whole`` for each period
            (False where the table stops short of it), and one
            series of values per combination of the `by` breakouts and their totals.
            None in a key means summed over that breakout; None as a value is a gap.
        """
        names = [f"b{i}" for i, name in enumerate(self.breakouts) if name in by]
        indices = [self._components.index(column) for column in columns]
        sums = [f"{p}{j}" for p in "mn" for j in indices]
        subsets = [
            subset
            for size in range(len(names) + 1)
            for subset in itertools.combinations(names, size)
        ]

        grains = {}
        for grain in self.grains:
            dates = list(self._periods[grain])
            position = {day: i for i, day in enumerate(dates)}
            series: dict[tuple[str | None, ...], list[list[float | None]]] = {}
            for subset in subsets:
                summed = self._frame.group_by([grain, *subset]).agg(nw.col(*sums).sum())
                lists = [
                    summed[name].to_list() if name in summed.columns else [None] * len(summed)
                    for name in (grain, *names, *sums)
                ]
                for row in zip(*lists, strict=True):
                    key = row[1 : 1 + len(names)]
                    if key not in series:
                        series[key] = [[None] * len(dates) for _ in indices]
                    day = position[row[0]]
                    numbers = row[1 + len(names) :]
                    for j, column in enumerate(series[key]):
                        column[day] = _total(numbers[j], numbers[len(indices) + j])
            grains[grain] = {
                "dates": dates,
                "ends": [end for end, _ in self._periods[grain].values()],
                "whole": [whole for _, whole in self._periods[grain].values()],
                "series": [
                    {"key": list(key), "values": dict(zip(columns, series[key], strict=True))}
                    for key in sorted(series, key=repr)
                ],
            }
        placed = [name for name in self.breakouts if name in by]
        return {"by": placed, "columns": list(columns), "grains": grains}

    def branch(
        self, columns: Sequence[str], where: Mapping[str, str], by: str | None
    ) -> dict[str | None, dict[str, list[float | None]]]:
        """Sum the rows with the given breakout values, at the table's own grain.

        Parameters
        ----------
        columns
            Measure columns to sum.
        where
            The value each of these breakouts must have, as text, as `breakouts` lists it.
        by
            A breakout whose values are kept apart, or None to sum them all.

        Returns
        -------
        dict
            For each value of `by` that has rows, or for None without `by`, one list per
            column with one sum for each of `periods`. None as a sum is a gap.
        """
        codes = {name: f"b{i}" for i, name in enumerate(self.breakouts)}
        indices = [self._components.index(column) for column in columns]
        grain = self.grains[0]
        position = {day: i for i, day in enumerate(self._periods[grain])}
        frame = self._frame
        if where:
            frame = frame.filter(*[nw.col(codes[name]) == value for name, value in where.items()])
        keys = [grain] if by is None else [grain, codes[by]]
        sums = [f"{p}{j}" for p in "mn" for j in indices]
        summed = frame.group_by(keys).agg(nw.col(*sums).sum())

        def gaps() -> dict[str, list[float | None]]:
            return {column: [None] * len(position) for column in columns}

        found: dict[str | None, dict[str, list[float | None]]] = {}
        if by is None:
            found[None] = gaps()
        for row in zip(*[summed[name].to_list() for name in (*keys, *sums)], strict=True):
            value = None if by is None else row[1]
            if value not in found:
                found[value] = gaps()
            day = position[row[0]]
            numbers = row[len(keys) :]
            for j, column in enumerate(columns):
                found[value][column][day] = _total(numbers[j], numbers[len(indices) + j])
        return found
