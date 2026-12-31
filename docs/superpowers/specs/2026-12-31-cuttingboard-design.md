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
        metrics=[Metric("conversion_rate", formula="orders / sessions", format="percent")],
        lines="platform",
        grain="week",
    )
)
```

`CuttingBoard(data, *, metrics, time="date", breakouts=None, labels=None, **settings)`

| Argument | Meaning |
|---|---|
| `data` | A pandas, polars or pyarrow table: one row per date and combination of dimension values, one column per measure. Rows that share a date and combination are added up. |
| `metrics` | `Metric(name, formula=None, format="number")`. Without a formula, `name` is a column. `format` is `number`, `percent` or `currency` (dollars). |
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
| `focus` | `[]` | values of the breakout that colours the lines |
| `date_range` | `[]` (all) | start and end date, both included |
| `title`, `subtitle` | `""` (automatic title) | text |
| `show_settings` | `True` | |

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
- **Null dimension values** become a value named `(missing)`, so that lines still add up to the
  total.
- **Week and month** are sums of days; weeks start on Monday. A period at either end that the
  table covers only partly is left out. Days missing inside the table do not remove a period.
- **Weekly and monthly tables** work as they are. If every date is the first of a month the table
  is monthly; otherwise if all gaps are multiples of seven days it is weekly. Such a table offers
  only its own grain, because weeks do not add up to months.
- **Grains on offer** are the table's own grain, plus each coarser one with two or more whole
  periods.
- **Order of values** (and so their colours) is by the first metric's first column, largest first,
  fixed for the life of the widget.

Two limits are stated in the README because no cube can avoid them: unique counts cannot be summed
across rows, and a table must not contain subtotal rows. Summing over time is also wrong for levels
such as "active subscribers at the end of the day"; such a table should be used at its own grain.

## Formulas

`+ - * /`, brackets, numbers and column names. Python parses the text with `ast` and accepts only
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
        grains: ["day", "week", "month"]}

_data  {by: ["platform", "market"],            # placed breakouts, in _spec order
        grains: {day: {dates: ["2026-06-01", …],
                       series: [{key: [null, null], values: {sessions: [4120, …]}},
                                {key: ["ios", null], values: …},
                                {key: ["ios", "US"], values: …}]}, …}}
```

A key has one entry per placed breakout; `null` means summed over it. All four levels of a pair are
sent because charts draw a total line and shares need a denominator. All grains are sent, so a grain
switch needs no round trip.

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
- While `_data.by` does not match the slots, the charts stay as they were, dimmed. In a static HTML
  export there is no Python: smoothing, focus, grain, scale and range still work, a new cut does not,
  and the charts stay dimmed until the slots are put back.
- `widget.value` in marimo lists every synced trait, `_spec` and `_data` included. marimo offers no
  way to leave them out, so the README shows reading settings as attributes (`board.lines`).

## Checks on settings

One function, `check_settings(settings, spec)`, holds every rule and names the allowed values in its
message. The constructor calls it and raises `ValueError`. Assigning a trait later goes through the
same function and raises `traitlets.TraitError`, leaving the old value. Rules: known names; at most
two breakouts, each in one slot; several measures need `"measures"` on rows or columns; focus values
belong to the colouring breakout; log scale and include zero exclude each other; the date range
overlaps the table's dates.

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
tests/                            test_metric, test_cube, test_widget, test_browser, widget.test.js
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
| Real numbers | 30 × 30 values × 365 days × 3 columns is about 1 million numbers per pair | Only the placed pair is sent |
| Noise | One missing day for a small value would blank its week | Sum what is there |
| Noise | A table refreshed mid-week ends in a false drop | Partial end periods left out |
| Not proven or broken | Weekly table refused as "not daily" | Own grain detected |
| Recovery | A misspelt name | Refused, with the allowed names |
| Usual way | `labels` twice, formats twice | One place each |

Known and accepted: a text column with thousands of values is offered as a breakout, and picking it
is slow. `breakouts=` leaves it out. The remedy, showing the largest N, is put to the owner.

## Not in this version

A semantic-layer adapter is out by the owner's words above. Overlapping groups, a largest-N limit, a
filter, and a settings-only dictionary are open questions for the owner and are not built.
