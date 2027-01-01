# Metric tree implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `MetricTree` shows which drivers and groups moved a metric, live in marimo or as plain HTML.

**Architecture:** `Cube` gains one method that sums the table for one branch of the tree. A new module with no
table and no HTML works out windows and contributions. `MetricTree` joins them, builds coeftable cards and
holds the settings. A small script sends the reader's picks to Python, which redraws.

**Tech Stack:** Python 3.12+, narwhals, anywidget, traitlets, coeftable 0.16, plain JavaScript.

**Spec:** docs/superpowers/specs/2027-01-01-metric-tree-design.md

## Scope ledger

The spec's ledger holds: every row is owner decided or accepted, "Unattributed" included ("yes to unattributed"), and
so is the "Left out" table ("sure!"). This plan adds no capability.

Landscape and user path: see the spec's sections of those names.

## Global Constraints

- `coeftable>=0.16,<0.17` is a normal dependency. Import it only in `_metric_tree.py`.
- No text from a caller is passed to `eval`, `exec` or a shell. Formulas are walked as trees.
- All arithmetic is in Python. The browser holds no rules.
- Works with pandas, polars and pyarrow tables, through narwhals.
- Messages name the argument, the value given and what is allowed, as in `check_settings`.
- NumPy-style docstrings on public names; ruff and ty pass.
- A task is verified with `make lint`, `make typecheck` and the test files it touches. `make test-all` runs once, on the
  finished branch, and in CI.
- Commit messages and comments describe the product, never the tools used to build it.

## Review Focus

1. **The earlier value is zero or a gap** (a product launched this month): the card shows its value with no percent
   change, and nothing raises. Task 2.
2. **A group or metric with no data in the whole span**, such as a ratio with no sessions: the card shows "–" and no
   small chart, because coeftable refuses a chart with no points. Task 2.
3. **A Monday-to-Friday table**: windows are still 28 calendar days, and weekends are no gaps. Task 1.
4. **Two trees on one page**: element ids do not clash, so each keeps its arrowheads. Task 2.
5. **Very long group names**: the card clips them and the tree keeps its width. Task 2.

## Shared concepts and PR shape

One lane, one pull request. Tasks run in order and each uses the one before, so no file is edited in parallel. `Metric`
and `labels` are reused as they are. `date_range` has the same text form and uses `_is_range`, but the tree has its own
default, needs room for an earlier window, and reads `[]` as the default range, not as all dates.

Each widget has one function that holds its setting rules: `check_settings` for `CuttingBoard`, `check_tree_settings` for
`MetricTree`. Number formatting and formulas exist in JavaScript and Python; `tests/number_cases.json` is read by both suites,
as `slot_cases.json` is.

## Files

| File | Holds |
|---|---|
| `src/cuttingboard/_cube.py` | + `Cube.periods`, `Cube.branch()` |
| `src/cuttingboard/_contribution.py` | new: windows, kinds of split, contributions, formatting of numbers |
| `src/cuttingboard/_metric_tree.py` | new: `MetricTree` |
| `src/cuttingboard/static/metric_tree.js` | new: controls and requests |
| `src/cuttingboard/static/widget.css` | shared by both widgets; gains the few rules only the tree needs |
| `src/cuttingboard/_widget.py` | label and metric-list helpers reused; `_build_spec`'s inner `label` becomes a module function |

---

### Task 1: The numbers

**Files:** create `src/cuttingboard/_contribution.py`, `tests/test_contribution.py`, `tests/number_cases.json`; modify
`src/cuttingboard/_cube.py`, `tests/test_cube.py`, `tests/widget.test.mjs`.

**Interfaces, produced:**

