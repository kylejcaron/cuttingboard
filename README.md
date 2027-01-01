# cuttingboard

cuttingboard draws time series dashboards in [marimo](https://marimo.io). You give it a long table of dates, dimensions and measures. The reader of the notebook can then re-cut the charts without writing code: pick the breakouts for lines, rows and columns, switch between day, week and month, smooth, focus, filter, or narrow the date range.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-dark.png">
  <img alt="A dashboard of conversion rate by platform from March to June 2026. iOS is in focus and drops in early June, at a vertical line marked Checkout release." src="docs/images/demo-light.png">
</picture>

The package is not released yet.

## Install from a checkout

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/). In your own uv project (`uv init` makes one):

```sh
uv add --editable path/to/cuttingboard
uv add marimo polars
uv run marimo edit notebook.py
```

To see a longer demo, run this from the root of the checkout:

```sh
uvx marimo run --sandbox examples/demo.py
```

## Your first chart

Run this in a marimo cell:

```python
from datetime import date, timedelta

import marimo as mo
import polars as pl

from cuttingboard import CuttingBoard

cube = pl.DataFrame(
    [
        {
            "date": date(2026, 6, 1) + timedelta(day),
            "platform": platform,
            "market": market,
            "orders": size + day % 7,
            "sessions": 20 * size + 5 * day,
        }
        for day in range(28)
        for platform, market, size in [
            ("ios", "US", 40),
            ("ios", "UK", 30),
            ("web", "US", 20),
            ("web", "UK", 10),
        ]
    ]
)

board = mo.ui.anywidget(CuttingBoard(cube, metrics="orders", lines="platform"))
board
```

You get daily orders, one line for each platform. The settings card above the chart offers `market` too, and `week`.

## What the table must look like

One row for each date and combination of dimension values, and one column for each measure. It can be a pandas, polars or pyarrow table.

| Argument | What it takes |
|---|---|
| `data` | The table. Rows with the same date and dimension values are added up. |
| `metrics` | A column name or `Metric`, or a list of them. Required. |
| `time` | The date column, `"date"` by default. It holds dates, timestamps or text that starts `YYYY-MM-DD`, with no empty cells. |
| `breakouts` | The dimension columns on offer. By default: every text, category or yes/no column that is not the date and not used by a metric. |
| `labels` | Display names, `{name: text}`, for columns and metrics. By default: the name with spaces for underscores, capitalised. |

- Measure columns must hold numbers.
- A dimension stored as numbers, such as a store ID, is not picked up. Name it in `breakouts=`, together with the others you want.
- A missing dimension value shows as `(missing)`.
- No breakout can be named `measures`.
- The table must hold no subtotal or total rows. They would be added to the rows they total.

## Formulas

A ratio must be worked out after the sums, so give it as a formula and not as a column. This cell uses the same `cube`:

```python
from cuttingboard import Metric

ratios = mo.ui.anywidget(
    CuttingBoard(
        cube,
        metrics=[
            Metric("conversion_rate", formula="orders / sessions", format="percent"),
            "orders",
        ],
        lines="platform",
        rows="market",
        grain="week",
    )
)
ratios
```

A formula may use `+ - * /`, a leading minus, brackets, numbers and column names. Anything else is refused. It is read as text and never run as code. A plain word is letters, digits and underscores, does not start with a digit, and is not a Python keyword such as `class`. Put backticks around any other column name, as in ``"`orders.count` / sessions"``. A name that holds a backtick cannot be used.

Smoothing a ratio smooths its parts, then divides them.

A formula's chart can also have a dotted line named Total. It works the formula out over all the values of a breakout together. It is drawn:

- when `lines` holds a breakout: the total of the lines in that chart;
- when the only breakout is on `rows` or `columns` and `shared_y` is on: the total of the whole table, in each of the formula's charts.

A plain column has no Total line.

`format` is `"number"` (the default), `"percent"` or `"currency"`. Currency is shown in dollars.

## Settings

Each setting is an argument of `CuttingBoard` and an attribute with the same name.

