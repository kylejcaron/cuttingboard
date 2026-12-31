"""The dashboard widget and the rules its settings follow."""

from __future__ import annotations

import warnings
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Final

import anywidget
import narwhals as nw
import traitlets

from cuttingboard._cube import Cube
from cuttingboard._metric import Metric

_STATIC: Final = Path(__file__).parent / "static"

# grain -> smoothing windows on offer, in periods; the first is the default
_WINDOWS: Final = {"day": (7, 28), "week": (4, 13), "month": (3, 12)}
_METHODS: Final = ("rolling", "ewm")
_SLOTS: Final = ("lines", "rows", "columns")
_SETTINGS: Final = (
    "measures",
    *_SLOTS,
    "grain",
    "smooth",
    "smooth_method",
    "smooth_window",
    "share",
    "shared_y",
    "log_scale",
    "include_zero",
    "focus",
    "date_range",
    "title",
    "subtitle",
    "show_settings",
)


def _options(values: Sequence[str]) -> str:
    return ", ".join(repr(value) for value in values) or "none"


def _is_iso_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def _check_measures(measures: list[str], names: list[str]) -> None:
    unknown = [name for name in measures if name not in names]
    if unknown or not measures or len(set(measures)) < len(measures):
        raise ValueError(
            f"measures must be one or more of {_options(names)}, each once; got {measures!r}"
        )


def _check_slots(settings: dict, breakouts: list[str]) -> list[str]:
    """Check the three slots and return the breakouts placed in them."""
    for slot in _SLOTS:
        allowed = ["", *breakouts] if slot == "lines" else ["", *breakouts, "measures"]
        if settings[slot] not in allowed:
            raise ValueError(f"{slot} must be one of {_options(allowed)}; got {settings[slot]!r}")
    held = [settings[slot] for slot in _SLOTS if settings[slot]]
    placed = [name for name in held if name != "measures"]
    if len(set(held)) < len(held) or len(placed) > 2:
        raise ValueError(
            "lines, rows and columns hold at most two breakouts and 'measures', "
            f"each in one slot; got {[settings[slot] for slot in _SLOTS]!r}"
        )
    if len(settings["measures"]) > 1 and "measures" not in held:
        raise ValueError("several measures need rows or columns to be 'measures'")
    return placed


def check_settings(settings: dict, spec: dict) -> None:
    """Check that a complete set of settings can be drawn together.

    Parameters
    ----------
    settings
        Every setting of the widget by name.
    spec
        What the table offers: the widget's ``_spec``.

    Raises
    ------
    ValueError
        Naming what is allowed instead.
    """
    _check_measures(settings["measures"], [measure["name"] for measure in spec["measures"]])
    values = {breakout["name"]: breakout["values"] for breakout in spec["breakouts"]}
    placed = _check_slots(settings, list(values))

    # Lines colour the charts; without them, the only placed breakout does.
    coloured = settings["lines"] or (placed[0] if len(placed) == 1 else "")
    focus = settings["focus"]
    if focus and not coloured:
        raise ValueError(f"focus={focus!r} needs a breakout on lines to pick values from")
    if any(value not in values.get(coloured, ()) for value in focus):
        raise ValueError(
            f"focus must hold values of {coloured!r}: {_options(values[coloured])}; got {focus!r}"
        )

    if settings["grain"] not in spec["grains"]:
        raise ValueError(
            f"grain must be one of {_options(list(spec['grains']))}; got {settings['grain']!r}"
        )
    if settings["smooth_method"] not in _METHODS:
        raise ValueError(
            f"smooth_method must be one of {_options(_METHODS)}; got {settings['smooth_method']!r}"
        )
    window = settings["smooth_window"]
    if not isinstance(window, int) or window < 2:
        raise ValueError(f"smooth_window must be a whole number, 2 or more; got {window!r}")
    if settings["log_scale"] and settings["include_zero"]:
        raise ValueError("a log scale has no zero: set log_scale=False or include_zero=False")

    span = settings["date_range"]
    first, last = spec["dates"]
    if span and not (
        len(span) == 2
        and all(_is_iso_date(day) for day in span)
        and span[0] <= span[1]
        and span[0] <= last
        and span[1] >= first
    ):
        raise ValueError(
            f"date_range must be [] or a start and end date that overlap {first} to {last}; "
            f"got {span!r}"
        )


def _metric_list(metrics: str | Metric | Sequence[str | Metric]) -> list[Metric]:
    if isinstance(metrics, str | Metric):
        metrics = [metrics]
    listed = [Metric(metric) if isinstance(metric, str) else metric for metric in metrics]
    if not listed:
        raise ValueError("metrics must name at least one column or Metric")
    names = [metric.name for metric in listed]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"metrics must have different names; repeated: {_options(repeated)}")
    return listed


