"""A metric tree: the drivers and groups that moved a metric, drawn as cards joined by wires."""

from __future__ import annotations

import hashlib
import html
import json
import math
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from typing import Any, Final, Literal

import traitlets
from coeftable.cards import Card, CardAppearance, TextBlock, Trend
from coeftable.cards import Metric as Headline
from coeftable.format import Currency, Number, Percent
from coeftable.graph import Graph, LayeredDag, Wire
from coeftable.theme import Theme

from cuttingboard._contribution import (
    Values,
    driver_contributions,
    driver_kind,
    format_contribution,
    format_value,
    group_contributions,
    group_kind,
    windows,
    work_out,
)
from cuttingboard._cube import Cube, Span
from cuttingboard._metric import Metric
from cuttingboard._widget import _day, _is_range, _label, _listed, _metric_list, _options

THEME: Final = Theme(
    text="light-dark(#1f2328, #e6edf3)",
    muted="light-dark(#6e7781, #7d8590)",
    axis="light-dark(#57606a, #8b949e)",
    neutral="light-dark(#57606a, #8b949e)",
    surface="light-dark(#ffffff, #0d1117)",
    rule="light-dark(#d0d7de, #30363d)",
)
# Breakout values drawn beside the chosen one; the rest are summed as "Other".
_TOP: Final = 5
# Daily series longer than this are binned by week, so the trend stays legible.
_LONG: Final = 60
_BIN: Final = 7
_CARD_WIDTH: Final = 190
_GAP_TEXT: Final = "–"
_COMPARE: Final = ("previous", "year")
_MONTHS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
_HEADLINE: Final[dict[str, Any]] = {
    "currency": Currency(compact=True),
    "percent": Percent(decimals=1, scale=100, signed=False),
    "number": Number(compact=True),
}

type Pile = dict[str, list[float | None]]  # column -> one sum per period; None is a gap


@dataclass(frozen=True)
class _Drivers:
    names: list[str]
    kind: Literal["add", "multiply", "parts"]
    signs: tuple[int, ...]


@dataclass(frozen=True)
class _Table:
    cube: Cube
    measures: dict[str, Metric]
    drivers: dict[str, _Drivers]
    columns: list[str]
    labels: dict[str, str]
    first: str


@dataclass(frozen=True)
class _Step:
    split: str  # "drivers" or a breakout name
    chosen: str | None  # the driver or value the path follows; None if the path stops here


@dataclass(frozen=True)
class _Plan:
    metric: str
    steps: list[_Step]
    before: Span
    after: Span


@dataclass(frozen=True)
class _Frame:
    before: list[int]
    after: list[int]
    groups: list[list[int]]  # the periods each point of a trend sums
    size: int


