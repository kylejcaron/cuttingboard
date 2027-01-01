"""A metric tree: the drivers and groups that moved a metric, as cards joined by wires."""

from __future__ import annotations

import hashlib
import html
import itertools
import json
import math
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import partial
from typing import Any, Final, Literal, cast

import anywidget
import narwhals as nw
import traitlets
from coeftable.cards import Card, CardAppearance, SelectControl, TextBlock, Trend
from coeftable.cards import Metric as Headline
from coeftable.graph import Graph, LayeredDag, Wire
from coeftable.theme import Theme

from cuttingboard._contribution import (
    Values,
    _months_earlier,
    driver_contributions,
    driver_kind,
    format_contribution,
    format_value,
    group_contributions,
    group_kind,
    windows,
    work_out,
)
from cuttingboard._cube import Cube, Span, _months_apart
from cuttingboard._metric import Metric
from cuttingboard._widget import (
    _STATIC,
    _day,
    _is_range,
    _label,
    _listed,
    _options,
    _summed,
    _typed,
)

_THEME: Final = Theme(
    text="light-dark(#1f2328, #e6edf3)",
    muted="light-dark(#6e7781, #7d8590)",
    axis="light-dark(#57606a, #8b949e)",
    neutral="light-dark(#1f2328, #e6edf3)",  # as text, so that the path stands out
    surface="light-dark(#ffffff, #0d1117)",
    rule="light-dark(#d0d7de, #30363d)",
)
_TOP: Final = 5  # groups drawn, beside one named in the path; the rest are summed
_LONG: Final = 60  # days; a longer small chart is drawn in seven-day sums
_MONTHS: Final = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
# the settings that `check_tree_settings` has a rule for
_CHECKED: Final = ("metric", "path", "date_range", "compare")
# the settings the live view is drawn from
_DRAWN: Final = (*_CHECKED, "title", "subtitle")

type Pile = dict[str, list[float | None]]  # column -> one sum per period; None is a gap


@dataclass(frozen=True)
class _Table:
    """What the data and the metrics offer a tree."""

    cube: Cube
    periods: list[Span]  # the cube's, each covering all the months it stands for
    measures: dict[str, Metric]  # the metrics, then the columns they read
    drivers: dict[str, tuple[list[str], Literal["add", "multiply", "parts"], tuple[int, ...]]]
    labels: dict[str, str]
    declared: list[str]  # the names of the caller's metrics