```python
type Values = dict[str, float | None]  # column -> sum
type Span = tuple[date, date]  # first and last day, both included

# _cube.py
Cube.periods: list[Span]  # the table's own periods, in order, as first and last day
Cube.branch(columns: Sequence[str], where: Mapping[str, str], by: str | None)
    -> dict[str | None, dict[str, list[float | None]]]
    # Sums at the table's own grain, one list entry per period, of the rows where each breakout in
    # `where` has the value given. One entry per value of `by` that has rows, or {None: …}. None = gap.

# _contribution.py
def work_out(tree: Tree, values: Values) -> float | None          # same rules as `evaluate` in widget.js
def windows(periods: list[Span], grain: str, span: Span | None, compare: str) -> tuple[Span, Span] | None
    # (before, after). None when the table has no room for the earlier window, or `span` overlaps no period.
def group_kind(tree: Tree) -> Literal["sum", "ratio"] | None      # how a breakout splits the metric
def driver_kind(parent: Tree, drivers: Sequence[Tree]) -> tuple[Literal["add", "multiply", "parts"], tuple[int, ...]] | None
def driver_contributions(kind, signs, parent: tuple, drivers: list[tuple]) -> list[float | None]
    # each tuple is (before, after)
def group_contributions(tree: Tree, total: tuple[Values, Values], groups: list[tuple[Values, Values]]) -> list[float | None]
def format_value(value: float | None, format: str) -> str         # same text as `formatValue` in widget.js
```

- [ ] **Step 1: Write the failing cube test.** In `tests/test_cube.py`, using the four-library `make` fixture:
  `test_a_branch_sums_the_rows_of_its_values`. Two days, `platform` ios/web, `market` US/UK, `orders` 1, 2, 4, 8 in the order
  ios-US, ios-UK, web-US, web-UK, each day. Assert:

```python
assert cube.branch(["orders"], {}, None) == {None: {"orders": [15, 15]}}
assert cube.branch(["orders"], {"platform": "ios"}, "market") == {
    "US": {"orders": [1, 1]},
    "UK": {"orders": [2, 2]},
}
```

  Extend one existing weekend-gap test to assert `cube.periods` of a Monday-to-Friday table holds no Saturday.

- [ ] **Step 2: Run it.** `uv run pytest tests/test_cube.py -k "branch or week" -q`. Expected: fails, no attribute `branch`.
- [ ] **Step 3: Implement `Cube.periods` and `Cube.branch`.** Share the null-and-count rule with `view` in one private helper.
  `view` itself is no substitute: it sums every combination of its breakouts at every grain, which takes 5 to 6 seconds
  for a pair of 30 values over three years, and a path can hold more than two breakouts.
- [ ] **Step 4: Write the failing arithmetic tests** in `tests/test_contribution.py`, as tables of rows.

  `test_windows`, rows `(table, span, compare, before, after)`. A weekly table's period is its own date, first and last day alike,
  as `_grains` already has it:

| Table | Span | Compare | Before | After |
|---|---|---|---|---|
| daily, 2026-01-01 to 2026-07-05 | none | previous | 05-11 to 06-07 | 06-08 to 07-05 |
| same, Monday to Friday only, ending Fri 2026-07-03 | none | previous | 05-09 to 06-05 | 06-06 to 07-03 |
| daily, as the first row | 06-01 to 06-30 | previous | 05-01 to 05-31 | 06-01 to 06-30 |
| same | 06-02 to 06-30 | previous | 05-04 to 06-01 | 06-02 to 06-30 |
| same | 01-05 to 01-20 | previous | `None` | |
| daily, 2025-01-01 to 2026-07-05 | 06-08 to 07-05 (2026) | year | 2025-06-09 to 2025-07-06 | as given |
| same | 06-01 to 06-30 (2026) | year | 2025-06-01 to 2025-06-30 | as given |
| daily, 10 days from 2026-06-01 | none | previous | 06-01 to 06-05 | 06-06 to 06-10 |
| weekly, 10 Mondays from 2026-01-05 | none | previous | 01-19 to 02-09 | 02-16 to 03-09 |
| monthly, 2025-01 to 2026-06 | none | year | 2025-04-01 to 2025-06-30 | 2026-04-01 to 2026-06-30 |

  `test_a_split_is_chosen_from_the_formulas`, rows for `group_kind`: `a`, `a - b`, `-a` → `"sum"`; `a / b`, `100 * a / b`,
  `a / b * 100`, `(a - c) / b`, `a / (b + c)` → `"ratio"`; `a * b`, `a / b - c / b`, `a + 1` → `None`. Rows for `driver_kind`:

