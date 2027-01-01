# How cuttingboard works

For people changing the code. The [README](../../README.md) is for people using it.

## What it is for

An analyst, or an agent writing a marimo notebook, has a table of measures by date and
dimension. One call turns it into charts that a reader can re-cut without more code. The call
decides what the reader sees first. A second call, `MetricTree`, says which drivers and groups of
the same table moved a metric.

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
default, so the window read back is always the one drawn. Python holds the smoothing windows on offer
(7 and 28 days, 4 and 13 weeks, 3 and 12 months; the first is the default) and sends them in `_spec`.

## Sums

The Python side reduces the table once, at construction, to one row per date and combination of
breakouts. For each view it sums that to the breakouts placed in the slots. A metric tree sums it at
the table's own grain, once for the rows under each split of its path.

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

## The metric tree

It is shown in a live notebook, in a finished report and in a chat reply. The last two are plain
HTML with nothing running, so Python works out and draws the whole tree, and all three show the same
one. Every choice a reader can make is a setting that can be assigned and read back.

### Windows

Two windows of dates are compared. Only the table's dates and the range decide them, never which
range was chosen or how, so a default range read back and assigned again means the same.

- The default is the last 28 days, 4 weeks or 3 months, or half the table if that is shorter.
- `"previous"` is the same number of days before; for a range of whole calendar months, the whole
  months before, if the table holds them. `"year"` is 364 days earlier, which keeps weekdays in step,
  or the same months a year earlier for whole months.
- A daily range that runs past the last day ends there: half of June against all of May would read
  as a fall. Days missing at either end do not count if they fall on weekdays the table does not
  usually have rows on.
- Weekly and monthly tables use their own periods, whole.

### Contributions

A card's value is its metric's formula over the sums of its rows. A line's number is in the
parent's units, and the numbers under a card add up to the parent's change. With `P0`, `P1` the
parent before and after, and `x` a child:

| Split | Contribution |
|---|---|
| Drivers that add or subtract | `±(x1 − x0)` |
| Drivers that multiply or divide | `±(P1 − P0) / (ln P1 − ln P0) × (ln x1 − ln x0)` |
| Groups of a metric that adds up across groups | `x1 − x0` |
| Groups of a ratio `N/D`, with `n`, `d` the group's top and bottom over the total bottom `D` | `(n1 − n0) − (P0 + P1) / 2 × (d1 − d0)` |

- The ratio row counts a group's own rate and its share. It needs no rate for the group, so a new
  group, or one with a top and no bottom, is still exact.
- The log split shares a product's change in a way that does not depend on the order of the
  drivers. As `P1` nears `P0` the fraction is `P0`. It needs positive values.
- "Unattributed" is what parts of a total leave over. A part with no rows counts as 0, so that a
  product launched in the later window explains its own growth.

### How a split is chosen

From the formulas alone, so that filtering the table cannot change it. Each formula's tree is worked
out at fixed sets of positive numbers; no text is run.

- Drivers fit if signs of 1 or −1 make them add, or multiply, to the parent at every set.
- Else, if the parent and every driver add up across groups (`f(a + b) = f(a) + f(b)`), they are
  parts of a total. Any other drivers are refused.
- A breakout splits a metric that adds up, or a ratio: a formula that rewrites to one fraction
  whose top and bottom both add up. `a / b - c / b` is not recognised.

### Drawing

Cards, lines and HTML come from coeftable's `Card` and `Graph`, given labels and numbers already
worked out. Its `DriverTree` is not used: it refuses splits of a ratio and would redo the arithmetic.
All text from the table is escaped by coeftable; the title and subtitle are escaped here. The HTML
follows the page's `color-scheme` and does not set one, so that it cannot disagree with the page
around it.

## How the two sides talk

`CuttingBoard` sends data to the browser in two private synced traits; everything else it syncs is a
setting.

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

`MetricTree` has `check_tree_settings(settings, table)`, used in the same way by the call, by an
assignment and by a pick. The rest of this section is about `CuttingBoard`.

One function, `check_settings(settings, spec)`, holds every rule and names the allowed values in its
message. The constructor calls it and raises `ValueError`. Assigning a trait later goes through the
same function and raises `traitlets.TraitError`, leaving the old value. Rules: known names; at most
two breakouts, each in one slot; several measures need `"measures"` on rows or columns; focus values
belong to the colouring breakout; log scale and include zero exclude each other; the date range
overlaps the periods drawn at the table's own grain.

