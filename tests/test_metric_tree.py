"""The metric tree: its rows, its refusals, its fallbacks and its HTML."""

import html
import json
import math
import re
from datetime import date, timedelta
from typing import Any

import polars as pl
import pytest
import traitlets

from cuttingboard import Metric, MetricTree
from cuttingboard._metric_tree import _THEME

START = date(2026, 5, 11)
SWITCH = date(2026, 6, 8)  # the first day of the later window; 28 days each side
DAYS = 56

COLUMNS = ("sessions", "orders", "revenue", "new_revenue", "old_revenue")
# The sums on each day of the earlier and later window, by (platform, market).
BEFORE = {
    ("ios", "US"): (1000, 30, 1500, 1000, 470),
    ("ios", "<b>UK</b>"): (500, 15, 750, 375, 360),
    ("web", "US"): (600, 18, 900, 300, 582),
    ("web", "<b>UK</b>"): (400, 12, 600, 200, 388),
}
AFTER = {
    ("ios", "US"): (900, 36, 1800, 900, 864),
    ("ios", "<b>UK</b>"): (300, 9, 450, 200, 241),
    ("web", "US"): (250, 10, 500, 200, 290),
    ("web", "<b>UK</b>"): (150, 5, 250, 140, 105),
}
TABLE = pl.DataFrame(
    [
        (day, *key, *(BEFORE if day < SWITCH else AFTER)[key])
        for day in (START + timedelta(offset) for offset in range(DAYS))
        for key in BEFORE
    ],
    schema=["date", "platform", "market", *COLUMNS],
    orient="row",
)

METRICS = [
    Metric("revenue", format="currency"),
    Metric("conversion_rate", formula="orders / sessions", format="percent"),
    Metric("order_value", formula="revenue / orders", format="currency"),
    "sessions",
    "orders",
    "new_revenue",
    "old_revenue",
]
DRIVERS = {"revenue": ["sessions", "conversion_rate", "order_value"]}
PATH_IOS = ["drivers", "conversion_rate", "platform", "ios"]
PATH_UK = ["drivers", "conversion_rate", "market", "<b>UK</b>"]


def _main(data=TABLE, **settings) -> MetricTree:
    arguments: dict[str, Any] = {
        "metrics": METRICS,
        "drivers": DRIVERS,
        "metric": "revenue",
    } | settings
    return MetricTree(data, **arguments)


def _with_market(name: str, first: date = START, **columns) -> pl.DataFrame:
    """TABLE with one more market on ios, on each day from `first` on."""
    rows = [
        {"date": START + timedelta(offset), "platform": "ios", "market": name, **columns}
        for offset in range((first - START).days, DAYS)
    ]
    return pl.concat([TABLE, pl.DataFrame(rows, schema=TABLE.schema)])


def _cards(drawn: str) -> list[str]:
    """The HTML of each card, top first."""
    return re.split(r'(?=<div id="cbt-\w+-card-)', drawn)[1:]


def _texts(card: str) -> list[str]:
    return [text for text in re.findall(r">([^<>]+)<", card) if not text.startswith(".")]


def _points(drawn: str) -> int:
    """The number of points of the top card's small chart."""
    return sum(len(line.split()) for line in re.findall(r'points="([^"]*)"', _cards(drawn)[0]))


def _check_rows(rows: list[dict], expected: list[tuple]) -> None:
    """Compare rows with (path, label, before, after, change, contribution), to rounding."""
    assert [(row["path"], row["label"]) for row in rows] == [want[:2] for want in expected]
    for row, want in zip(rows, expected, strict=True):
        numbers = [row[key] for key in ("before", "after", "change", "contribution")]
        assert numbers == [None if n is None else pytest.approx(n) for n in want[2:]], row


def test_contributions_read_as_rows():
    tree = _main(path=["drivers", "conversion_rate", "platform"])
    rate = ["drivers", "conversion_rate"]
    _check_rows(
        tree.contributions,
        [
            ([], "Revenue", 105000, 84000, -21000, None),
            (["drivers", "sessions"], "Sessions", 70000, 44800, -25200, -42000),
            (rate, "Conversion rate", 0.03, 0.0375, 0.0075, 21000),
            (["drivers", "order_value"], "Order value", 50, 50, 0, 0),
            ([*rate, "platform", "ios"], "ios", 0.03, 0.0375, 0.0075, 0.0050625),
            ([*rate, "platform", "web"], "web", 0.03, 0.0375, 0.0075, 0.0024375),
        ],
    )


