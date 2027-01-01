import json
import warnings
from datetime import date, timedelta
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd
import polars as pl
import pytest
import traitlets

from cuttingboard import CuttingBoard, Metric
from cuttingboard._widget import check_settings

SLOT_CASES = json.loads((Path(__file__).parent / "slot_cases.json").read_text())

_ROWS = [
    (date(2026, 6, 1) + timedelta(i), platform, market, channel)
    for i in range(14)
    for platform in ("ios", "web")
    for market in ("US", "UK")
    for channel in ("ad", "seo")
]
TABLE = pl.DataFrame(
    _ROWS, schema=["date", "platform", "market", "channel"], orient="row"
).with_columns(orders=pl.lit(1), sessions=pl.lit(10), a=pl.lit(1), b=pl.lit(2))

SETTINGS = (
    "measures lines rows columns grain smooth smooth_method smooth_window share shared_y "
    "log_scale include_zero include_incomplete focus date_range vlines hlines title subtitle "
    "show_settings filters"
).split()


def _board(metrics=("orders", "sessions"), **settings):
    return CuttingBoard(TABLE, metrics=metrics, **settings)


def _read(board):
    return {name: getattr(board, name) for name in SETTINGS}


def test_a_metric_name_stands_for_a_plain_metric():
    assert _board(["orders"])._spec == _board([Metric("orders")])._spec
    assert _board("orders")._spec == _board([Metric("orders")])._spec


def test_the_spec_lists_metrics_then_the_other_formula_columns():
    board = _board(
        [Metric("rate", formula="orders / sessions", format="percent"), "orders"],
        labels={"sessions": "Visits", "platform": "OS"},
    )
    assert board._spec["measures"] == [
        {
            "name": "rate",
            "label": "Rate",
            "formula": "orders / sessions",
            "tree": ["/", "orders", "sessions"],
            "components": ["orders", "sessions"],
            "format": "percent",
            "is_metric": True,
        },
        {
            "name": "orders",
            "label": "Orders",
            "formula": "orders",
            "tree": "orders",
            "components": ["orders"],
            "format": "number",
            "is_metric": True,
        },
        {
            "name": "sessions",
            "label": "Visits",
            "formula": "sessions",
            "tree": "sessions",
            "components": ["sessions"],
            "format": "number",
            "is_metric": False,
        },
    ]
    assert [(b["name"], b["label"]) for b in board._spec["breakouts"]] == [
        ("platform", "OS"),
        ("market", "Market"),
        ("channel", "Channel"),
    ]
    assert board._spec["grains"] == {"day": [7, 28], "week": [4, 13]}


@pytest.mark.parametrize("case", SLOT_CASES)
def test_slot_layouts_shared_with_the_browser(case):
    board = _board("orders")
    measures = ["orders", "sessions"][: case["measures"]]
    spec = _board()._spec
    settings = _read(board) | {"measures": measures}
    # A case with no "repaired" is one the browser leaves as it is.
    check_settings(settings | case.get("repaired", case["slots"]), spec)
    if case["valid"]:
        check_settings(settings | case["slots"], spec)
    else:
        with pytest.raises(ValueError):
            check_settings(settings | case["slots"], spec)


@pytest.mark.parametrize(
    "scale", [{"log_scale": True}, {"include_zero": True}], ids=["log", "zero"]
)
def test_every_setting_reads_back_as_passed(scale):
    passed = {
        "measures": ["sessions", "orders"],
        "lines": "platform",
        "rows": "market",
        "columns": "measures",
        "grain": "week",
        "smooth": True,
        "smooth_method": "ewm",
        "smooth_window": 5,
        "share": True,
        "shared_y": False,
        "focus": ["ios"],
        "date_range": ["2026-06-02", "2026-06-09"],
        "vlines": {"2026-06-05": "Launch"},
        "hlines": {"orders": {2.0: "Target"}},
        "title": "Title",
        "subtitle": "Subtitle",
        "include_incomplete": True,
        "show_settings": False,
        "filters": {"market": ["US"], "channel": {"exclude": ["ad"]}},
    } | scale
    read = _read(_board(**passed))
    assert read == {"log_scale": False, "include_zero": False} | passed
    assert _read(_board(**read)) == read


