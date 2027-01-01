# Metric tree: design

## What it is for

`CuttingBoard` shows that a metric moved. A metric tree shows which parts moved it: revenue fell
because conversion fell, and conversion fell on ios. It reads the same table and the same
`Metric` formulas.

It is shown in three places: a live marimo notebook, where the reader picks the splits; a finished
report; and a chat reply written by an agent. The last two are plain HTML with nothing running
behind it.

It succeeds when:

1. A table and metrics already used for `CuttingBoard` need only one more fact: which metrics drive which.
2. The contributions under a card always add up to that card's change, for ratios too.
3. The notebook, the report and the chat reply show the same tree, drawn by the same code.
4. An agent or analyst can set every choice a reader can make, and read it back.

## Scope ledger

| Capability | Source | Decided by |
|---|---|---|
| A metric tree in cuttingboard, on the same table | "Does that fit in as an analagous feature to our time series dashboards? does it belong here?", then "yeah happy with that split, lets do" | owner decided |
| coeftable is a dependency and draws the tree | "I was thinking more of calling coeftable and having it as a dep"; "happy with that split" | owner decided |
| One path highlighted, other branches closed or dimmed | "a finished report may have a certain path highlighted and others closed or dimmed" | owner decided |
| HTML output for a report or a chat reply | "it would show HTML, in a marimo notebook or a chat UI" | owner decided |
| Splits picked by the reader in a live notebook | Asked whether the reader is exploring live or reading a report: "I could see both" | owner decided |
| Splitting by drivers and by breakouts, ratios included | Agent's proposal in chat, in the design the owner accepted | agent recommended, owner accepted |
| Comparison with the same length before, or a year earlier | same | agent recommended, owner accepted |
| No red, green or "ns" labels | same; the owner also declined status colours for `CuttingBoard` ("lets not") | agent recommended, owner accepted |
| Largest values shown, the rest as "Other" | same | agent recommended, owner accepted |
| Contributions as data, for an agent to read | Asked whether an agent should be able to read them: "yes, great idea" | agent recommended, owner accepted |
| "Unattributed", for parts that do not quite add up to a total column | Asked whether to include the card: "yes to unattributed" | agent recommended, owner accepted |

### Left out

Asked whether the first version can leave these out, the owner said "sure!" (agent recommended, owner accepted).

| Left out | How often it is wanted | Instead | Could it be included? |
|---|---|---|---|
| Branches in a report that start closed and can be opened | Reports whose readers want a second path | One tree for each path | Yes, with a small coeftable release. A pre-ticked fold control started a branch closed and opened it on click. |
| Following the largest mover automatically | Chat replies and scheduled reports | The agent reads `contributions` and sets `path` | Yes. Power BI has it as "AI splits". |
| Event lines on the small charts | Trees about a launch | `CuttingBoard` with `vlines` beside it | Yes. coeftable draws such lines. |
| Two open branches at once | Comparing two causes side by side | Two trees | Yes, but each node would then need an address. |
| Any two date ranges | Before and after a launch, with unequal lengths | A `date_range` starting at the launch | Yes. Sums over unequal lengths would need a per-day rate. |

## Landscape

Read or run on 2027-01-01. The example is made-up data: 182 days, three platforms, three markets; the last
28 days against the 28 before.

