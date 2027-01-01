# Filters: design

## What it is for

A reader sees a drop on iOS and wants to know whether it is only in the US, or only among new users. Today charts hold two breakouts at most, so a third one is out of reach. The only way round it is to filter the table above the widget, which builds a new board and loses the reader's picks.

It succeeds when:

1. A reader can narrow the charts to some values of any breakout, placed or not, without losing any other pick.
2. Every number drawn equals a `GROUP BY` sum of the table with the matching `WHERE`. Ratios, totals and shares included.
3. The filters in force can be read on the screen, whatever the title says and with the settings closed.
4. A filter written here says the same thing as the filter of a semantic layer, so either can be turned into the other.

## Landscape

Read on 2027-01-01.

| Capability | Who has it | Verdict |
|---|---|---|
| Pick several values of a dimension | [Metabase](https://www.metabase.com/docs/latest/dashboards/filters), [Superset](https://github.com/apache/superset/blob/master/superset-frontend/src/filters/components/Select/controlPanel.ts), Cube [`equals`](https://docs.cube.dev/reference/core-data-apis/rest-api/query-format) | in this plan |
| Everything except some values | Metabase "Is not", Superset "Inverse selection", Cube `notEquals` | in this plan |
| Search in a long list | Metabase | in this plan |
| Yes/no columns | Metabase "Boolean filter"; [Snowflake](https://docs.snowflake.com/en/user-guide/views-semantic/filters) filters and Cube [segments](https://docs.cube.dev/reference/data-modeling/segments) are yes/no columns | in this plan, as any other column |
| A filter inside one measure, such as completed orders | [LookML](https://docs.cloud.google.com/looker/docs/reference/param-field-filters), [dbt](https://docs.getdbt.com/docs/build/ratio), Cube | have: it arrives as its own column, and formulas take it |
| Column names such as `orders.count` in a formula | pandas `query`, with backticks | in this plan |
| Lists that follow the other filters | Metabase [linked filters](https://www.metabase.com/docs/latest/dashboards/linked-filters), set up by the author | left out: can be added later without changing `filters` |
| Click a line or bar to filter to it | Metabase [cross-filtering](https://www.metabase.com/docs/latest/dashboards/interactive), set up by the author | left out: a click on a line already sets the focus. Instead: tick it in the menu. |
| Go back to the author's filters | Metabase "Reset filter to default state" | left out: wanted when a reader removes a chip the author set. Instead: tick it again, or rerun the cell. |
| A filter the reader cannot change | Tableau [data source filters](https://help.tableau.com/current/pro/desktop/en-us/filtering.htm) | left out: filter the table before the call |
| Text and number conditions ("contains", "over 100") | Metabase, Superset, Cube | declined: the table holds sums, so the rows are gone. Put the condition in the table as a yes/no column. |

Left out with them: largest N values with the rest as "Other", which is a separate piece of work.

## The setting

```python
board = mo.ui.anywidget(
    CuttingBoard(
        cube,
        metrics="orders",
        lines="platform",
        filters={"market": ["US", "UK"], "is_new": False, "channel": {"exclude": "email"}},
    )
)
board.filters
# {"market": ["US", "UK"], "is_new": ["False"], "channel": {"exclude": ["email"]}}
```

`filters` is `{breakout: values}`. Default: none.

| Value | Keeps rows where the breakout is | Semantic layer (Cube) |
|---|---|---|
| `"US"` or `["US", "UK"]` | any of these | `equals` |
| `{"exclude": "US"}` or `{"exclude": ["US"]}` | none of these | `notEquals` |

- Several breakouts are combined with "and".
- Values are compared as the text the charts show, so `False` is `"False"` and a store ID `12` is `"12"`.
- A missing value is the value `(missing)`, which the call also takes as `None` or NaN inside a list; Cube's `values` take `null` for it. So excluding `US` keeps the rows with no market, as `notEquals` does.
- An empty list or a bare `None`, as from a multiselect or dropdown with nothing picked, is no filter, and is dropped from what reads back.
- Assigned later, it takes the form that reads back: lists of text.

**What is refused:** a name that is no breakout; a dict with a key other than `exclude`; anything that is not a dict.

**A value that is not in the table** stays in the setting and matches no rows. Raising would stop a daily notebook on the day an excluded test campaign has no rows. Dropping it would show every market under a filter for one.

The call warns only when the filter on a breakout keeps none of its values, and names the values there are. So `["FR"]` warns in a table of US and UK, while `["US", "FR"]` and `{"exclude": "FR"}` do not. Assigning later gives no warning.

## The sums

Python keeps the rows that match, then sums as now. So a total, the denominator of a share and a ratio are all over the filtered rows.

These stay as they are for the whole table, so that charts can be compared before and after a filter: the dates, which periods are incomplete, the grains on offer, and the order of values.

`_data` gains `filters`, the filters its sums were made with. The browser draws only when they equal the setting, as it does now for the breakouts placed.

If no row matches, every grain in `_data` has an empty `series`.

## On the screen

**The control.** A "Filters" button in the settings card, beside Grain. It reads "None", or the breakouts filtered ("Market", "Market and Channel", "Market + 2 more"). Its menu lists every breakout. Choosing one opens its values under it, one at a time. If there is only one breakout it starts open.

Under an open breakout, in this order:

- a search box, if it has more than 10 values (the menu shows about 10 rows). It matches any part of a value, in any letter case. What is typed stays while values are ticked.
- a tick "Exclude these". It is off and disabled until a value is ticked.
- one tick for each value, in the order of the charts. A value in the setting that the table lacks is listed last, so that it can be unticked.

Each tick is sent at once. Unticking the last value removes the filter.

**The filters in force.** A line under the settings card, shown only when there is a filter: one chip for each, "Market: US and UK", "Channel: not email", "Country: US + 3 more", with the full list as its tooltip. Clicking a chip removes that filter. The line is not part of the automatic title, because a title written by the author would hide it.

**What is drawn** is taken from the values that have sums, not from every value of the table. So a filtered-out value has no line, no chip under "Focus" and no empty chart.

**Colours.** A value among the six largest always keeps its colour. Other values take the colours left free, in order. So filtering to three small countries gives three colours and not three grays. With no filter, nothing changes.

**Focus** on a value that is filtered out has no effect until the value is back. The setting is kept.

**No rows match:** the charts, legend and slider give way to "No rows match these filters." The filter line stays, so the way back is on the screen.

**A static export** cannot filter, as it cannot make any new cut. The charts stay dimmed until the filter is undone.

## Names that are not plain words, in formulas

```python
Metric("completion_rate", formula="`orders.completed_count` / `orders.count`", format="percent")
```

A name between backticks is a column name as it stands. This covers Cube's `orders.count`, Databricks' `Order Month` and the README's `Revenue ($)`. Names that are plain words stay as they are. Every other rule for formulas is unchanged. A name that holds a backtick cannot be used.

The refusal message says so: "use + - * /, brackets, numbers and column names, with backticks around a name that is not a plain word".

In the measures menu, the line under a formula shows such a column by its label, and a `/` or `*` inside a name is left alone.

## Practicality audit

| Check | Failure | Fix |
|---|---|---|
| 1. First use | none: no filter is the default | |
| 2. Real numbers | 200 countries, all but one: 199 ticks | Exclude |
| 2. Real numbers | 40 countries filtered to three small ones: three gray lines | Free colours are given out |
| 2. Real numbers | Two breakouts of 30 values over three years take 1.35 s to sum, measured. Each tick sums again. | A filter makes it less, never more: rows are dropped before the sums |
| 3. Routine noise | A filtered value has no rows after today's refresh | Silent while other values are left; a warning and "No rows match" if none is |
| 3. Routine noise | A multiselect above the widget is empty | No filter |
| 5. Recovery | A reader filters everything away | The chips stay and remove filters one by one |
| 7. The usual way | SQL `NOT IN` drops nulls, which surprises people | `(missing)` is a value like any other |

## Limits for the README

- A filter can use only the columns in the table, so ask for them when you query.
- With a metric such as completed orders ÷ orders, filtering on order status gives 100% or nothing. Leave the status column out of `breakouts`.

## Code

```
src/cuttingboard/_metric.py     backticks
src/cuttingboard/_cube.py       view() takes filters
src/cuttingboard/_widget.py     the setting, its checks, the warning
src/cuttingboard/static/        the menu, the chips, what is drawn, colours
docs/development/design.md      the setting and the payload, before the code
README.md
```

No new dependency. This file is removed before the branch merges; `design.md` keeps the lasting parts.