@pytest.mark.parametrize(
    ("setting", "passed", "read"),
    [
        ("vlines", "2026-06-05", {"2026-06-05": ""}),
        ("vlines", [date(2026, 6, 5), "2026-06-09"], {"2026-06-05": "", "2026-06-09": ""}),
        ("vlines", {date(2026, 6, 5): "Launch"}, {"2026-06-05": "Launch"}),
        ("vlines", {"2026-06-05 09:00": "A", "2026-06-05 15:00": "B"}, {"2026-06-05": "A, B"}),
        ("vlines", np.datetime64("2026-06-05"), {"2026-06-05": ""}),
        ("hlines", {"orders": 2}, {"orders": {2.0: ""}}),
        ("hlines", {"orders": [2, 3.5]}, {"orders": {2.0: "", 3.5: ""}}),
        ("hlines", {"orders": np.int64(2)}, {"orders": {2.0: ""}}),
        ("filters", {"market": "US"}, {"market": ["US"]}),
        ("filters", {"market": {"exclude": "US"}}, {"market": {"exclude": ["US"]}}),
        # The table has no missing values, so these filters keep nothing and warn.
        pytest.param(
            "filters",
            {"market": [None]},
            {"market": ["(missing)"]},
            marks=pytest.mark.filterwarnings("ignore:filters:UserWarning"),
        ),
        pytest.param(
            "filters",
            {"market": [float("nan")]},
            {"market": ["(missing)"]},
            marks=pytest.mark.filterwarnings("ignore:filters:UserWarning"),
        ),
        ("filters", {"market": [], "channel": {"exclude": []}}, {}),
        ("filters", {"market": None}, {}),
    ],
)
def test_short_forms_are_read_back_in_full(setting, passed, read):
    assert getattr(_board(**{setting: passed}), setting) == read


def test_filter_values_are_the_text_the_charts_show():
    table = pl.DataFrame(
        {
            "date": [date(2026, 6, 1)] * 4,
            "is_new": [True, False, False, True],
            "store": [12, 12, 7, 7],
            "orders": [1, 2, 4, 8],
        }
    )
    board = CuttingBoard(
        table,
        metrics="orders",
        breakouts=["is_new", "store"],
        filters={"is_new": False, "store": 12},
    )
    assert board.filters == {"is_new": ["False"], "store": ["12"]}
    assert board._data["grains"]["day"]["series"] == [{"key": [], "values": {"orders": [2]}}]


def test_a_bad_reference_line_assignment_keeps_the_old_one():
    board = _board(hlines={"orders": 2})
    with pytest.raises(traitlets.TraitError):
        board.hlines = {"refunds": {1.0: ""}}
    assert board.hlines == {"orders": {2.0: ""}}


@pytest.mark.parametrize(
    ("slots", "placed"),
    [
        ({}, ("measures", "")),
        ({"rows": "market"}, ("market", "measures")),
        ({"rows": "market", "columns": "platform"}, None),
    ],
)
def test_several_measures_are_given_a_free_slot(slots, placed):
    if placed is None:
        with pytest.raises(ValueError, match="measures"):
            _board(["a", "b"], measures=["a", "b"], **slots)
    else:
        board = _board(["a", "b"], measures=["a", "b"], **slots)
        assert (board.rows, board.columns) == placed


@pytest.mark.parametrize(
    ("settings", "allowed"),
    [
        ({"measures": "refunds"}, "'orders'"),
        ({"measures": ["orders", "orders"]}, "'sessions'"),
        ({"rows": "nope"}, "'platform'"),
        ({"focus": ["ios"]}, "lines"),
        ({"lines": "platform", "focus": ["US"]}, "'ios'"),
        ({"grain": "hour"}, "'week'"),
        ({"smooth_method": "mean"}, "'rolling'"),
        ({"smooth_window": 1}, "2 or more"),
        ({"smooth_window": "7"}, "2 or more"),
        ({"date_range": ["2026-06-09", "2026-06-02"]}, "2026-06-14"),
        ({"log_scale": True, "include_zero": True}, "include_zero=False"),
        ({"labels": {"refunds": "Refunds"}}, "refunds"),
        ({"metrics": ["orders", Metric("orders", formula="a + b")]}, "orders"),
        ({"metrics": []}, "at least one"),
        ({"metrics": ["orders", 3]}, "metrics must be a column name or Metric"),
        ({"smooth": "yes"}, "smooth must be True or False"),
        ({"title": None}, "title must be text"),
        ({"focus": 1}, "focus must be text or a list of text"),
        ({"grain": ["day"]}, "grain must be text"),
        ({"date_range": 5}, "date_range must be"),
        ({"labels": ["orders"]}, "labels must be"),
        ({"breakouts": 3}, "breakouts must be"),
        ({"time": 3}, "time must be text"),
        ({"vlines": "June 5"}, "vlines must be dates"),
        ({"vlines": "2026-06-155"}, "vlines must be dates"),
        ({"date_range": ["2026-06-02", "2026-06-155"]}, "date_range must be"),
        ({"vlines": 5}, "vlines must be"),
        ({"hlines": {"refunds": 2}}, "hlines must name measures"),
        ({"hlines": {"orders": float("nan")}}, "finite"),
        ({"hlines": {"orders": True}}, "hlines must be numbers"),
        ({"hlines": {"orders": [[2]]}}, "hlines must be numbers"),
        ({"hlines": {"orders": 10**400}}, "hlines must be numbers"),
        ({"hlines": 2}, "hlines must be"),
        ({"filters": {"nope": "US"}}, "'platform'"),
        ({"filters": {"market": {"only": ["US"]}}}, "exclude"),
        ({"filters": "US"}, "filters must be"),
        ({"filters": {"nope": []}}, "'platform'"),
        ({"filters": {"market": {"exclude": {"only": ["US"]}}}}, "filters must be"),
    ],
)
def test_bad_arguments_are_refused_saying_what_is_allowed(settings, allowed):
    with pytest.raises(ValueError, match=allowed):
        CuttingBoard(TABLE, **{"metrics": ["orders", "sessions"]} | settings)