| Parent | Drivers | Result |
|---|---|---|
| `revenue` | `sessions`, `orders / sessions`, `revenue / orders` | `("multiply", (1, 1, 1))` |
| `orders / sessions` | `orders`, `sessions` | `("multiply", (1, -1))` |
| `revenue - cost` | `revenue`, `cost` | `("add", (1, -1))` |
| `revenue - cost` | `revenue`, `(revenue - cost) / revenue` | `("multiply", (1, 1))` |
| `revenue` | `new`, `returning` | `("parts", (1, 1))` |
| `revenue` | `sessions`, `orders / sessions` | `None` |

  `test_contributions_add_up_to_the_change`, rows with literal expected values. Each also asserts
  `math.fsum(result) == pytest.approx(change)`:

| Case | Input (before → after) | Expected |
|---|---|---|
| add, one subtracted | parent 60 → 50; revenue 100 → 110, cost 40 → 60 | `[10, -20]` |
| multiply | parent 100 → 400; drivers 10 → 20, 10 → 20 | `[150, 150]` |
| multiply, parent unchanged | parent 100 → 100; 10 → 20, 10 → 5 | `[69.3147, -69.3147]` |
| groups of a sum | 10 → 14, 5 → 3 | `[4, -2]` |
| groups of a ratio, only shares move | orders/sessions 10/100, 20/100 → 15/150, 10/50 | `[-0.009375, -0.015625]` |
| groups of a ratio, one new | 5/100, no rows → 5/100, 10/100 | `[0.00625, 0.01875]` |
| groups of a ratio, orders without sessions | 5/100, 3/0 → 4/110, 7/0 | `[-0.0136364, 0.0336364]` |

  Two more rows expect `[None, None]`: a multiplied driver that is 0 before, and a parent that is a gap.

  `test_numbers_read_as_in_the_browser` reads `tests/number_cases.json`: `{"format": [[value, format, text]], "formula": [[tree,
  columns, values]]}`. Formula rows keep the browser's shape, parsed trees with a list per column and a list of results; the Python test
  calls `work_out` once for each position. Move the `formatValue` and `evaluate` rows of `tests/widget.test.mjs` there and read the file in
  both suites. Add a tie, `[0.125, "currency", "$0.13"]`. JavaScript's `toFixed` rounds ties up, so use
  `Decimal(value).quantize(…, ROUND_HALF_UP)` in Python.

- [ ] **Step 5: Run them.** `uv run pytest tests/test_contribution.py -q`. Expected: import error.
- [ ] **Step 6: Implement `_contribution.py`.**
  - `group_kind` and `driver_kind` compare values at three fixed sets of positive numbers, one per column, drawn from
    `random.Random(0)`, with `math.isclose(rel_tol=1e-9)`. `"ratio"`: rewrite the tree as one (top, bottom) pair, then both must add up.
  - `driver_kind` finds the signs by solving, not searching, so the number of drivers has no limit. With `n` drivers, take `n` sets of
    numbers, and solve the `n` linear equations "parent = sum of sign × driver" by elimination. For multiplying, do the same with the
    logarithms of their sizes, leaving out sets with a zero or a gap, and check the sign of the product too.
    Accept only if every solution is 1 or −1 and two more sets agree. Otherwise `"parts"` if the parent and all drivers are
    `"sum"`, else `None`. Add a row with ten columns that are parts of `revenue`, and one with ten columns subtracted in a formula.
  - `driver_contributions`: for `"parts"` the caller adds "Unattributed"; this function returns the drivers only.
  - `windows`: for a daily table shift by days, or by months if the span is whole calendar months (for `"previous"` only if the table holds the
    months before, else by days). For weekly and
    monthly tables the span is every period it overlaps, shifted by whole periods; `"year"` is 364 days or 12 months.
