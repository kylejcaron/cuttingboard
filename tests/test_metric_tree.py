"""The metric tree: its rows, its refusals, its fallbacks and its HTML."""

import re
from datetime import date, timedelta
from typing import Any

import polars as pl
import pytest
import traitlets

from cuttingboard import Metric, MetricTree
from cuttingboard._metric_tree import THEME

START = date(2026, 5, 11)
SWITCH = date(2026, 6, 8)  # the first day of the later window; 28 days each side
DAYS = 56

# The sums on each day of the earlier and later window, by (platform, market).
BEFORE = {
    ("ios", "US"): {
        "sessions": 1000,
        "orders": 30,
        "revenue": 1500,
        "new_revenue": 1000,
        "old_revenue": 470,
    },
    ("ios", "<b>UK</b>"): {
        "sessions": 500,
        "orders": 15,
        "revenue": 750,
        "new_revenue": 375,
        "old_revenue": 360,
    },
    ("web", "US"): {
        "sessions": 600,
        "orders": 18,
        "revenue": 900,
        "new_revenue": 300,
        "old_revenue": 582,
    },
    ("web", "<b>UK</b>"): {
        "sessions": 400,
        "orders": 12,
        "revenue": 600,
        "new_revenue": 200,
        "old_revenue": 388,
    },
}
AFTER = {
    ("ios", "US"): {
        "sessions": 900,
        "orders": 36,
        "revenue": 1800,
        "new_revenue": 900,
        "old_revenue": 864,
    },
    ("ios", "<b>UK</b>"): {
        "sessions": 300,
        "orders": 9,
        "revenue": 450,
        "new_revenue": 200,
        "old_revenue": 241,
    },
    ("web", "US"): {
        "sessions": 250,
        "orders": 10,
        "revenue": 500,
        "new_revenue": 200,
        "old_revenue": 290,
    },
    ("web", "<b>UK</b>"): {
        "sessions": 150,
        "orders": 5,
        "revenue": 250,
        "new_revenue": 140,
        "old_revenue": 105,
    },
}
COLUMNS = ("sessions", "orders", "revenue", "new_revenue", "old_revenue")


def _group_rows(day: date, key: tuple[str, str]) -> dict:
    platform, market = key
    window = BEFORE if day < SWITCH else AFTER
    return {"platform": platform, "market": market, **window[key]}