| Capability | Who has it | Verdict |
|---|---|---|
| Click a node, choose what to split it by, in any order | Power BI decomposition tree, ["Explain by"](https://learn.microsoft.com/en-us/power-bi/visuals/power-bi-visualization-decomposition-tree) | in this plan |
| One open path; choosing a node at an earlier level changes the path | Power BI, same page | in this plan |
| Top values only | Power BI, fixed at 10 per level | in this plan: 5, and the rest summed as "Other" |
| Author fixes levels for the reader | Power BI, "Locking" | a report is fixed already; declined for the live tree, since nobody asked |
| Automatic choice of split | Power BI, "AI splits" | left out, see above |
| Drivers declared per metric, by name | Lightdash, [`drivers:`](https://docs.lightdash.com/explore/metrics-catalog/drivers) | in this plan, same word and shape |
| Hand-drawn links with no arithmetic | Lightdash [Saved Trees](https://docs.lightdash.com/explore/metrics-catalog/build-saved-trees) | declined: coeftable's `MetricTree` does it |
| Contribution of each group to a change in a ratio | `icanexplain` 0.3.0, `MeanExplainer` | in this plan. Run on the example: both total −0.3146 points. |
| Rate and mix effects as separate numbers | `icanexplain`, `inner` and `mix` columns | declined: one number per card. ios is −0.279 and −0.016 there and −0.295 here. |
| Contribution of multiplied drivers | `icanexplain` `FunnelExplainer` (not run: it needs a group column); coeftable `DriverTree` | in this plan, with coeftable's log split |
| Usual-movement bands, trade-off warnings | coeftable `DriverTree` | declined with the "ns" labels in the ledger: rules of thumb that ignore seasonality |

## User path

```python
from cuttingboard import Metric, MetricTree

metrics = [
    Metric("revenue", format="currency"),
    Metric("conversion_rate", formula="orders / sessions", format="percent"),
    Metric("order_value", formula="revenue / orders", format="currency"),
]
tree = MetricTree(
    cube,
    metrics=metrics,
    drivers={"revenue": ["sessions", "conversion_rate", "order_value"]},
)
```

- **In a notebook:** `mo.ui.anywidget(tree)`. Each card has a "Split by" menu.
- **In a report or a chat reply:** the same call with a path, then `tree.to_html()`.

```python
MetricTree(
    cube,
    metrics=metrics,
    drivers={"revenue": ["sessions", "conversion_rate", "order_value"]},
    path=["drivers", "conversion_rate", "platform", "ios"],
).to_html()
```

**Practical?** The user enters the table, the metrics and the drivers. Only the drivers are new.
Nothing is entered twice: how drivers combine is worked out from the formulas. Without
`drivers` the tree splits by breakouts alone, so `MetricTree(cube, metrics="orders")` works.

**Conventional?** `drivers` is Lightdash's word. One open path and a menu on each node are Power BI's.
It differs from both by showing each part's contribution to a change, which neither page describes.

**Worth it?** Naming the drivers is the one added input, and it is what makes the tree more than a
breakdown by group. Parts that miss their total are accepted, and the gap is drawn as its own card, so the
contributions still add up.

An agent reads the same numbers as plain rows, one for each card drawn, top first:

```python
tree.contributions
# [{"path": [], "label": "Revenue", "before": 198260.3, "after": 187850.6,
#   "change": -10409.7, "contribution": None},
#  {"path": ["drivers", "conversion_rate"], "label": "Conversion rate", "before": 0.0372,
#   "after": 0.0341, "change": -0.0031, "contribution": -17033.7}, …]
```

`path` is the path that leads to the card, so it can be assigned to `tree.path`. It is `None` for "Other" and
"Unattributed", which cannot be followed. A value that is a gap, or a contribution that cannot be worked out, is `None`.

## The call

`MetricTree(data, *, metrics, drivers=None, time="date", breakouts=None, labels=None, **settings)`

`data`, `metrics`, `time`, `breakouts` and `labels` mean what they mean for `CuttingBoard`.
`drivers` is `{metric: [names]}`; a name is a metric or a column a formula uses, as for `measures`.

| Setting | Default | Values |
|---|---|---|
| `metric` | the first metric | the metric at the top |
| `path` | `["drivers"]`, else the first breakout that can split the metric, else `[]` | see below |
| `date_range` | the last 28 days, 4 weeks or 3 months, or half the table if that is shorter | a start and end date, both included; `[]` is the default range |
| `compare` | `"previous"` | `"previous"` or `"year"` |
| `title`, `subtitle` | `""` (written from the numbers) | text |

Each setting is an argument and a synced trait of the same name. `to_html()` returns the tree as it
stands.

**Path.** It alternates a split and the child to follow: `["drivers", "conversion_rate",
"platform", "ios"]` reads "split revenue by its drivers, follow conversion rate, split it by
platform, follow ios". It may stop after either. The children of the last split are drawn. At each
level with a child chosen, the others are dimmed and have nothing below them. Each breakout can be
used once. `"drivers"` joins `"measures"` as a name no breakout may have here.

## The numbers

Each card is a metric, a set of breakout values and two windows of dates. Its value is the metric's formula
over the sums of the matching rows, so a ratio is always a ratio of sums.

**Windows.**

- `"previous"` is the same number of days just before. If the range is whole calendar months, it is
  the same number of whole months before, so June is compared with May.
- `"year"` is 364 days earlier, which keeps the weekdays in step. For whole calendar months it is the same
  months a year earlier.
- If the table does not hold the whole months before, `"previous"` takes the same number of days before instead. So
  the default range always fits, and it needs no rule of its own.
- The earlier window may start before the table if it reaches into it and the days it misses fall on weekdays the
  table does not usually have rows on: a Monday-to-Friday table that starts on 3 August can compare September with August.
- A range that runs past the last day of a daily table ends on that day, and reads back so. Otherwise half of June
  against all of May would read as a fall. Days the table does not usually have rows on do not count: a Monday-to-Friday
  table that ends on Friday 29 May 2026 still compares all of May with April.
- Weekly and monthly tables use their own periods, whole.
- The subtitle states both windows. Whole months can differ in length, which moves a sum by itself: a
  flat metric is 11% higher in March than in February. The subtitle then adds "(31 days against 28)".

**Contributions** are in the parent's own units: dollars of revenue, points of conversion. They add
up to the parent's change. With $P_0, P_1$ the parent before and after, and $x$ a child:

| Split | Contribution |
|---|---|
| Drivers that add or subtract | $\pm(x_1 - x_0)$ |
| Drivers that multiply or divide | $\pm\dfrac{P_1 - P_0}{\ln P_1 - \ln P_0}\,(\ln x_1 - \ln x_0)$ |
| Breakout of a metric that adds up across groups | $x_1 - x_0$ |
| Breakout of a ratio $N/D$, where $n$ and $d$ are the group's top and bottom over the total bottom $D$ | $(n_1 - n_0) - \dfrac{P_0 + P_1}{2}\,(d_1 - d_0)$ |

- **The ratio row** counts both a group's own rate and its share: a group below the average that grows
  pulls the total down. It needs no rate for the group, so it stays exact for a group that is new, or has orders but no
  sessions.
- **Multiplied drivers need positive values** in both windows, parent included. Otherwise the cards
  are drawn with values and no contributions.
- **When $P_1 = P_0$** the fraction in the second row is $P_0$, its limit.

**Which split applies** is decided from the formulas, never the data, so filtering the table cannot change it.
The parsed tree of each formula is worked out at a few fixed sets of positive numbers, as the browser does
for charts. No text is run.

- Drivers fit exactly if adding or subtracting each one, or multiplying or dividing by each one, gives
  the parent at every set. So `revenue` and `cost` are drivers of `revenue - cost`, and a higher cost
  counts against it.
- Otherwise, if the parent and every driver add up across groups, the drivers are taken as parts of a
  total, such as `new_revenue` and `returning_revenue` of a `revenue` column. What they leave over is a card
  named "Unattributed", with its own value and contribution. A part with no rows in a window counts as 0, so a product
  launched in the later window explains its own growth. It is not drawn when both read as zero in the parent's
  format. A part that lowers the total is given as a formula: `Metric("refund_cost", formula="-refunds")`.
- A metric adds up across groups if $f(a + b) = f(a) + f(b)$.
- Any other formula is rewritten as one fraction, and is a ratio if the top and the bottom both add up.
  In a check of nine formulas, `100 * a / b` and `(a - c) / b` were ratios and `a * b` was neither.
- One limit: `a / b - c / b` is not recognised as a ratio, though it equals `(a - c) / b`. The refusal
  suggests writing a ratio as one division.

Any other drivers are refused when the tree is built. Leaving out order value, for example, gives:

> drivers of 'revenue' do not combine to it: multiplying or adding 'sessions' and 'conversion_rate' does not give
> revenue, and 'conversion_rate' is a ratio, so it cannot be a part of a total

A metric that is neither is not offered breakout splits. A `path` that asks for one is refused, with the reason.

**Children.** Drivers keep the order given. Breakout values are ordered by the size of their
contribution. The five largest are drawn and the rest are summed into "Other (n)", which has no split menu. A
value named in `path` is always drawn.

**Small charts** show each card's metric from the start of the earlier window to the end of the later one. A daily
table is drawn by day up to 60 days, and beyond that in seven-day sums that end on the last day. Gaps follow the
same rules as `CuttingBoard`.

## Drawing

cuttingboard works out the numbers and the labels. coeftable lays out the cards, routes the
lines and returns HTML. It is called through `Card` and `Graph` with the contributions already worked
out, not through `DriverTree`, which refuses ratio splits and would redo the arithmetic.

- A card holds the name, the value, the change ("−8.4% from 3.7%"), the small chart and, in a notebook,
  the menu. The change is left out when the earlier value is zero, negative or a gap.
- The label on each line is the contribution, gray when it is off the path.
- The wrapper scrolls sideways. Six cards across are 1,252 px wide.
- Colours use `light-dark()`, as in `CuttingBoard`. Both schemes were drawn and read.
- `to_html()` has no menus, scripts, form controls or outside files. A ten-card tree was 25 kB.
- All text from the table is escaped by coeftable. The title and subtitle are escaped here.

**No change to coeftable is needed.** A ten-card tree with one open path, gray branches, gaps, menus
and both colour schemes was drawn with coeftable as of 0.16.0. Its connecting lines are all one gray.

## Live notebook

```mermaid
sequenceDiagram
    participant R as Reader
    participant B as Browser
    participant P as Python
    R->>B: picks "Platform" on the Conversion rate card
    B->>P: request: path
    P->>P: checks it, sums, draws
    P->>B: path, HTML
    B->>R: redraws
```

Three private synced traits carry this; everything else synced is a setting. They go into
`docs/development/design.md` before the widget is written.

```
_view     {html: "<div …>",                          # the tree with its menus
           metrics: [{name, label}],
           dates: ["2026-01-05", "2026-07-05"]}      # first and last day a reader may pick
_request  {id: 3, picks: [{path: ["drivers", "conversion_rate", "platform"]}]}    # browser to Python; picks not yet answered come first
_refusal  {id: 3, reason: ""}                        # empty when the request was accepted
```

- Each menu option carries the path it leads to, so the browser needs no rules and does not rely on coeftable's
  element ids. Picking on a card off the path moves the path there.
- Above the tree: the metric, the comparison and two dates. Changing the metric resets the path.
- The browser sends a request, not a setting. If Python refuses it, for example because there is no data a year
  earlier, the settings stay as they were and the reason is shown beside the controls.
- Tested in marimo with a stand-in: a pick reached Python and the new tree came back.
- In a static export of a notebook, the menus do nothing. The README says so and points to `to_html()`.

## Mistakes and how they are reported

Bad arguments raise `ValueError` with the allowed values. Later assignment raises `TraitError` and keeps the
old value. Filtering the table above the widget can cause three cases, so the call warns and falls back, as for
`CuttingBoard`: a `date_range` wholly outside the table, or one that leaves no room for the window before it, becomes
the default range; `compare="year"` without data a year earlier becomes `"previous"`. The subtitle states the
windows used. Only the call falls back: a later assignment or a reader's pick of the same kind is refused and
changes nothing. A table with fewer than two periods raises.

## Practicality audit

| Check | Failure | Fix |
|---|---|---|
| 1. First use | All dates as the default would leave nothing to compare with | Default to the last 28 days, 4 weeks or 3 months |
| 2. Real numbers | 50 countries at 206 px a card is over 10,000 px | Five and "Other": 1,252 px |
| 2. Real numbers | On a 1.1 million row table, building took 3–7 s before (measured for `CuttingBoard`) | The same sums are used, once per build. Each pick sums again; to be timed in the plan. |
| 3. Routine noise | June (30 days) against the 30 days before starts on 2 May | Whole months compare with whole months, and the subtitle says when their lengths differ |
| 3. Routine noise | A new market has no earlier rate, or has orders and no sessions | The ratio row needs no rate for the group |
| 3. Routine noise | The newest day is half loaded, so every sum looks low | Not detected: a table that is already summed gives no sign of it. The README says to end the range on a complete day. |
| 4. Not proven or broken | A zero among multiplied drivers | Values without contributions, not an error |
| 4. Not proven or broken | Parts miss their total by rounding, refunds or untagged rows | "Unattributed" shows the gap. No limit on its size: the reader sees it. |
| 5. Recovery | A reader picks dates with no earlier data | The tree stays and the reason is shown |
| 7. The usual way | Two percentages per card, which coeftable's README spends a paragraph separating | One percentage, the card's own change. Contributions are in the parent's units. |

## Limits for the README

- It is arithmetic, not cause.
- Unique counts cannot be summed, and levels such as active subscribers cannot be summed over time.
- Contributions depend a little on the method. Another tool may split the same change slightly differently.

## Code

```
src/cuttingboard/_cube.py             + sums between two dates for given breakout values
src/cuttingboard/_contribution.py     windows, kinds of split, contributions; no table, no HTML
src/cuttingboard/_metric_tree.py      MetricTree: settings, checks, coeftable cards
src/cuttingboard/static/metric_tree.js    controls and requests; styled by widget.css
tests/test_contribution.py, tests/test_metric_tree.py, and one journey in tests/test_browser.py
```

`coeftable>=0.16,<0.17` is a normal dependency: its graph API is marked experimental. It takes the install from 24
packages to 33 and adds about 0.06 s to the import. `docs/development/design.md` gains this design's
lasting parts, and this file is removed before the branch merges.

## Tests

- **Contributions**, rows with hand-worked numbers: each kind of split, a subtracted driver, parts that miss their
  total, a new group, "Other", a zero driver. Each row also checks that the parts add up to the change.
- **Windows**, rows: days, a whole month, a year, a weekly table, a monthly table, a short table.
- **Refusals**, rows: drivers that do not match, a metric that cannot be split, a bad path, `"year"` assigned with no
  earlier year. One row for the call's fallback from `"year"`.
- **HTML**: a path dims the right cards; no menus or scripts; a value holding `<b>` is escaped.
- **Browser**, one journey in marimo: pick a split, see it drawn, read `path` back in another cell; then a
  refused date shows its reason.

## The agent's own choices

Undoing any of these is free before a release.

- The name `MetricTree`. coeftable has a lower-level one; nobody needs to import both.
- Contributions in the parent's units. In chat they were percentage points of the parent's change.
- One path, not a set of open nodes.
- 364 days for a year, five values, 60 days.
- "Unattributed" with no size limit. coeftable's `DriverTree` refuses a gap over 20%.