- [ ] **Step 7: Run and commit.** `uv run pytest tests/test_contribution.py tests/test_cube.py -q`, `make test-js`, `make lint`, `make typecheck`.
  Expected: pass. Commit "feat: work out how drivers and groups moved a metric".

### Task 2: The tree as HTML

**Files:** create `src/cuttingboard/_metric_tree.py`, `tests/test_metric_tree.py`; modify `src/cuttingboard/__init__.py`,
`src/cuttingboard/_widget.py`, `pyproject.toml`, `uv.lock`.

**Interfaces.** Consumes everything Task 1 produces. Produces:

```python
class MetricTree(anywidget.AnyWidget):
    def __init__(self, data, *, metrics, drivers=None, time="date", breakouts=None, labels=None,
                 metric=None, path=None, date_range=None, compare="previous", title="", subtitle=""): ...
    metric: str; path: list[str]; date_range: list[str]; compare: str; title: str; subtitle: str  # synced traits
    contributions: list[dict]   # property, rows as in the spec
    def to_html(self) -> str: ...
    def _draw(self, menus: bool) -> str: ...        # Task 3 calls it with menus=True
```

- [ ] **Step 1: Write the failing tests** in `tests/test_metric_tree.py`. One module-level table: daily, 2026-05-11 to
  2026-07-05, `platform` ios/web, `market` US/`<b>UK</b>`, columns `sessions`, `orders`, `revenue`, `new_revenue`,
  `old_revenue`. Constant numbers within each window, chosen so that totals are round. `new_revenue + old_revenue` is 2% short of `revenue`.
  - `test_contributions_read_as_rows`: for `path=["drivers", "conversion_rate", "platform"]`, assert the whole list of rows,
    with `path`, `label`, `before`, `after`, `change`, `contribution`, against literals worked from the constants.
  - `test_parts_that_miss_their_total_leave_an_unattributed_row`: last row has `label == "Unattributed"`, `path is None`, and the
    contributions sum to the root's change. With exact parts there is no such row.
  - `test_small_groups_are_summed_as_other`: 8 markets, path through the smallest. Rows are five largest, the one in the path, and
    `"Other (2)"` with `path is None`.
  - `test_the_shortest_call`: `MetricTree(TABLE, metrics="orders")` has `path == ["platform"]`, `compare == "previous"`,
    `date_range == ["2026-06-08", "2026-07-05"]`. `date_range=[]` gives the same, in the call and assigned later.
  - `test_bad_arguments_are_refused`, rows of `(arguments, text in the message)`: drivers that do not combine; a driver that is no metric
    or column; `path=["country"]`; `path=["platform", "tv"]`; `path=["platform", "ios", "platform"]`; `"drivers"` in
    a path of a metric with none; `path=["platform"]` for a metric that is `a * b`; a breakout named `drivers`; `compare="month"`.
  - `test_what_filtering_can_cause_falls_back_in_the_call_only`: `compare="year"` warns and reads back `"previous"`; an early
    `date_range` warns and reads back the default; assigning either later raises `TraitError` and changes nothing.
  - `test_assigning_a_metric_resets_the_path`.
  - `test_labels_and_headings`: on the module's table, the title, one percent contribution (written like `"-0.29 pt"`) and one currency
    contribution (like `"-$17.0k"`) against text worked from its constants; after the fallback from `"year"` the subtitle names the
    windows used.
  - `test_long_ranges`, on a table of one order a day from 2025-12-01 to 2026-06-30: June against May has a subtitle ending "(30 days
    against 31)"; for 2026-03-31 to 2026-06-29 the small chart has 26 points, and for the default range 56.
  - `test_html_is_complete_on_its_own`: for the four-step path, `to_html()` holds no `<script`, `<select`, `<input`, `<link`, `src=`, `@import` or
    `url(http`; holds
    `&lt;b&gt;UK&lt;/b&gt;` and not `<b>UK</b>`; the text of the chosen cards is not in the muted colour and that of the others is.
    Two different trees share no `id`.
  - `test_cards_without_numbers_still_draw`, rows: nothing in the earlier window (no percent change shown), a ratio with no sessions at
    all (shows "–"), a 200-character group name (same width as with a short one).