@pytest.mark.parametrize(
    ("setting", "value", "drawn"),
    [
        ("grain", "month", "day"),
        ("date_range", ["2026-01-01", "2026-01-31"], []),
        ("filters", {"market": ["FR"]}, {"market": ["FR"]}),
        ("filters", {"market": {"exclude": ["US", "UK"]}}, {"market": {"exclude": ["US", "UK"]}}),
    ],
)
def test_settings_the_table_no_longer_fits_warn(setting, value, drawn):
    with pytest.warns(UserWarning, match=setting):
        board = _board(**{setting: value})
    assert getattr(board, setting) == drawn


def test_labels_can_be_any_mapping_and_one_breakout_a_text():
    board = _board(labels=MappingProxyType({"platform": "OS"}), breakouts="platform")
    assert [breakout["label"] for breakout in board._spec["breakouts"]] == ["OS"]


def test_numpy_values_are_stored_as_python_ones_and_none_is_no_focus():
    board = _board(smooth=np.True_, smooth_window=np.int64(5), focus=None)
    assert board.smooth is True
    assert type(board.smooth_window) is int
    assert board.focus == []


@pytest.mark.parametrize(
    "days",
    [
        pd.date_range("2026-06-02", "2026-06-09", 2),
        np.array(["2026-06-02", "2026-06-09"], "M8[ns]"),
    ],
    ids=["pandas", "numpy"],
)
def test_a_date_range_can_be_an_index_or_array(days):
    assert _board(date_range=days).date_range == ["2026-06-02", "2026-06-09"]


@pytest.mark.parametrize(
    ("setting", "passed", "read"),
    [
        ("date_range", [date(2026, 5, 1), "2026-06-03"], ["2026-05-01", "2026-06-03"]),
        ("filters", {"market": ["US", "FR"]}, {"market": ["US", "FR"]}),
        ("filters", {"market": {"exclude": ["FR"]}}, {"market": {"exclude": ["FR"]}}),
    ],
)
def test_settings_that_fit_in_part_are_kept_without_a_warning(setting, passed, read):
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        board = _board(**{setting: passed})
    assert getattr(board, setting) == read


def test_a_date_range_inside_the_last_month_of_a_monthly_table_is_kept():
    table = pl.DataFrame({"date": [date(2026, 5, 1), date(2026, 6, 1)], "orders": [1, 2]})
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        board = CuttingBoard(table, metrics="orders", date_range=["2026-06-10", "2026-06-20"])
    assert board.date_range == ["2026-06-10", "2026-06-20"]
    assert board._spec["dates"] == ["2026-05-01", "2026-06-30"]


def test_new_slots_and_measures_bring_new_sums():
    board = _board()
    board.rows = "market"
    assert board._data["by"] == ["market"]
    board.columns = "measures"
    board.measures = ["orders", "sessions"]
    assert board._data["columns"] == ["orders", "sessions"]
    before = board._data
    with pytest.raises(traitlets.TraitError):
        board.rows = "nope"
    assert (board.rows, board._data) == ("market", before)

    def total():
        series = board._data["grains"]["day"]["series"]
        return next(line["values"]["orders"][0] for line in series if line["key"] == [None])

    assert total() == 8
    board.filters = {"market": ["US"]}
    assert total() == 4
    board.filters = {"market": []}
    assert (board.filters, total()) == ({}, 8)
    with pytest.raises(traitlets.TraitError):
        board.filters = {"nope": []}


def test_slots_swapped_in_one_message_are_accepted():
    board = _board(lines="platform", rows="market")
    board.set_state({"lines": "market", "rows": "platform"})
    assert (board.lines, board.rows) == ("market", "platform")
    assert board._data["by"] == ["platform", "market"]