# revenue: sessions 1500 a day before and 1200 after on ios, with the same sales.
_IOS_SESSIONS = 63000 * math.log(1200 / 1500)


@pytest.mark.parametrize(
    ("data", "drivers", "path", "expected"),
    [
        pytest.param(
            TABLE,
            DRIVERS,
            ["platform", "ios", "drivers", "sessions"],
            [
                (["platform", "web"], -21000),
                (["platform", "ios"], 0),
                (["platform", "ios", "drivers", "sessions"], _IOS_SESSIONS),
                (["platform", "ios", "drivers", "conversion_rate"], -_IOS_SESSIONS),
                (["platform", "ios", "drivers", "order_value"], 0),
            ],
            id="drivers of a group",
        ),
        pytest.param(
            TABLE,
            DRIVERS | {"conversion_rate": ["orders", "sessions"]},
            ["drivers", "conversion_rate", "drivers", "orders"],
            [
                (["drivers", "sessions"], -42000),
                (["drivers", "conversion_rate"], 21000),
                (["drivers", "order_value"], 0),
                (["drivers", "conversion_rate", "drivers", "orders"], -0.0075),
                (["drivers", "conversion_rate", "drivers", "sessions"], 0.015),
            ],
            id="drivers of a driver",
        ),
        pytest.param(
            TABLE.with_columns(market=pl.col("market").replace("US", "platform")),
            DRIVERS,
            ["market", "platform", "platform", "ios"],
            [
                (["market", "<b>UK</b>"], -18200),
                (["market", "platform"], -2800),
                (["market", "platform", "platform", "web"], -11200),
                (["market", "platform", "platform", "ios"], 8400),
            ],
            id="a value named like a breakout",
        ),
    ],
)
def test_a_path_alternates_splits_and_children(data, drivers, path, expected):
    rows = _main(data, drivers=drivers, path=path).contributions[1:]
    assert [row["path"] for row in rows] == [want for want, _ in expected]
    assert [row["contribution"] for row in rows] == pytest.approx([n for _, n in expected])


PARTS = {"revenue": ["new_revenue", "old_revenue"]}


def test_parts_that_miss_their_total_leave_an_unattributed_row():
    rows = _main(drivers=PARTS).contributions
    # The parts miss 75 a day before and 60 after.
    _check_rows(rows[-1:], [(None, "Unattributed", 2100, 1680, -420, -420)])
    assert sum(row["contribution"] for row in rows[1:]) == pytest.approx(-21000)

    # A part with nothing after the switch counts as nothing there.
    gap = TABLE.with_columns(
        old_revenue=pl.when(pl.col("date") < SWITCH).then(pl.col("old_revenue"))
    )
    rows = _main(gap, drivers=PARTS).contributions
    assert [row["contribution"] for row in rows[1:]] == pytest.approx([-12180, -50400, 41580])
    _check_rows(rows[-1:], [(None, "Unattributed", 2100, 43680, 41580, 41580)])

    # Parts that add up, but for rounding, leave no row.
    exact = TABLE.with_columns(revenue=0.3, new_revenue=0.1, old_revenue=0.2)
    assert [row["label"] for row in _main(exact, drivers=PARTS).contributions][1:] == [
        "New revenue",
        "Old revenue",
    ]


def test_small_groups_are_summed_as_other():
    markets = pl.DataFrame(
        [
            {
                "date": START + timedelta(offset),
                "market": f"m{i}",
                "orders": (110 if START + timedelta(offset) >= SWITCH else 100) * (9 - i),
            }
            for offset in range(DAYS)
            for i in range(1, 9)
        ]
    )
    tree = MetricTree(markets, metrics="orders", path=["market", "m8"])
    rows = tree.contributions
    labels = [row["label"] for row in rows]
    assert labels == ["Orders", "m1", "m2", "m3", "m4", "m5", "m8", "Other (2)"]
    assert [row["path"] for row in rows[-2:]] == [["market", "m8"], None]
    # m6 and m7 rose by 30 and 20 a day.
    assert rows[-1]["contribution"] == pytest.approx(28 * 50)