@dataclass
class _Node:
    """The numbers of one card."""

    label: str
    metric: str  # whose formula the card has
    format: str
    path: list[str] | None  # None for "Other" and "Unattributed", which cannot be followed
    figure: Callable[[Values], float | None]
    pile: Pile
    sums: tuple[Values, Values]  # before and after
    before: float | None
    after: float | None
    series: list[float | None] = field(default_factory=list)
    parent: int | None = None
    contribution: float | None = None
    unit: str | None = None  # the format of the contribution, which is the parent's
    split: str | None = None  # how the card is split, if the path splits it
    dimmed: bool = False

    @property
    def change(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        return self.after - self.before

    @property
    def rate(self) -> float | None:
        """The change as a share of an earlier value above zero, else None."""
        if self.change is None or self.before is None or self.before <= 0:
            return None
        rate = self.change / self.before
        return 0.0 if abs(rate) < 1e-12 else rate

    def row(self) -> dict[str, Any]:
        """Give the card as `MetricTree.contributions` lists it."""
        return {
            "path": self.path,
            "label": self.label,
            "before": self.before,
            "after": self.after,
            "change": self.change,
            "contribution": self.contribution,
            "format": self.format,
            "unit": self.unit,
        }


def _periods(cube: Cube) -> list[Span]:
    """Give the table's periods in full: a quarter, say, covers its three months.

    A table dated in the second half of its months dates each period at its last month, any
    other at its first.
    """
    if cube.grains[0] != "month":
        return cube.periods
    step = _months_apart(cube.periods[0][0], cube.periods[1][0])
    back, ahead = (step - 1, 0) if cube.end_dated else (0, step - 1)
    return [
        (_months_earlier(period, back)[0], _months_earlier(period, -ahead)[1])
        for period in cube.periods
    ]


def _read(data: Any, arguments: Mapping[str, Any]) -> _Table:
    """Sum the table and check that its drivers combine to their metrics."""
    metrics, cube, columns = _summed(data, arguments)
    table = nw.from_native(data, eager_only=True)
    endless = [name for name in columns if (table[name].cast(nw.Float64).abs() == math.inf).any()]
    if endless:
        raise ValueError(
            f"columns {_options(endless)} hold infinite values; replace them with empty values"
        )
    if len(cube.periods) < 2:
        raise ValueError("the table needs at least two periods to compare")
    if "drivers" in cube.breakouts:
        raise ValueError("a breakout cannot be named 'drivers': rename the column")
    measures = {metric.name: metric for metric in metrics}
    for column in columns:
        measures.setdefault(column, Metric(column))

    combined = {}
    for name, names in arguments["drivers"].items():
        if not names or len(set(names)) < len(names):
            raise ValueError(f"drivers of {name!r} must be names, each once; got {names!r}")
        if unknown := [one for one in (name, *names) if one not in measures]:
            raise ValueError(
                f"drivers names {_options(unknown)}, which is not a metric or a column a formula "
                f"uses: {_options(list(measures))}"
            )
        found = driver_kind(measures[name].tree, [measures[one].tree for one in names])
        if found is None:
            # Parts that all add up would have been accepted, so one of these does not.
            culprit, kind = next(
                (one, kind)
                for one in (*names, name)
                if (kind := group_kind(measures[one].tree)) != "sum"
            )
            why = (
                "is a ratio"
                if kind == "ratio"
                else "does not add up across groups (write a ratio as one division)"
            )
            effect = "it has no parts" if culprit == name else "it cannot be a part of a total"
            raise ValueError(
                f"drivers of {name!r} do not combine to it: multiplying or adding "
                f"{_options(names)} does not give {name}, and {culprit!r} {why}, so {effect}"
            )
        combined[name] = (names, *found)
    declared = [metric.name for metric in metrics]
    labels = {name: label for name, label in arguments["labels"].items() if label}
    return _Table(cube, _periods(cube), measures, combined, labels, declared)


def _default_path(table: _Table, metric: str) -> list[str]:
    if metric in table.drivers:
        return ["drivers"]
    if metric in table.measures and group_kind(table.measures[metric].tree):
        return list(table.cube.breakouts)[:1]
    return []


def _steps(path: Sequence[str]) -> list[tuple[str, str | None]]:
    """Pair each split of a path with the child followed, None after a last split."""
    return list(itertools.zip_longest(path[::2], path[1::2]))


def _check_path(table: _Table, metric: str, path: Sequence[str]) -> None:
    breakouts = table.cube.breakouts
    for split, child in _steps(path):
        if split == "drivers":
            if metric not in table.drivers:
                raise ValueError(f"path cannot split {metric!r} by 'drivers': it has none")
            names = table.drivers[metric][0]
        elif split not in breakouts:
            raise ValueError(
                f"path cannot split by {split!r}: {_options(['drivers', *breakouts])}"
            )
        elif path[::2].count(split) > 1:
            raise ValueError(f"path splits by {split!r} twice; each breakout can split once")
        elif group_kind(table.measures[metric].tree) is None:
            raise ValueError(
                f"{metric!r} cannot be split by a breakout: it neither adds up across groups "
                "nor is a ratio (write a ratio as one division)"
            )
        else:
            names = breakouts[split]
        if child is not None and child not in names:
            raise ValueError(f"{child!r} cannot follow {split!r} in path: {_options(names)}")
        if child is not None and split == "drivers":
            metric = child


def _windows(table: _Table, span: list[str], compare: str) -> tuple[Span, Span] | None:
    chosen = (date.fromisoformat(span[0]), date.fromisoformat(span[1])) if span else None
    return windows(table.periods, table.cube.grains[0], chosen, compare)


def check_tree_settings(settings: Mapping[str, Any], table: _Table) -> tuple[Span, Span]:
    """Check the settings of a metric tree together, and give the two windows they compare.

    Raises ValueError, naming what is allowed instead. A date range of ``[]`` is the default one.
    """
    metric, span, compare = settings["metric"], settings["date_range"], settings["compare"]
    if metric not in table.measures:
        raise ValueError(f"metric must be one of {_options(list(table.measures))}; got {metric!r}")
    if compare not in ("previous", "year"):
        raise ValueError(f"compare must be 'previous' or 'year'; got {compare!r}")
    if span and not _is_range(span):
        raise ValueError(
            "date_range must be [] or a start and end date written YYYY-MM-DD, in order; "
            f"got {span!r}"
        )
    found = _windows(table, span, compare)
    if found is None:
        first, last = table.periods[0][0], table.periods[-1][1]
        if span and not any(str(a) <= span[1] and str(b) >= span[0] for a, b in table.periods):
            raise ValueError(
                f"date_range={span!r} holds none of the table's dates, {first} to {last}"
            )
        if compare == "year":
            raise ValueError(
                "compare='year' needs matching dates a year before the range, which the table "
                "does not have; use 'previous'"
            )
        raise ValueError(f"date_range={span!r} has no window of the same length before it")
    _check_path(table, metric, settings["path"])
    return found


def _fall_back(table: _Table, span: list[str], compare: str) -> tuple[list[str], str]:
    """Replace, with a warning, a range or comparison that filtering the table can cause."""
    if span and not _is_range(span):
        return span, compare  # which is then refused
    if (_windows(table, span, compare) or _windows(table, span, "previous")) is None:
        warnings.warn(
            f"date_range={span!r} holds none of the table's dates or has no window before "
            "them; using the default range",
            stacklevel=3,
        )
        span = []
    if compare == "year" and _windows(table, span, compare) is None:
        warnings.warn(
            "compare='year' has no matching dates a year before; using 'previous'", stacklevel=3
        )
        compare = "previous"
    return span, compare


def _total(numbers: Sequence[float | None]) -> float | None:
    found = [number for number in numbers if number is not None]
    return math.fsum(found) if found else None


def _rest(whole: float | None, parts: list[float | None], scale: float) -> float | None:
    """Take the parts that are numbers from the whole; rounding alone leaves zero."""
    if whole is None:
        return None
    rest = whole - math.fsum(part for part in parts if part is not None)
    return 0.0 if abs(rest) <= 1e-12 * abs(scale) else rest


def _within(periods: list[Span], span: Span) -> list[int]:
    return [k for k, (first, last) in enumerate(periods) if first >= span[0] and last <= span[1]]


def _points(periods: list[Span], grain: str, start: date, end: date) -> list[list[int]]:
    """List the periods summed by each point of the small charts."""
    days = (end - start).days + 1
    if grain != "day" or days <= _LONG:
        return [[k] for k in _within(periods, (start, end))]
    weeks: list[list[int]] = [[] for _ in range(days // 7)]
    start += timedelta(days % 7)  # a shorter first week is left out
    for k in _within(periods, (start, end)):
        weeks[(periods[k][0] - start).days // 7].append(k)
    return weeks


def _sums(pile: Pile, indices: list[int]) -> Values:
    return {column: _total([values[k] for k in indices]) for column, values in pile.items()}


def _build(
    table: _Table, metric: str, path: Sequence[str], before: Span, after: Span
) -> list[_Node]:
    """Walk the path into its cards: the top one, then the children of each split."""
    cube = table.cube
    periods = table.periods
    windowed = (_within(periods, before), _within(periods, after))

    def node(
        label: str,
        metric: str,
        path: list[str] | None,
        pile: Pile,
        figure: Callable[[Values], float | None] | None = None,
    ) -> _Node:
        figure = figure or partial(work_out, table.measures[metric].tree)
        before, after = (_sums(pile, indices) for indices in windowed)
        form = table.measures[metric].format
        return _Node(
            label, metric, form, path, figure, pile, (before, after), figure(before), figure(after)
        )

    def drivers(parent: _Node, path: list[str]) -> list[_Node]:
        names, kind, signs = table.drivers[parent.metric]
        cards = [
            node(_label(name, table.labels), name, [*path, name], parent.pile) for name in names
        ]
        found = driver_contributions(
            kind, signs, (parent.before, parent.after), [(c.before, c.after) for c in cards]
        )
        for card, contribution in zip(cards, found, strict=True):
            card.contribution = contribution
        if kind != "parts":
            return cards

        trees = [table.measures[name].tree for name in names]

        def left_over(values: Values) -> float | None:
            whole = parent.figure(values)
            return _rest(whole, [work_out(tree, values) for tree in trees], whole or 0)

        rest = node("Unattributed", parent.metric, None, parent.pile, left_over)
        size = max(abs(parent.before or 0), abs(parent.after or 0))
        rest.contribution = _rest(parent.change, found, size)
        return cards if rest.after == rest.contribution == 0 else [*cards, rest]

    def groups(
        parent: _Node, path: list[str], where: dict[str, str], child: str | None
    ) -> list[_Node]:
        split = path[-1]
        piles = cube.branch(where, split)
        cards = []
        for value in cube.breakouts[split]:
            label = value or "(empty)"
            card = node(label, parent.metric, [*path, value], piles[value], parent.figure)
            # A value with nothing in either window is not a group of this card.
            if value == child or any(x is not None for side in card.sums for x in side.values()):
                cards.append(card)
        found = group_contributions(
            table.measures[parent.metric].tree, parent.sums, [card.sums for card in cards]
        )
        for card, contribution in zip(cards, found, strict=True):
            card.contribution = contribution
        cards.sort(key=lambda card: -abs(card.contribution or 0))
        shown = cards[:_TOP] + [card for card in cards[_TOP:] if card.path == [*path, child]]
        rest = [card for card in cards[_TOP:] if card.path != [*path, child]]
        if rest:
            pile = {
                column: [
                    _total(sums) for sums in zip(*(c.pile[column] for c in rest), strict=True)
                ]
                for column in parent.pile
            }
            other = node(f"Other ({len(rest)})", parent.metric, None, pile, parent.figure)
            other.contribution = _total([card.contribution for card in rest])
            shown.append(other)
        return shown

    top = node(_label(metric, table.labels), metric, [], cube.branch({}, None)[None])
    nodes, at, where = [top], 0, {}
    for split, child in _steps(path):
        parent = nodes[at]
        parent.split = split
        here = [*(parent.path or []), split]
        if split == "drivers":
            cards = drivers(parent, here)
        else:
            cards = groups(parent, here, where, child)
        for card in cards:
            card.parent, card.unit = at, parent.format
            card.dimmed = child is not None and card.path != [*here, child]
        nodes += cards
        if child is not None:
            at = next(i for i, card in enumerate(nodes) if card.path == [*here, child])
            if split != "drivers":
                where = where | {split: child}

    points = _points(periods, cube.grains[0], before[0], after[1])
    for card in nodes:
        card.series = [card.figure(_sums(card.pile, indices)) for indices in points]
    return nodes


def _menu(table: _Table, node: _Node, path: list[str]) -> SelectControl | None:
    """Make the "Split by" control of a card; each option is the path it leads to, as JSON."""
    options = [(json.dumps(path), "Nothing")]
    if node.metric in table.drivers:
        options.append((json.dumps([*path, "drivers"]), "Drivers"))
    if group_kind(table.measures[node.metric].tree):
        options += [
            (json.dumps([*path, name]), _label(name, table.labels))
            for name in table.cube.breakouts
            if name not in path[::2]
        ]
    if len(options) == 1:
        return None
    selected = json.dumps([*path, node.split] if node.split else path)
    return SelectControl("Split by", tuple(options), selected)


def _card(table: _Table, node: _Node, menus: bool) -> Card:
    form = node.format
    content: list[Any] = [
        TextBlock("–")
        if node.after is None
        else Headline(node.after, partial(format_value, format=form), role="neutral")
    ]
    if any(point is not None for point in node.series):
        content.append(
            Trend(
                x=list(range(len(node.series))),
                y=node.series,
                show_axis=False,
                show_endpoint=False,
                role="neutral",
            )
        )
    if menus and node.path is not None and (menu := _menu(table, node, node.path)):
        content.append(menu)
    subtitle = None
    if node.rate is not None:
        sign = "+" if node.rate > 0 else "-" if node.rate < 0 else ""
        before = format_value(node.before, form)
        subtitle = f"{sign}{format_value(abs(node.rate), 'percent')} from {before}"
    return Card(
        title=node.label,
        content=tuple(content),
        subtitle=subtitle,
        width=190,
        theme=_THEME,
        appearance=CardAppearance(emphasis="muted" if node.dimmed else "default"),
    )


def _title(top: _Node) -> str:
    if top.rate is None:
        return top.label
    if top.rate == 0:
        return f"{top.label} did not change"
    verb = "fell" if top.rate < 0 else "rose"
    return f"{top.label} {verb} {format_value(abs(top.rate), 'percent')}"


def _dates(span: Span) -> str:
    first, last = span
    year = f" {first.year}" if first.year != last.year else ""
    return (
        f"{first.day} {_MONTHS[first.month - 1]}{year} to "
        f"{last.day} {_MONTHS[last.month - 1]} {last.year}"
    )


def _subtitle(before: Span, after: Span) -> str:
    text = f"{_dates(after)}, compared with {_dates(before)}"
    days, earlier = ((last - first).days + 1 for first, last in (after, before))
    return text if days == earlier else f"{text} ({days} days against {earlier})"


class MetricTree(anywidget.AnyWidget):
    """A metric and the drivers and groups that moved it, drawn as a tree of cards.

    Each card shows a metric over a window of dates, its change against an earlier
    window and a small chart, and each line how much of the parent's change the card
    accounts for. Every setting below is also an attribute of the same name that can
    be read and assigned; `to_html` gives the tree as it stands.

    Show it in marimo with ``mo.ui.anywidget(tree)``: each card then has a "Split by"
    menu, and the metric, the comparison and the dates can be picked above the tree.
    A pick that cannot be drawn changes nothing and says why.

    Parameters
    ----------
    data
        A pandas, polars or pyarrow table: one row per date and combination of
        dimension values, one column per measure. Rows that share a date and
        combination are added up.
    metrics
        Column names, or `Metric` where a formula or format is needed. Required.
    drivers
        ``{metric: [names]}``: the metrics, or columns a formula uses, that make up a
        metric. Each must add or multiply to it, or all be parts of its total, which
        leaves what they miss as "Unattributed". Default None: no drivers.
    time
        The date column: dates, timestamps or text that starts ``YYYY-MM-DD``.
        Default ``"date"``.
    breakouts
        The dimension columns on offer. Default None: every text, category or yes/no
        column that is not the date and not used by a metric. One name may be given
        as text. None of them may be named ``drivers``.
    labels
        Display names for columns and metrics, ``{name: text}``. Default None: the
        name with spaces for underscores, capitalised.
    metric
        The metric at the top. Default None: the first metric.
    path
        A split and the child to follow, in turn: ``"drivers"`` or a breakout, then a
        driver or a value, such as ``["drivers", "conversion_rate", "platform", "ios"]``.
        It may end after either. Default None: ``["drivers"]``, else the first breakout
        that can split the metric, else ``[]``.
    date_range
        Start and end date of the window to explain, both included. Default None: the
        last 28 days, the last 4 dates of a weekly table or the last 3 periods of a
        monthly one (3 quarters of a quarterly table), or half the table if that is shorter.
    compare
        ``"previous"`` for the window just before, which is whole months for a range of
        whole months the table holds, or ``"year"`` for a year earlier. Default
        ``"previous"``.
    title
        Heading. Default ``""``: written from the change of the metric.
    subtitle
        Line under the title. Default ``""``: the two windows.

    Raises
    ------
    ValueError
        If the table cannot be summed, the drivers do not combine or a setting cannot
        be drawn.

    Warns
    -----
    UserWarning
        If `date_range` is outside the table or has no window before it, which becomes
        the default range, or there is no data for ``compare="year"``, which becomes
        ``"previous"``.
    """

    _esm = _STATIC / "metric_tree.js"
    _css = _STATIC / "widget.css"

    # what the browser shows, what it asks for and what became of that
    _view = traitlets.Dict().tag(sync=True)
    _request = traitlets.Dict(allow_none=True, default_value=None).tag(sync=True)
    _refusal = traitlets.Dict().tag(sync=True)
    metric = traitlets.Unicode().tag(sync=True)
    path = traitlets.List(traitlets.Unicode()).tag(sync=True)
    date_range = traitlets.List(traitlets.Unicode()).tag(sync=True)
    compare = traitlets.Unicode("previous").tag(sync=True)
    title = traitlets.Unicode("").tag(sync=True)
    subtitle = traitlets.Unicode("").tag(sync=True)

    def __init__(
        self,
        data: Any,
        *,
        metrics: str | Metric | Sequence[str | Metric],
        drivers: Mapping[str, Sequence[str]] | None = None,
        time: str = "date",
        breakouts: str | Sequence[str] | None = None,
        labels: Mapping[str, str] | None = None,
        metric: str | None = None,
        path: Sequence[str] | None = None,
        date_range: Sequence[str | date] | None = None,
        compare: str = "previous",
        title: str = "",
        subtitle: str = "",
    ) -> None:
        dates = _listed(date_range)
        if drivers is None:
            drivers = {}
        if isinstance(drivers, Mapping):
            drivers = {name: _listed(names) for name, names in drivers.items()}
        arguments = {
            "metrics": _listed(metrics),
            "drivers": drivers,
            "time": time,
            "breakouts": None if breakouts is None else _listed(breakouts),
            "labels": dict(labels or {}) if isinstance(labels, Mapping | None) else labels,
            "date_range": [_day(day) for day in dates] if isinstance(dates, list) else dates,
            "compare": compare,
            "title": title,
            "subtitle": subtitle,
        }
        given = {"metric": metric, "path": None if path is None else _listed(path)}
        arguments |= {name: value for name, value in given.items() if value is not None}
        typed = _typed(self, arguments)
        table = _read(data, typed)
        metric = typed.get("metric", next(iter(table.measures)))
        span, compare = _fall_back(table, typed["date_range"], typed["compare"])
        settings = {
            "metric": metric,
            "path": typed["path"] if "path" in typed else _default_path(table, metric),
            "date_range": span,
            "compare": compare,
        }
        check_tree_settings(settings, table)
        self._table = table
        super().__init__(**settings, title=typed["title"], subtitle=typed["subtitle"])
        self._applying = False  # whether the picks of a request are being applied
        self._drawn: list[Any] = []  # the settings `_view` was drawn from
        self._redraw()
        # Observers are called in this order: the path is reset before the tree is drawn.
        self.observe(self._reset_path, names="metric")
        self.observe(self._redraw, names=_DRAWN)
        self.observe(self._answer, names="_request")

    @traitlets.validate(*_CHECKED)
    def _validate_setting(self, proposal: Any) -> Any:
        name, value = proposal["trait"].name, proposal["value"]
        settings = self._settings() | {name: value}
        if name == "metric":
            settings["path"] = []  # a new metric resets the path
        try:
            _, after = check_tree_settings(settings, self._table)
        except ValueError as error:
            # Only TraitError makes traitlets roll back a batch of changes.
            raise traitlets.TraitError(str(error)) from None
        # The range reads back as the dates it stands for, also when given as [].
        return [day.isoformat() for day in after] if name == "date_range" else value

    def _settings(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in _CHECKED}

    def _reset_path(self, change: Any) -> None:
        # A pick sets the path that goes with its metric itself.
        if not self._applying:
            self.path = _default_path(self._table, change["new"])

    def _redraw(self, _change: Any = None) -> None:
        """Draw `_view` again, once however many settings changed together."""
        drawn = [getattr(self, name) for name in _DRAWN]
        if self._applying or drawn == self._drawn:
            return
        self._drawn = drawn
        table = self._table
        names = dict.fromkeys([*table.declared, self.metric])
        self._view = {
            "html": self._draw(menus=True),
            "metrics": [{"name": name, "label": _label(name, table.labels)} for name in names],
            "dates": [str(table.periods[0][0]), str(table.periods[-1][1])],
        }

    def _answer(self, change: Any) -> None:
        """Apply a request's picks in order, and say in `_refusal` what became of them."""
        request, reasons = change["new"], []
        self._applying = True
        try:
            # The browser sends a pick again, with all that came after it, until it is
            # answered. Applying them in the same order ends where it did before, so a
            # metric picked again cannot undo a path picked after it: that path follows.
            for pick in request["picks"]:
                try:
                    self._apply(pick)
                except ValueError as error:
                    reasons.append(str(error))
        finally:
            self._applying = False
        self._redraw()
        self._refusal = {"id": request["id"], "reason": "; ".join(dict.fromkeys(reasons))}

    def _apply(self, pick: dict[str, Any]) -> None:
        """Check the settings a pick would give, then set them as one change."""
        changes = _typed(self, pick)
        if "metric" in changes and "path" not in changes:
            changes["path"] = _default_path(self._table, changes["metric"])
        check_tree_settings(self._settings() | changes, self._table)
        # The validators run when all are set, the metric's first.
        with self.hold_trait_notifications():
            for name in sorted(changes, key=lambda name: name != "metric"):
                setattr(self, name, changes[name])

    def _nodes(self) -> tuple[tuple[Span, Span], list[_Node]]:
        spans = check_tree_settings(self._settings(), self._table)
        return spans, _build(self._table, self.metric, self.path, *spans)

    @property
    def windows(self) -> dict[str, list[str]]:
        """The dates compared: ``{"before": [first, last], "after": [first, last]}``."""
        spans = check_tree_settings(self._settings(), self._table)
        return {
            name: [day.isoformat() for day in span]
            for name, span in zip(("before", "after"), spans, strict=True)
        }

    @property
    def contributions(self) -> list[dict[str, Any]]:
        """One row for each card drawn, top first.

        Each has the ``path`` that leads to the card (None for "Other" and
        "Unattributed"), its ``label``, its value ``before`` and ``after``, their
        ``change``, its ``contribution`` to the change of its parent, the ``format`` of
        its values and the ``unit`` of its contribution, which is its parent's format
        (None for the top card). A value that is a gap, or a contribution that cannot be
        worked out, is None.
        """
        return [node.row() for node in self._nodes()[1]]

    def to_html(self) -> str:
        """Give the tree as it stands, as HTML that needs no script or outside file.

        Returns
        -------
        str
            A ``div`` that scrolls sideways, in the light or dark colours of the page.
        """
        return self._draw(menus=False)

    def _draw(self, menus: bool) -> str:
        """Draw the tree, with the "Split by" menus of the live view if `menus`."""
        spans, nodes = self._nodes()
        title = self.title or _title(nodes[0])
        subtitle = self.subtitle or _subtitle(*spans)
        wires = []
        for i, node in enumerate(nodes):
            if node.parent is None:
                continue
            label = colour = None
            if node.contribution is not None:
                label = format_contribution(node.contribution, cast(str, node.unit))
                colour = _THEME.muted if node.dimmed else _THEME.text
            wire = Wire(f"w{i}", f"n{node.parent}", f"n{i}", label=label, label_color=colour)
            wires.append(wire)
        # Ids that differ between trees, so that two on one page do not share any.
        cards = [(node.row(), node.series) for node in nodes]
        content = [cards, self._settings(), title, subtitle, menus]
        digest = hashlib.sha256(json.dumps(content).encode()).hexdigest()
        graph = Graph(
            nodes=tuple(
                (f"n{i}", _card(self._table, node, menus)) for i, node in enumerate(nodes)
            ),
            layout=LayeredDag(),
            wires=tuple(wires),
            gap=16,
            dom_prefix=f"cbt-{digest[:8]}",
            theme=_THEME,
        )
        return (
            f'<div style="overflow:auto;color:{_THEME.text};font-family:system-ui,sans-serif">'
            f'<div style="font-size:16px;font-weight:600">{html.escape(title)}</div>'
            f'<div style="font-size:12px;color:{_THEME.muted};margin-bottom:12px">'
            f"{html.escape(subtitle)}</div>"
            f"{graph.as_raw_html()}</div>"
        )