TABLE = pl.DataFrame(
    [
        {"date": START + timedelta(offset), **_group_rows(START + timedelta(offset), key)}
        for offset in range(DAYS)
        for key in BEFORE
    ]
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


def _main(**settings) -> MetricTree:
    arguments: dict[str, Any] = {
        "metrics": METRICS,
        "drivers": DRIVERS,
        "metric": "revenue",
    } | settings
    return MetricTree(TABLE, **arguments)


def _same(actual, expected):
    """Compare one number of a row: a gap is None, any other number only to rounding."""
    return actual == (None if expected is None else pytest.approx(expected))


def _check_rows(rows: list[dict], expected: list[dict]) -> None:
    assert len(rows) == len(expected)
    for row, want in zip(rows, expected, strict=True):
        assert row["path"] == want["path"]
        assert row["label"] == want["label"]
        for key in ("before", "after", "change", "contribution"):
            assert _same(row[key], want[key]), (key, row)


def _colour_at(html: str, text: str) -> str:
    """The colour that was set last before the text, of the two a card's text uses."""
    start = html.index(f">{text}<")
    found = [(html.rfind(colour, 0, start), colour) for colour in (THEME.muted, THEME.text)]
    return max(found)[1]


def test_contributions_read_as_rows():
    tree = _main(path=["drivers", "conversion_rate", "platform"])
    _check_rows(
        tree.contributions,
        [
            {
                "path": [],
                "label": "Revenue",
                "before": 105000,
                "after": 84000,
                "change": -21000,
                "contribution": None,
            },
            {
                "path": ["drivers", "sessions"],
                "label": "Sessions",
                "before": 70000,
                "after": 44800,
                "change": -25200,
                "contribution": -42000,
            },
            {
                "path": ["drivers", "conversion_rate"],
                "label": "Conversion rate",
                "before": 0.03,
                "after": 0.0375,
                "change": 0.0075,
                "contribution": 21000,
            },
            {
                "path": ["drivers", "order_value"],
                "label": "Order value",
                "before": 50,
                "after": 50,
                "change": 0,
                "contribution": 0,
            },
            {
                "path": ["drivers", "conversion_rate", "platform", "ios"],
                "label": "ios",
                "before": 0.03,
                "after": 0.0375,
                "change": 0.0075,
                "contribution": 0.0050625,
            },
            {
                "path": ["drivers", "conversion_rate", "platform", "web"],
                "label": "web",
                "before": 0.03,
                "after": 0.0375,
                "change": 0.0075,
                "contribution": 0.0024375,
            },
        ],
    )


def test_parts_that_miss_their_total_leave_an_unattributed_row():
    tree = _main(drivers={"revenue": ["new_revenue", "old_revenue"]}, path=["drivers"])
    rows = tree.contributions
    assert rows[-1]["label"] == "Unattributed"
    assert rows[-1]["path"] is None
    assert rows[-1]["contribution"] == pytest.approx(-420)
    assert sum(row["contribution"] for row in rows[1:]) == pytest.approx(rows[0]["change"])
    assert rows[0]["change"] == pytest.approx(-21000)


def test_small_groups_are_summed_as_other():
    markets = pl.DataFrame(
        [
            {
                "date": START + timedelta(offset),
                "market": f"m{i}",
                "orders": 100 * (9 - i)
                + (10 * (9 - i) if START + timedelta(offset) >= SWITCH else 0),
            }
            for offset in range(DAYS)
            for i in range(1, 9)
        ]
    )
    tree = MetricTree(markets, metrics="orders", path=["market", "m8"])
    labels = [row["label"] for row in tree.contributions]
    paths = [row["path"] for row in tree.contributions]
    assert labels == ["Orders", "m1", "m2", "m3", "m4", "m5", "m8", "Other (2)"]
    assert paths[-1] is None
    assert paths[-2] == ["market", "m8"]


def test_the_shortest_call():
    tree = MetricTree(TABLE, metrics="orders")
    assert tree.path == ["platform"]
    assert tree.compare == "previous"
    assert tree.date_range == ["2026-06-08", "2026-07-05"]
    assert MetricTree(TABLE, metrics="orders", date_range=[]).date_range == tree.date_range
    tree.date_range = []
    assert tree.date_range == ["2026-06-08", "2026-07-05"]


REFUSED = [
    ({"drivers": {"revenue": ["sessions", "conversion_rate"]}}, "do not combine"),
    ({"drivers": {"revenue": ["nope"]}}, "nope"),
    ({"path": ["country"]}, "country"),
    ({"path": ["platform", "tv"]}, "tv"),
    ({"path": ["platform", "ios", "platform"]}, "platform"),
    ({"metrics": "orders", "drivers": None, "metric": None, "path": ["drivers"]}, "drivers"),
    (
        {
            "metrics": [Metric("product", formula="sessions * orders")],
            "metric": None,
            "drivers": None,
            "path": ["platform"],
        },
        "product",
    ),
    ({"metrics": "orders", "drivers": None, "metric": None, "compare": "month"}, "compare"),
]


@pytest.mark.parametrize(("arguments", "text"), REFUSED)
def test_bad_arguments_are_refused(arguments, text):
    with pytest.raises(ValueError, match=text):
        _main(**arguments)


def test_a_breakout_named_drivers_is_refused():
    table = TABLE.with_columns(drivers=pl.col("platform"))
    with pytest.raises(ValueError, match="drivers"):
        MetricTree(table, metrics="orders")


def test_what_filtering_can_cause_falls_back_in_the_call_only():
    with pytest.warns(UserWarning, match="year"):
        tree = MetricTree(TABLE, metrics="orders", compare="year")
    assert tree.compare == "previous"
    with pytest.warns(UserWarning, match="date_range"):
        early = MetricTree(TABLE, metrics="orders", date_range=["2026-05-11", "2026-05-20"])
    assert early.date_range == ["2026-06-08", "2026-07-05"]
    with pytest.warns(UserWarning, match="date_range"):
        late = MetricTree(TABLE, metrics="orders", date_range=["2026-08-01", "2026-08-28"])
    assert late.date_range == ["2026-06-08", "2026-07-05"]
    with pytest.raises(traitlets.TraitError):
        tree.compare = "year"
    assert tree.compare == "previous"
    with pytest.raises(traitlets.TraitError):
        tree.date_range = ["2026-05-11", "2026-05-20"]
    assert tree.date_range == ["2026-06-08", "2026-07-05"]


def test_assigning_a_metric_resets_the_path():
    tree = _main(path=PATH_IOS)
    tree.metric = "orders"
    assert tree.path == ["platform"]


def test_a_table_with_one_period_is_refused():
    one_day = TABLE.filter(pl.col("date") == START)
    with pytest.raises(ValueError, match="two periods"):
        MetricTree(one_day, metrics="orders")


def test_a_constant_gap_between_parts_and_total_keeps_its_unattributed_row():
    gap = pl.DataFrame(
        [
            {
                "date": START + timedelta(offset),
                "revenue": 105,
                "new_revenue": 60,
                "old_revenue": 40,
            }
            for offset in range(DAYS)
        ]
    )
    tree = MetricTree(
        gap,
        metrics=[Metric("revenue", format="currency"), "new_revenue", "old_revenue"],
        drivers={"revenue": ["new_revenue", "old_revenue"]},
        metric="revenue",
    )
    unattributed = tree.contributions[-1]
    assert unattributed["label"] == "Unattributed"
    assert unattributed["before"] == pytest.approx(140)
    assert unattributed["after"] == pytest.approx(140)
    assert unattributed["contribution"] == pytest.approx(0)


def test_the_default_range_is_not_read_back_as_a_chosen_one():
    days = [date(2027, 1, 4) + timedelta(offset) for offset in range(56)]
    table = pl.DataFrame({"date": days, "revenue": [float(day.day) for day in days]})
    tree = MetricTree(table, metrics="revenue")
    assert tree.date_range == ["2027-02-01", "2027-02-28"]
    assert tree.to_html()
    root = tree.contributions[0]
    assert root["before"] == pytest.approx(sum(range(4, 32)))
    assert root["after"] == pytest.approx(sum(range(1, 29)))


def test_labels_and_headings():
    with pytest.warns(UserWarning, match="year"):
        tree = _main(path=PATH_IOS, compare="year")
    html = tree.to_html()
    assert "Revenue fell 20.0%" in html
    assert "+0.51 pt" in html
    assert "-$42.0k" in html
    assert "8 Jun to 5 Jul 2026, compared with 11 May to 7 Jun 2026" in html


def test_long_ranges():
    days = [date(2025, 12, 1) + timedelta(offset) for offset in range(212)]
    long = pl.DataFrame({"date": days, "orders": [1] * len(days)})
    june = MetricTree(long, metrics="orders", date_range=["2026-06-01", "2026-06-30"])
    assert "(30 days against 31)" in june.to_html()
    quarter = MetricTree(long, metrics="orders", date_range=["2026-03-31", "2026-06-29"])
    assert len(quarter._cards()[0].series) == 26
    default = MetricTree(long, metrics="orders")
    assert len(default._cards()[0].series) == 56


def test_html_is_complete_on_its_own():
    html = _main(path=PATH_UK).to_html()
    for text in ("<script", "<select", "<input", "<link", "src=", "@import", "url(http"):
        assert text not in html
    assert "&lt;b&gt;UK&lt;/b&gt;" in html
    assert "<b>UK</b>" not in html
    for chosen in ("Conversion rate", "&lt;b&gt;UK&lt;/b&gt;"):
        assert _colour_at(html, chosen) != THEME.muted
    for dimmed in ("Sessions", "Order value", "US"):
        assert _colour_at(html, dimmed) == THEME.muted
    other = MetricTree(TABLE, metrics="orders", path=["platform", "ios"]).to_html()
    ids = set(re.findall(r'\bid="([^"]*)"', html))
    assert ids
    assert not ids & set(re.findall(r'\bid="([^"]*)"', other))


def test_cards_without_numbers_still_draw():
    # A market with orders after the switch only has nothing in the earlier window.
    new = [
        {
            "date": START + timedelta(offset),
            "platform": "ios",
            "market": "NEW",
            "sessions": 0,
            "orders": 5,
            "revenue": 50,
            "new_revenue": 50,
            "old_revenue": 0,
        }
        for offset in range(DAYS)
        if START + timedelta(offset) >= SWITCH
    ]
    with_new = pl.concat([TABLE, pl.DataFrame(new, schema=TABLE.schema)])
    tree = MetricTree(
        with_new,
        metrics=METRICS,
        drivers=DRIVERS,
        metric="revenue",
        path=["drivers", "sessions", "market", "NEW"],
    )
    row = next(row for row in tree.contributions if row["label"] == "NEW")
    assert row["before"] is None
    assert "–" in tree.to_html()

    # A group with orders but no sessions has no rate, and its card shows a dash.
    ghost = [
        {
            "date": START + timedelta(offset),
            "platform": "ios",
            "market": "GHOST",
            "sessions": None,
            "orders": 2,
            "revenue": 100,
            "new_revenue": 0,
            "old_revenue": 100,
        }
        for offset in range(DAYS)
    ]
    with_ghost = pl.concat([TABLE, pl.DataFrame(ghost, schema=TABLE.schema)])
    tree = MetricTree(
        with_ghost,
        metrics=METRICS,
        drivers=DRIVERS,
        metric="revenue",
        path=["drivers", "conversion_rate", "market"],
    )
    ghost_row = next(row for row in tree.contributions if row["label"] == "GHOST")
    assert ghost_row["before"] is None
    assert ghost_row["contribution"] is not None
    assert "–" in tree.to_html()

    # A long group name does not change the width of its card.
    long_name = "x" * 200
    longer = [
        {
            "date": START + timedelta(offset),
            "platform": "ios",
            "market": long_name,
            "sessions": 10,
            "orders": 1,
            "revenue": 20,
            "new_revenue": 20,
            "old_revenue": 0,
        }
        for offset in range(DAYS)
    ]
    with_long = pl.concat([TABLE, pl.DataFrame(longer, schema=TABLE.schema)])
    wide = MetricTree(
        with_long,
        metrics=METRICS,
        drivers=DRIVERS,
        metric="revenue",
        path=["drivers", "conversion_rate", "market"],
    ).to_html()
    assert wide.count("width:190px") == _main(path=PATH_UK).to_html().count("width:190px") > 0