def test_the_shortest_call():
    tree = MetricTree(TABLE, metrics="orders")
    assert tree.path == ["platform"]
    assert tree.compare == "previous"
    assert tree.date_range == ["2026-06-08", "2026-07-05"]
    assert MetricTree(TABLE, metrics="orders", date_range=[]).date_range == tree.date_range
    tree.date_range = []
    assert tree.date_range == ["2026-06-08", "2026-07-05"]

    alone = MetricTree(TABLE, metrics="orders", breakouts=[])
    assert alone.path == []
    assert len(_cards(alone.to_html())) == 1


@pytest.mark.parametrize(
    ("first_day", "before"),
    [
        (1, sum(range(1, 32))),  # February against the whole of January
        (4, sum(range(4, 32))),  # January is not all there: the 28 days before
    ],
)
def test_the_dates_of_the_default_range_can_be_assigned_back(first_day, before):
    days = [date(2027, 1, first_day) + timedelta(i) for i in range(60 - first_day)]
    table = pl.DataFrame({"date": days, "revenue": [float(day.day) for day in days]})
    tree = MetricTree(table, metrics="revenue")
    assert tree.date_range == ["2027-02-01", "2027-02-28"]
    assert tree.contributions[0]["before"] == before
    tree.date_range = list(tree.date_range)
    assert tree.contributions[0]["before"] == before


_WRONG_DRIVERS = (
    "drivers of 'revenue' do not combine to it: multiplying or adding 'sessions', "
    "'conversion_rate' does not give revenue, and 'conversion_rate' is a ratio, so it cannot "
    "be a part of a total"
)
_ONE_METRIC = {"metrics": "orders", "drivers": None, "metric": None}


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"drivers": {"revenue": ["sessions", "conversion_rate"]}}, re.escape(_WRONG_DRIVERS)),
        ({"drivers": {"revenue": ["nope"]}}, "'nope', which is not a metric"),
        ({"drivers": {"conversion_rate": []}}, "drivers of 'conversion_rate' must be names"),
        ({"path": ["country"]}, "split by 'country'"),
        ({"path": ["platform", "tv"]}, "'tv' cannot follow"),
        ({"path": ["platform", "ios", "platform"]}, "'platform' twice"),
        ({"drivers": ["revenue"]}, "drivers must be a dict"),
        ({"drivers": {"revenue": 5}}, "drivers must be a dict"),
        ({"drivers": {"revenue": ["sessions", "sessions"]}}, "each once"),
        (_ONE_METRIC | {"path": ["drivers"]}, "by 'drivers': it has none"),
        (
            _ONE_METRIC
            | {"metrics": Metric("product", formula="sessions * orders"), "path": ["platform"]},
            "'product' cannot be split",
        ),
        (_ONE_METRIC | {"compare": "month"}, "compare must be"),
        (_ONE_METRIC | {"date_range": ("2026-09", "2026-09")}, "written YYYY-MM-DD"),
        (
            _ONE_METRIC | {"data": TABLE.with_columns(orders=pl.col("orders") / 0)},
            "columns 'orders' hold infinite values; replace them with empty values",
        ),
        (_ONE_METRIC | {"data": TABLE.with_columns(drivers="platform")}, "named 'drivers'"),
        (_ONE_METRIC | {"data": TABLE.filter(pl.col("date") == START)}, "two periods"),
    ],
)
def test_bad_arguments_are_refused(arguments, message):
    with pytest.raises(ValueError, match=message):
        _main(**arguments)


def test_what_filtering_can_cause_falls_back_in_the_call_only():
    with pytest.warns(UserWarning, match="year"):
        tree = MetricTree(TABLE, metrics="orders", compare="year")
    assert tree.compare == "previous"
    for span in (["2026-05-11", "2026-05-20"], ["2026-08-01", "2026-08-28"]):
        with pytest.warns(UserWarning, match="date_range"):
            fallen = MetricTree(TABLE, metrics="orders", date_range=span)
        assert fallen.date_range == ["2026-06-08", "2026-07-05"]
        with pytest.raises(traitlets.TraitError, match="date_range"):
            tree.date_range = span
    with pytest.raises(traitlets.TraitError, match="year"):
        tree.compare = "year"
    assert (tree.compare, tree.date_range) == ("previous", ["2026-06-08", "2026-07-05"])


