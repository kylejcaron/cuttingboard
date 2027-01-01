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
    _cities = ["Austin", "Boston", "Chicago", "Denver", "Houston", "Miami"]
    _cities += ["Oakland", "Portland", "Reno", "Seattle", "Tampa", "Tucson"]
    _rows = [(*_row, _cities[(_row[0] - date(2026, 6, 3)).days % 12]) for _row in _rows]
    # "constructor" is also a name that every JavaScript object has.
    _columns = ["date", "platform", "market", "orders", "constructor"]
    table = pl.DataFrame(_rows, schema=_columns, orient="row")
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
    return board, mo


@app.cell
def _(board, mo):
    _series = board.value["_data"]["grains"][board.grain]["series"]
    _finest = [_line for _line in _series if None not in _line["key"]]
    mo.plain_text(
        f"lines=[{board.lines}] rows=[{board.rows}] columns=[{board.columns}] "
        f"grain={board.grain} window={board.smooth_window} "
        f"log={board.log_scale} zero={board.include_zero} incomplete={board.include_incomplete} "
        f"focus={board.focus} filters={board.filters} "
        f"series={len(_finest)} orders={sum(sum(_line['values']['orders']) for _line in _finest)}"
    )
    return


if __name__ == "__main__":
    app.run()
