# cuttingboard: design of the first version

Date: 2026-12-31. Input: the prototype and its handoff note, kept on the local branch
`prototype/timeseries-widget` (`prototypes/timeseries_widget/`), which is never published.

## What it is for

The owner's words: "a time series dashboard widget that can be used with semantic layers and with
marimo"; "its like a dashboard for time series or panel datasets"; "people would use a semantic
layer upstream, but the widget only needs a longform panel dataframe and input args"; and "the way
to make it defaulted to certain settings is a great feature for agents".

So: an analyst, or an agent writing a marimo notebook, has a table of measures by date and
dimension. One call turns it into charts that a reader can re-cut without more code. The call
decides what the reader sees first.

It succeeds when:

1. The shortest call works on an ordinary table, with nothing entered twice.
2. Every number drawn equals a `GROUP BY` sum of the table, whichever cut is picked.
3. Every setting is an argument and reads back under the same name.
4. No text from the caller is ever run as code.

## The call

```python
import marimo as mo
from cuttingboard import CuttingBoard, Metric

board = mo.ui.anywidget(
    CuttingBoard(
        cube,  # date | platform | market | sessions | orders
        metrics=[
            "orders",
            Metric("conversion_rate", formula="orders / sessions", format="percent"),
        ],
        lines="platform",
        grain="week",
    )
)
```

`CuttingBoard(data, *, metrics, time="date", breakouts=None, labels=None, **settings)`

| Argument | Meaning |
|---|---|
| `data` | A pandas, polars or pyarrow table: one row per date and combination of dimension values, one column per measure. Rows that share a date and combination are added up. |
| `metrics` | Column names, or `Metric(name, formula=None, format="number")` where a formula or format is needed. `format` is `number`, `percent` or `currency` (dollars). |
| `time` | The date column: dates, timestamps, or text that starts `YYYY-MM-DD`. |
| `breakouts` | The dimension columns on offer. Default: every text, category or yes/no column that is not the date and not used by a metric. |
| `labels` | Display names for columns and metrics, `{name: text}`. Default: the name with spaces, capitalised. |

Settings, each a constructor argument and a synced trait of the same name:

| Setting | Default | Values |
|---|---|---|
| `measures` | first metric | one name or a list: metrics and the columns their formulas use |
| `lines` | `""` | a breakout |
| `rows`, `columns` | `""` | a breakout or `"measures"` |
| `grain` | the table's own | `day`, `week`, `month` |
| `smooth`, `smooth_method`, `smooth_window` | `False`, `rolling`, 7 / 4 / 3 periods for day / week / month | `rolling` or `ewm`; 2 or more periods |
| `share`, `shared_y`, `log_scale`, `include_zero` | `False`, `True`, `False`, `False` | log and zero not together |
| `include_incomplete` | `False` | any; `True` draws the periods cut short at either end |
| `focus` | `[]` | values of the breakout that colours the lines |
| `date_range` | `[]` (all) | start and end date, both included; dates or `YYYY-MM-DD` text in the call, text when assigned later |
| `vlines` | `{}` | a date, a list of dates, or `{date: label}` (label may be empty); dates are `YYYY-MM-DD` text or dates |
| `hlines` | `{}` | `{measure: value}`, `{measure: [values]}` or `{measure: {value: label}}`; the dict form is the only one assigned later |
| `title`, `subtitle` | `""` (automatic title) | text |
| `show_settings` | `True` | |

When a reader switches the grain in the card, the browser also sets `smooth_window` to that grain's
default, so the window read back is always the one drawn. Python holds the windows on offer
(7 and 28 days, 4 and 13 weeks, 3 and 12 months; the first is the default) and sends them in `_spec`.

Differences from the prototype's call, all agent choices, all free to undo before a release:

- `CuttingBoard` replaces `MetricExplorer`, so the package holds one thing named after it.
- `breakout_col`, `value_col`, `breakout2_col`, `value2_col` go: the table no longer has them.
- `labels` is the only place for display names (as in Plotly Express); `Metric.label` goes.
- `formats` goes. A formula part that needs a format is listed as a metric, for example
  `Metric("revenue", format="currency")`. This removes a second way to say the same thing.

## Sums

