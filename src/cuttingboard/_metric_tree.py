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
from typing import Any, Final, Literal

import anywidget
import narwhals as nw
import traitlets
from coeftable.cards import Card, CardAppearance, SelectControl, TextBlock, Trend
from coeftable.cards import Metric as Headline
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
from cuttingboard._widget import (
    _STATIC,
    _day,
    _is_range,
    _label,
    _listed,
    _metric_list,
    _options,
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
    measures: dict[str, Metric]  # the metrics, then the columns they read
    drivers: dict[str, tuple[list[str], Literal["add", "multiply", "parts"], tuple[int, ...]]]
    columns: list[str]
    labels: dict[str, str]
    declared: list[str]  # the names of the caller's metrics


@dataclass(frozen=True)
class _Plan:
    """The settings of a tree, worked out against its table."""

    metric: str
    steps: list[tuple[str, str | None]]  # each split of the path and the child followed
    before: Span
    after: Span


@dataclass
class _Node:
    """The numbers of one card."""

    label: str
    metric: str  # whose formula and format the card has
    path: list[str] | None  # None for "Other" and "Unattributed", which cannot be followed
    figure: Callable[[Values], float | None]
    pile: Pile
    sums: tuple[Values, Values]  # before and after
    before: float | None
    after: float | None
    series: list[float | None] = field(default_factory=list)
    parent: int | None = None
    contribution: float | None = None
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
        }


def _listing(names: Sequence[str]) -> str:
    """Write names as "'a', 'b' and 'c'"."""
    *rest, last = [repr(name) for name in names]
    return f"{', '.join(rest)} and {last}" if rest else last


def _read(
    data: Any,
    metrics: list[Metric],
    drivers: dict[str, list[str]],
    time: str,
    breakouts: list[str] | None,
    labels: dict[str, str],
) -> _Table:
    """Sum the table and check that its drivers combine to their metrics."""
    columns = list(dict.fromkeys(column for metric in metrics for column in metric.components))
    cube = Cube(data, time=time, breakouts=breakouts, components=columns)
    if len(cube.periods) < 2:
        raise ValueError("the table needs at least two periods to compare")
    if "drivers" in cube.breakouts:
        raise ValueError("a breakout cannot be named 'drivers': rename the column")
    known = dict.fromkeys(
        [*(metric.name for metric in metrics), *nw.from_native(data, eager_only=True).columns]
    )
    if unknown := [name for name in labels if name not in known]:
        raise ValueError(f"labels names {_options(unknown)}; it may name {_options(list(known))}")
    measures = {metric.name: metric for metric in metrics}
    for column in columns:
        measures.setdefault(column, Metric(column))

    combined = {}
    for name, names in drivers.items():
        if not names:
            raise ValueError(f"drivers of {name!r} names none: give one or more, or leave it out")
        if len(set(names)) < len(names):
            raise ValueError(f"drivers of {name!r} names one of them twice: {_options(names)}")
        for one in (name, *names):
            if one not in measures:
                raise ValueError(
                    f"drivers names {one!r}, which is not a metric or a column a formula uses: "
                    f"{_options(list(measures))}"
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
                f"{_listing(names)} does not give {name}, and {culprit!r} {why}, so {effect}"
            )
        combined[name] = (names, *found)
    declared = [metric.name for metric in metrics]
    return _Table(cube, measures, combined, columns, labels, declared)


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
    used: set[str] = set()
    for split, child in _steps(path):
        if split == "drivers":
            if metric not in table.drivers:
                raise ValueError(f"path cannot split {metric!r} by 'drivers': it has none")
            names = table.drivers[metric][0]
            if child is None:
                continue
            if child not in names:
                raise ValueError(f"{child!r} is not a driver of {metric!r}: {_options(names)}")
            metric = child
            continue
        if split not in breakouts:
            raise ValueError(
                f"path cannot split by {split!r}: {_options(['drivers', *breakouts])}"
            )
        if split in used:
            raise ValueError(f"path splits by {split!r} twice; each breakout can split once")
        if group_kind(table.measures[metric].tree) is None:
            raise ValueError(
                f"{metric!r} cannot be split by a breakout: it neither adds up across groups "
                "nor is a ratio (write a ratio as one division)"
            )
        if child is not None and child not in breakouts[split]:
            raise ValueError(
                f"{child!r} is not a value of {split!r}: {_options(breakouts[split])}"
            )
        used.add(split)


def _windows(table: _Table, span: list[str], compare: str) -> tuple[Span, Span] | None:
    chosen = (date.fromisoformat(span[0]), date.fromisoformat(span[1])) if span else None
    return windows(table.cube.periods, table.cube.grains[0], chosen, compare)


def _outside(table: _Table, span: list[str]) -> bool:
    first, last = table.cube.dates
    return span[0] > last or span[1] < first


def _empty(table: _Table, span: list[str]) -> bool:
    """Whether the span overlaps no period of the table."""
    start, end = map(date.fromisoformat, span)
    return not any(first <= end and last >= start for first, last in table.cube.periods)