Two settings can stop fitting when the table is filtered or refreshed above the widget, which is
ordinary in marimo. For these the constructor warns and falls back instead of raising: a grain the
table is too short for becomes the table's own grain, and a date range that overlaps none of its periods
becomes all dates. What reads back is what is drawn. `focus` raises.

The browser needs the slot rules too, to turn a click into a valid layout before it sends anything.
One file of slot cases, each with the layout the browser repairs it to, is read by both test suites:
the browser must produce that layout and Python must accept it.

If the call gives several measures and no slot for them, the constructor puts them on rows, or on
columns if rows is taken. If both hold breakouts it raises.

### The metric tree

The browser shows the HTML that Python drew and asks for changes. Three private synced traits carry
that; everything else synced is a setting.

```
_view     {html: "<div …>",                          # the tree with its "Split by" menus
           metrics: [{name, label}],                 # what the metric control offers
           dates: ["2026-01-05", "2026-07-05"]}      # first and last day of the table
_request  {id: 3, picks: [{path: ["drivers", "conversion_rate", "platform"]}]}   # browser to Python
_refusal  {id: 3, reason: ""}                        # why picks were refused; empty if none was
```

```mermaid
sequenceDiagram
    participant R as Reader
    participant B as Browser
    participant P as Python
    R->>B: picks "Platform" on the Conversion rate card
    B->>P: _request: picks
    P->>P: checks it, sums, draws
    P->>B: path, _view, _refusal
    B->>R: redraws
```

- A pick is a dict of some of `metric`, `path`, `date_range` and `compare`. Python applies the
  picks of a request in order, each checked against what the ones before left. A refused pick
  changes nothing and does not stop the next; the reason joins the reasons of the refused ones, each
  once. Anything malformed is refused the same way. A metric picked without a path gets its default
  path.
- `_view` is rebuilt once per change of Python's or per request, however many picks it holds.
- The browser sends a pick of a menu at once, and dates 600 ms after the last edit of either
  field, once both are set and in order; a pick made before that takes the waiting dates along.
  "From" after "To" is said and not sent.
- marimo keeps only the newest value of `_request` while Python is busy. So while the last request
  has no answer (`_refusal.id` differs from `_request.id`), the next one holds its picks followed by
  the new ones. A pick that had been applied is applied again, which ends in the same state, since
  all that was picked after it follows.
- If no answer comes within 10 seconds, as in a static export where there is no Python, the tree
  is undimmed, the controls are set back and a line says so. A late answer is still applied.
- A redraw keeps the sideways scroll and the focused menu. Edited date fields stay while they wait
  to be sent, and after a refusal until the next answer without a reason or a change made in Python;
  otherwise every control shows what Python holds.
- Each option of a "Split by" menu holds, as JSON, the path it leads to, and the first option is the
  card's own path. The browser needs no rules about paths, dates or comparisons.

## Front end

`widget.js` and `metric_tree.js` are plain files: anywidget loads them as they are, with no build step. The functions that
calculate are exported and tested with Node's own test runner.

**Dark mode.** Colours are CSS variables using `light-dark()`, and the solid background is
`var(--jp-layout-color0, var(--background, Canvas))`. marimo passes both `--background` and
`color-scheme` into the widget, so a theme switch needs no script.

## Files

```
src/cuttingboard/__init__.py      CuttingBoard, Metric, MetricTree
src/cuttingboard/_metric.py       Metric, formula parsing
src/cuttingboard/_cube.py         table in, sums out
src/cuttingboard/_widget.py       CuttingBoard, check_settings
src/cuttingboard/_metric_tree.py  MetricTree, check_tree_settings
src/cuttingboard/_contribution.py windows, kinds of split, contributions
src/cuttingboard/static/          widget.js, metric_tree.js, widget.css
examples/demo.py                  marimo notebook on synthetic data
tests/                            test_metric, test_cube, test_widget, test_contribution, test_metric_tree,
                                  widget.test.mjs, slot_cases.json, number_cases.json,
                                  test_browser and the notebook it serves, browser_app
```
