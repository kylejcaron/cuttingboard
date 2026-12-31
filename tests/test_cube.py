import math
from datetime import date, timedelta

import pandas as pd
import polars as pl
import pyarrow as pa
import pytest

from cuttingboard._cube import Cube


def _polars(columns, categories=()):
    return pl.DataFrame(columns).with_columns(
        pl.col(name).cast(pl.Categorical) for name in categories
    )


def _pandas(columns, categories=()):
    frame = pd.DataFrame(columns)
    if columns["date"] and isinstance(columns["date"][0], date):
        frame["date"] = pd.to_datetime(frame["date"])
    return frame.astype({name: "category" for name in categories})


def _pandas_text_dates(columns, categories=()):
    dates = [None if d is None else str(d) for d in columns["date"]]
    return pd.DataFrame(columns | {"date": dates}).astype({n: "category" for n in categories})


def _arrow(columns, categories=()):
    table = pa.table(columns)
    for name in categories:
        index = table.column_names.index(name)
        table = table.set_column(index, name, table[name].dictionary_encode())
    return table


@pytest.fixture(params=[_polars, _pandas, _pandas_text_dates, _arrow])
def make(request):
    return request.param


def _days(start, end):
    return [start + timedelta(i) for i in range((end - start).days + 1)]


def _mondays(first, count):
    return [str(first + timedelta(weeks=i)) for i in range(count)]


def _cube(table, breakouts=None, components=("orders",)):
    return Cube(table, time="date", breakouts=breakouts, components=list(components))


def _series(data, grain):
    return {tuple(line["key"]): line["values"] for line in data["grains"][grain]["series"]}


_WEEKDAYS_AND_A_SATURDAY = sorted(
    [d for d in _days(date(2026, 6, 1), date(2026, 6, 26)) if d.weekday() < 5]
    + [date(2026, 6, 13)]
)


def test_every_cut_is_a_group_by_sum(make):
    combos = [("ios", "US", 1), ("ios", "UK", 2), ("web", "US", 4), ("web", "UK", 8)]
    rows = [
        (day, *combo) for day in _days(date(2026, 6, 1), date(2026, 6, 14)) for combo in combos
    ]
    days, platforms, markets, orders = (list(column) for column in zip(*rows, strict=True))
    cube = _cube(
        make(
            {
                "date": days,
                "platform": platforms,
                "market": markets,
                "orders": orders,
                "sessions": [10 * n for n in orders],
            }
        ),
        components=["orders", "sessions"],
    )
    assert cube.breakouts == {"platform": ["web", "ios"], "market": ["UK", "US"]}
    assert cube.dates == ["2026-06-01", "2026-06-14"]

    expected = {
        (): {(): (15, 105)},
        ("platform",): {(None,): (15, 105), ("web",): (12, 84), ("ios",): (3, 21)},
        ("market", "platform"): {
            (None, None): (15, 105),
            ("ios", None): (3, 21),
            ("web", None): (12, 84),
            (None, "US"): (5, 35),
            (None, "UK"): (10, 70),
            ("ios", "US"): (1, 7),
            ("ios", "UK"): (2, 14),
            ("web", "US"): (4, 28),
            ("web", "UK"): (8, 56),
        },
    }
    for by, sums in expected.items():
        data = cube.view(by, ["orders", "sessions"])
        assert data["by"] == sorted(by, reverse=True)  # the table's order: platform first
        assert data["grains"]["day"]["dates"][:2] == ["2026-06-01", "2026-06-02"]
        assert data["grains"]["week"]["dates"] == ["2026-06-01", "2026-06-08"]
        assert data["grains"]["week"]["ends"] == ["2026-06-07", "2026-06-14"]
        assert data["grains"]["day"]["ends"] == data["grains"]["day"]["dates"]
        for grain, column in (("day", 0), ("week", 1)):
            first = {key: values["orders"][0] for key, values in _series(data, grain).items()}
            assert first == {key: pair[column] for key, pair in sums.items()}
    sessions = _series(cube.view([], ["sessions"]), "week")
    assert sessions == {(): {"sessions": [1050, 1050]}}


