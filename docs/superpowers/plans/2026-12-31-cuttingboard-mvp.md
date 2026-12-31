# cuttingboard first version: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An installable, tested `cuttingboard` package whose widget re-cuts an ordinary long table in marimo.

**Architecture:** Python parses formulas, checks settings and sums the table to the placed breakouts. One plain JavaScript file, adapted from the prototype, draws the charts and writes settings back. Two private traits carry data to it.

**Tech Stack:** Python ≥3.12, anywidget, traitlets, narwhals, hatchling, uv; plain JavaScript; pytest, `node --test`, Playwright with marimo.

**Spec:** docs/superpowers/specs/2026-12-31-cuttingboard-design.md

## Scope ledger

Quotes are the owner's, 2026-12-30 and 31. "Accepted" means agent recommended, owner accepted: it was on screen or in the call through six rounds of the prototype, after which the owner said "lets plan out the real build now".

| Capability | Source | Decided by |
|---|---|---|
| Three slots, up to two breakouts | "yeah lets prototype the three slot version" | owner decided |
| Layout map in the settings card | "lets go with C, just make it less susceptible to page size changes" | owner decided |
| Smoothing as an added dashed line | "an additional line thats more transparent and dashed, not a replacement line" | owner decided |
| Rolling average or EWM | "maybe selectable rolling avg or ewm" | owner decided |
| Grain switch | "I think we need a grain selection (daily/weekly/monthly)" | owner decided |
| One picker for metrics and formula parts | "maybe the component multiselect should also handle metrics?" | owner decided |
| Time range slider | "I want a double sided range slider" | owner decided |
| Title and subtitle | "we should also support a title and subtitle" | owner decided |
| Log scale, include zero | "lets add a log scale tick and a include zero in the y axis tick?" | owner decided |
| Focus that grays the rest | "graying out less important series"; "validate focus" | owner decided |
| Share of total | "maybe share of total" | owner decided |
| Settings from the call | "the defaulting is parameterized" | owner decided |
| Long table in, no semantic layer | "the widget only needs a longform panel dataframe and input args" | owner decided |
| Weekly and monthly tables at their own grain | "time series or panel datasets"; the rule for detecting them is the agent's | owner decided (input), agent (rule) |
| pandas, polars or pyarrow tables | "narwhals?" in the owner's feature list | owner decided |
| Shared y axis tick, direct labels, tooltip | prototype | accepted |
| `labels=` for display names | prototype call | accepted |
| Formulas not run as code; tests; CI; README | handoff build order | accepted |
| Readable in marimo's dark theme | handoff build order | accepted |
| Public package named cuttingboard | "cuttingboard it is"; "public, not private" | owner decided |
| Licence | — | unconfirmed, no task |
| Overlapping groups | — | unconfirmed, no task |
| Largest N values of a breakout | prototype note | unconfirmed, no task |
| Filter by a third breakout | prototype note | unconfirmed, no task |
| Settings-only dictionary, without the data marimo's `value` includes | agent | unconfirmed, no task |
| Comparison with an earlier period; week start other than Monday; downloads; currencies other than dollars; value order and colours; wrapped facets; export as code | landscape | unconfirmed, no task |

Exclusions, all agent-proposed except the first: semantic-layer adapters (owner decided, quote above); overlapping groups, largest N and filter (questions above). Unique counts are not an exclusion but arithmetic: `count(distinct)` per platform does not add up to the total.

## User path

- **Practical?** Shortest complete call: `board = mo.ui.anywidget(CuttingBoard(cube, metrics=["orders"]))`, then `board.lines` in any other cell. The user enters the table and a metric name. Dates, dimensions, grain, labels and order come from the table. Nothing is entered twice.
- **Conventional?** `px.line(cube, x="date", y="orders", color="platform", facet_row="market")` is the closest call. Ours takes `lines=`/`rows=`/`columns=` in place of `color=`/`facet_row=`/`facet_col=` because those are the labels on the layout map, and because `rows` and `columns` can also hold the measures. `labels=` is the same.
- **Worth it?** `metrics=` is the one required argument beyond the table. It buys ratios that stay right when summed, and a clear line between measures and dimensions.