| Setting | Default | Values |
|---|---|---|
| `measures` | the first metric | One name or a list: metrics, or columns their formulas use. |
| `lines` | `""` (none) | A breakout. |
| `rows` | `""` | A breakout or `"measures"`. |
| `columns` | `""` | A breakout or `"measures"`. |
| `grain` | the table's own | `"day"`, `"week"` or `"month"`. |
| `smooth` | `False` | `True` adds a dashed rolling mean, or the mean named by `smooth_method`. |
| `smooth_method` | `"rolling"` | `"rolling"` or `"ewm"` (exponentially weighted mean). |
| `smooth_window` | 7 days, 4 weeks or 3 months | A whole number of periods, 2 or more. |
| `share` | `False` | `True` draws each line as a share of the total. |
| `shared_y` | `True` | Whether charts share one y axis. |
| `log_scale` | `False` | Logarithmic y axes. |
| `include_zero` | `False` | Y axes start at zero. Not together with `log_scale`. |
| `include_incomplete` | `False` | Draws a week or month cut short at either end of the table. The tick is shown only when there is one. |
| `focus` | none | One value or a list, of the breakout that colours the lines. The rest turn gray. |
| `date_range` | all dates | A start and end date, both included: dates or `YYYY-MM-DD` text. |
| `vlines` | none | A date, a list of dates, or `{date: label}`. Each date gets a vertical line across every chart. |
| `hlines` | none | `{measure: value}`, `{measure: [values]}` or `{measure: {value: label}}`. Each value gets a horizontal line across that measure's charts. |
| `filters` | none | `{breakout: values}`. The charts sum only the rows that match. See [Filters](#filters). |
| `title` | `""` (written for you) | Text. |
| `subtitle` | `""` | Text. |
| `show_settings` | `True` | Whether the settings card starts open. |

When you assign a setting later, `measures` and `focus` take a list, even for one value, and `date_range` takes a list of two `YYYY-MM-DD` texts. `vlines` and `hlines` take the dict forms, `{date: label}` and `{measure: {value: label}}`. `filters` takes the form that reads back, with lists of text: `{"market": ["US"]}` or `{"market": {"exclude": ["US"]}}`.

How they fit together:

- `lines`, `rows` and `columns` hold at most two breakouts, each in one place.
- Several measures need `rows` or `columns` to be `"measures"`. If you set neither, the call uses `rows`, or `columns` when `rows` is taken. If both hold breakouts, it is an error.
- `focus` picks from the breakout on `lines`, or from the only breakout placed. A value that is not in the table is an error.
- A share needs a breakout and a measure that is a plain column, not a formula. It is not offered when `rows` and `columns` both hold breakouts. Where it is not offered, `share` is ignored.

A bad setting raises `ValueError` in the call, with the allowed values in the message. Assigning one later raises `traitlets.TraitError` and keeps the old value.

Three cases warn and do not raise, because filtering a table can cause them:

- A `grain` the table cannot serve becomes the table's own grain.
- A `date_range` that lies wholly outside the table becomes all dates.
- A filter that keeps none of a breakout's values stays as it is.

## Filters

A filter narrows the charts to some values of a breakout, whether or not that breakout is on lines, rows or columns. Every total, share and ratio is worked out over the rows that are left. This cell uses the same `cube`:

```python
filtered = mo.ui.anywidget(
    CuttingBoard(
        cube,
        metrics="orders",
        lines="platform",
        filters={"market": "US", "platform": {"exclude": "web"}},
    )
)
filtered
```

`filtered.filters` reads back as `{"market": ["US"], "platform": {"exclude": ["web"]}}`.

| Value | Keeps rows where the breakout is |
|---|---|
| `"US"` or `["US", "UK"]` | any of these |
| `{"exclude": "US"}` or `{"exclude": ["US"]}` | none of these |

- Filters on several breakouts are combined with "and".
- Values are compared as the text the charts show, so `False` is `"False"` and a store ID `12` is `"12"`.
- A missing value is the value `(missing)`, which the call also takes as `None` or NaN inside a list. So excluding `US` keeps the rows with no market.
- An empty list or a bare `None`, as from a multiselect or dropdown with nothing picked, is no filter.
- A value that is not in the table stays in the setting and matches no rows. The call warns when the filter on a breakout keeps none of its values. Assigning later, as in `filtered.filters = {"market": ["FR"]}`, gives no warning for a value the table lacks.

The reader sets filters with the Filters button in the settings card. Each filter in force is shown under the card, and a click on it removes it. A `focus` value that is filtered out has no effect until it is back.

Keep in mind:

- A filter can use only the columns in the table, so ask for them when you query.
- With a metric such as completed orders ÷ orders, filtering on order status gives 100% or nothing. Leave the status column out of `breakouts`.
- Whole-number IDs in a column that also has missing values can arrive as decimals, so they are `"12.0"` and not `"12"`. Cast the column to text first.

## Reference lines

Mark a date with `vlines` and a value with `hlines`. This cell uses the same `cube`:

```python
marked = mo.ui.anywidget(
    CuttingBoard(
        cube,
        metrics=Metric("conversion_rate", formula="orders / sessions", format="percent"),
        lines="platform",
        vlines={"2026-06-15": "Checkout release"},
        hlines={"conversion_rate": {0.05: "Target"}},
    )
)
marked
```

Labels are optional: `vlines="2026-06-15"` and `hlines={"conversion_rate": 0.05}` work too, and so do lists of dates or values.

- **A vertical line** is on every chart. It is not drawn while its date is outside the dates shown.
- **A horizontal line** is on the charts of its measure, and the y axis stretches to show it. It is not drawn on a share of the total, or at zero or less on a log scale.
- **Weeks and months:** a vertical line stands at its own date, but a point stands at the start of its week or month. So a fall can seem to start before the line.
- **Sums:** a horizontal line on a sum such as orders keeps its value at every grain and breakout. Say in the label what it is for, as in "Daily target".

## Read the settings in another cell

Read them as attributes of `board`. The cell runs again when the reader changes something.

```python
board.lines, board.rows, board.grain, board.measures
```

`board.value` also holds every setting, but it holds the chart data too.

## Gaps, weeks and months

A gap is a break in a line. It is not a zero. A point is a gap when:

- the table has no rows for it, or every value behind it is empty;
- a formula lacks a part or divides by zero.

A week or month adds up the days it has, so missing days make it lower. A rolling mean is empty wherever its window holds a gap.

A date with no rows at all is a gap only on a usual weekday: one with rows in at least half of the weeks that have any. So a Monday-to-Friday table has no weekend gaps.

The table's own dates decide which grains you can pick:

- **Daily table:** `day`, plus `week` and `month` where it has at least two whole ones. A week or month cut short at either end is drawn only when `include_incomplete` is on.
- **Monthly table** (at least two dates, each in its own calendar month and 28 days or more apart): `month` only.
- **Weekly table** (not monthly, and all dates a whole number of weeks apart): its own dates only.

So in a daily table the newest week or month is left out until it is complete, unless `include_incomplete` is on.

A week or month is drawn if any of its days is in `date_range`.

## Limits

- **Unique counts cannot be summed.** Users counted per platform do not add up to total users, so do not pass them as a measure.
- **Levels are wrong when summed over time.** Active subscribers at the end of each day do not add up to a week or a month. Use such a measure at the table's own grain.
- **Weeks start on Monday**, unless the table is weekly.
- **Six colours.** Values are ordered by the first metric's first column, largest first. The six largest keep their colours. The others are gray, unless a filter leaves colours free.
- **A static HTML export cannot make new cuts.** Smoothing, focus, grain, scale and date range still work. A new breakout, measure or filter leaves the charts dimmed until it is undone. Other cells do not update either.
- **Large pairs are slow.** With two breakouts of about 30 values each over three years, each pick takes 5 to 6 seconds.

## License

MIT. See [LICENSE](LICENSE).