def test_missing_values_are_skipped_and_never_zero(make):
    rows: list[tuple[date, str | None, float | None]] = []
    for day in _days(date(2026, 6, 1), date(2026, 6, 14)):
        ios, web = [1.0], [2.0]
        if day == date(2026, 6, 1):
            ios = [None]
        if day == date(2026, 6, 2):
            ios = [None, 5.0]
        if day == date(2026, 6, 3):
            web = []
        if day == date(2026, 6, 4):
            rows.append((day, None, 7.0))
        if day == date(2026, 6, 5):
            ios = [1.0, 3.0]
        if day == date(2026, 6, 6):
            web = [math.nan]
        if day == date(2026, 6, 8):
            web = [math.inf]
        rows += [(day, "ios", value) for value in ios] + [(day, "web", value) for value in web]
    days, platforms, orders = (list(column) for column in zip(*rows, strict=True))
    data = _cube(make({"date": days, "platform": platforms, "orders": orders})).view(
        ["platform"], ["orders"]
    )

    day = {key: values["orders"][:7] for key, values in _series(data, "day").items()}
    assert day[("ios",)] == [None, 5, 1, 1, 4, 1, 1]
    assert day[("web",)] == [2, 2, None, 2, 2, None, 2]
    assert day[("(missing)",)] == [None, None, None, 7, None, None, None]
    assert day[(None,)] == [2, 7, 1, 10, 6, 1, 3]
    week = {key: values["orders"] for key, values in _series(data, "week").items()}
    assert week[("ios",)] == [13, 7]
    assert week[("web",)] == [10, None]
    assert _series(data, "day")[("web",)]["orders"][7] is None
    assert week[("(missing)",)] == [7, None]


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        pytest.param(
            _days(date(2026, 6, 1), date(2026, 6, 14)),
            {"day": 14, "week": (["2026-06-01", "2026-06-08"], [7, 7])},
            id="two whole weeks",
        ),
        pytest.param(
            _days(date(2026, 6, 3), date(2026, 6, 12)), {"day": 10}, id="no whole week or month"
        ),
        pytest.param(
            [date(2026, 6, 7) + timedelta(weeks=i) for i in range(15)],
            {
                "week": (
                    [str(date(2026, 6, 7) + timedelta(weeks=i)) for i in range(15)],
                    [1] * 15,
                )
            },
            id="weekly",
        ),
        pytest.param(
            [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)],
            {"month": (["2026-01-01", "2026-02-01", "2026-03-01"], [1, 1, 1])},
            id="monthly, month starts",
        ),
        pytest.param(
            [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)],
            {"month": (["2026-01-01", "2026-02-01", "2026-03-01"], [1, 1, 1])},
            id="monthly, month ends",
        ),
        pytest.param(
            _days(date(2026, 5, 1), date(2026, 6, 30)),
            {
                "day": 61,
                "week": (_mondays(date(2026, 5, 4), 8), [7] * 8),
                "month": (["2026-05-01", "2026-06-01"], [31, 30]),
            },
            id="all three",
        ),
        pytest.param(
            _days(date(2026, 6, 3), date(2026, 6, 23)),
            {"day": 21, "week": (["2026-06-08", "2026-06-15"], [7, 7])},
            id="partial weeks at both ends",
        ),
        pytest.param(
            _days(date(2026, 5, 2), date(2026, 7, 31)),
            {
                "day": 91,
                "week": (
                    _mondays(date(2026, 5, 4), 12),
                    [7] * 12,
                ),
                "month": (["2026-06-01", "2026-07-01"], [30, 31]),
            },
            id="partial first month",
        ),
        pytest.param(
            [d for d in _days(date(2026, 6, 1), date(2026, 6, 12)) if d.weekday() < 5],
            {"day": 10, "week": (["2026-06-01", "2026-06-08"], [5, 5])},
            id="weekdays only",
        ),
    ],
)
def test_grains_and_periods_follow_the_dates(make, days, expected):
    cube = _cube(make({"date": days, "orders": [1] * len(days)}))
    assert cube.grains == list(expected)
    grains = cube.view([], ["orders"])["grains"]
    assert list(grains) == list(expected)
    for grain, periods in expected.items():
        found = grains[grain]
        if grain == "day":
            assert len(found["dates"]) == periods
        else:
            assert (found["dates"], found["series"][0]["values"]["orders"]) == periods