The Python side reduces the table once, at construction, to one row per date and combination of
breakouts. For each view it sums that to the breakouts placed in the slots.

- **Null measures** are skipped. If every value behind a point is null, or there are no rows, the
  point is a gap and not a zero. This is what SQL `SUM` with `GROUP BY` returns.
- **Dates missing from the whole table** are gaps too. The dates drawn run from the first to the last
  at the table's own step, which is the greatest common divisor of the gaps between its dates: days
  for a daily table, weeks for a weekly one, months for a monthly one (so a quarterly table steps by
  three months and has no gaps). In a daily table a day counts as missing only on a usual weekday, one
  with rows in at least half of the weeks that have any, so weekends, one odd date or a table of 1sts
  and 15ths do not break a line into dots. A gap also blanks the rolling averages that cover it.
- **Null dimension values** become a value named `(missing)`, so that lines still add up to the
  total.
- **Week and month** are sums of days; weeks start on Monday. A period at either end is cut short if
  the table stops short of it: some day of the period lies outside the table's dates and falls on a
  usual weekday (or, if there is none, on any weekday the table uses). So a Monday-to-Friday table
  has a week that ends on Friday as a whole one. Cut-short periods are kept, marked `whole: false`,
  and drawn only when `include_incomplete` is on. Days missing inside the table do not make a period
  cut short.
- **Weekly and monthly tables** work as they are, with nothing trimmed. With two or more dates, each
  in its own calendar month and 28 days or more apart, the table is monthly, whether dated at the start or end of the
  month, and each month is labelled by its first day. Otherwise, if all gaps are multiples of seven
  days it is weekly and keeps its own dates. Such a table offers only its own grain, because weeks do
  not add up to months.
- **Grains on offer** for a daily table are day, plus week and month where the table has two or more
  whole ones.
- **Order of values** (and so their colours) is by the first metric's first column, largest first,
  fixed for the life of the widget.

Two limits are stated in the README because no cube can avoid them: unique counts cannot be summed
across rows, and a table must not contain subtotal rows. Summing over time is also wrong for levels
such as "active subscribers at the end of the day"; such a table should be used at its own grain.

## Formulas

`+ - * /`, a leading minus, brackets, numbers and column names. Python parses the text with `ast` and accepts only
those node types, giving a small tree such as `["/", "orders", "sessions"]`. The browser walks the
tree. Neither side evaluates text. Anything else is refused at construction, naming the formula and
what is allowed. Column names that are not Python identifiers can be used as metrics without a
formula, not inside one.

A missing part, or division by zero, gives a gap. Smoothing applies to the parts before the formula,
so a smoothed ratio is the ratio of smoothed parts.

## How the two sides talk

Two private synced traits carry data to the browser; everything else synced is a setting.

```
_spec  {measures: [{name, label, formula, tree, components, format, is_metric}],
        breakouts: [{name, label, values}],
        grains: {day: [7, 28], week: [4, 13], month: [3, 12]},   # on offer, with smoothing windows
        dates: ["2025-07-01", "2026-06-30"]}   # first and last day drawn at the table's grain (whole months if monthly)

_data  {by: ["platform", "market"],            # placed breakouts, in _spec order
        columns: ["orders", "sessions"],       # columns the ticked measures use
        grains: {day: {dates: ["2026-06-01", …],   # first day of each period, or a weekly table's own date
                       ends: ["2026-06-01", …],    # last day of each period
                       whole: [true, …],           # false for a period the table stops short of
                       series: [{key: [null, null], values: {sessions: [4120, …]}},
                                {key: ["ios", null], values: …},
                                {key: ["ios", "US"], values: …}]}, …}}
```

For a weekly table `ends` equals `dates`, because its dates are labels and not known week starts.

**Date range.** `date_range` is in days whatever the grain. A period is drawn if any of its days is in
the range, and one period is enough. The slider writes the first day of its first period and the last
day of its last. If no period is in the range, all are drawn.

