import itertools
import json
import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from cuttingboard import Metric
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

CASES = json.loads((Path(__file__).parent / "number_cases.json").read_text())


def _tree(formula):
    return Metric("metric", formula=formula).tree


def _daily(first, last, weekdays_only=False):
    days = (first + timedelta(i) for i in range((last - first).days + 1))
    return [(day, day) for day in days if not weekdays_only or day.weekday() < 5]


def _weekly(first, count):
    return [(first + timedelta(weeks=i),) * 2 for i in range(count)]


def _monthly(year, count):
    starts = [date(year + i // 12, i % 12 + 1, 1) for i in range(count + 1)]
    return [(start, after - timedelta(1)) for start, after in itertools.pairwise(starts)]


def _span(first, last):
    return date.fromisoformat(first), date.fromisoformat(last)


HALF_YEAR = _daily(date(2026, 1, 1), date(2026, 7, 5))
TWO_YEARS = _daily(date(2025, 1, 1), date(2026, 7, 5))
WEEKDAYS = _daily(date(2026, 1, 1), date(2026, 7, 3), weekdays_only=True)


@pytest.mark.parametrize(
    ("periods", "grain", "span", "compare", "expected"),
    [
        (
            HALF_YEAR,
            "day",
            None,
            "previous",
            (("2026-05-11", "2026-06-07"), ("2026-06-08", "2026-07-05")),
        ),
        (
            WEEKDAYS,
            "day",
            None,
            "previous",
            (("2026-05-09", "2026-06-05"), ("2026-06-06", "2026-07-03")),
        ),
        (
            HALF_YEAR,
            "day",
            ("2026-06-01", "2026-06-30"),
            "previous",
            (("2026-05-01", "2026-05-31"), ("2026-06-01", "2026-06-30")),
        ),
        (
            HALF_YEAR,
            "day",
            ("2026-06-02", "2026-06-30"),
            "previous",
            (("2026-05-04", "2026-06-01"), ("2026-06-02", "2026-06-30")),
        ),
        (HALF_YEAR, "day", ("2026-01-05", "2026-01-20"), "previous", None),
        (
            TWO_YEARS,
            "day",
            ("2026-06-08", "2026-07-05"),
            "year",
            (("2025-06-09", "2025-07-06"), ("2026-06-08", "2026-07-05")),
        ),
        (
            TWO_YEARS,
            "day",
            ("2026-06-01", "2026-06-30"),
            "year",
            (("2025-06-01", "2025-06-30"), ("2026-06-01", "2026-06-30")),
        ),
        (
            _daily(date(2026, 6, 1), date(2026, 6, 10)),
            "day",
            None,
            "previous",
            (("2026-06-01", "2026-06-05"), ("2026-06-06", "2026-06-10")),
        ),
        (
            _weekly(date(2026, 1, 5), 10),
            "week",
            None,
            "previous",
            (("2026-01-19", "2026-02-09"), ("2026-02-16", "2026-03-09")),
        ),
        (
            _monthly(2025, 18),
            "month",
            None,
            "year",
            (("2025-04-01", "2025-06-30"), ("2026-04-01", "2026-06-30")),
        ),
        (
            _monthly(2025, 18),
            "month",
            ("2026-05-10", "2026-06-10"),
            "previous",
            (("2026-03-01", "2026-04-30"), ("2026-05-01", "2026-06-30")),
        ),
        # Whole months before that the table does not hold give way to the same number of days.
        (
            _daily(date(2026, 1, 4), date(2026, 2, 28)),
            "day",
            None,
            "previous",
            (("2026-01-04", "2026-01-31"), ("2026-02-01", "2026-02-28")),
        ),
        (
            _daily(date(2026, 1, 1), date(2026, 2, 28)),
            "day",
            None,
            "previous",
            (("2026-01-01", "2026-01-31"), ("2026-02-01", "2026-02-28")),
        ),
        # The days missing before the table are a weekend, which it has no rows on anyway.
        (
            _daily(date(2026, 8, 3), date(2026, 9, 30), weekdays_only=True),
            "day",
            ("2026-09-01", "2026-09-30"),
            "previous",
            (("2026-08-01", "2026-08-31"), ("2026-09-01", "2026-09-30")),
        ),
        # One stray Saturday does not make Saturday a day the table has rows on.
        (
            sorted(
                [
                    *_daily(date(2026, 8, 3), date(2026, 9, 30), weekdays_only=True),
                    (date(2026, 9, 12), date(2026, 9, 12)),
                ]
            ),
            "day",
            ("2026-09-01", "2026-09-30"),
            "previous",
            (("2026-08-01", "2026-08-31"), ("2026-09-01", "2026-09-30")),
        ),
        # A range that runs past the last day of data ends there.
        (
            _daily(date(2026, 5, 1), date(2026, 6, 15)),
            "day",
            ("2026-06-01", "2026-06-30"),
            "previous",
            (("2026-05-17", "2026-05-31"), ("2026-06-01", "2026-06-15")),
        ),
        # A weekend after a Friday end is no day the table would have had.
        (
            _daily(date(2026, 3, 2), date(2026, 5, 29), weekdays_only=True),
            "day",
            ("2026-05-01", "2026-05-31"),
            "previous",
            (("2026-04-01", "2026-04-30"), ("2026-05-01", "2026-05-31")),
        ),
        # The weekend before a Monday start holds none of the table.
        (
            _daily(date(2026, 8, 3), date(2026, 9, 30), weekdays_only=True),
            "day",
            ("2026-08-03", "2026-08-04"),
            "previous",
            None,
        ),
    ],
)
def test_windows(periods, grain, span, compare, expected):
    found = windows(periods, grain, span and _span(*span), compare)
    assert found == (expected and tuple(_span(*window) for window in expected))


TEN = [f"c{i}" for i in range(10)]
PROFIT = "revenue - c0 - c1 - c2 - c3 - c4"


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("a", "sum"),
        ("a - b", "sum"),
        ("-a", "sum"),
        ("a / b", "ratio"),
        ("100 * a / b", "ratio"),
        ("a / b * 100", "ratio"),
        ("(a - c) / b", "ratio"),
        ("a / (b + c)", "ratio"),
        ("a * b", None),
        ("a / b - c / b", None),
        ("a + 1", None),
    ],
)
def test_a_split_is_chosen_from_the_formulas(formula, expected):
    assert group_kind(_tree(formula)) == expected