def check_tree_settings(settings: Mapping[str, Any], table: _Table) -> _Plan:
    """Check the settings of a metric tree together and work out what they draw.

    Parameters
    ----------
    settings
        ``metric``, ``path``, ``date_range`` and ``compare``; a date range of ``[]`` is
        the default one.
    table
        What the data offers.

    Returns
    -------
    _Plan
        The steps of the path, and the two windows compared.

    Raises
    ------
    ValueError
        Naming what is allowed instead.
    """
    metric, span, compare = settings["metric"], settings["date_range"], settings["compare"]
    if metric not in table.measures:
        raise ValueError(f"metric must be one of {_options(list(table.measures))}; got {metric!r}")
    if compare not in ("previous", "year"):
        raise ValueError(f"compare must be 'previous' or 'year'; got {compare!r}")
    if span and not (_is_range(span) and not _outside(table, span)):
        first, last = table.cube.dates
        raise ValueError(
            f"date_range must be [] or a start and end date that overlap {first} to {last}; "
            f"got {span!r}"
        )
    found = _windows(table, span, compare)
    if found is None:
        if span and table.cube.grains[0] != "day" and _empty(table, span):
            raise ValueError(f"date_range={span!r} holds none of the table's dates")
        if compare == "year":
            raise ValueError(
                "compare='year' needs data a year before the range, which the table does not "
                "have; use 'previous'"
            )
        raise ValueError(f"date_range={span!r} has no window of the same length before it")
    _check_path(table, metric, settings["path"])
    return _Plan(metric, _steps(settings["path"]), *found)


