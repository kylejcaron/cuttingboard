"""A long table of measures by date and breakout, summed to any cut of the breakouts."""

from __future__ import annotations

import calendar
import itertools
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Final, NamedTuple

import narwhals as nw

_MISSING: Final = "(missing)"
_BREAKOUT_TYPES: Final = (nw.String, nw.Categorical, nw.Enum, nw.Boolean)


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


class _Grain(NamedTuple):
    """One grain on offer: its periods, and the period each date of the table falls in."""

    labels: Mapping[date, str]
    """Date to its period: its first day (a weekly table: the date)."""
    periods: dict[str, str]
    """Period to its last day (itself in a weekly table), in order, with or without rows."""
    whole: frozenset[str]
    """The periods the table does not stop short of at either end; the others are incomplete."""


def _months_apart(first: date, last: date) -> int:
    return (last.year - first.year) * 12 + last.month - first.month


def _grains(days: list[date]) -> dict[str, _Grain]:
    """Find the grains on offer for the distinct dates of a table, given in order."""
    first, last = days[0], days[-1]
    # Two days or two weekly dates can also sit in different months, but closer together.
    if len(days) > 1 and all(
        _months_apart(a, b) and (b - a).days >= 28 for a, b in itertools.pairwise(days)
    ):
        step = math.gcd(*(_months_apart(first, day) for day in days))
        labels = {day: day.replace(day=1).isoformat() for day in days}
        periods = {}
        for months in range(0, _months_apart(first, last) + 1, step):
            year, month = divmod(first.month - 1 + months, 12)
            start, end = _month(date(first.year + year, month + 1, 1))
            periods[start.isoformat()] = end.isoformat()
        return {"month": _Grain(labels, periods, frozenset(periods))}

    step = math.gcd(*((day - first).days for day in days)) or 1
    steps = [first + timedelta(i) for i in range(0, (last - first).days + 1, step)]
    if len(days) > 1 and step % 7 == 0:
        dates = {day: day.isoformat() for day in steps}
        return {
            "week": _Grain(
                {day: dates[day] for day in days},
                {d: d for d in dates.values()},
                frozenset(dates.values()),
            )
        }

    # A day with no rows is missing only on a weekday that has rows in half the weeks with any.
    used = Counter(day.weekday() for day in days)
    weeks = len({_week(day)[0] for day in days})
    usual = {weekday for weekday, count in used.items() if 2 * count >= weeks}
    present = set(days)
    dates = [day.isoformat() for day in steps if day in present or day.weekday() in usual]
    expected = usual or set(used)
    grains = {
        "day": _Grain(
            {day: day.isoformat() for day in days},
            {day: day for day in dates},
            frozenset(dates),
        )
    }
    for grain, period in (("week", _week), ("month", _month)):
        periods, whole = {}, set()
        start, end = period(first)
        while start <= last:
            periods[start.isoformat()] = end.isoformat()
            # Cut short if the table stops short of a day it would have had a row for.
            short = any(
                other.weekday() in expected and not first <= other <= last
                for other in (start + timedelta(i) for i in range((end - start).days + 1))
            )
            if not short:
                whole.add(start.isoformat())
            start, end = period(end + timedelta(1))
        if len(whole) >= 2:
            labels = {day: period(day)[0].isoformat() for day in days}
            grains[grain] = _Grain(labels, periods, frozenset(whole))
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
        column that is neither the date nor a measure. One name may be given as text.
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
    """

    def __init__(
        self,
        data: Any,
        *,
        time: str,
        breakouts: str | Sequence[str] | None,
        components: Sequence[str],
    ) -> None:
        try:
            table = nw.from_native(data, eager_only=True)
        except TypeError:
            raise ValueError(
                f"data must be a pandas, polars or pyarrow table; got {type(data).__name__}"
            ) from None
        self._components = list(dict.fromkeys(components))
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
        elif isinstance(breakouts, str):
            names = [breakouts]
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
        grains = _grains(distinct)
        self.grains = list(grains)
        self._periods = {grain: found.periods for grain, found in grains.items()}
        self._whole = {grain: found.whole for grain, found in grains.items()}
        own = self._periods[self.grains[0]]
        self.dates = [next(iter(own)), next(reversed(own.values()))]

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
        periods = [
            nw.new_series(
                grain, [found.labels[days[stamp]] for stamp in stamps], nw.String, backend=backend
            )
            for grain, found in grains.items()
        ]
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

        # Every grain holds every row, so the first grain's series are the series of all.
        keys: list[tuple[str | None, ...]] = []
        grains = {}
        for grain in self.grains:
            dates = list(self._periods[grain])
            position = {day: i for i, day in enumerate(dates)}
            series: dict[tuple[str | None, ...], list[list[float | None]]] = {
                key: [[None] * len(dates) for _ in indices] for key in keys
            }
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
                        total, count = numbers[j], numbers[len(indices) + j]
                        if count and math.isfinite(total):
                            column[day] = total
            if not keys:
                keys = sorted(series, key=repr)
            grains[grain] = {
                "dates": dates,
                "ends": list(self._periods[grain].values()),
                "whole": [day in self._whole[grain] for day in dates],
                "series": [
                    {"key": list(key), "values": dict(zip(columns, series[key], strict=True))}
                    for key in keys
                ],
            }
        placed = [name for name in self.breakouts if name in by]
        return {"by": placed, "columns": list(columns), "grains": grains}