@pytest.mark.parametrize(
    ("parent", "drivers", "expected"),
    [
        (
            "revenue",
            ["sessions", "orders / sessions", "revenue / orders"],
            ("multiply", (1, 1, 1)),
        ),
        ("orders / sessions", ["orders", "sessions"], ("multiply", (1, -1))),
        ("revenue - cost", ["revenue", "cost"], ("add", (1, -1))),
        ("revenue - cost", ["revenue", "(revenue - cost) / revenue"], ("multiply", (1, 1))),
        ("revenue", ["new", "returning"], ("parts", (1, 1))),
        ("revenue", ["sessions", "orders / sessions"], None),
        ("revenue", TEN, ("parts", (1,) * 10)),
        (" - ".join(TEN), TEN, ("add", (1, *[-1] * 9))),
        # Rarely above zero at a draw: the profit and its margin multiply whatever their sign.
        (PROFIT, ["revenue", f"({PROFIT}) / revenue"], ("multiply", (1, 1))),
    ],
)
def test_drivers_are_matched_to_their_parent(parent, drivers, expected):
    assert driver_kind(_tree(parent), [_tree(driver) for driver in drivers]) == expected


def _sums(**columns):
    """Sums before and after, from one (before, after) pair for each column."""
    return tuple({name: pair[side] for name, pair in columns.items()} for side in (0, 1))


def _ratio(before, after):
    """Orders and sessions of one group, each window as a pair or None for no rows."""
    rows = (before or (None, None), after or (None, None))
    return tuple({"orders": orders, "sessions": sessions} for orders, sessions in rows)


def _drivers(kind, signs, parent, *drivers):
    return driver_contributions(kind, signs, parent, list(drivers)), parent


