# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "cuttingboard",
#     "marimo",
#     "numpy",
#     "polars",
# ]
#
# [tool.uv.sources]
# cuttingboard = { path = "..", editable = true }
# ///
# From the root of a checkout: uvx marimo run --sandbox examples/demo.py
"""Five dashboards and a metric tree on made-up data of an online shop."""

import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell
def _():
    from datetime import date
    from itertools import product

    import marimo as mo
    import numpy as np
    import polars as pl

    from cuttingboard import CuttingBoard, Metric, MetricTree

    return CuttingBoard, Metric, MetricTree, date, mo, np, pl, product


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    # cuttingboard

    Five dashboards and a metric tree on the made-up data of an online shop: a year of days by
    platform, market and channel. One thing is wrong in it: conversion on iOS falls from
    5 June 2026.

    Every chart can be re-cut in its settings card. Click a square of the layout map to move a
    breakout to the lines, the rows or the columns.
    """)
    return


@app.cell
def _(date, np, pl, product):
    # One row for each day, platform, market and channel.
    _rng = np.random.default_rng(7)
    _dates = pl.date_range(date(2025, 7, 1), date(2026, 6, 30), eager=True)
    _n = len(_dates)

    # value -> (share of sessions, conversion multiplier)
    _platforms = {"web": (0.50, 1.00), "ios": (0.30, 1.25), "android": (0.20, 0.80)}
    _markets = {
        "US": (0.40, 1.05),
        "UK": (0.20, 1.00),
        "DE": (0.15, 0.95),
        "FR": (0.15, 0.92),
        "JP": (0.10, 1.10),
    }
    _channels = {
        "organic": (0.35, 1.00),
        "paid_search": (0.25, 0.85),
        "direct": (0.20, 1.30),
        "email": (0.12, 1.60),
        "social": (0.08, 0.50),
    }
    _order_value = {"US": 1.10, "UK": 1.00, "DE": 0.95, "FR": 0.90, "JP": 1.20}

    _cells = list(product(_platforms, _markets, _channels))
    _share = np.array([_platforms[p][0] * _markets[m][0] * _channels[c][0] for p, m, c in _cells])
    _lift = np.array([_platforms[p][1] * _markets[m][1] * _channels[c][1] for p, m, c in _cells])

    _weekday = _dates.dt.weekday().to_numpy() - 1  # Monday = 0
    _weekday_factor = np.array([1.00, 0.98, 0.97, 1.00, 1.08, 1.20, 1.15])[_weekday]
    _trend = np.linspace(1.00, 1.25, _n)
    _day_noise = _rng.lognormal(0, 0.04, _n)
    _sessions = _rng.poisson(
        40000 * _share * (_weekday_factor * _trend * _day_noise)[:, None],
    )

    _rate = 0.032 * _lift * np.where(_weekday >= 5, 0.92, 1.0)[:, None]
    # Conversion on iOS falls from 5 June 2026.
    _dropped = (_dates >= date(2026, 6, 5)).to_numpy()[:, None]
    _ios = np.array([p == "ios" for p, _, _ in _cells])
    _rate = np.where(_dropped & _ios, _rate * 0.72, _rate)

    _converted = _rng.binomial(_sessions, _rate)
    _orders = _converted + _rng.poisson(0.06 * _converted)
    _price = 58 * np.array([_order_value[m] for _, m, _ in _cells])
    _revenue = np.round(_orders * _price * _rng.normal(1, 0.03, _orders.shape), 2)

    shop = pl.DataFrame(
        {
            "date": np.repeat(_dates.to_numpy(), len(_cells)),
            "platform": [p for p, _, _ in _cells] * _n,
            "market": [m for _, m, _ in _cells] * _n,
            "channel": [c for _, _, c in _cells] * _n,
            "sessions": _sessions.ravel(),
            "sessions_with_an_order": _converted.ravel(),
            "orders": _orders.ravel(),
            "revenue": _revenue.ravel(),
        }
    )
    return (shop,)


@app.cell
def _(Metric):
    metrics = [
        Metric("conversion_rate", formula="sessions_with_an_order / sessions", format="percent"),
        Metric("orders"),
        Metric("sessions"),
        Metric("revenue", format="currency"),
        Metric("average_order_value", formula="revenue / orders", format="currency"),
    ]
    return (metrics,)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Two breakouts and a formula

    Conversion rate and its two parts, with markets as lines, platforms down and the measures
    across. The US is in focus.
    """)
    return