## Global Constraints

- `requires-python = ">=3.12"`; runtime dependencies are only `anywidget`, `traitlets`, `narwhals`.
- No licence file or licence field. No remote, push or publish.
- No string from the caller is evaluated, in Python or JavaScript, or inserted as HTML.
- No build step for JavaScript. No npm dependencies.
- Commit messages, code, README and `AGENTS.md` describe the product only; no names of planning or review tools.
- Every task ends with `make lint typecheck` and the test files it touches. `make test-all` runs once, on the finished branch.
- Tests follow: rows of data with literal expected values through public functions; no test of wording, wiring or constants.

**Harness QA:** heavy command `\bmake\s+test-all(?![-\w])`; allowed only in the integration worktree.

**Shared files:** Task 1 creates every shared file (`pyproject.toml`, `Makefile`, CI, `tests/slot_cases.json`, and stubs of the two static files so that Task 2 can build a widget). Tasks 2 and 3 run at the same time in the same worktree and share no file. Branch shape: one local branch, no pull request until the owner creates a remote.

**Shared concepts:** the `_spec` and `_data` payloads are owned by Task 2 as defined in the spec; Task 3 consumes them. The expression tree is owned by Task 1.

**Temporary things:** Nothing temporary on this branch: the prototype is adapted, not copied in and later deleted. The original stays on `prototype/timeseries-widget`, outside the plan.

## Review Focus

1. Text dates from `read_csv` → same result as real dates. (Task 2)
2. A value missing on some days → gap that day, week still summed. (Task 2)
3. A breakout value containing quotes, `|` or `<b>` → drawn as text, not mixed with another. (Tasks 3, 4)
4. Picking a slot twice quickly → the charts end on the last pick. (Task 4)
5. A table too short for a whole week or month → that grain is not offered. (Task 2)

---

### Task 1: Package skeleton and safe formulas

**Files:**
- Create: `pyproject.toml`, `uv.lock`, `Makefile`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `AGENTS.md`, `README.md` (name and one paragraph), `src/cuttingboard/__init__.py`, `src/cuttingboard/_metric.py`, `src/cuttingboard/py.typed`, `src/cuttingboard/static/widget.js` (`export default { render() {} };`), `src/cuttingboard/static/widget.css` (empty), `tests/slot_cases.json`
- Modify: `.gitignore`
- Test: `tests/test_metric.py`

**Interfaces:**
- Produces: `Metric(name: str, formula: str | None = None, format: str = "number")`, a frozen dataclass; property `tree: Tree`; property `components: list[str]` (columns in order of first use). `Tree = str | int | float | list` where a string is a column, a number a constant, and a list is `[op, left, right]` with op in `+ - * /`. A leading minus becomes `["-", 0, x]`.
- Produces: make targets `setup`, `lint`, `typecheck`, `test` (`pytest -m "not slow"`), `test-js` (`node --test 'tests/*.test.mjs'`; it fails if no test ran once Task 3 lands), `test-browser` (`pytest -m slow`), `test-all`.
- Produces: `tests/slot_cases.json`, a list of `{"measures": n, "slots": {lines, rows, columns}, "valid": bool, "repaired": {lines, rows, columns}}` over breakouts `platform`, `market`, `channel`; empty slots are left out of `slots` and `repaired`, and `repaired` appears only where it differs from `slots`. Valid and repaired to themselves: nothing placed; one breakout in each slot in turn; lines with rows; rows with columns; two measures with `"measures"` on rows, and on columns beside a breakout on rows and one on lines. Valid but repaired to an empty slot: one measure with `"measures"` on rows, so that Python can go from two measures to one in a single assignment. Invalid: `"measures"` on lines; `"measures"` on both rows and columns; one breakout in two slots; three breakouts; two measures and no `"measures"`. Repaired layouts follow the prototype's `repairSlots`.