def _groups(formula, *groups):
    tree = _tree(formula)

    def summed(side: int) -> Values:
        return {
            column: math.fsum(group[side][column] or 0 for group in groups)
            for column in groups[0][side]
        }

    total = summed(0), summed(1)
    parent = tuple(work_out(tree, values) for values in total)
    return group_contributions(tree, total, list(groups)), parent


@pytest.mark.parametrize(
    ("split", "inputs", "expected"),
    [
        pytest.param(
            _drivers,
            ("add", (1, -1), (60, 50), (100, 110), (40, 60)),
            [10, -20],
            id="add, one subtracted",
        ),
        pytest.param(
            _drivers,
            ("multiply", (1, 1), (100, 400), (10, 20), (10, 20)),
            [150, 150],
            id="multiply",
        ),
        pytest.param(
            _drivers,
            ("multiply", (1, 1), (100, 100), (10, 20), (10, 5)),
            [69.3147, -69.3147],
            id="multiply, parent unchanged",
        ),
        pytest.param(
            _drivers,
            ("multiply", (1, 1), (0.3, 0.1 + 0.2), (10, 20), (10, 5)),
            [0.207944, -0.207944],
            id="multiply, parent unchanged but for rounding",
        ),
        pytest.param(
            _drivers,
            ("parts", (1, 1), (1000, 2000), (1000, 1000), (None, 1000)),
            [0, 1000],
            id="parts, one launched",
        ),
        pytest.param(_groups, ("a", _sums(a=(10, 14)), _sums(a=(5, 3))), [4, -2], id="sum"),
        pytest.param(
            _groups,
            ("orders / sessions", _ratio((10, 100), (15, 150)), _ratio((20, 100), (10, 50))),
            [-0.009375, -0.015625],
            id="ratio, only shares move",
        ),
        pytest.param(
            _groups,
            ("orders / sessions", _ratio((5, 100), (5, 100)), _ratio(None, (10, 100))),
            [0.00625, 0.01875],
            id="ratio, one group new",
        ),
        pytest.param(
            _groups,
            ("orders / sessions", _ratio((5, 100), (4, 110)), _ratio((3, 0), (7, 0))),
            [-0.0136364, 0.0336364],
            id="ratio, orders without sessions",
        ),
    ],
)
def test_contributions_add_up_to_the_change(split, inputs, expected):
    result, (before, after) = split(*inputs)
    assert result == pytest.approx(expected, rel=1e-5)
    assert math.fsum(result) == pytest.approx(after - before)


@pytest.mark.parametrize(
    ("split", "inputs", "expected"),
    [
        pytest.param(
            _drivers,
            ("multiply", (1, 1), (100, 200), (0, 20), (10, 10)),
            [None, None],
            id="a driver that was zero",
        ),
        pytest.param(
            _drivers,
            ("add", (1, 1), (None, 50), (100, 110), (40, 60)),
            [None, None],
            id="a parent that is a gap",
        ),
        pytest.param(
            _groups,
            (
                "revenue / orders * orders",
                _sums(revenue=(10, 14), orders=(2, 2)),
                _sums(revenue=(5, 7), orders=(None, None)),
            ),
            [4, None],
            id="a group with nothing to divide by",
        ),
    ],
)
def test_contributions_that_cannot_be_worked_out(split, inputs, expected):
    assert split(*inputs)[0] == expected


@pytest.mark.parametrize(
    ("value", "format", "text"),
    [
        (-0.00001, "percent", "0.00 pt"),
        (0.00001, "percent", "0.00 pt"),
        (-0.0001, "percent", "-0.01 pt"),
        (-0.004, "currency", "-$0.004"),
    ],
)
def test_a_contribution_has_a_sign_only_if_it_does_not_read_as_zero(value, format, text):
    assert format_contribution(value, format) == text


def test_numbers_read_as_in_the_browser():
    for value, format, text in CASES["format"]:
        assert format_value(value, format) == text, (value, format)
    for tree, columns, expected in CASES["formula"]:
        rows = [
            dict(zip(columns, row, strict=True)) for row in zip(*columns.values(), strict=True)
        ]
        assert [work_out(tree, row) for row in rows] == expected, tree