@pytest.mark.parametrize(
    ("days", "grain", "dates", "ends", "orders"),
    [
        pytest.param(
            [d for d in _days(date(2026, 6, 1), date(2026, 6, 14)) if not 4 <= d.day <= 6],
            "day",
            [str(d) for d in _days(date(2026, 6, 1), date(2026, 6, 14))],
            [str(d) for d in _days(date(2026, 6, 1), date(2026, 6, 14))],
            [1, 1, 1, None, None, None, 1, 1, 1, 1, 1, 1, 1, 1],
            id="days missing",
        ),
        pytest.param(
            [
                *_days(date(2026, 6, 1), date(2026, 6, 7)),
                *_days(date(2026, 6, 15), date(2026, 6, 21)),
            ],
            "week",
            ["2026-06-01", "2026-06-08", "2026-06-15"],
            ["2026-06-07", "2026-06-14", "2026-06-21"],
            [7, None, 7],
            id="a whole week missing",
        ),
        pytest.param(
            [d for d in _days(date(2026, 6, 1), date(2026, 6, 12)) if d.weekday() < 5],
            "day",
            [f"2026-06-{n:02}" for n in (1, 2, 3, 4, 5, 8, 9, 10, 11, 12)],
            [f"2026-06-{n:02}" for n in (1, 2, 3, 4, 5, 8, 9, 10, 11, 12)],
            [1] * 10,
            id="weekends never used",
        ),
        pytest.param(
            [date(2026, 6, 7), date(2026, 6, 14), date(2026, 6, 28)],
            "week",
            ["2026-06-07", "2026-06-14", "2026-06-21", "2026-06-28"],
            ["2026-06-07", "2026-06-14", "2026-06-21", "2026-06-28"],
            [1, 1, None, 1],
            id="a week missing from a weekly table",
        ),
        pytest.param(
            [date(2026, month, 1) for month in (1, 2, 5, 6)],
            "month",
            [f"2026-{month:02}-01" for month in range(1, 7)],
            ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31", "2026-06-30"],
            [1, 1, None, None, 1, 1],
            id="months missing",
        ),
        pytest.param(
            [date(2026, month, 1) for month in (1, 4, 7, 10)],
            "month",
            ["2026-01-01", "2026-04-01", "2026-07-01", "2026-10-01"],
            ["2026-01-31", "2026-04-30", "2026-07-31", "2026-10-31"],
            [1, 1, 1, 1],
            id="quarterly",
        ),
        pytest.param(
            [date(2026, month, day) for month in range(1, 7) for day in (1, 15)],
            "day",
            [f"2026-{month:02}-{day:02}" for month in range(1, 7) for day in (1, 15)],
            [f"2026-{month:02}-{day:02}" for month in range(1, 7) for day in (1, 15)],
            [1] * 12,
            id="twice a month",
        ),
        pytest.param(
            _WEEKDAYS_AND_A_SATURDAY,
            "day",
            [str(d) for d in _WEEKDAYS_AND_A_SATURDAY],
            [str(d) for d in _WEEKDAYS_AND_A_SATURDAY],
            [1] * 21,
            id="one saturday",
        ),
        pytest.param(
            _WEEKDAYS_AND_A_SATURDAY,
            "week",
            _mondays(date(2026, 6, 1), 4),
            ["2026-06-07", "2026-06-14", "2026-06-21", "2026-06-28"],
            [5, 6, 5, 5],
            id="one saturday keeps a week ending friday",
        ),
        pytest.param(
            [date(2026, 1, 5) + timedelta(weeks=i, days=int(i == 10)) for i in range(26)],
            "day",
            [*_mondays(date(2026, 1, 5), 11), "2026-03-17", *_mondays(date(2026, 3, 23), 15)],
            [*_mondays(date(2026, 1, 5), 11), "2026-03-17", *_mondays(date(2026, 3, 23), 15)],
            [*[1] * 10, None, *[1] * 16],
            id="one monday moved to tuesday",
        ),
        pytest.param(
            [
                *_days(date(2026, 1, 1), date(2026, 1, 14)),
                *_days(date(2026, 3, 1), date(2026, 3, 14)),
            ],
            "day",
            [str(d) for d in _days(date(2026, 1, 1), date(2026, 3, 14))],
            [str(d) for d in _days(date(2026, 1, 1), date(2026, 3, 14))],
            [*[1] * 14, *[None] * 45, *[1] * 14],
            id="a long outage",
        ),
    ],
)
def test_dates_missing_from_the_table_are_gaps(make, days, grain, dates, ends, orders):
    found = _cube(make({"date": days, "orders": [1] * len(days)})).view([], ["orders"])
    found = found["grains"][grain]
    assert (found["dates"], found["ends"]) == (dates, ends)
    assert found["series"][0]["values"]["orders"] == orders


