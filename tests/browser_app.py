import marimo

app = marimo.App()


@app.cell
def _():
    from datetime import date, timedelta

    import marimo as mo
    import polars as pl

    from cuttingboard import CuttingBoard

    _rows = [
        (date(2026, 6, 3) + timedelta(day), platform, market, size + day % 5)
        for day in range(28)
        for platform, market, size in [
            ("ios", "US", 40),
            ("ios", "<b>UK</b>", 30),
            ("web", "US", 20),
            ("web", "<b>UK</b>", 10),
        ]
    ]
    table = pl.DataFrame(_rows, schema=["date", "platform", "market", "orders"], orient="row")
    board = mo.ui.anywidget(
        CuttingBoard(
            table,
            metrics="orders",
            lines="platform",
            vlines={"2026-06-10": "Launch"},
            hlines={"orders": {25.5: "Target"}},
        )
    )
    board  # noqa: B018  (the cell shows the widget)
    return board, mo, table


@app.cell
def _(board, mo):
    _series = board.value["_data"]["grains"][board.grain]["series"]
    _finest = [_line for _line in _series if None not in _line["key"]]
    mo.plain_text(
        f"lines=[{board.lines}] rows=[{board.rows}] columns=[{board.columns}] "
        f"grain={board.grain} window={board.smooth_window} "
        f"log={board.log_scale} zero={board.include_zero} incomplete={board.include_incomplete} "
        f"focus={board.focus} "
        f"series={len(_finest)} orders={sum(sum(_line['values']['orders']) for _line in _finest)}"
    )
    return


@app.cell
def _(mo, table):
    from cuttingboard import Metric, MetricTree

    tree = mo.ui.anywidget(
        MetricTree(table, metrics=["orders", Metric("double_orders", formula="2 * orders")])
    )
    tree  # noqa: B018
    return (tree,)


@app.cell
def _(mo, tree):
    mo.plain_text(
        f"metric={tree.metric} path={tree.path} compare={tree.compare} dates={tree.date_range}"
    )
    return


@app.cell
def _(tree):
    import time

    # Keeps Python busy after a pick of the second metric, as a notebook's own cells would.
    if tree.metric == "double_orders":
        time.sleep(0.5)
    return


if __name__ == "__main__":
    app.run()