def test_a_range_past_the_last_day_ends_there():
    days = [date(2026, 4, 1) + timedelta(i) for i in range(76)]  # to 15 June
    table = pl.DataFrame({"date": days, "orders": [100] * len(days)})
    asked = ["2026-06-01", "2026-06-30"]
    tree = MetricTree(table, metrics="orders", date_range=asked)
    assert tree.date_range == ["2026-06-01", "2026-06-15"]
    assert tree.contributions[0]["change"] == 0
    tree.date_range = []
    tree.date_range = asked
    assert tree.date_range == ["2026-06-01", "2026-06-15"]


def test_a_range_between_a_weekly_tables_dates_holds_none_of_them():
    weeks = [date(2026, 1, 5) + timedelta(weeks=i) for i in range(10)]
    table = pl.DataFrame({"date": weeks, "orders": [1] * len(weeks)})
    between = ["2026-01-06", "2026-01-08"]
    with pytest.warns(UserWarning, match="holds none of the table's dates"):
        tree = MetricTree(table, metrics="orders", date_range=between)
    with pytest.raises(traitlets.TraitError, match="holds none of the table's dates"):
        tree.date_range = between


_QUARTER_STARTS = [date(2024 + i // 4, i % 4 * 3 + 1, 1) for i in range(6)]
_QUARTER_ENDS = [day - timedelta(1) for day in [*_QUARTER_STARTS[1:], date(2025, 7, 1)]]
_SECOND_QUARTER = ["2025-04-01", "2025-06-30"]


@pytest.mark.parametrize(
    ("days", "asked", "before", "sums", "dates"),
    [
        pytest.param(
            _QUARTER_STARTS,
            _SECOND_QUARTER,
            ["2025-01-01", "2025-03-31"],
            (50, 60),
            ["2024-01-01", "2025-06-30"],
            id="dated at quarter starts",
        ),
        pytest.param(
            _QUARTER_ENDS,
            _SECOND_QUARTER,
            ["2025-01-01", "2025-03-31"],
            (50, 60),
            ["2024-01-01", "2025-06-30"],
            id="dated at quarter ends",
        ),
        pytest.param(
            [
                date(2024, 3, 29),
                date(2024, 6, 28),
                date(2024, 9, 30),
                date(2024, 12, 31),
                date(2025, 3, 31),
                date(2025, 6, 30),
            ],
            _SECOND_QUARTER,
            ["2025-01-01", "2025-03-31"],
            (50, 60),
            ["2024-01-01", "2025-06-30"],
            id="dated at last weekdays",
        ),
        pytest.param(
            [date(year, 12, 31) for year in range(2022, 2026)],
            ["2025-01-01", "2025-12-31"],
            ["2024-01-01", "2024-12-31"],
            (30, 40),
            ["2022-01-01", "2025-12-31"],
            id="dated at year ends",
        ),
        pytest.param(
            [date(year, 1, 1) for year in (2000, 2005, 2010, 2015)],
            ["2010-01-01", "2019-12-31"],
            ["2000-01-01", "2009-12-31"],
            (30, 70),
            ["2000-01-01", "2019-12-31"],
            id="every five years",
        ),
    ],
)
def test_a_period_of_several_months_covers_them_all(days, asked, before, sums, dates):
    table = pl.DataFrame({"date": days, "orders": [10 * (i + 1) for i in range(len(days))]})
    tree = MetricTree(table, metrics="orders", date_range=asked)
    assert tree.windows == {"before": before, "after": asked}
    top = tree.contributions[0]
    assert (top["before"], top["after"]) == sums
    assert tree._view["dates"] == dates
    with pytest.raises(traitlets.TraitError, match=f"dates, {dates[0]} to {dates[1]}"):
        tree.date_range = ["2031-01-01", "2031-01-31"]


def test_a_year_earlier_that_cuts_periods_falls_back():
    days = [date(year, 1, 1) for year in (2000, 2005, 2010, 2015)]
    table = pl.DataFrame({"date": days, "orders": [10, 20, 30, 40]})
    with pytest.warns(UserWarning, match="year"):
        tree = MetricTree(table, metrics="orders", compare="year")
    assert tree.compare == "previous"


def test_a_decimal_column_draws():
    table = TABLE.with_columns(revenue=pl.col("revenue").cast(pl.Decimal(12, 2)))
    tree = MetricTree(table, metrics="revenue")
    assert tree.contributions[0]["before"] == 105000


def test_rows_say_how_their_numbers_are_written():
    rows = _main(path=PATH_IOS).contributions
    assert [(row["format"], row["unit"]) for row in (rows[0], rows[2], rows[4])] == [
        ("currency", None),
        ("percent", "currency"),
        ("percent", "percent"),
    ]


def test_an_empty_label_leaves_the_default_name():
    tree = MetricTree(TABLE, metrics="orders", labels={"orders": ""})
    assert tree.contributions[0]["label"] == "Orders"


def test_assigning_a_metric_resets_the_path():
    tree = _main(path=PATH_IOS)
    with pytest.raises(traitlets.TraitError, match="tv"):
        tree.path = ["platform", "tv"]
    assert tree.path == PATH_IOS
    tree.metric = "orders"
    assert tree.path == ["platform"]


def test_labels_and_headings():
    with pytest.warns(UserWarning, match="year"):
        tree = _main(path=PATH_IOS, compare="year")
    drawn = tree.to_html()
    assert "Revenue fell 20.0%" in drawn
    assert ">+0.51 pt<" in drawn
    assert ">-$42.0k<" in drawn
    assert ">8 Jun to 5 Jul 2026, compared with 11 May to 7 Jun 2026<" in drawn
    # The value is there twice: in the card and in the chip its folded header shows.
    assert _texts(_cards(drawn)[0]) == ["Revenue", "-20.0% from $105.0k", "$84.0k", "$84.0k"]


@pytest.mark.parametrize(
    ("weekdays_only", "span", "points"),
    [
        (False, ["2026-03-31", "2026-06-29"], 26),  # 182 days
        (True, ["2026-03-31", "2026-06-29"], 26),  # five rows are still a week
        (False, ["2026-06-01", "2026-06-30"], 8),  # 61 days: the first five are left out
        (False, [], 56),
    ],
)
def test_long_ranges(weekdays_only, span, points):
    days = [date(2025, 12, 1) + timedelta(offset) for offset in range(212)]
    if weekdays_only:
        days = [day for day in days if day.weekday() < 5]
    long = pl.DataFrame({"date": days, "orders": [1] * len(days)})
    drawn = MetricTree(long, metrics="orders", date_range=span).to_html()
    assert _points(drawn) == points
    assert ("(30 days against 31)" in drawn) == (span[:1] == ["2026-06-01"])


def _colour_at(drawn: str, text: str) -> str:
    """The colour set last before the text, of the two a card's title can have."""
    start = drawn.index(f">{text}<")
    found = [(drawn.rfind(colour, 0, start), colour) for colour in (_THEME.muted, _THEME.text)]
    return max(found)[1]


def test_html_is_complete_on_its_own():
    drawn = _main(path=PATH_UK).to_html()
    for text in ("<script", "<select", "<input", "<link", "src=", "@import", "url(http"):
        assert text not in drawn
    assert "&lt;b&gt;UK&lt;/b&gt;" in drawn
    assert "<b>UK</b>" not in drawn
    for chosen in ("Conversion rate", "&lt;b&gt;UK&lt;/b&gt;"):
        assert _colour_at(drawn, chosen) == _THEME.text
    for dimmed in ("Sessions", "Order value", "US"):
        assert _colour_at(drawn, dimmed) == _THEME.muted
    # The line to the followed card is in the text colour, its sibling's gray.
    for label, colour in (("+$21.0k", _THEME.text), ("-$42.0k", _THEME.muted)):
        assert re.search(rf'fill="{re.escape(colour)}"[^>]*>{re.escape(label)}<', drawn), label
    # Trees that differ only in a format or in the days of a window share no id either.
    swapped = TABLE.with_columns(
        orders=pl.when(pl.col("date") == SWITCH)
        .then(pl.col("orders") + 1)
        .when(pl.col("date") == SWITCH + timedelta(1))
        .then(pl.col("orders") - 1)
        .otherwise(pl.col("orders"))
    )
    trees = [
        MetricTree(TABLE, metrics="orders"),
        MetricTree(TABLE, metrics=Metric("orders", format="currency")),
        MetricTree(swapped, metrics="orders"),
    ]
    ids = [set(re.findall(r'\bid="([^"]*)"', tree.to_html())) for tree in trees]
    assert all(ids)
    assert len(set().union(*ids)) == sum(map(len, ids))


def test_menus_lead_to_paths():
    rate = ["drivers", "conversion_rate"]
    cards = _cards(_main(path=[*rate, "platform"])._draw(menus=True))

    def menu(card: str) -> tuple[list, list]:
        options = re.findall(r'<option value="([^"]*)"( selected)?>', card)
        paths = [json.loads(html.unescape(value)) for value, _ in options]
        return paths, [path for path, (_, on) in zip(paths, options, strict=True) if on]

    assert menu(cards[2]) == (
        [rate, [*rate, "platform"], [*rate, "market"]],
        [[*rate, "platform"]],
    )
    off = ["drivers", "sessions"]
    assert menu(cards[1]) == ([off, [*off, "platform"], [*off, "market"]], [off])


def test_cards_without_numbers_still_draw():
    # A market that starts after the switch has no earlier value: a value and no change.
    new = _with_market("NEW", SWITCH, orders=5, revenue=50)
    drawn = _main(new, path=["market", "NEW"]).to_html()
    card = next(card for card in _cards(drawn) if ">NEW<" in card)
    assert _texts(card) == ["NEW", "$1.4k", "$1.4k"]

    # Orders but no sessions at all: no rate, so the card shows a dash.
    ghost = _with_market("GHOST", orders=2, revenue=100)
    tree = _main(ghost, path=["drivers", "conversion_rate", "market"])
    card = next(card for card in _cards(tree.to_html()) if ">GHOST<" in card)
    assert _texts(card) == ["GHOST", "–"]
    row = next(row for row in tree.contributions if row["label"] == "GHOST")
    assert row["contribution"] is not None

    # Nor is a change from below zero a percentage.
    lost = _main(metrics=Metric("lost", formula="orders - sessions"), drivers=None, metric=None)
    drawn = lost.to_html()
    assert ">Lost</div>" in drawn
    assert " from " not in _cards(drawn)[0]


def _ask(tree: MetricTree, *picks: Any, number: int = 1) -> None:
    """Send picks as the browser does."""
    tree._request = {"id": number, "picks": list(picks)}


def test_a_new_metric_from_the_browser_starts_a_new_path():
    tree = _main(path=PATH_IOS)
    _ask(tree, {"metric": "orders"})
    assert (tree.metric, tree.path) == ("orders", ["platform"])
    assert tree._refusal == {"id": 1, "reason": ""}

    # Picks are applied in order, and the tree is drawn once for all of them.
    drawn = []
    tree.observe(drawn.append, names="_view")
    picks = ({"metric": "revenue"}, {"path": ["drivers"]})
    _ask(tree, *picks, number=2)
    assert (tree.metric, tree.path) == ("revenue", ["drivers"])
    assert len(drawn) == 1
    # Sent again, as when no answer had come back yet, they leave the same tree.
    _ask(tree, *picks, number=3)
    assert (tree.metric, tree.path, len(drawn)) == ("revenue", ["drivers"], 1)
    tree.metric = "orders"
    assert len(drawn) == 2
    assert "Orders fell" in tree._view["html"]


def test_a_refused_pick_does_not_stop_the_next():
    tree = _main(path=PATH_IOS)
    year = {"compare": "year"}
    _ask(tree, year, {"path": ["platform"]}, year)
    assert (tree.compare, tree.path) == ("previous", ["platform"])
    assert tree._refusal["reason"].count("a year before") == 1  # each reason once


@pytest.mark.parametrize(
    ("request_", "reason"),
    [
        ({"id": 7, "picks": [{"compare": "year", "path": []}]}, "a year before"),
        ({"id": 7, "picks": [{"date_range": ["0002-06-01", "2026-07-05"]}]}, "no window"),
        ({"id": 7, "picks": [{"path": 5}]}, "path must be"),
    ],
)
def test_a_refused_request_changes_nothing(request_, reason):
    tree = _main(path=PATH_IOS)
    before = tree.get_state(["metric", "path", "date_range", "compare", "title", "_view"])
    tree._request = request_
    assert tree.get_state(list(before)) == before
    assert tree._refusal["id"] == 7
    assert reason in tree._refusal["reason"]