- [ ] **Step 1:** `pyproject.toml`: hatchling, static version `0.1.0.dev0`, `packages = ["src/cuttingboard"]`; `dev` dependency group with pytest, pandas, polars, pyarrow, ruff, ty, prek, marimo, playwright. Ruff and ty settings follow `coeftable` (line length 99, numpy docstrings, tests exempt from `D` and `S101`). Markers `integration` and `slow`, `--strict-markers`. `make setup` installs the hooks. The `no-commit-to-branch` hook protects `main`.
- [ ] **Step 2: failing tests**

```python
@pytest.mark.parametrize(
    ("formula", "tree"),
    [
        (None, "orders"),
        ("a / b", ["/", "a", "b"]),
        ("(a - b) * 100", ["*", ["-", "a", "b"], 100]),
        ("a - b - c", ["-", ["-", "a", "b"], "c"]),
        ("-a + 1.5", ["+", ["-", 0, "a"], 1.5]),
    ],
)
def test_formula_becomes_a_tree(formula, tree):
    assert Metric("orders", formula=formula).tree == tree

@pytest.mark.parametrize(
    "formula",
    ["", "a +", "f(a)", "a.b", "a ** b", "a[0]", "'x'", "True", "a if b else c", "__import__('os')", "1 / 2"],
)
def test_other_formulas_are_refused(formula):
    with pytest.raises(ValueError, match="formula"):
        Metric("m", formula=formula)
```

Also: `Metric("Revenue ($)").components == ["Revenue ($)"]`; `Metric("m", formula="a / (a + b)").components == ["a", "b"]`; an unknown `format` raises naming the three.

- [ ] **Step 3:** Implement with `ast.parse(formula, mode="eval")` and an explicit match on `BinOp`, `UnaryOp`, `Constant` (int or float, not bool) and `Name`. A formula with no column is refused. Checks run in `__post_init__`.
- [ ] **Step 4:** CI jobs: `lint` (prek), `test` on 3.12, 3.13, 3.14, `frontend` (`make test-js`), `browser` (installs Chromium), `package` (builds the wheel, installs it in a clean environment and checks that `import cuttingboard` works and that both static files are in it). `make test-js` passes when there are no tests yet. The workflow itself first runs when the owner creates a remote; until then its commands are run locally.
- [ ] **Step 5:** `AGENTS.md`: the make targets, one line on `check_settings` holding the setting rules, with the browser's slot repair kept in step by `tests/slot_cases.json`, one on `_spec`/`_data` pointing at the spec, the two test lanes, and that no caller text is evaluated.
- [ ] **Step 6:** `make lint typecheck test` pass. Commit: `feat: package skeleton with formulas parsed to a tree`.

### Task 2: The cube and the Python widget

**Files:**
- Create: `src/cuttingboard/_cube.py`, `src/cuttingboard/_widget.py`
- Modify: `src/cuttingboard/__init__.py`
- Test: `tests/test_cube.py`, `tests/test_widget.py`

**Interfaces:**
- Consumes: `Metric` from Task 1.
- Produces: `Cube(data, *, time: str, breakouts: Sequence[str] | None, components: Sequence[str])` with `breakouts: dict[str, list[str]]` (name to values, largest first), `grains: list[str]`, `dates: list[str]` (first and last ISO date), and `view(by: Sequence[str], columns: Sequence[str]) -> dict` returning `_data` as in the spec.
- Produces: `CuttingBoard` with the constructor and traits in the spec; `check_settings(settings: dict, spec: dict) -> None`.