@dataclass
class _Card:
    path: list[str] | None  # None for "Other" and "Unattributed", which the path cannot follow
    label: str
    key: str | None  # the driver name or breakout value that leads here
    metric: Metric
    where: dict[str, str]
    pile: Pile
    figure: Callable[[Values], float | None]
    parent: int | None
    before: float | None = None
    after: float | None = None
    contribution: float | None = None
    series: list[float | None] = field(default_factory=list)
    chosen: bool = False
    dimmed: bool = False

    @property
    def change(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        return self.after - self.before

    def row(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "label": self.label,
            "before": self.before,
            "after": self.after,
            "change": self.change,
            "contribution": self.contribution,
        }


def _table(
    data: Any,
    metrics: list[Metric],
    drivers: Mapping[str, Sequence[str]],
    time: str,
    breakouts: Sequence[str] | None,
    labels: Mapping[str, str],
) -> _Table:
    components = list(dict.fromkeys(column for metric in metrics for column in metric.components))
    cube = Cube(data, time=time, breakouts=breakouts, components=components)
    if len(cube.periods) < 2:
        raise ValueError("the table needs at least two periods to compare")
    if "drivers" in cube.breakouts:
        raise ValueError(
            "'drivers' is reserved for splitting a metric by its drivers; rename the column"
        )
    measures = {metric.name: metric for metric in metrics}
    for column in components:
        measures.setdefault(column, Metric(column))
    found: dict[str, _Drivers] = {}
    for name, names in drivers.items():
        if name not in measures:
            raise ValueError(f"drivers names {name!r}, which is not a metric or column")
        for driver in names:
            if driver not in measures:
                raise ValueError(
                    f"{driver!r} is not a metric or column: {_options(list(measures))}"
                )
        combined = driver_kind(measures[name].tree, [measures[d].tree for d in names])
        if combined is None:
            message = (
                f"drivers of {name!r} do not combine to it: adding or multiplying "
                f"{_options(list(names))} does not give {name!r}"
            )
            ratios = [d for d in names if group_kind(measures[d].tree) == "ratio"]
            if ratios:
                message += f"; {ratios[0]!r} is a ratio, and a ratio cannot be a part of a total"
            raise ValueError(message)
        kind, signs = combined
        found[name] = _Drivers(list(names), kind, signs)
    return _Table(cube, measures, found, components, dict(labels), metrics[0].name)


def _check_metric(table: _Table, metric: str) -> None:
    if metric not in table.measures:
        raise ValueError(f"metric must be one of {_options(list(table.measures))}; got {metric!r}")


def _default_path(table: _Table, metric: str) -> list[str]:
    if metric in table.drivers:
        return ["drivers"]
    if group_kind(table.measures[metric].tree) and table.cube.breakouts:
        return [next(iter(table.cube.breakouts))]
    return []


def _steps(path: Sequence[str], metric: str, table: _Table) -> list[_Step]:
    steps: list[_Step] = []
    tokens = list(path)
    current, used = metric, set()
    while tokens:
        word = tokens.pop(0)
        if word == "drivers":
            if steps:
                raise ValueError("'drivers' can only be the first step of a path")
            if metric not in table.drivers:
                raise ValueError(
                    f"metric {metric!r} has no drivers, so the path cannot start with 'drivers'"
                )
            chosen = None
            if tokens:
                chosen = tokens.pop(0)
                names = table.drivers[metric].names
                if chosen not in names:
                    raise ValueError(
                        f"{chosen!r} is not a driver of {metric!r}: {_options(names)}"
                    )
                current = chosen
            if chosen is None and tokens:
                raise ValueError(
                    f"'drivers' has no driver name, so the path cannot go on to {tokens[0]!r}"
                )
            steps.append(_Step("drivers", chosen))
            continue
        if word not in table.cube.breakouts:
            raise ValueError(f"{word!r} is not a breakout: {_options(list(table.cube.breakouts))}")
        if word in used:
            raise ValueError(f"breakout {word!r} is repeated on the path; each can split once")
        if group_kind(table.measures[current].tree) is None:
            raise ValueError(
                f"{current!r} cannot be split by a breakout: "
                "it neither adds up across groups nor is a ratio"
            )
        chosen = None
        if tokens and tokens[0] not in table.cube.breakouts:
            chosen = tokens.pop(0)
            values = table.cube.breakouts[word]
            if chosen not in values:
                raise ValueError(f"{chosen!r} is not a value of {word!r}: {_options(values)}")
        if chosen is None and tokens:
            raise ValueError(f"{word!r} has no value, so the path cannot go on to {tokens[0]!r}")
        steps.append(_Step(word, chosen))
        used.add(word)
    return steps


def _check_compare(compare: str) -> None:
    if compare not in _COMPARE:
        raise ValueError(f"compare must be 'previous' or 'year'; got {compare!r}")


def _check_range(span: list[str]) -> None:
    if span and not _is_range(span):
        raise ValueError(f"date_range must be [] or a start and an end date; got {span!r}")


def _overlaps(table: _Table, span: list[str]) -> bool:
    first, last = table.cube.dates
    return span[0] <= last and span[1] >= first


def _check_span(table: _Table, span: list[str]) -> None:
    _check_range(span)
    if span and not _overlaps(table, span):
        first, last = table.cube.dates
        raise ValueError(
            f"date_range must overlap the table's dates, {first} to {last}; got {span!r}"
        )


def _windows(table: _Table, span: list[str], compare: str) -> tuple[Span, Span] | None:
    chosen = (date.fromisoformat(span[0]), date.fromisoformat(span[1])) if span else None
    return windows(table.cube.periods, table.cube.grains[0], chosen, compare)


def _windows_or_raise(table: _Table, span: list[str], compare: str) -> tuple[Span, Span]:
    _check_span(table, span)
    found = _windows(table, span, compare)
    if found is None:
        if span:
            raise ValueError(f"date_range={span!r} has no window of the same length before it")
        raise ValueError(
            f"compare={compare!r} has no window of the same length before the default range"
        )
    return found


def _fall_back(table: _Table, span: list[str], compare: str) -> tuple[list[str], str]:
    """Drop a date range or comparison that the table cannot make, with a warning."""
    _check_compare(compare)
    _check_range(span)
    if span and (not _overlaps(table, span) or _windows(table, span, compare) is None):
        warnings.warn(
            f"date_range={span!r} is outside the table or has no window of the same length "
            "before it, so the default range is used",
            UserWarning,
            stacklevel=3,
        )
        span = []
    if compare == "year" and _windows(table, span, compare) is None:
        warnings.warn(
            "compare='year' has no window a year before this one in the table, "
            "so 'previous' is used",
            UserWarning,
            stacklevel=3,
        )
        compare = "previous"
    return span, compare


def check_tree_settings(settings: Mapping[str, Any], table: _Table) -> _Plan:
    """Check the settings of a metric tree together and work out the path they draw.

    Parameters
    ----------
    settings
        The metric, path, date range and comparison; a date range of ``[]`` is the default.
    table
        What the data offers, as the constructor built it.

    Returns
    -------
    _Plan
        The steps of the path, and the two windows compared.

    Raises
    ------
    ValueError
        Naming the setting that cannot be drawn and what would work.
    """
    _check_metric(table, settings["metric"])
    before, after = _windows_or_raise(table, settings["date_range"], settings["compare"])
    return _Plan(
        settings["metric"], _steps(settings["path"], settings["metric"], table), before, after
    )


def _within(periods: list[Span], span: Span) -> list[int]:
    return [k for k, (first, last) in enumerate(periods) if first >= span[0] and last <= span[1]]


def _frame(periods: list[Span], grain: str, plan: _Plan) -> _Frame:
    inside = _within(periods, (plan.before[0], plan.after[1]))
    groups = [[k] for k in inside]
    if grain == "day" and len(inside) > _LONG:
        end = plan.after[1]
        weeks: dict[int, list[int]] = {}
        for k in inside:
            weeks.setdefault((end - periods[k][0]).days // _BIN, []).append(k)
        groups = [weeks[week] for week in sorted(weeks, reverse=True)]
        if len(groups[0]) < _BIN:
            groups = groups[1:]
    return _Frame(
        before=_within(periods, plan.before),
        after=_within(periods, plan.after),
        groups=groups,
        size=len(periods),
    )


def _total(numbers: Sequence[float | None]) -> float | None:
    found = [number for number in numbers if number is not None]
    return sum(found) if found else None


def _sum_all(numbers: Sequence[float | None]) -> float | None:
    found = [number for number in numbers if number is not None]
    return sum(found) if len(found) == len(numbers) else None


def _sums(pile: Pile, indices: Sequence[int]) -> Values:
    return {column: _total([values[i] for i in indices]) for column, values in pile.items()}


def _added(piles: list[Pile]) -> Pile:
    return {
        column: [_total(values) for values in zip(*(pile[column] for pile in piles), strict=True)]
        for column in piles[0]
    }


def _leftover(
    total: Callable[[Values], float | None], parts: list[Callable[[Values], float | None]]
) -> Callable[[Values], float | None]:
    def figure(values: Values) -> float | None:
        whole = total(values)
        pieces = [part(values) for part in parts]
        if whole is None or any(piece is None for piece in pieces):
            return None
        return whole - sum(piece for piece in pieces if piece is not None)

    return figure


def _measure(card: _Card, frame: _Frame) -> None:
    card.before = card.figure(_sums(card.pile, frame.before))
    card.after = card.figure(_sums(card.pile, frame.after))
    card.series = [card.figure(_sums(card.pile, group)) for group in frame.groups]


def _driver_children(
    table: _Table, frame: _Frame, index: int, parent: _Card, chosen: str | None
) -> list[_Card]:
    drivers = table.drivers[parent.metric.name]
    cards = []
    for name in drivers.names:
        metric = table.measures[name]
        cards.append(
            _Card(
                path=["drivers", name],
                label=_label(name, table.labels),
                key=name,
                metric=metric,
                where=parent.where,
                pile=parent.pile,
                figure=partial(work_out, metric.tree),
                parent=index,
            )
        )
    for card in cards:
        _measure(card, frame)
    contributions = driver_contributions(
        drivers.kind,
        drivers.signs,
        (parent.before, parent.after),
        [(card.before, card.after) for card in cards],
    )
    for card, contribution in zip(cards, contributions, strict=True):
        card.contribution = contribution
    if drivers.kind == "parts":
        # What the parts leave unexplained, such as a total that is not the sum of its parts.
        leftover = _Card(
            path=None,
            label="Unattributed",
            key=None,
            metric=parent.metric,
            where=parent.where,
            pile=parent.pile,
            figure=_leftover(parent.figure, [card.figure for card in cards]),
            parent=index,
        )
        _measure(leftover, frame)
        total, parts = parent.change, _sum_all([card.contribution for card in cards])
        leftover.contribution = None if total is None or parts is None else total - parts
        reads = (leftover.after, leftover.contribution)
        if any(value is None or not math.isclose(value, 0, abs_tol=1e-9) for value in reads):
            cards.append(leftover)
    for card in cards:
        card.chosen = chosen is not None and card.key == chosen
        card.dimmed = chosen is not None and not card.chosen
    return cards


def _breakout_children(
    table: _Table, frame: _Frame, step: _Step, index: int, parent: _Card
) -> list[_Card]:
    split = step.split
    values = table.cube.breakouts[split]
    gap: Pile = {column: [None] * frame.size for column in table.columns}
    groups = table.cube.branch(table.columns, parent.where, split)
    piles = [groups.get(value, gap) for value in values]
    cards = [
        _Card(
            path=[*(parent.path or []), split, value],
            label=value,
            key=value,
            metric=parent.metric,
            where={**parent.where, split: value},
            pile=pile,
            figure=parent.figure,
            parent=index,
        )
        for value, pile in zip(values, piles, strict=True)
    ]
    for card in cards:
        _measure(card, frame)
    found = group_contributions(
        parent.metric.tree,
        (_sums(parent.pile, frame.before), _sums(parent.pile, frame.after)),
        [(_sums(pile, frame.before), _sums(pile, frame.after)) for pile in piles],
    )
    for card, contribution in zip(cards, found, strict=True):
        card.contribution = contribution
        card.chosen = step.chosen is not None and card.key == step.chosen
    ranked = sorted(range(len(cards)), key=lambda i: -abs(cards[i].contribution or 0))
    keep = set(ranked[:_TOP]) | {i for i, card in enumerate(cards) if card.chosen}
    shown = [cards[i] for i in ranked if i in keep]
    rest = [i for i in ranked if i not in keep]
    if rest:
        other = _Card(
            path=None,
            label=f"Other ({len(rest)})",
            key=None,
            metric=parent.metric,
            where=parent.where,
            pile=_added([piles[i] for i in rest]),
            figure=parent.figure,
            parent=index,
        )
        _measure(other, frame)
        other.contribution = _sum_all([cards[i].contribution for i in rest])
        shown.append(other)
    for card in shown:
        card.dimmed = step.chosen is not None and not card.chosen
    return shown


def _build(table: _Table, plan: _Plan) -> list[_Card]:
    """Build the cards, the root first, then the children of each step on the path."""
    cube = table.cube
    frame = _frame(cube.periods, cube.grains[0], plan)
    metric = table.measures[plan.metric]
    root = _Card(
        path=[],
        label=_label(metric.name, table.labels),
        key=None,
        metric=metric,
        where={},
        pile=cube.branch(table.columns, {}, None)[None],
        figure=partial(work_out, metric.tree),
        parent=None,
    )
    _measure(root, frame)
    cards = [root]
    current = 0
    for step in plan.steps:
        start = len(cards)
        if step.split == "drivers":
            new = _driver_children(table, frame, current, cards[current], step.chosen)
        else:
            new = _breakout_children(table, frame, step, current, cards[current])
        cards.extend(new)
        following = [start + i for i, card in enumerate(new) if card.chosen]
        if not following:
            break
        current = following[0]
    return cards


def _span_text(first: date, last: date) -> str:
    start = f"{first.day} {_MONTHS[first.month - 1]}"
    if first.year != last.year:
        start += f" {first.year}"
    return f"{start} to {last.day} {_MONTHS[last.month - 1]} {last.year}"


def _days(span: Span) -> int:
    return (span[1] - span[0]).days + 1


def _title(root: _Card) -> str:
    if not root.before or root.change is None:
        return root.label
    if root.change == 0:
        return f"{root.label} did not change"
    verb = "fell" if root.change < 0 else "rose"
    return f"{root.label} {verb} {format_value(abs(root.change / root.before), 'percent')}"


def _subtitle(plan: _Plan) -> str:
    text = _span_text(*plan.after)
    if _days(plan.after) != _days(plan.before):
        text += f" ({_days(plan.after)} days against {_days(plan.before)})"
    return f"{text}, compared with {_span_text(*plan.before)}"


def _signed(value: float) -> str:
    return "+" if value > 0 else "-" if value < 0 else ""


def _card(card: _Card, series: list[float | None]) -> Card:
    content: list[Any] = []
    if card.after is None:
        content.append(TextBlock(_GAP_TEXT))
    else:
        content.append(Headline(card.after, _HEADLINE[card.metric.format], role="neutral"))
    if any(point is not None for point in series):
        content.append(
            Trend(
                x=list(range(len(series))),
                y=series,
                show_axis=False,
                show_endpoint=False,
                role="neutral",
            )
        )
    subtitle = None
    if card.before is not None and card.before > 0 and card.change is not None:
        rate = card.change / card.before
        change = f"{_signed(rate)}{format_value(abs(rate), 'percent')}"
        subtitle = f"{change} from {format_value(card.before, card.metric.format)}"
    return Card(
        title=card.label,
        content=tuple(content),
        subtitle=subtitle,
        width=_CARD_WIDTH,
        theme=THEME,
        appearance=CardAppearance(emphasis="muted" if card.dimmed else "default"),
    )


class MetricTree(traitlets.HasTraits):
    """A metric and the drivers and groups that moved it, drawn as a tree of cards.

    Parameters
    ----------
    data
        A table with a date column, the breakout columns and the metric columns.
    metrics
        The metrics to draw: column names or ``Metric`` objects.
    drivers
        For each metric, the metrics or columns that make it up. Drivers that add up or
        multiply to the metric are split into a contribution for each.
    time
        The date column.
    breakouts
        The columns to split groups by; the default is every text column.
    labels
        Labels to show in place of the names of metrics, drivers and values.
    metric
        The metric the tree starts from; the first metric by default.
    path
        The steps to draw: ``"drivers"`` and a driver name, and breakouts with their values.
        The default is the drivers, or else the first breakout.
    date_range
        The current window as two dates; the default is the last window of the table.
    compare
        ``"previous"`` for the window before, or ``"year"`` for the same window a year earlier.
    title
        The heading; the default describes the change of the metric.
    subtitle
        The line under the heading; the default gives the two windows.

    Raises
    ------
    ValueError
        When a setting cannot be drawn; the message names the setting and what would work.
    """

    metric = traitlets.Unicode()
    path = traitlets.List()
    date_range = traitlets.List()
    compare = traitlets.Unicode("previous")
    title = traitlets.Unicode()
    subtitle = traitlets.Unicode()

    def __init__(
        self,
        data: Any,
        *,
        metrics: str | Metric | Sequence[str | Metric],
        drivers: Mapping[str, Sequence[str]] | None = None,
        time: str = "date",
        breakouts: Sequence[str] | None = None,
        labels: Mapping[str, str] | None = None,
        metric: str | None = None,
        path: Sequence[str] | None = None,
        date_range: Sequence[str | date] | None = None,
        compare: str = "previous",
        title: str = "",
        subtitle: str = "",
    ) -> None:
        super().__init__()
        self._args = {
            "data": data,
            "metrics": metrics,
            "drivers": drivers,
            "time": time,
            "breakouts": breakouts,
            "labels": labels,
        }
        self._building = True
        listed = _metric_list(_listed(metrics))
        table = _table(data, listed, drivers or {}, time, _listed(breakouts) or None, labels or {})
        self._table = table
        name = table.first if metric is None else metric
        _check_metric(table, name)
        span, compare = _fall_back(table, [_day(day) for day in date_range or []], compare)
        chosen_path = _default_path(table, name) if path is None else list(path)
        plan = check_tree_settings(
            {"metric": name, "path": chosen_path, "date_range": span, "compare": compare}, table
        )
        self.metric = name
        self.compare = compare
        self._span = span
        self.date_range = [plan.after[0].isoformat(), plan.after[1].isoformat()]
        self.path = chosen_path
        self.title = title
        self.subtitle = subtitle
        self._building = False

    def __or__(self, settings: Mapping[str, Any]) -> MetricTree:
        """Return a tree with these settings changed; fallbacks warn, as in a new tree."""
        kwargs: dict[str, Any] = {
            **self._args,
            "metric": self.metric,
            "path": self.path,
            "date_range": self._span,
            "compare": self.compare,
            "title": self.title,
            "subtitle": self.subtitle,
        }
        if "metric" in settings and "path" not in settings:
            kwargs["path"] = None
        return MetricTree(**(kwargs | dict(settings)))

    @traitlets.validate("metric")
    def _check_metric_trait(self, proposal: traitlets.Bunch) -> str:
        if not self._building:
            try:
                _check_metric(self._table, proposal["value"])
            except ValueError as error:
                raise traitlets.TraitError(str(error)) from error
        return proposal["value"]

    @traitlets.observe("metric")
    def _reset_path(self, change: traitlets.Bunch) -> None:
        if not self._building:
            self.path = _default_path(self._table, change["new"])

    @traitlets.validate("date_range")
    def _check_date_range(self, proposal: traitlets.Bunch) -> list[str]:
        if self._building:
            return proposal["value"]
        span = list(proposal["value"])
        try:
            _, after = _windows_or_raise(self._table, span, self.compare)
        except ValueError as error:
            raise traitlets.TraitError(str(error)) from error
        self._span = span
        return [after[0].isoformat(), after[1].isoformat()]

    @traitlets.validate("compare")
    def _check_compare_trait(self, proposal: traitlets.Bunch) -> str:
        if self._building:
            return proposal["value"]
        try:
            _check_compare(proposal["value"])
            _windows_or_raise(self._table, self._span, proposal["value"])
        except ValueError as error:
            raise traitlets.TraitError(str(error)) from error
        return proposal["value"]

    @traitlets.validate("path")
    def _check_path(self, proposal: traitlets.Bunch) -> list[str]:
        if not self._building:
            settings = {
                "metric": self.metric,
                "path": proposal["value"],
                "date_range": self._span,
                "compare": self.compare,
            }
            try:
                check_tree_settings(settings, self._table)
            except ValueError as error:
                raise traitlets.TraitError(str(error)) from error
        return list(proposal["value"])

    def _settings(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "path": self.path,
            "date_range": self._span,
            "compare": self.compare,
        }

    def _cards(self) -> list[_Card]:
        """Return every card of the tree, the root first."""
        return _build(self._table, check_tree_settings(self._settings(), self._table))

    @property
    def contributions(self) -> list[dict[str, Any]]:
        """One row per card: its path, label, before and after values, change and contribution."""
        return [card.row() for card in self._cards()]

    def to_html(self) -> str:
        """Return the tree as HTML with inline styles, for a page or a marimo output."""
        plan = check_tree_settings(self._settings(), self._table)
        cards = _build(self._table, plan)
        title = self.title or _title(cards[0])
        subtitle = self.subtitle or _subtitle(plan)
        settings = {"title": title, "subtitle": subtitle, **self._settings()}
        digest = hashlib.sha256(
            json.dumps([[card.row() for card in cards], settings], default=str).encode()
        )
        nodes = tuple((f"n{i}", _card(card, card.series)) for i, card in enumerate(cards))
        wires = tuple(
            Wire(
                id=f"w{i}",
                src=f"n{card.parent}",
                dst=f"n{i}",
                label=format_contribution(card.contribution, cards[card.parent].metric.format),
                label_color=THEME.muted if card.dimmed else None,
            )
            for i, card in enumerate(cards)
            if card.parent is not None
        )
        graph = Graph(
            nodes=nodes,
            layout=LayeredDag(),
            wires=wires,
            gap=16,
            dom_prefix=f"cbt-{digest.hexdigest()[:8]}",
            theme=THEME,
        )
        return (
            f'<div style="overflow:auto;color-scheme:light dark;color:{THEME.text};'
            'font-family:system-ui,sans-serif">'
            f'<div style="font-size:16px;font-weight:600">{html.escape(title)}</div>'
            f'<div style="font-size:12px;color:{THEME.muted};margin-bottom:12px">'
            f"{html.escape(subtitle)}</div>"
            f"{graph.as_raw_html()}</div>"
        )
