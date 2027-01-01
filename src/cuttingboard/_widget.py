"""The dashboard widget and the rules its settings follow."""

from __future__ import annotations

import contextlib
import copy
import math
import warnings
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from numbers import Real
from pathlib import Path
from typing import Any, Final

import anywidget
import narwhals as nw
import traitlets

from cuttingboard._cube import MISSING, Cube, Filters
from cuttingboard._metric import Metric

_STATIC: Final = Path(__file__).parent / "static"

# grain -> smoothing windows on offer, in periods; the first is the default
_WINDOWS: Final = {"day": (7, 28), "week": (4, 13), "month": (3, 12)}
_METHODS: Final = ("rolling", "ewm")
_SLOTS: Final = ("lines", "rows", "columns")
# the settings that `check_settings` has a rule for
_CHECKED: Final = (
    "measures",
    *_SLOTS,
    "grain",
    "smooth_method",
    "smooth_window",
    "log_scale",
    "include_zero",
    "focus",
    "date_range",
    "vlines",
    "hlines",
    "filters",
)


# what a message says an argument takes, by the kind of its trait
_KINDS: Final[dict[type, str]] = {
    traitlets.Bool: "True or False",
    traitlets.Int: "a whole number, 2 or more",
    traitlets.Unicode: "text",
    traitlets.List: "text or a list of text",
}
# the arguments that need other words
_WORDS: Final = {
    "metrics": "a column name or Metric, or a list of them",
    "breakouts": "a column name or a list of them",
    "labels": "a dict of names to display names",
    "date_range": "[] or a start and end date",
    "vlines": "a date, a list of dates, or a dict of dates to labels",
    "hlines": "a dict of measures to a value, a list of values, or a dict of values to labels",
    "filters": "a dict of breakouts to a value, a list of values, or {'exclude': values}",
}
# the arguments that are no setting, with the trait each must pass
_ARGUMENTS: Final[dict[str, Any]] = {
    "metrics": traitlets.List(traitlets.Union([traitlets.Unicode(), traitlets.Instance(Metric)])),
    "time": traitlets.Unicode(),
    "breakouts": traitlets.List(traitlets.Unicode()),
    "labels": traitlets.Dict(key_trait=traitlets.Unicode(), value_trait=traitlets.Unicode()),
}
# the arguments for which None asks for the default
_OPTIONAL: Final = ("breakouts", "measures", "grain", "smooth_window")


def _listed(value: Any) -> Any:
    """One value or several as a list, and None as none; anything else is returned as it is."""
    if value is None:
        return []
    if isinstance(value, str | Metric):
        return [value]
    return list(value) if isinstance(value, Iterable) else value


def _day(value: Any) -> str:
    """Cut a date or time to its day, as text; leave other text whole, to be refused."""
    text = str(value)
    return text[:10] if text[10:11] in ("", " ", "T") else text


def _options(values: Sequence[str]) -> str:
    return ", ".join(repr(value) for value in values) or "none"


def _is_day(text: str) -> bool:
    """Whether `text` is a date written ``YYYY-MM-DD``."""
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def _is_range(span: list[str]) -> bool:
    """Whether `span` is a start and an end date, in order, as ``YYYY-MM-DD`` text."""
    return len(span) == 2 and all(map(_is_day, span)) and span[0] <= span[1]


def _labelled(value: Any, key: Callable[[Any], Any]) -> dict[Any, str]:
    """Positions as ``{position: label}``; labels at one position are joined."""
    if isinstance(value, Mapping):
        pairs = list(value.items())
    else:
        listed = _listed(value)
        pairs = [(position, "") for position in (listed if isinstance(listed, list) else [listed])]
    lines: dict[Any, str] = {}
    for position, label in pairs:
        place = key(position)
        held = lines.get(place)
        lines[place] = f"{held}, {label}" if held and label else held or label
    return lines


def _texts(value: Any) -> Any:
    """One filter value or several as the text the charts show, and None as none.

    A dict, or a list within the list, is left as it is for `_check_filters` to refuse.
    """
    if isinstance(value, Mapping):
        return value
    listed = _listed(value)
    texts = []
    for item in listed if isinstance(listed, list) else [listed]:
        # NaN is the one number that does not equal itself.
        if item is None or (isinstance(item, Real) and item != item):
            texts.append(MISSING)
        else:
            nested = isinstance(item, Iterable) and not isinstance(item, str)
            texts.append(item if nested else str(item))
    return texts