- [ ] **Step 1: failing cube tests.** One small table as literal rows: 2 platforms, 2 markets, 1 to 14 June 2026 (two whole Monday weeks). Parametrize the constructor of the table over polars, pandas, pandas with text dates, and pyarrow.
  - Views by nothing, by platform, and by platform and market give literal sums for the first day and first week, the pair view holding all of `[null, null]`, `["ios", null]`, `[null, "US"]`, `["ios", "US"]`.
  - Rows: null measure behind a point → `None`; one null of two → the other; a combination absent on a day → `None` that day and a week sum of the rest; null dimension → `"(missing)"`; two rows with the same keys → added.
  - Rows of dates → grains: 1–14 June → `["day", "week"]`; 3–12 June → `["day"]`; fifteen Sundays in a row → `["week"]` with those dates; three firsts of months, and three month ends → `["month"]` with the first of each month and all three sums; 1 May to 30 June → all three grains, with literal sums for both months.
  - Ends: Wednesday to the Tuesday three weeks later drops both partial weeks; 2 May to 31 July drops May; Monday to Friday dates from 1 to 12 June keep both weeks.
  - Breakouts by default are the text, category and yes/no columns only; `breakouts=["store_id"]` takes a whole-number column.
  - Refused with the names in the message: missing column, text measure, empty table, null date, date text such as `06/01/2026`, a breakout named `measures`.
- [ ] **Step 2:** Implement. Cast measures to `Float64`, turn NaN to null, group once by date and breakouts keeping a sum and a non-null count per component, then add a text column per grain on offer. For a daily table those are day, Monday week and calendar month, with null for a partial end period; for a weekly table the date itself; for a monthly one the first of its month. `view` groups that by grain and each subset of `by`. Rename columns internally (`b0`, `m0`, `n0`), so no user column name can clash. A count of zero, or a value that is not finite, becomes `None`.
- [ ] **Step 3: failing widget tests**
  - `metrics=["orders"]` gives the same `_spec` as `metrics=[Metric("orders")]`.
  - `check_settings` accepts or refuses each row of `slot_cases.json` as marked, and accepts every `repaired` layout.
  - Every setting in the spec's table, passed with a non-default value, reads back equal; and a second board built from the values read back is equal.
  - `measures=["a", "b"]` with no slot → `rows == "measures"`; with `rows` a breakout → `columns == "measures"`; with both taken → `ValueError`.
  - One table of bad settings, each raising `ValueError` whose message contains an allowed value: unknown measure, repeated measure, unknown slot name, focus with no colouring breakout, focus on another breakout's value, unknown grain, unknown smoothing method, window of 1, reversed date range, log with zero.
  - Falling back, each with a warning and a literal value read back: `grain="month"` on two weeks of days → `"day"`; a date range wholly before the table → `[]`. A range that overlaps in part is kept as given, with no warning.
  - `board.rows = "market"` changes `_data["by"]`, and ticking a second measure changes `_data["columns"]`; `board.rows = "nope"` raises `TraitError` and leaves `rows` and `_data` as they were; `set_state({"lines": "market", "rows": "platform"})` on a board with those two swapped is accepted.
- [ ] **Step 4:** Implement. `@validate` on every setting calls `check_settings` with the proposal and turns `ValueError` into `TraitError`; `@observe` on the slots and `measures` replaces `_data` only when the placed breakouts or needed columns change.
- [ ] **Step 5:** `make lint typecheck`, `uv run pytest tests/test_cube.py tests/test_widget.py` pass. Commit cube and widget separately.

### Task 3: The front end on the new data

**Files:**
- Modify: `src/cuttingboard/static/widget.js`, `src/cuttingboard/static/widget.css` (stubs from Task 1)
- Test: `tests/widget.test.mjs`

**Interfaces:**
- Consumes: `_spec`, `_data` as in the spec; the setting traits; `Tree` from Task 1.
- Produces: default export `{ render }`; named exports `evaluate(tree, columns)`, `smooth`, `niceTicks`, `logTicks`, `deoverlap`, `selection`, `repairSlots(slots, measureCount, breakoutNames)`, `assignSlot(slots, slot, item, measureCount, breakoutNames)`, `isReady(data, spec, state)`, `buildView(spec, data, state, range)`.