**Reference lines.** `vlines` takes a date, a list of dates, or `{date: label}`. Each date draws a vertical
line on every chart, and labels are optional. At week and month grain the line stands at its own date while
a point stands at its period's first day, so a fall can seem to start before the line. A date after the last
point but inside its period is drawn on that point. A date outside the periods drawn is not drawn.
`hlines` takes `{measure: value}`, `{measure: [values]}` or `{measure: {value: label}}`. Each value draws a
horizontal line only on charts of its measure, and it stretches the y axis to include that value. A share
view draws no horizontal line, and a log axis does not draw a value of zero or less. A line on a sum keeps
its value at every grain and breakout, so its label should say what it is for ("Daily target"): tying it to
one grain would need a state that does not read back. A bad date, unknown measure or non-finite value is refused by the checks on
settings; a date outside the data is not an error and is simply not drawn.

Series come in no particular order: the browser looks them up by key.

A key has one entry per placed breakout; `null` means summed over it. All four levels of a pair are
sent because charts draw a total line and shares need a denominator. All grains are sent, which adds
about a sixth, so a grain switch needs no round trip.

```mermaid
sequenceDiagram
    participant R as Reader
    participant B as Browser
    participant P as Python
    R->>B: picks Market for Rows
    B->>B: repairs the slots, dims the charts
    B->>P: lines, rows, columns, focus (one message)
    P->>P: sums the table to the new breakouts
    P->>B: _data
    B->>R: redraws
```

**Probed on 2026-12-31** with marimo 0.26.1 and Chromium: a trait set in the browser reached a Python
observer, whose reply reached the browser and `widget.value`. A sums-per-view probe gave identical
results for pandas (dates, date objects, text dates, categories), polars and pyarrow. On 27,375 rows
building took 0.06–0.10 s and eight views 0.16–0.53 s; on 1.1 million rows building took 3–7 s.

- The browser sends each action as one message, so Python only ever sees valid combinations.
- The browser draws only when `_data.by` equals the placed breakouts and `_data.columns` holds every
  ticked measure's columns. Until then the charts stay as they were, dimmed. In a static HTML export there is no Python: smoothing, focus, grain, scale and range
  still work; a new cut or measure does not, and the charts stay dimmed until it is undone.
- `widget.value` in marimo lists every synced trait, `_spec` and `_data` included. marimo offers no
  way to leave them out, so the README shows reading settings as attributes (`board.lines`).

## Checks on settings

One function, `check_settings(settings, spec)`, holds every rule and names the allowed values in its
message. The constructor calls it and raises `ValueError`. Assigning a trait later goes through the
same function and raises `traitlets.TraitError`, leaving the old value. Rules: known names; at most
two breakouts, each in one slot; several measures need `"measures"` on rows or columns; focus values
belong to the colouring breakout; log scale and include zero exclude each other; the date range
overlaps the periods drawn at the table's own grain.

Two settings can stop fitting when the table is filtered or refreshed above the widget, which is
ordinary in marimo. For these the constructor warns and falls back instead of raising: a grain the
table is too short for becomes the table's own grain, and a date range that overlaps none of its periods
becomes all dates. What reads back is what is drawn. `focus` still raises, because the owner asked to
"validate focus"; whether it should also fall back is put to them.

The browser needs the slot rules too, to turn a click into a valid layout before it sends anything.
One file of slot cases, each with the layout the browser repairs it to, is read by both test suites:
the browser must produce that layout and Python must accept it.

If the call gives several measures and no slot for them, the constructor puts them on rows, or on
columns if rows is taken. If both hold breakouts it raises.

## Front end

`widget.js` stays one plain file: anywidget loads it as it is, with no build step. The functions that
calculate are exported and tested with Node's own test runner. The prefix `tsx-` becomes `cb-`.

Because any pair can now be summed, the prototype's list of available pairs and its rules go.

**Dark mode.** Colours are CSS variables using `light-dark()`, and the solid background is
`var(--jp-layout-color0, var(--background, Canvas))`. marimo passes both `--background` and
`color-scheme` into the widget (probed), so a theme switch needs no script.

## Files

```
src/cuttingboard/__init__.py      CuttingBoard, Metric
src/cuttingboard/_metric.py       Metric, formula parsing
src/cuttingboard/_cube.py         table in, sums out
src/cuttingboard/_widget.py       CuttingBoard, check_settings
src/cuttingboard/static/          widget.js, widget.css
examples/demo.py                  marimo notebook on synthetic data
tests/                            test_metric, test_cube, test_widget, widget.test.mjs, slot_cases.json,
                                  test_browser and the notebook it serves, browser_app
```