def _fall_back(table: _Table, span: list[str], compare: str) -> tuple[list[str], str]:
    """Replace, with a warning, a range or comparison that filtering the table can cause."""
    if _is_range(span) and (
        _outside(table, span)
        or (_windows(table, span, compare) or _windows(table, span, "previous")) is None
    ):
        warnings.warn(
            f"date_range={span!r} holds none of the table's dates or has no window before "
            "them; using the default range",
            stacklevel=3,
        )
        span = []
    if compare == "year" and (not span or _is_range(span)):
        if _windows(table, span, compare) is None:
            warnings.warn(
                "compare='year' has no data a year earlier; using 'previous'", stacklevel=3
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


def _points(periods: list[Span], grain: str, plan: _Plan) -> list[list[int]]:
    """List the periods summed by each point of the small charts."""
    start, end = plan.before[0], plan.after[1]
    inside = _within(periods, (start, end))
    days = (end - start).days + 1
    if grain != "day" or days <= _LONG:
        return [[k] for k in inside]
    weeks: list[list[int]] = [[] for _ in range(days // 7)]  # a shorter first week is left out
    for k in inside:
        ago = (end - periods[k][0]) // timedelta(7)
        if ago < len(weeks):
            weeks[-1 - ago].append(k)
    return weeks


def _sums(pile: Pile, indices: list[int]) -> Values:
    return {column: _total([values[k] for k in indices]) for column, values in pile.items()}


def _build(table: _Table, plan: _Plan) -> list[_Node]:
    """Walk the path into its cards: the top one, then the children of each split."""
    cube = table.cube
    periods = cube.periods
    windowed = (_within(periods, plan.before), _within(periods, plan.after))

    def node(
        label: str,
        metric: str,
        path: list[str] | None,
        pile: Pile,
        figure: Callable[[Values], float | None] | None = None,
    ) -> _Node:
        figure = figure or partial(work_out, table.measures[metric].tree)
        before, after = (_sums(pile, indices) for indices in windowed)
        return _Node(
            label, metric, path, figure, pile, (before, after), figure(before), figure(after)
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
        before, after = parent.before, parent.after
        if before is not None and after is not None:
            rest.contribution = _rest(after - before, found, max(abs(before), abs(after)))
        form = table.measures[parent.metric].format
        reads = (format_value(rest.after, form), format_contribution(rest.contribution, form))
        if reads != (format_value(0, form), format_contribution(0, form)):
            cards.append(rest)
        return cards

    def groups(
        parent: _Node, path: list[str], where: dict[str, str], child: str | None
    ) -> list[_Node]:
        split = path[-1]
        piles = cube.branch(table.columns, where, split)
        gap: Pile = {column: [None] * len(periods) for column in table.columns}
        cards = []
        for value in cube.breakouts[split]:
            card = node(
                value or "(empty)",
                parent.metric,
                [*path, value],
                piles.get(value, gap),
                parent.figure,
            )
            # A value with nothing in either window is not a group of this card.
            if value == child or any(x is not None for side in card.sums for x in side.values()):
                cards.append(card)
        found = group_contributions(
            table.measures[parent.metric].tree, parent.sums, [card.sums for card in cards]
        )
        for card, contribution in zip(cards, found, strict=True):
            card.contribution = contribution
        cards.sort(key=lambda card: -abs(card.contribution or 0))
        shown, rest = [], []
        for rank, card in enumerate(cards):
            drawn = rank < _TOP or (card.path is not None and card.path[-1] == child)
            (shown if drawn else rest).append(card)
        if rest:
            pile = {
                column: [
                    _total(sums) for sums in zip(*(c.pile[column] for c in rest), strict=True)
                ]
                for column in table.columns
            }
            other = node(f"Other ({len(rest)})", parent.metric, None, pile, parent.figure)
            other.contribution = _total([card.contribution for card in rest])
            shown.append(other)
        return shown

    top = node(
        _label(plan.metric, table.labels),
        plan.metric,
        [],
        cube.branch(table.columns, {}, None)[None],
    )
    nodes, at, where = [top], 0, {}
    for split, child in plan.steps:
        parent = nodes[at]
        parent.split = split
        path = [*(parent.path or []), split]
        if split == "drivers":
            cards = drivers(parent, path)
        else:
            cards = groups(parent, path, where, child)
        for card in cards:
            card.parent = at
        nodes += cards
        if child is None:
            break
        followed = [*path, child]
        for i in range(len(nodes) - len(cards), len(nodes)):
            if nodes[i].path == followed:
                at = i
            else:
                nodes[i].dimmed = True
        if split != "drivers":
            where = {**where, split: child}

    points = _points(periods, cube.grains[0], plan)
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
    form = table.measures[node.metric].format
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


def _subtitle(plan: _Plan) -> str:
    text = f"{_dates(plan.after)}, compared with {_dates(plan.before)}"
    after, before = ((last - first).days + 1 for first, last in (plan.after, plan.before))
    return text if after == before else f"{text} ({after} days against {before})"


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
        last 28 days, 4 weeks or 3 months, or half the table if that is shorter.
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
    _request = traitlets.Any().tag(sync=True)  # anything, so that nonsense is answered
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
        table = _read(
            data,
            _metric_list(typed["metrics"]),
            typed["drivers"],
            typed["time"],
            typed["breakouts"],
            typed["labels"],
        )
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
            plan = check_tree_settings(settings, self._table)
        except ValueError as error:
            # Only TraitError makes traitlets roll back a batch of changes.
            raise traitlets.TraitError(str(error)) from None
        # The range reads back as the dates it stands for, also when given as [].
        return [day.isoformat() for day in plan.after] if name == "date_range" else value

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
            "dates": table.cube.dates,
        }

    def _answer(self, change: Any) -> None:
        """Apply a request's picks in order, and say in `_refusal` what became of them."""
        request = change["new"]
        number, picks = None, None
        if isinstance(request, Mapping):
            number, picks = request.get("id"), request.get("picks")
        reasons = []
        if not isinstance(picks, list):
            reasons.append(f"a request holds a list of picks; got {request!r}")
            picks = []
        self._applying = True
        try:
            # The browser sends a pick again, with all that came after it, until it is
            # answered. Applying them in the same order ends where it did before, so a
            # metric picked again cannot undo a path picked after it: that path follows.
            for pick in picks:
                try:
                    self._apply(pick)
                except ValueError as error:
                    reasons.append(str(error))
        finally:
            self._applying = False
        self._redraw()
        self._refusal = {"id": number, "reason": "; ".join(dict.fromkeys(reasons))}

    def _apply(self, pick: Any) -> None:
        """Check the settings a pick would give, then set them as one change."""
        if not isinstance(pick, Mapping) or not set(pick) <= set(_CHECKED):
            raise ValueError(f"a pick holds some of {_options(_CHECKED)}; got {pick!r}")
        changes = _typed(self, dict(pick))
        if "metric" in changes and "path" not in changes:
            changes["path"] = _default_path(self._table, changes["metric"])
        check_tree_settings(self._settings() | changes, self._table)
        # The validators run when all are set, the metric's first.
        with self.hold_trait_notifications():
            for name in sorted(changes, key=lambda name: name != "metric"):
                setattr(self, name, changes[name])

    def _nodes(self) -> tuple[_Plan, list[_Node]]:
        plan = check_tree_settings(self._settings(), self._table)
        return plan, _build(self._table, plan)

    @property
    def contributions(self) -> list[dict[str, Any]]:
        """One row for each card drawn, top first.

        Each has the ``path`` that leads to the card (None for "Other" and
        "Unattributed"), its ``label``, its value ``before`` and ``after``, their
        ``change`` and its ``contribution`` to the change of its parent, in the
        parent's units. A value that is a gap, or a contribution that cannot be worked
        out, is None.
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
        plan, nodes = self._nodes()
        title = self.title or _title(nodes[0])
        subtitle = self.subtitle or _subtitle(plan)
        wires = []
        for i, node in enumerate(nodes):
            if node.parent is None:
                continue
            form = self._table.measures[nodes[node.parent].metric].format
            label = (
                None if node.contribution is None else format_contribution(node.contribution, form)
            )
            colour = _THEME.muted if node.dimmed else _THEME.text
            wires.append(
                Wire(
                    id=f"w{i}",
                    src=f"n{node.parent}",
                    dst=f"n{i}",
                    label=label,
                    label_color=None if label is None else colour,
                )
            )
        # Ids that differ between trees, so that two on one page do not share any.
        cards = [
            (node.row(), self._table.measures[node.metric].format, node.series) for node in nodes
        ]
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