def _without_empty(filters: Mapping[str, Any]) -> dict[str, Any]:
    """Drop the filters with no values, which are no filter."""
    return {
        name: picked for name, picked in filters.items() if picked not in ([], {"exclude": []})
    }


def _filtered(value: Any) -> Any:
    """Turn the values of ``filters`` into lists of text; a non-dict is left for the type check."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        return value
    return {
        name: {key: _texts(values) for key, values in picked.items()}
        if isinstance(picked, Mapping)
        else _texts(picked)
        for name, picked in value.items()
    }


def _number(value: Any) -> float:
    if isinstance(value, Real) and not isinstance(value, bool):
        # An integer too large for a float is refused below, as it could not be drawn.
        with contextlib.suppress(OverflowError):
            return float(value)
    raise ValueError(f"hlines must be numbers; got {value!r}")


def _measured_lines(value: Any) -> Any:
    """``hlines`` as ``{measure: {value: label}}``; a non-dict is left for the type check."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        return value
    return {name: _labelled(lines, _number) for name, lines in value.items()}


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
        got = ", ".join(f"{slot}={settings[slot]!r}" for slot in _SLOTS)
        raise ValueError(
            "lines, rows and columns hold at most two breakouts and 'measures', "
            f"each in one slot; got {got}"
        )
    if len(settings["measures"]) > 1 and "measures" not in held:
        raise ValueError("several measures need rows or columns to be 'measures'")
    return placed


def _check_filters(filters: Filters, breakouts: list[str]) -> None:
    for name, picked in filters.items():
        if name not in breakouts:
            raise ValueError(
                f"filters must name breakouts in {_options(breakouts)}; got {name!r}. "
                "Any other column must be named in breakouts="
            )
        values = picked
        if isinstance(picked, dict) and list(picked) == ["exclude"]:
            values = picked["exclude"]
        if not (isinstance(values, list) and all(isinstance(value, str) for value in values)):
            raise ValueError(
                f"filters[{name!r}] must be a list of text or {{'exclude': a list of text}}; "
                f"got {picked!r}"
            )


def check_settings(settings: dict, spec: dict) -> None:
    """Check that a complete set of settings can be drawn together.

    Parameters
    ----------
    settings
        The settings by name; those with no rule may be left out.
    spec
        What the table offers: the widget's ``_spec``.

    Raises
    ------
    ValueError
        Naming what is allowed instead.
    """
    names = [measure["name"] for measure in spec["measures"]]
    _check_measures(settings["measures"], names)
    values = {breakout["name"]: breakout["values"] for breakout in spec["breakouts"]}
    placed = _check_slots(settings, list(values))
    _check_filters(settings["filters"], list(values))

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
    if span and not (_is_range(span) and span[0] <= last and span[1] >= first):
        raise ValueError(
            f"date_range must be [] or a start and end date that overlap {first} to {last}; "
            f"got {span!r}"
        )

    # Lines outside the drawn dates or values are left off the charts, not refused.
    bad_days = [day for day in settings["vlines"] if not _is_day(day)]
    if bad_days:
        raise ValueError(f"vlines must be dates written YYYY-MM-DD; got {_options(bad_days)}")
    unknown = [name for name in settings["hlines"] if name not in names]
    if unknown:
        raise ValueError(
            f"hlines must name measures in {_options(names)}; got {_options(unknown)}"
        )
    for name, lines in settings["hlines"].items():
        if not all(math.isfinite(number) for number in lines):
            raise ValueError(
                f"hlines values must be finite numbers; got {list(lines)!r} for {name!r}"
            )


def _metric_list(metrics: Sequence[str | Metric]) -> list[Metric]:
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


