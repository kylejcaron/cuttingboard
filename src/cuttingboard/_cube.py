"""A long table of measures by date and breakout, summed to any cut of the breakouts."""

from __future__ import annotations

import calendar
import itertools
import math
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any, Final

import narwhals as nw

_MISSING: Final = "(missing)"
_BREAKOUT_TYPES: Final = (nw.String, nw.Categorical, nw.Enum, nw.Boolean)


def _week(day: date) -> tuple[date, date]:
    start = day - timedelta(day.weekday())
    return start, start + timedelta(6)


def _month(day: date) -> tuple[date, date]:
    return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _date(value: object, column: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ValueError(
            f"column {column!r} must hold dates, timestamps or text that starts YYYY-MM-DD; "
            f"got {value!r}"
        ) from None


def _period_labels(days: list[date]) -> dict[str, dict[date, str | None]]:
    """For each grain on offer, the period each date is drawn in; None leaves the date out.

    Parameters
    ----------
    days
        The distinct dates of the table, in order.
    """
    months = {(day.year, day.month) for day in days}
    if len(days) > 1 and len(months) == len(days):
        return {"month": {day: day.replace(day=1).isoformat() for day in days}}
    if len(days) > 1 and all((day - days[0]).days % 7 == 0 for day in days):
        return {"week": {day: day.isoformat() for day in days}}

    grains: dict[str, dict[date, str | None]] = {"day": {day: day.isoformat() for day in days}}
    first, last = days[0], days[-1]
    weekdays = {day.weekday() for day in days}
    for grain, period in (("week", _week), ("month", _month)):
        labels: dict[date, str | None] = {}
        whole: dict[date, str | None] = {}
        for day in days:
            start, end = period(day)
            if start not in whole:
                # Partial if the table stops short of a day it would have had a row for.
                short = any(
                    other.weekday() in weekdays and not first <= other <= last
                    for other in (start + timedelta(i) for i in range((end - start).days + 1))
                )
                whole[start] = None if short else start.isoformat()
            labels[day] = whole[start]
        if sum(label is not None for label in whole.values()) >= 2:
            grains[grain] = labels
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
        The first and last date of the table.
    """

    def __init__(
        self,
        data: Any,
        *,
        time: str,
        breakouts: Sequence[str] | None,
        components: Sequence[str],
    ) -> None:
        table = nw.from_native(data, eager_only=True)
        self._components = list(dict.fromkeys(components))
        if breakouts is None:
            names = [
                name
                for name, dtype in table.schema.items()
                if name != time
                and name not in self._components
                and isinstance(dtype, _BREAKOUT_TYPES)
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
        labels = _period_labels(distinct)
        self.grains = list(labels)
        self.dates = [distinct[0].isoformat(), distinct[-1].isoformat()]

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
                grain, [label[days[stamp]] for stamp in stamps], nw.String, backend=backend
            )
            for grain, label in labels.items()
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
            raise ValueError(f"the table has no column {missing}; it has {table.columns}")
        if "measures" in breakouts:
            raise ValueError(
                "a breakout cannot be named 'measures': rename the column or leave it "
                "out of `breakouts=`"
            )
        if len(table) == 0:
            raise ValueError("the table has no rows")
        text = [name for name in self._components if not table.schema[name].is_numeric()]
        if text:
            raise ValueError(f"measure columns must hold numbers; {text} do not")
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
            ``{by, columns, grains}``, where each grain holds its ``dates`` and one
            series of values per combination of the `by` breakouts and their totals.
            None in a key means summed over that breakout; None as a value is a gap.
        """
        placed = [(i, name) for i, name in enumerate(self.breakouts) if name in by]
        ranks = [
            {value: rank for rank, value in enumerate(self.breakouts[name])} for _, name in placed
        ]
        indices = [self._components.index(column) for column in columns]
        aggregates = [nw.col(f"{p}{j}").sum() for p in "mn" for j in indices]
        subsets = [
            subset
            for size in range(len(placed) + 1)
            for subset in itertools.combinations(range(len(placed)), size)
        ]

        # The first grain holds every row, so it names the series of the coarser ones.
        keys: list[tuple[str | None, ...]] = []
        grains = {}
        for grain in self.grains:
            rows = self._frame.filter(~nw.col(grain).is_null()) if grains else self._frame
            dates = sorted(set(rows[grain].to_list()))
            position = {day: i for i, day in enumerate(dates)}
            series: dict[tuple[str | None, ...], list[list[float | None]]] = {
                key: [[None] * len(dates) for _ in indices] for key in keys
            }
            for subset in subsets:
                names = [f"b{placed[p][0]}" for p in subset]
                summed = rows.group_by([grain, *names]).agg(*aggregates)
                lists = [
                    summed[name].to_list()
                    for name in (grain, *names, *(f"{p}{j}" for p in "mn" for j in indices))
                ]
                for row in zip(*lists, strict=True):
                    key: list[str | None] = [None] * len(placed)
                    for p, value in zip(subset, row[1 : 1 + len(subset)], strict=True):
                        key[p] = value
                    values = series.get(tuple(key))
                    if values is None:
                        values = series[tuple(key)] = [[None] * len(dates) for _ in indices]
                    day = position[row[0]]
                    numbers = row[1 + len(subset) :]
                    for j, column in enumerate(values):
                        total, count = numbers[j], numbers[len(indices) + j]
                        if count and math.isfinite(total):
                            column[day] = total
            if not keys:
                keys = sorted(
                    series,
                    key=lambda key: (
                        sum(value is not None for value in key),
                        [(p, ranks[p][value]) for p, value in enumerate(key) if value is not None],
                    ),
                )
            grains[grain] = {
                "dates": dates,
                "series": [
                    {"key": list(key), "values": dict(zip(columns, series[key], strict=True))}
                    for key in keys
                ],
            }
        return {"by": [name for _, name in placed], "columns": list(columns), "grains": grains}