@app.cell
def _(CuttingBoard, metrics, mo, shop):
    slots_view = mo.ui.anywidget(
        CuttingBoard(
            shop,
            metrics=metrics,
            measures=["conversion_rate", "sessions_with_an_order", "sessions"],
            lines="market",
            rows="platform",
            columns="measures",
            focus="US",
            grain="week",
        )
    )
    mo.show_code(slots_view, position="above")
    return (slots_view,)


@app.cell
def _(mo, slots_view):
    mo.md(f"""
    Python reads each setting back by its name, and this text follows what you pick above:
    `lines={slots_view.lines!r}`, `rows={slots_view.rows!r}`, `columns={slots_view.columns!r}`,
    `grain={slots_view.grain!r}`, `focus={slots_view.focus!r}`.
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Two breakouts, one metric

    A grid of platforms by channels, one chart for each combination.
    """)
    return


@app.cell
def _(CuttingBoard, metrics, mo, shop):
    grid_view = mo.ui.anywidget(
        CuttingBoard(
            shop,
            metrics=metrics,
            rows="platform",
            columns="channel",
            grain="week",
        )
    )
    mo.show_code(grid_view, position="above")
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## One chart, one series in focus

    iOS is in focus and the other platforms are gray. A vertical line marks the checkout release
    on June 5, and a horizontal line marks the 3.5% target. Drag the time range slider under the
    chart to widen the range.
    """)
    return


@app.cell
def _(CuttingBoard, metrics, mo, shop):
    focus_view = mo.ui.anywidget(
        CuttingBoard(
            shop,
            metrics=metrics,
            lines="platform",
            smooth=True,
            focus="ios",
            title="iOS conversion fell in early June",
            subtitle="Share of sessions with an order, by platform",
            date_range=("2026-03-01", "2026-06-30"),
            vlines={"2026-06-05": "Checkout release"},
            hlines={"conversion_rate": {0.035: "Target"}},
        )
    )
    mo.show_code(focus_view, position="above")
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## A set of metrics, monthly

    `measures=` chooses which of the metrics are drawn at the start. The settings card starts
    collapsed; the Settings button at the top right opens it.
    """)
    return


@app.cell
def _(CuttingBoard, metrics, mo, shop):
    metrics_view = mo.ui.anywidget(
        CuttingBoard(
            shop,
            metrics=metrics,
            measures=["orders", "revenue", "average_order_value"],
            grain="month",
            columns="measures",
            title="Orders, revenue and order value",
            show_settings=False,
        )
    )
    mo.show_code(metrics_view, position="above")
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Share of total

    Each channel's share of orders, smoothed with an exponentially weighted mean.
    """)
    return


@app.cell
def _(CuttingBoard, metrics, mo, shop):
    share_view = mo.ui.anywidget(
        CuttingBoard(
            shop,
            metrics=metrics,
            measures="orders",
            lines="channel",
            share=True,
            include_zero=True,
            smooth=True,
            smooth_method="ewm",
            smooth_window=28,
        )
    )
    mo.show_code(share_view, position="above")
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Why revenue moved

    The last 28 days against the 28 before, split into sessions, conversion rate and the value of a
    conversion, then conversion rate by platform. Pick another split on any card.
    """)
    return


@app.cell
def _(Metric, MetricTree, metrics, mo, shop):
    tree_view = mo.ui.anywidget(
        MetricTree(
            shop,
            metrics=[
                *metrics,
                Metric(
                    "value_per_conversion",
                    formula="revenue / sessions_with_an_order",
                    format="currency",
                ),
            ],
            metric="revenue",
            drivers={"revenue": ["sessions", "conversion_rate", "value_per_conversion"]},
            path=["drivers", "conversion_rate", "platform", "ios"],
        )
    )
    mo.show_code(tree_view, position="above")
    return


if __name__ == "__main__":
    app.run()
