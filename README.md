# cuttingboard

cuttingboard draws time series dashboards in [marimo](https://marimo.io). You give it a long table of dates, dimensions and measures. The reader of the notebook can then re-cut the charts without writing code: pick the breakouts for lines, rows and columns, switch between day, week and month, smooth, focus, or narrow the date range. A [metric tree](#why-did-it-move) shows which drivers and groups moved a metric.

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

To see a longer demo, which ends with a metric tree, run this from the root of the checkout:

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

A formula may use `+ - * /`, a leading minus, brackets, numbers and column names. Anything else is refused. It is read as text and never run as code. A column whose name is not a Python identifier, such as `Revenue ($)`, can be a metric but cannot appear in a formula.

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
| `title` | `""` (written for you) | Text. |
| `subtitle` | `""` | Text. |
| `show_settings` | `True` | Whether the settings card starts open. |

When you assign a setting later, `measures` and `focus` take a list, even for one value, and `date_range` takes a list of two `YYYY-MM-DD` texts. `vlines` and `hlines` take the dict forms, `{date: label}` and `{measure: {value: label}}`.

How they fit together:

- `lines`, `rows` and `columns` hold at most two breakouts, each in one place.
- Several measures need `rows` or `columns` to be `"measures"`. If you set neither, the call uses `rows`, or `columns` when `rows` is taken. If both hold breakouts, it is an error.
- `focus` picks from the breakout on `lines`, or from the only breakout placed. A value that is not in the table is an error.
- A share needs a breakout and a measure that is a plain column, not a formula. It is not offered when `rows` and `columns` both hold breakouts. Where it is not offered, `share` is ignored.

A bad setting raises `ValueError` in the call, with the allowed values in the message. Assigning one later raises `traitlets.TraitError` and keeps the old value.

Two cases warn and fall back, because filtering a table can cause them:

- A `grain` the table cannot serve becomes the table's own grain.
- A `date_range` that lies wholly outside the table becomes all dates.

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

## Why did it move?

A metric tree compares a window of dates with an earlier one. It splits the change among the drivers you name and the values of a breakout. This cell uses the same `cube`:

```python
from cuttingboard import MetricTree

metrics = ["orders", Metric("conversion_rate", formula="orders / sessions", format="percent")]
drivers = {"orders": ["sessions", "conversion_rate"]}

tree = mo.ui.anywidget(MetricTree(cube, metrics=metrics, drivers=drivers))
tree
```

You get a card for orders and one for each driver, for 15 to 28 June against 1 to 14 June. The title reads "Orders did not change", and the drivers show what that hides: sessions rose 13.1% and added 194 orders, while conversion rate fell 11.6% and took 194 away.

The reader picks the metric, the comparison and the dates above the tree, and splits a card with its "Split by" menu. A pick that cannot be drawn changes nothing and says why. If you have finished series and no table, use `DriverTree` from [coeftable](https://github.com/kylejcaron/coeftable); `MetricTree` works from a table.

The [demo](#install-from-a-checkout) ends with a tree on a larger table, where one group explains a fall:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/tree-dark.png">
  <img alt="A metric tree from the demo. Revenue fell 6.8%. Under it, conversion rate took $308.3k away, while sessions added $88.1k and value per conversion $5.9k. Under conversion rate, ios accounts for -0.34 points, web +0.01 and android 0.00." src="docs/images/tree-light.png">
</picture>

### Read a card

A card shows the metric's name, its change and earlier value, its value now and a small chart from the start of the earlier window to the end of the later one. A daily chart longer than 60 days is drawn in seven-day sums. A ratio is always worked out from the sums of its rows.

The number on a line is how much of the change of the card above it accounts for, in that card's units: dollars of revenue, orders, or points of a percentage. It is not the change of the card below it. The numbers under a card add up to that card's change. There is more than one way to share a change out, and the tree uses these:

- Drivers that multiply or divide: the log-mean split, by how far the logarithm of each driver moved.
- Groups of a ratio: each group's change in rate and in share of the total, at their averages over the two windows.

Elsewhere on a card:

- Cards you did not follow are gray.
- The change is left out when the earlier value is zero, below zero or missing. A value that cannot be worked out shows as `–`.
- When drivers multiply, every value must be above zero in both windows. Otherwise the cards have values, and their lines have no numbers.
- A group of a ratio counts both its own rate and its share of the total. A group with a low rate can pull the ratio down just by growing.

### Drivers

`drivers` is `{metric: [names]}`. A name is a metric, or a column that a formula uses. The drivers of a metric must combine to it in one of two ways:

- **Arithmetic:** adding or subtracting them, or multiplying or dividing them, gives the metric, as sessions × conversion rate gives orders.
- **Parts of a total:** the metric and every driver can be added up across groups, such as `new_revenue` and `returning_revenue` under `revenue`. What they miss is drawn as "Unattributed", unless it is zero. A part with no rows in a window counts as 0. Give a part that lowers the total as a formula: `Metric("refund_cost", formula="-refunds")`.

Anything else is refused when the tree is built, with the drivers named. This is decided from the formulas, never from the data. Write a ratio as one division: `(a - c) / b` is recognised as a ratio, and `a / b - c / b` is not.

### Follow a path

`path` names a split and the card to follow, in turn. This one splits orders by its drivers, follows conversion rate, splits it by platform and follows iOS:

```python
followed = mo.ui.anywidget(
    MetricTree(
        cube,
        metrics=metrics,
        drivers=drivers,
        path=["drivers", "conversion_rate", "platform", "ios"],
    )
)
followed
```

Tip: split by groups first and end with drivers, as in `["platform", "ios", "drivers"]`, and every number on a line stays in the top metric's unit.

A path may end after a split or after a card. `"drivers"` works at any step, for the metric reached there, and each breakout splits once. Only a metric that adds up across groups, or is a ratio, can be split by a breakout.

A breakout draws the five values whose numbers are largest, up or down, and any value named in the path. The rest are one card, "Other (N)", where N counts them. A wide tree scrolls sideways.

### Put it in a report or a chat reply

`to_html()` returns the tree as it stands, as HTML with no menus, scripts or outside files:

```python
report = MetricTree(
    cube, metrics=metrics, drivers=drivers, path=["drivers", "conversion_rate", "platform"]
)
mo.Html(report.to_html())
```

It uses the light or dark colours that the page asks for with CSS `color-scheme`, and light ones if the page does not ask. In an exported notebook the menus of a live tree do nothing, so use `to_html()` there.

### Give the numbers to an agent

```python
report.contributions
```

You get one dict for each card drawn, top first. The second one here, rounded:

```python
{"path": ["drivers", "sessions"], "label": "Sessions", "before": 29820, "after": 33740,
 "change": 3920, "contribution": 193.7, "format": "number", "unit": "number"}
```

`format` says how to write the card's own values, and `unit` how to write its contribution: it is the format of the card above, and `None` for the top card. `path` leads to the card, so you can assign it to `tree.path`. It is `None` for the "Other" card and "Unattributed". A value or number that cannot be worked out is `None`.

Take the dates of a sentence from `windows`, not from the table:

```python
report.windows
```

Here it is `{"before": ["2026-06-01", "2026-06-14"], "after": ["2026-06-15", "2026-06-28"]}`.

### Tree settings

`data`, `metrics`, `time`, `breakouts` and `labels` mean [what they do for `CuttingBoard`](#what-the-table-must-look-like). A metric tree also refuses a breakout named `drivers`, a table with fewer than two periods, and infinite values in a column its metrics read: replace them with empty values. Each setting below is an argument and an attribute of the same name.

| Setting | Default | Values |
|---|---|---|
| `metric` | the first metric | The metric at the top. |
| `path` | `["drivers"]`, else the first breakout that can split the metric | See [Follow a path](#follow-a-path). |
| `date_range` | the last 28 days, the last 4 dates of a weekly table, the last 3 months (or quarters) of a monthly (or quarterly) one, or half the table if that is shorter | A start and end date, both included. `[]` is the default. |
| `compare` | `"previous"` | `"previous"` or `"year"`. |
| `title` | `""` (written for you) | Text. |
| `subtitle` | `""` (the two windows) | Text. |

The two windows:

- `"previous"` is the same number of days just before. A range of whole months is compared with the whole months before it, June with May, if the table holds them. The subtitle says so when their lengths differ.
- `"year"` is 364 days earlier, so weekdays line up. Whole months are compared with the same months a year earlier.
- A range that runs past the last day of a daily table ends on that day.
- A weekly or monthly table uses its own weeks or months, whole. In a table with a date every few months, such as a quarterly one, each date stands for all of those months: the months that end with its month if every date is in the second half of a month, else the months that start with it. `"year"` needs the earlier window to be as many whole weeks or months of the table as the later one: a table dated every three weeks or every five years has none.

A bad setting raises `ValueError`, and a bad assignment `traitlets.TraitError`, as [for the dashboard](#settings). The call warns and falls back in two cases: a `date_range` outside the table, or with no room for the window before it, becomes the default; `compare="year"` without matching dates a year earlier becomes `"previous"`.

### Before you trust it

- **It is arithmetic, not cause.** The tree says where a change is, not why it happened.
- **End the range on a complete day.** A half-loaded day reads as a fall.
- **Missing days or weeks make a window lower.** Look for gaps in the small charts.
- **Months differ in length.** A month of 31 days against one of 30 moves a sum by itself.
- **Unique counts and levels cannot be summed**, as in [Limits](#limits).
- **Other tools may split a change slightly differently.** There is more than one fair way to share it out.
- **Speed:** on a table of 1.1 million rows, on one laptop, building took about half a second and a pick about 0.05 s.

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
- **Six colours.** Values are ordered by the first metric's first column, largest first. From the seventh on, lines are gray.
- **A static HTML export cannot make new cuts.** Smoothing, focus, grain, scale and date range still work. A new breakout or measure leaves the charts dimmed. Other cells do not update either.
- **Large pairs are slow.** With two breakouts of about 30 values each over three years, each pick takes 5 to 6 seconds.

## License

MIT. See [LICENSE](LICENSE).