def _build_spec(
    cube: Cube,
    metrics: list[Metric],
    components: list[str],
    labels: Mapping[str, str],
) -> dict[str, Any]:
    def label(name: str) -> str:
        if name in labels:
            return labels[name]
        spaced = name.replace("_", " ")
        return spaced[:1].upper() + spaced[1:]

    declared = {metric.name for metric in metrics}
    parts = [Metric(name) for name in components if name not in declared]
    return {
        "measures": [
            {
                "name": metric.name,
                "label": label(metric.name),
                "formula": metric.formula or metric.name,
                "tree": metric.tree,
                "components": metric.components,
                "format": metric.format,
                "is_metric": metric.name in declared,
            }
            for metric in [*metrics, *parts]
        ],
        "breakouts": [
            {"name": name, "label": label(name), "values": values}
            for name, values in cube.breakouts.items()
        ],
        "grains": {grain: list(_WINDOWS[grain]) for grain in cube.grains},
        "dates": cube.dates,
    }


def _needed(spec: dict, settings: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """List the breakouts and columns the charts need, both in a fixed order."""
    held = {settings[slot] for slot in _SLOTS}
    by = [breakout["name"] for breakout in spec["breakouts"] if breakout["name"] in held]
    used = {
        column
        for measure in spec["measures"]
        if measure["name"] in settings["measures"]
        for column in measure["components"]
    }
    every = dict.fromkeys(
        column for measure in spec["measures"] for column in measure["components"]
    )
    return by, [column for column in every if column in used]


class CuttingBoard(anywidget.AnyWidget):
    """Time series charts of a long table, re-cut by the reader without more code.

    Show it in marimo with ``mo.ui.anywidget(board)``. Every setting below is also
    an attribute of the same name that can be read and assigned.

    Parameters
    ----------
    data
        A pandas, polars or pyarrow table: one row per date and combination of
        dimension values, one column per measure. Rows that share a date and
        combination are added up.
    metrics
        Column names, or `Metric` where a formula or format is needed. Required.
    time
        The date column: dates, timestamps or text that starts ``YYYY-MM-DD``.
        Default ``"date"``.
    breakouts
        The dimension columns on offer. Default None: every text, category or yes/no
        column that is not the date and not used by a metric. One name may be given
        as text.
    labels
        Display names for columns and metrics, ``{name: text}``. Default None: the
        name with spaces for underscores, capitalised.
    measures
        One name or a list: metrics and the columns their formulas use. Default None:
        the first metric.
    lines
        A breakout drawn as lines within each chart. Default ``""``: none.
    rows
        A breakout or ``"measures"``, down the grid of charts. Default ``""``: none,
        unless several measures need a slot.
    columns
        A breakout or ``"measures"``, across the grid. Default ``""``: none, unless
        several measures need a slot and `rows` is taken.
    grain
        ``"day"``, ``"week"`` or ``"month"``. Default None: the table's own.
    smooth
        Whether to add a smoothed line. Default False.
    smooth_method
        ``"rolling"`` or ``"ewm"``. Default ``"rolling"``.
    smooth_window
        Periods smoothed over, 2 or more. Default None: 7, 4 or 3 for day, week or
        month.
    share
        Whether to draw each line as a share of the total. Default False.
    shared_y
        Whether charts share one y axis. Default True.
    log_scale
        Whether y axes are logarithmic. Default False.
    include_zero
        Whether y axes start at zero; not together with `log_scale`. Default False.
    focus
        Values of the breakout that colours the lines; the others are grayed.
        Default ``()``: all in colour.
    date_range
        Start and end date, both included. Default None: all dates.
    title
        Heading. Default ``""``: written from what is drawn.
    subtitle
        Line under the title. Default ``""``.
    show_settings
        Whether the settings card starts open. Default True.

    Raises
    ------
    ValueError
        If the table cannot be summed or a setting cannot be drawn.

    Warns
    -----
    UserWarning
        If the table is too short for `grain`, which becomes the table's own, or
        `date_range` lies wholly outside the periods drawn, which becomes all dates.
    """

    _esm = _STATIC / "widget.js"
    _css = _STATIC / "widget.css"

    _spec = traitlets.Dict().tag(sync=True)
    _data = traitlets.Dict().tag(sync=True)
    measures = traitlets.List(traitlets.Unicode()).tag(sync=True)
    lines = traitlets.Unicode("").tag(sync=True)
    rows = traitlets.Unicode("").tag(sync=True)
    columns = traitlets.Unicode("").tag(sync=True)
    grain = traitlets.Unicode("day").tag(sync=True)
    smooth = traitlets.Bool(False).tag(sync=True)
    smooth_method = traitlets.Unicode("rolling").tag(sync=True)
    smooth_window = traitlets.Int(7).tag(sync=True)
    share = traitlets.Bool(False).tag(sync=True)
    shared_y = traitlets.Bool(True).tag(sync=True)
    log_scale = traitlets.Bool(False).tag(sync=True)
    include_zero = traitlets.Bool(False).tag(sync=True)
    # The setting replaces the unused `DOMWidget.focus()` method.
    focus = traitlets.List(traitlets.Unicode()).tag(sync=True)  # ty: ignore[incompatible-attribute-override]
    date_range = traitlets.List(traitlets.Unicode()).tag(sync=True)
    title = traitlets.Unicode("").tag(sync=True)
    subtitle = traitlets.Unicode("").tag(sync=True)
    show_settings = traitlets.Bool(True).tag(sync=True)

    def __init__(
        self,
        data: Any,
        *,
        metrics: str | Metric | Sequence[str | Metric],
        time: str = "date",
        breakouts: str | Sequence[str] | None = None,
        labels: Mapping[str, str] | None = None,
        measures: str | Sequence[str] | None = None,
        lines: str = "",
        rows: str = "",
        columns: str = "",
        grain: str | None = None,
        smooth: bool = False,
        smooth_method: str = "rolling",
        smooth_window: int | None = None,
        share: bool = False,
        shared_y: bool = True,
        log_scale: bool = False,
        include_zero: bool = False,
        focus: str | Sequence[str] = (),
        date_range: Sequence[str | date] | None = None,
        title: str = "",
        subtitle: str = "",
        show_settings: bool = True,
    ) -> None:
        metrics = _metric_list(metrics)
        components = list(dict.fromkeys(c for metric in metrics for c in metric.components))
        cube = Cube(data, time=time, breakouts=breakouts, components=components)
        labels = labels or {}
        columns_of_data = nw.from_native(data, eager_only=True).columns
        names = dict.fromkeys([*(metric.name for metric in metrics), *columns_of_data])
        unknown = [name for name in labels if name not in names]
        if unknown:
            raise ValueError(
                f"labels names {_options(unknown)}; it may name {_options(list(names))}"
            )
        spec = _build_spec(cube, metrics, components, labels)

        if grain is None:
            grain = cube.grains[0]
        elif grain in _WINDOWS and grain not in cube.grains:
            warnings.warn(
                f"grain={grain!r} is not on offer for this table; using {cube.grains[0]!r}",
                stacklevel=2,
            )
            grain = cube.grains[0]

        span = [str(day)[:10] for day in date_range or ()]
        first, last = cube.dates
        if (
            len(span) == 2
            and all(_is_iso_date(day) for day in span)
            and span[0] <= span[1]
            and (span[0] > last or span[1] < first)
        ):
            warnings.warn(
                f"date_range={span!r} is outside what the table draws ({first} to {last}); "
                "using all dates",
                stacklevel=2,
            )
            span = []

        if measures is None:
            measures = [metrics[0].name]
        measures = [measures] if isinstance(measures, str) else list(measures)
        if len(measures) > 1 and "measures" not in (rows, columns):
            if not rows:
                rows = "measures"
            elif not columns:
                columns = "measures"

        settings = {
            "measures": measures,
            "lines": lines,
            "rows": rows,
            "columns": columns,
            "grain": grain,
            "smooth": smooth,
            "smooth_method": smooth_method,
            # An unknown grain has no window; check_settings refuses the grain.
            "smooth_window": _WINDOWS.get(grain, (2,))[0]
            if smooth_window is None
            else smooth_window,
            "share": share,
            "shared_y": shared_y,
            "log_scale": log_scale,
            "include_zero": include_zero,
            "focus": [focus] if isinstance(focus, str) else list(focus),
            "date_range": span,
            "title": title,
            "subtitle": subtitle,
            "show_settings": show_settings,
        }
        check_settings(settings, spec)

        self._cube = cube
        super().__init__(_spec=spec, _data=cube.view(*_needed(spec, settings)), **settings)

    @traitlets.validate(*_SETTINGS)
    def _validate_setting(self, proposal: Any) -> Any:
        settings = {name: getattr(self, name) for name in _SETTINGS}
        settings[proposal["trait"].name] = proposal["value"]
        try:
            check_settings(settings, self._spec)
        except ValueError as error:
            # Only TraitError makes traitlets roll back a batch of changes.
            raise traitlets.TraitError(str(error)) from None
        return proposal["value"]

    @traitlets.observe("measures", *_SLOTS)
    def _sum_again(self, _change: Any) -> None:
        settings = {name: getattr(self, name) for name in ("measures", *_SLOTS)}
        by, columns = _needed(self._spec, settings)
        if (by, columns) != (self._data["by"], self._data["columns"]):
            self._data = self._cube.view(by, columns)