def test_one_breakout_can_be_named_without_a_list():
    table = _polars({"date": [date(2026, 6, 1)], "platform": ["ios"], "orders": [1]})
    assert _cube(table, breakouts="platform").breakouts == {"platform": ["ios"]}


def test_a_pandas_object_column_of_yes_and_no_is_a_breakout():
    table = pd.DataFrame(
        {
            "date": [date(2026, 6, 1)] * 3,
            "paid": pd.Series([True, False, None], dtype=object),
            "tags": pd.Series([["a"], True, None], dtype=object),
            "orders": [1, 2, 4],
        }
    )
    assert _cube(table).breakouts == {"paid": ["(missing)", "False", "True"]}


def test_breakouts_are_text_category_and_yes_no_columns_unless_named(make):
    table = make(
        {
            "date": [date(2026, 6, 1)] * 2,
            "platform": ["ios", "web"],
            "channel": ["ad", "seo"],
            "paid": [True, False],
            "store_id": [1, 2],
            "orders": [1, 2],
        },
        categories=["channel"],
    )
    assert _cube(table).breakouts == {
        "platform": ["web", "ios"],
        "channel": ["seo", "ad"],
        "paid": ["False", "True"],
    }
    assert _cube(table, breakouts=["store_id"]).breakouts == {"store_id": ["2", "1"]}


_TWO_DAYS = [date(2026, 6, 1), date(2026, 6, 2)]


@pytest.mark.parametrize(
    ("columns", "components", "named"),
    [
        ({"date": _TWO_DAYS, "orders": [1, 2]}, ["refunds"], "refunds"),
        ({"date": _TWO_DAYS, "orders": ["a", "b"]}, ["orders"], "orders"),
        ({"date": [], "orders": []}, ["orders"], "no rows"),
        ({"date": [date(2026, 6, 1), None], "orders": [1, 2]}, ["orders"], "'date'"),
        ({"date": ["06/01/2026", "06/02/2026"], "orders": [1, 2]}, ["orders"], "06/0"),
        ({"date": _TWO_DAYS, "measures": ["a", "b"], "orders": [1, 2]}, ["orders"], "measures"),
    ],
)
def test_tables_that_cannot_be_summed_are_refused(make, columns, components, named):
    with pytest.raises(ValueError, match=named):
        _cube(make(columns), components=components)