- [ ] **Step 1:** Start from the prototype's `widget.js` and `widget.css` on branch `prototype/timeseries-widget`. Rename `tsx` to `cb`. Remove `pairKeys`, `hasPair` and `new Function`.
- [ ] **Step 2: failing tests** with `node:test`, as rows
  - `evaluate(["/", "a", "b"], {a: [1, null, 1], b: [2, 2, 0]})` → `[0.5, null, null]`; nested, and constants.
  - `smooth` rolling with a gap, and `ewm`, literal outputs.
  - `repairSlots` and `assignSlot`: a pick that swaps two slots; measures moved off a slot by a second breakout; a third breakout dropped; one measure clears the measures slot. `repairSlots` turns each row of `slot_cases.json` into its `repaired` layout.
  - `buildView` on a literal `_data` with a pair: a line's values, the share of a line in its row, a ratio's total line, focus graying, a shared y domain; and keys `["a|b", "c"]` and `["a", "b|c"]` drawn as two lines with their own values.
  - `isReady(data, spec, state)` is false when `_data.by` has a breakout too few or too many, or lacks a ticked measure's column.
- [ ] **Step 3:** Implement. Series are looked up by `JSON.stringify(key)`.
- [ ] **Step 4:** Each action writes one message: ticking measures sends the repaired slots with it, and a slot change that changes the colouring breakout sends `focus: []` with it, a grain switch sends that grain's first window from `_spec.grains`, and ticking log scale sends `include_zero: false`. The repair on first render and the stale-focus reset in `draw` go. While `isReady` is false, only the settings card redraws and the rest gets the class `cb-waiting` (opacity 0.5).
- [ ] **Step 5:** `make test-js` and `node --check` pass. Commit: `feat: front end drawing sums sent per view`.

### Task 4: Browser test and dark mode

**Files:**
- Modify: `src/cuttingboard/static/widget.css`, `src/cuttingboard/static/widget.js`
- Test: `tests/test_browser.py`, `tests/browser_app.py` (the marimo notebook it serves)

**Interfaces:** Consumes everything above.

- [ ] **Step 1: failing test**, marked `integration` and `slow`. A session fixture serves the notebook with `marimo run --headless` on a free port and stops it afterwards. The notebook prints `board.rows` and a sum from `_data` in a second cell. One test: pick Market for Rows through the layout map; the row headings become the market names, one of which is `<b>UK</b>` shown as text; Python prints `market`; swapping two filled slots prints both new values, which shows that marimo applies one message as a whole; then two picks without waiting end on the second. The notebook reads settings as the README does (`board.rows`). No console errors.
- [ ] **Step 2:** Palette, muted, grid and background colours become CSS variables with `light-dark()`; the script refers to `var(--cb-c1)` to `var(--cb-c6)` and no longer reads the page's background.
- [ ] **Step 3:** One test in the dark theme: the open menu's background is the page's background.
- [ ] **Step 4:** Look at screenshots in light and dark at widget widths of about 340, 700 and 1,080 px, for one chart, a pair grid and an open menu. Fix what is unreadable; series colours and muted text should reach a contrast of 3 to 1.
- [ ] **Step 5:** Time one pick of a pair by hand, 5 × 10 values over a year and 30 × 30 over three years, and report both. No timing assertion.
- [ ] **Step 6:** `make lint typecheck test-js test-browser` pass. Commit: `feat: dark theme and a browser test in marimo`.

### Task 5: README and demo

**Files:**
- Create: `examples/demo.py`
- Modify: `README.md`

- [ ] **Step 1:** `examples/demo.py`: the prototype's demo on a plain cube of platform, market and channel, without the overlapping audience breakout. Five views as before. It passes `marimo check` and runs as a script.
- [ ] **Step 2:** `README.md`: what it is, a screenshot, the call, what the table must look like, the settings table, reading settings back, and the limits (unique counts, levels, subtotal rows, dollars only, static export). It says the package is not released yet and shows installing from a checkout (`uv add --editable path/to/cuttingboard`). Every code block runs as printed; check by running them once.
- [ ] **Step 3:** `make lint` passes. Commit: `docs: README and demo notebook`.

### Finish

- `make test-all` once on the branch; build the wheel and import it in a clean environment.
- A fresh reader, given only the README, writes one notebook using a pair, a formula, focus and a date range, and reports anything entered twice or unclear.
- A reviewer that looks only for what to remove, then the branch review.