def _keeping_nothing(filters: Filters, breakouts: Mapping[str, list[str]]) -> list[str]:
    """Describe each filter that keeps none of its breakout's values."""
    found = []
    for name, picked in filters.items():
        excluded = isinstance(picked, dict)
        listed = set(picked["exclude"] if isinstance(picked, dict) else picked)
        values = breakouts[name]
        if all((value in listed) == excluded for value in values):
            more = f" and {len(values) - 10} more" if len(values) > 10 else ""
            found.append(
                f"filters={{{name!r}: {picked!r}}} keeps none of the values of {name!r}, "
                f"which are {_options(values[:10])}{more}"
            )
    return found


def _needed(spec: dict, settings: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """List the breakouts and columns the charts need."""
    held = {settings[slot] for slot in _SLOTS}
    by = [breakout["name"] for breakout in spec["breakouts"] if breakout["name"] in held]
    columns = dict.fromkeys(
        column
        for measure in spec["measures"]
        if measure["name"] in settings["measures"]
        for column in measure["components"]
    )
    return by, list(columns)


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
    include_incomplete
        Whether to draw a week or month cut short at either end of the table.
        Default False: only complete ones are drawn.
    focus
        Values of the breakout that colours the lines; the others are grayed.
        Default ``()``: all in colour, as with None.
    filters
        The rows to draw, ``{breakout: values}``: one value or a list keeps the rows
        with any of them, ``{"exclude": values}`` the rows with none of them. Values
        are compared as the text the charts show; None or NaN in a list is
        ``"(missing)"``. An empty list or None is no filter. Default None: all rows.
    date_range
        Start and end date, both included. Default None: all dates.
    vlines
        Dates marked by a vertical line, ``YYYY-MM-DD``: one date, a list of them, or
        ``{date: label}``. Default None: no lines.
    hlines
        Values marked by a horizontal line on a measure's charts, ``{measure: value}``,
        a list of values, or ``{value: label}``. Default None: no lines.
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
        Also if a breakout's filter keeps none of its values; that filter is kept.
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
    include_incomplete = traitlets.Bool(False).tag(sync=True)
    # The setting replaces the unused `DOMWidget.focus()` method.
    focus = traitlets.List(traitlets.Unicode()).tag(sync=True)  # ty: ignore[incompatible-attribute-override]
    date_range = traitlets.List(traitlets.Unicode()).tag(sync=True)
    # What it holds is checked by `_check_filters`, whose messages say what is allowed.
    filters = traitlets.Dict().tag(sync=True)
    vlines = traitlets.Dict(key_trait=traitlets.Unicode(), value_trait=traitlets.Unicode()).tag(
        sync=True
    )
    hlines = traitlets.Dict(
        key_trait=traitlets.Unicode(),
        value_trait=traitlets.Dict(key_trait=traitlets.Float(), value_trait=traitlets.Unicode()),
    ).tag(sync=True)
    title = traitlets.Unicode("").tag(sync=True)
    subtitle = traitlets.Unicode("").tag(sync=True)
    show_settings = traitlets.Bool(True).tag(sync=True)

    def __init__(  # noqa: PLR0913  (one keyword per setting, which is the API)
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
        include_incomplete: bool = False,
        focus: str | Sequence[str] | None = (),
        date_range: Sequence[str | date] | None = None,
        filters: Mapping[str, object] | None = None,
        vlines: str | date | Sequence[str | date] | Mapping[str | date, str] | None = None,
        hlines: Mapping[str, float | Sequence[float] | Mapping[float, str]] | None = None,
        title: str = "",
        subtitle: str = "",
        show_settings: bool = True,
    ) -> None:
        dates = _listed(date_range)
        if isinstance(dates, list):
            dates = [_day(day) for day in dates]
        settings = self._typed(
            {
                "metrics": _listed(metrics),
                "time": time,
                "breakouts": None if breakouts is None else _listed(breakouts),
                "labels": dict(labels or {}) if isinstance(labels, Mapping | None) else labels,
                "measures": None if measures is None else _listed(measures),
                "lines": lines,
                "rows": rows,
                "columns": columns,
                "grain": grain,
                "smooth": smooth,
                "smooth_method": smooth_method,
                "smooth_window": smooth_window,
                "share": share,
                "shared_y": shared_y,
                "log_scale": log_scale,
                "include_zero": include_zero,
                "include_incomplete": include_incomplete,
                "focus": _listed(focus),
                "date_range": dates,
                "filters": _filtered(filters),
                "vlines": _labelled(vlines, _day),
                "hlines": _measured_lines(hlines),
                "title": title,
                "subtitle": subtitle,
                "show_settings": show_settings,
            }
        )
        metrics = _metric_list(settings.pop("metrics"))
        time, breakouts, labels = (settings.pop(name) for name in ("time", "breakouts", "labels"))
        components = list(dict.fromkeys(c for metric in metrics for c in metric.components))
        cube = Cube(data, time=time, breakouts=breakouts, components=components)
        columns_of_data = nw.from_native(data, eager_only=True).columns
        names = dict.fromkeys([*(metric.name for metric in metrics), *columns_of_data])
        unknown = [name for name in labels if name not in names]
        if unknown:
            raise ValueError(
                f"labels names {_options(unknown)}; it may name {_options(list(names))}"
            )
        spec = _build_spec(cube, metrics, components, labels)

        if settings["grain"] is None:
            settings["grain"] = cube.grains[0]
        elif settings["grain"] in _WINDOWS and settings["grain"] not in cube.grains:
            warnings.warn(
                f"grain={settings['grain']!r} is not on offer for this table; "
                f"using {cube.grains[0]!r}",
                stacklevel=2,
            )
            settings["grain"] = cube.grains[0]

        span = settings["date_range"]
        first, last = cube.dates
        if _is_range(span) and (span[0] > last or span[1] < first):
            warnings.warn(
                f"date_range={span!r} is outside what the table draws ({first} to {last}); "
                "using all dates",
                stacklevel=2,
            )
            settings["date_range"] = []

        if settings["measures"] is None:
            settings["measures"] = [metrics[0].name]
        if len(settings["measures"]) > 1 and "measures" not in (rows, columns):
            if not rows:
                settings["rows"] = "measures"
            elif not columns:
                settings["columns"] = "measures"

        if settings["smooth_window"] is None:
            # An unknown grain has no window; check_settings refuses the grain.
            settings["smooth_window"] = _WINDOWS.get(settings["grain"], (2,))[0]
        check_settings(settings, spec)
        # Dropped only now, so that an unknown name is refused even with no values.
        settings["filters"] = _without_empty(settings["filters"])
        for message in _keeping_nothing(settings["filters"], cube.breakouts):
            warnings.warn(message, stacklevel=2)

        self._cube = cube
        data = cube.view(*_needed(spec, settings), settings["filters"])
        super().__init__(_spec=spec, _data=data, **settings)

    def _typed(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Check the type of each argument, and turn NumPy scalars into Python ones."""
        traits: dict[str, Any] = self.class_traits() | _ARGUMENTS
        typed = {}
        for name, value in arguments.items():
            if value is None and name in _OPTIONAL:
                typed[name] = None
                continue
            plain = value.item() if getattr(value, "shape", None) == () else value
            try:
                typed[name] = traits[name].validate(self, plain)
            except traitlets.TraitError:
                kind = _WORDS.get(name) or _KINDS[type(traits[name])]
                raise ValueError(f"{name} must be {kind}; got {value!r}") from None
        return typed

    @traitlets.validate(*_CHECKED)
    def _validate_setting(self, proposal: Any) -> Any:
        name, value = proposal["trait"].name, proposal["value"]
        settings = {other: getattr(self, other) for other in _CHECKED}
        settings[name] = value
        try:
            check_settings(settings, self._spec)
        except ValueError as error:
            # Only TraitError makes traitlets roll back a batch of changes.
            raise traitlets.TraitError(str(error)) from None
        # Copied, so that a list the caller changes later does not change the setting.
        return _without_empty(copy.deepcopy(value)) if name == "filters" else value

    @traitlets.observe("measures", *_SLOTS, "filters")
    def _sum_again(self, _change: Any) -> None:
        settings = {name: getattr(self, name) for name in ("measures", *_SLOTS)}
        by, columns = _needed(self._spec, settings)
        drawn = (self._data["by"], set(self._data["columns"]), self._data["filters"])
        if (by, set(columns), self.filters) != drawn:
            self._data = self._cube.view(by, columns, self.filters)