- [ ] **Step 2: Run them.** `uv run pytest tests/test_metric_tree.py -q`. Expected: cannot import `MetricTree`.
- [ ] **Step 3: Add the dependency.** `uv add "coeftable>=0.16,<0.17"`.
- [ ] **Step 4: Implement settings and rows.** `check_tree_settings(settings, spec)` in `_metric_tree.py` holds every rule, and the call, the
  trait validators and Task 3's observer all use it. It refuses a breakout named `drivers`; `CuttingBoard` still takes one. Reuse `_listed`, `_day`, `_metric_list`, `_is_range` and the label function
  from `_widget.py`. Walk the path once into a list of levels, each with its cards; `contributions`, `to_html` and the live view
  all read that one list. One `Cube.branch` call per level. Order and "Other" as in the spec; "Other" sums its groups' columns, then
  works out the formula. `where` grows by one entry at each breakout step; the metric changes at each driver step.
- [ ] **Step 5: Implement drawing.** Call coeftable's `Graph` with `LayeredDag()`, not its `MetricTree` or `DriverTree`.
  - `Card(width=190)`, content: `Metric(value, fmt, role="neutral")`, or `TextBlock("–")` for a gap; `Trend(show_axis=False,
    show_endpoint=False, role="neutral")` unless every point is a gap; `SelectControl("Split by", …)` when `menus`. Over 60 days,
    sum the columns in seven-day bins ending on the last day, drop a shorter first bin, then work out the formula.
  - Subtitle `"-8.4% from 3.7%"`. Left out when the earlier value is not above zero.
  - Dimmed: `CardAppearance(emphasis="muted")` and the muted `label_color` on the `Wire`. Only the siblings of a chosen card.
  - Contribution text: `+` or `-`, then `format_value(abs(value), format)`. For a percent metric, the value times 100 with two
    decimals and `" pt"`. Zero has no sign.
  - `gap=16`; `dom_prefix="cbt-"` plus 8 hex digits of a hash of the rows and settings. No class in `widget.css` starts so.
  - One `Theme` constant with `light-dark()` colours for `text`, `muted`, `axis`, `neutral`, `surface`, `rule`.
  - Around it: a scrolling `div` with the escaped title and subtitle, inline styles only. Automatic title: "Revenue fell 5.3%", "rose" or
    "did not change"; the metric's name alone when there is no percent change. Automatic subtitle: "8 Jun to 5 Jul 2026, compared
    with 11 May to 7 Jun 2026", plus "(31 days against 28)" when the windows differ in length.
  - Menu options are `(json.dumps(path it leads to), label)`: "Nothing", "Drivers", then the unused breakouts that can split the metric.
- [ ] **Step 6: Run and look.** `uv run pytest tests/test_metric_tree.py tests/test_widget.py -q`, `make lint`, `make typecheck`. Then write the
  four-step path's HTML to a temporary file, open it in Chromium in light and dark, and read both screenshots. Expected: as the
  spec's drawing section. Commit "feat: draw a metric tree as HTML".

### Task 3: The tree in a notebook

**Files:** create `src/cuttingboard/static/metric_tree.js`; modify `src/cuttingboard/static/widget.css`,
`src/cuttingboard/_metric_tree.py`, `docs/development/design.md`, `tests/browser_app.py`, `tests/test_browser.py`.

**Interfaces.** Consumes `MetricTree._draw(menus=True)`. Produces the synced traits `_view`, `_request`, `_refusal`, shaped as in the spec.