## Landscape

Read on 2026-12-31. `px.line` was run on an example cube: with `color` and `facet_row` it drew six
lines; with one breakout it drew 120 points for 60 days, because the caller must sum first.

| Capability | Source | Verdict |
|---|---|---|
| Colour, facet row, facet column | [`plotly.express.line`](https://plotly.com/python-api-reference/generated/plotly.express.line.html) `color`, `facet_row`, `facet_col` | In this plan: the three slots |
| Names for columns | `px.line(labels=)` | In this plan, same argument |
| Log axis, title, subtitle | `px.line(log_y=, title=, subtitle=)` | In this plan |
| Summing to the picked cut | PyGWalker, Metabase | In this plan |
| Formulas with `+ - * /`, brackets, numbers | [Metabase metrics explorer](https://www.metabase.com/docs/latest/questions/metrics-explorer) | In this plan, from the call only |
| Zoom to a period | Metabase | In this plan: the slider |
| Vertical and horizontal reference lines with labels | [Plotly shapes](https://plotly.com/python/horizontal-vertical-shapes/) `add_vline`, `add_hline`; [seaborn `FacetGrid.refline`](https://seaborn.pydata.org/generated/seaborn.FacetGrid.refline.html); [Metabase events](https://www.metabase.com/docs/latest/exploration-and-organization/events-and-timelines) | In this plan: `vlines`, `hlines` |
| Bare column names | `px.line(y="orders")` | In this plan: `metrics=["orders"]` |
| First day of the week | pandas `W-SUN`, `W-MON` (not read this session) | Proposed to the owner; Monday here |
| Download the chart or its data | Plotly's toolbar (not read this session) | Proposed to the owner; the caller holds the data |
| Currencies other than dollars | — | Proposed to the owner |
| Compare with an earlier period | Metabase's query builder (named in review, not read this session) | Proposed to the owner |
| Filter to some values | Metabase; [PyGWalker](https://github.com/Kanaries/pygwalker) | Proposed to the owner; filter the table before the call |
| Wrap facets at a width | `px.line(facet_col_wrap=)` | Declined: rows and columns carry meaning here; wide grids scroll |
| Choose value order and colours | `px.line(category_orders=, color_discrete_map=)` | Deferred: order is by size |
| Largest values only | none of the three documents it | Proposed to the owner |
| Other chart types | PyGWalker | Declined: the owner asked for time series |
| Export the view as code | PyGWalker `to_code` | Deferred: settings read back by name |

## Practicality audit

User: an analyst or agent in marimo; 1 to 3 years of days, 2 to 5 dimensions of 2 to 30 values.

| Check | Failure | Fix |
|---|---|---|
| Day 1 | `pd.read_csv` gives text dates | Text dates accepted |
| Day 1 | Listing dimensions the table already names | Inferred from column types |
| Real numbers | A dashboard of 10 measures, 5 × 10 values, 1 year: 66 series × 365 × 10 is 240,000 numbers a pick | Only ticked measures are sent: 24,000 each |
| Real numbers | 30 × 30 values, 3 years, 2 columns: 2.1 million numbers, and 900 charts to read | Accepted as slow; timed in Task 4 and reported |
| Noise | One missing day for a small value would blank its week | Sum what is there |
| Noise | A table refreshed mid-week ends in a false drop | Partial end periods marked; drawn only with `include_incomplete` |
| Noise | A dropdown above the widget narrows the table to six weeks; `grain="month"` would fail the cell | Warn, use the table's own grain |
| Noise | Monthly table dated at month ends, as pandas `resample("ME")` gives | Read as monthly |
| Not proven or broken | Weekly table refused as "not daily" | Own grain detected |
| Recovery | A misspelt name | Refused, with the allowed names |
| Usual way | `labels` twice, formats twice | One place each |

Known and accepted: a text column with thousands of values is offered as a breakout, and picking it
is slow. `breakouts=` leaves it out. The remedy, showing the largest N, is put to the owner.

## Not in this version

A semantic-layer adapter is out by the owner's words above. Overlapping groups, a largest-N limit, a
filter, and a settings-only dictionary are open questions for the owner and are not built.