- [ ] **Step 1: Put the three payloads in `docs/development/design.md`**, beside `_spec` and `_data`, with the spec's diagram.
- [ ] **Step 2: Write the failing browser test.** Add a `MetricTree` on the same table to `tests/browser_app.py`, in its own cell, and a
  cell that prints `path`, `compare` and `date_range`. Scope existing selectors that would now match twice. Then
  `test_a_readers_split_reaches_python`:
  1. Pick "Market" in the "Split by" menu of the top card. Expect the printed path to be `['market']` and the card `US` to be visible.
  2. Pick "Platform" on the `US` card. Expect `['market', 'US', 'platform']`.
  3. Pick "A year earlier" in the comparison. Expect the reason to be visible and the printed path and comparison unchanged.

  Add `test_a_new_metric_from_the_browser_starts_a_new_path` to `tests/test_metric_tree.py`: from a path through drivers, set `_request` to
  `{"id": 1, "picks": [{"metric": "orders"}]}`. Expect `orders`, its default path, and `_refusal == {"id": 1, "reason": ""}`.
- [ ] **Step 3: Run it.** `uv run pytest tests/test_browser.py -k split_reaches -q`. Expected: no such menu.
- [ ] **Step 4: Implement the Python side.** An observer on `_request` applies its picks in order, each checked with `check_tree_settings` and
  set as one change. A pick with a metric and no path first gets that metric's default path. A refused pick does not stop the next. It joins the reasons, and always answers with a `_refusal` carrying the request's `id`. Any change of a setting, from either side, rebuilds
  `_view`.
- [ ] **Step 5: Implement `metric_tree.js`.** A row of native controls: metric, comparison, two dates with `min` and `max` from `_view.dates`.
  Below it `_view.html`. One `change` listener on the tree sends `{path: JSON.parse(event.target.value)}`. Dates are sent when both are set
  and in order. While a request is unanswered the tree is dimmed; a `_refusal` with an older `id` is ignored. After a refusal the controls
  are set back from `_view` and the settings. Keyboard focus returns to the menu of the same card after a redraw. The metric control is
  hidden when there is one metric. `MetricTree._css` is `widget.css`. Only the row of controls has the `cb` class; the tree stands beside it,
  not inside it, so it looks the same in a notebook as in a report.
- [ ] **Step 6: Run and look.** `make test-browser`, `make test-js`, `make lint`, `make typecheck`. Read a screenshot of the notebook beside one of
  the same path from `to_html()`. Expected: the same tree, apart from the menus.
  Time one pick on a table of 1.1 million rows, once, and record the figure for the README's limits. Commit "feat: pick the splits of a metric
  tree in a notebook".

### Task 4: Documentation and example

**Files:** modify `README.md`, `docs/development/design.md`, `examples/demo.py`, `pyproject.toml` (description), `AGENTS.md`
(the payload, checker and shared-cases rules name both widgets, in no more lines than now).

- [ ] **Step 1: README.** A section "Why did it move?" after "Reference lines": `orders` driven by `sessions` and `conversion_rate`, on the README's own table, a
  picture, the settings table, `to_html()` for reports and chat replies, `contributions` for an agent, parts of a total and "Unattributed",
  and the spec's limits. Say which to use: coeftable's `DriverTree` when you already have finished series and no table; `MetricTree` from
  a table. Say that menus do nothing in a static export, and that `to_html()` is for that.
- [ ] **Step 2: design.md.** The lasting parts of the spec: what it is for, windows, the contribution table, how a split is chosen, drawing, files.
- [ ] **Step 3: demo.** One cell in `examples/demo.py` with the revenue drivers, on the demo's table.
- [ ] **Step 4: Run every README and demo example.** Extract the README's Python blocks to a temporary notebook and run it with
  `uv run marimo export html`. Expected: no errors. Commit "docs: explain the metric tree".

### Task 5: Remove what was only needed to build it

**Trigger:** Task 4 is committed and the branch is about to be published.

- [ ] **Step 1:** Delete `docs/superpowers/`. Check that `git grep -n superpowers` finds nothing. Commit "docs: drop working notes".
- [ ] **Step 2:** Run `make test-all` once on the finished branch. Expected: all pass. Record the time and the line counts.

Nothing is replaced: `CuttingBoard` keeps all its behaviour.
