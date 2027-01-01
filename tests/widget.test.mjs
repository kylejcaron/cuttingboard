import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  assignSlot,
  buildView,
  deoverlap,
  evaluate,
  fitLabels,
  formulaText,
  formatGiven,
  formatValue,
  isReady,
  logTicks,
  niceTicks,
  placeLineLabels,
  repairSlots,
  selection,
  smooth,
  timeTicks,
} from "../src/cuttingboard/static/widget.js";

const slots = (lines, rows, columns) => ({ lines, rows, columns });

test("a tree is calculated per date, with gaps for missing parts and division by zero", () => {
  const rows = [
    [["/", "a", "b"], { a: [1, null, 1], b: [2, 2, 0] }, [0.5, null, null]],
    [["*", ["-", "a", "b"], 100], { a: [3, 5], b: [1, null] }, [200, null]],
    [["+", ["-", 0, "a"], 1.5], { a: [1, -2] }, [0.5, 3.5]],
    ["a", { a: [4, null] }, [4, null]],
  ];
  for (const [tree, columns, expected] of rows) assert.deepEqual(evaluate(tree, columns), expected);
});

test("smoothing", () => {
  const rows = [
    ["rolling", 2, [1, 3, null, 5, 7], [null, 2, null, null, 6]],
    ["ewm", 3, [2, 4, null, 8], [2, 3, null, 5.5]],
  ];
  for (const [method, window, values, expected] of rows) assert.deepEqual(smooth(values, method, window), expected);
});

test("the selected periods are those overlapping the date range", () => {
  const days = ["2026-06-01", "2026-06-02", "2026-06-03"];
  const weeks = ["2026-06-01", "2026-06-08", "2026-06-15", "2026-06-22"];
  const weekEnds = ["2026-06-07", "2026-06-14", "2026-06-21", "2026-06-28"];
  const months = ["2026-05-01", "2026-06-01", "2026-07-01"];
  const monthEnds = ["2026-05-31", "2026-06-30", "2026-07-31"];
  const rows = [
    // [first days, last days, range, first and last index]
    [weeks, weekEnds, ["2026-06-03", "2026-06-20"], [0, 2]],
    [months, monthEnds, ["2026-06-01", "2026-06-30"], [1, 1]],
    [days, days, ["2026-06-02", "2026-06-02"], [1, 1]],
    [days, days, ["2026-07-01", "2026-07-05"], [0, 2]],
    [days, days, [], [0, 2]],
  ];
  for (const [dates, ends, range, expected] of rows) {
    assert.deepEqual(selection(dates, ends, range), expected, JSON.stringify(range));
  }
});

test("a formula is shown with labels, and signs inside a name are left alone", () => {
  const labels = { a: "A", "orders.count": "Orders" };
  const rows = [
    ["a / b * 2", "A ÷ b × 2"],
    ["`a/b` - a", "a/b - A"],
    ["`orders.count` / `Revenue ($)`", "Orders ÷ Revenue ($)"],
  ];
  for (const [formula, text] of rows) assert.equal(formulaText(formula, (column) => labels[column]), text);
});

test("ticks and label spacing", () => {
  assert.deepEqual(niceTicks(0, 100), [0, 50, 100]);
  assert.deepEqual(logTicks(1, 50), [1, 2, 5, 10, 20, 50]);
  assert.deepEqual(logTicks(1, 100), [1, 10, 100]);
  assert.deepEqual(deoverlap([100, 98, 20], 105), [105, 90, 20]);
});

test("a reference value is shown as it was given", () => {
  const rows = [
    [25.5, "number", "25.5"],
    [0.035, "percent", "3.5%"],
    [0.0325, "percent", "3.25%"],
    [-12500, "currency", "-$12.5k"],
    [0, "number", "0"],
  ];
  for (const [value, format, shown] of rows) assert.equal(formatGiven(value, format), shown, `${value} ${format}`);
});

test("a value is shown short, and never as zero when it is not", () => {
  const rows = [
    // [value, format, shown]
    [0, "number", "0"],
    [-5.6e-17, "number", "0"],
    [0.00004, "percent", "0.004%"],
    [0.0006, "percent", "0.1%"],
    [0, "percent", "0.0%"],
    [0.004, "number", "0.004"],
    [0.0044, "number", "0.0044"],
    [0.05, "number", "0.05"],
    [-0.04, "number", "-0.04"],
    [1.25, "number", "1.3"],
    [999.6, "number", "1.0k"],
    [999960, "number", "1.0M"],
    [-2.5e12, "number", "-2.5T"],
    [0.004, "currency", "$0.004"],
    [0.05, "currency", "$0.05"],
    [999.999, "currency", "$1.0k"],
    [999960000, "currency", "$1.0B"],
  ];
  for (const [value, format, shown] of rows) assert.equal(formatValue(value, format), shown, `${value} ${format}`);
});

test("end labels that do not all fit: focused lines first, then coloured ones, in their order", () => {
  const gray = { name: "gray" };
  const a = { name: "a", colored: true };
  const b = { name: "b", colored: true };
  const focused = { name: "f", colored: true, focused: true };
  const ends = [gray, a, b, focused].map((line) => ({ line }));
  const rows = [
    // [pixels from the first label's centre to the last's, names kept]
    [45, ["gray", "a", "b", "f"]],
    [44, ["a", "b", "f"]],
    [15, ["a", "f"]],
    [0, ["f"]],
  ];
  for (const [room, names] of rows) {
    assert.deepEqual(fitLabels(ends, room).map((end) => end.line.name), names, String(room));
  }
});

test("a single period is labelled, whatever its weekday", () => {
  const wednesday = Date.parse("2026-06-03");
  const rows = [
    ["day", "3 Jun 2026"],
    ["month", "Jun 2026"],
  ];
  for (const [grain, text] of rows) {
    const ticks = timeTicks(wednesday, wednesday, () => 40, 600, grain);
    assert.deepEqual(ticks.map((tick) => [tick.x, tick.text]), [[40, text]]);
  }
});

test("a few months are marked by month at month grain", () => {
  const [first, last] = ["2026-01-01", "2026-03-01"].map((day) => Date.parse(day));
  const ticks = timeTicks(first, last, (time) => time, 10, "month");
  assert.deepEqual(ticks.map((tick) => tick.text), ["Jan 2026", "Feb", "Mar"]);
});

test("every slot case repairs to the layout Python accepts", () => {
  const cases = JSON.parse(readFileSync(new URL("slot_cases.json", import.meta.url)));
  const empty = slots("", "", "");
  const names = ["platform", "market", "channel"];
  for (const { measures, slots: given, repaired = given } of cases) {
    const actual = repairSlots({ ...empty, ...given }, measures, names);
    assert.deepEqual(actual, { ...empty, ...repaired }, JSON.stringify({ measures, given }));
  }
});

test("a pick swaps, moves or drops what no longer fits", () => {
  const names = ["platform", "market", "channel"];
  const rows = [
    // [slots before, slot, item, measure count, slots after]
    [slots("platform", "market", ""), "lines", "market", 1, slots("market", "platform", "")],
    [slots("", "platform", "measures"), "columns", "market", 2, slots("market", "platform", "measures")],
    [slots("platform", "market", ""), "columns", "channel", 1, slots("platform", "market", "")],
    [slots("", "measures", ""), "lines", "platform", 1, slots("platform", "", "")],
  ];
  for (const [before, slot, item, count, after] of rows) {
    assert.deepEqual(assignSlot(before, slot, item, count, names), after);
  }
});

const measure = (name, tree, components) => ({
  name,
  label: name,
  formula: null,
  tree,
  components,
  format: "number",
  is_metric: true,
});

const spec = {
  measures: [
    measure("orders", "orders", ["orders"]),
    measure("rate", ["/", "orders", "sessions"], ["orders", "sessions"]),
  ],
  breakouts: [
    { name: "platform", label: "Platform", values: ["ios", "android"] },
    { name: "market", label: "Market", values: ["US", "CA"] },
  ],
  grains: { day: [7, 28] },
  dates: ["2026-06-01", "2026-06-02"],
};

const series = (key, orders, sessions) => ({ key, values: { orders, sessions } });

const data = {
  by: ["platform", "market"],
  columns: ["orders", "sessions"],
  grains: {
    day: {
      dates: ["2026-06-01", "2026-06-02"],
      ends: ["2026-06-01", "2026-06-02"],
      whole: [true, true],
      series: [
        series([null, null], [12, 16], [50, 80]),
        series(["ios", null], [4, 6], [20, 30]),
        series(["android", null], [8, 10], [30, 50]),
        series([null, "US"], [4, 8], [20, 40]),
        series([null, "CA"], [8, 8], [30, 40]),
        series(["ios", "US"], [1, 2], [10, 10]),
        series(["ios", "CA"], [3, 4], [10, 20]),
        series(["android", "US"], [3, 6], [10, 30]),
        series(["android", "CA"], [5, 4], [20, 20]),
      ],
    },
  },
};

const state = {
  measures: ["orders", "rate"],
  ...slots("platform", "market", "measures"),
  grain: "day",
  smooth: false,
  smooth_method: "rolling",
  smooth_window: 7,
  share: true,
  shared_y: true,
  log_scale: false,
  include_zero: false,
  focus: ["ios"],
  vlines: {},
  hlines: {},
};

test("a view of two breakouts: shares, a ratio's total, focus and the shared axis", () => {
  const { panels } = buildView(spec, data, state, [0, 1]);
  const drawn = panels.map((panel) => panel.lines.map((line) => [line.name, line.values, Boolean(line.colored)]));
  assert.deepEqual(drawn, [
    // US orders, as shares of US; the unfocused line is gray and underneath
    [["android", [0.75, 0.75], false], ["ios", [0.25, 0.25], true]],
    // US rate: a ratio is not shared, and has its own total
    [["Total", [0.2, 0.2], false], ["android", [0.3, 0.2], false], ["ios", [0.1, 0.2], true]],
    [["android", [0.625, 0.5], false], ["ios", [0.375, 0.5], true]],
    [["Total", [8 / 30, 0.2], false], ["android", [0.25, 0.2], false], ["ios", [0.3, 0.2], true]],
  ]);
  const [usOrders, , caOrders] = panels;
  assert.deepEqual(caOrders.domain, usOrders.domain);
  assert.ok(usOrders.domain[0] < 0.25 && usOrders.domain[1] > 0.75);
});

// The sums of a table with no breakout, and the settings that draw its orders.
const days = (count) => Array.from({ length: count }, (_, i) => `2026-06-${String(i + 1).padStart(2, "0")}`);
const sumsOf = (values, grain = "day", periods = {}) => {
  const dates = days(Object.values(values)[0].length);
  const whole = dates.map(() => true);
  return {
    by: [],
    columns: Object.keys(values),
    grains: { [grain]: { dates, ends: dates, whole, series: [{ key: [], values }], ...periods } },
  };
};
const plain = { ...state, measures: ["orders"], ...slots("", "", ""), share: false, focus: [] };
const threeWeeks = {
  dates: ["2026-05-25", "2026-06-01", "2026-06-08"],
  ends: ["2026-05-31", "2026-06-07", "2026-06-14"],
};

test("incomplete periods are left out of the drawing and the smoothing until asked for", () => {
  const weeks = sumsOf({ orders: [2, 7, 5] }, "week", { ...threeWeeks, whole: [false, true, true] });
  const drawn = [
    [false, [7, 5], [null, 6], [false, false]],
    [true, [2, 7], [null, 4.5], [true, false]],
  ];
  for (const [include_incomplete, values, smoothed, incomplete] of drawn) {
    const settings = { ...plain, grain: "week", smooth: true, smooth_window: 2, include_incomplete };
    const view = buildView(spec, weeks, settings, [0, 1]);
    const [line] = view.panels[0].lines;
    assert.deepEqual([line.values, line.smoothed, view.incomplete], [values, smoothed, incomplete]);
  }
});

test("a smoothed line stays inside the axis when the range starts after a spike", () => {
  const smoothed = { ...plain, smooth: true, smooth_window: 2 };
  const [panel] = buildView(spec, sumsOf({ orders: [100, 2, 2] }), smoothed, [1, 2]).panels;
  assert.deepEqual(panel.lines[0].smoothed, [51, 2]);
  assert.ok(panel.domain[1] > 51, String(panel.domain));
});

test("a smoothed ratio is the ratio of the smoothed parts", () => {
  const sums = sumsOf({ orders: [1, 9], sessions: [10, 30] });
  const smoothed = { ...plain, measures: ["rate"], smooth: true, smooth_window: 2 };
  const [line] = buildView(spec, sums, smoothed, [0, 1]).panels[0].lines;
  // The ratios are 0.1 and 0.3, whose mean is 0.2; the mean parts are 5 and 20.
  assert.deepEqual(line.smoothed, [null, 0.25]);
});

test("a flat series with float noise gets a finite axis", () => {
  const flat = sumsOf({ orders: days(21).map(() => 1.1) });
  for (const log_scale of [false, true]) {
    const [panel] = buildView(spec, flat, { ...plain, smooth: true, log_scale }, [0, 20]).panels;
    const [lo, hi] = panel.domain;
    assert.ok(lo < 1.09 && hi > 1.11 && Number.isFinite(hi - lo), String(panel.domain));
    assert.ok(panel.ticks.length >= 1 && panel.ticks.length <= 5, String(panel.ticks));
  }
});

test("only values with sums are drawn", () => {
  const { day } = data.grains;
  const kept = day.series.filter(({ key }) => !key.includes("android") && !key.includes("CA"));
  const filtered = { ...data, grains: { day: { ...day, series: kept } } };
  const settings = { ...state, measures: ["orders"], columns: "", focus: ["android"] };
  const { panels, legend, focus } = buildView(spec, filtered, settings, [0, 1]);
  assert.deepEqual(
    panels.map((panel) => [panel.rowKey.value, panel.lines.map((line) => [line.name, line.colored])]),
    [["US", [["ios", true]]]],
  );
  assert.deepEqual(legend, [{ value: "ios", color: "var(--cb-c1)" }]);
  assert.deepEqual(focus, []);
});

test("small values take the colours left free", () => {
  const values = Array.from({ length: 8 }, (_, i) => `v${i + 1}`);
  const eight = { ...spec, breakouts: [{ name: "x", label: "X", values }] };
  const rows = [
    // [values with sums, their colours]
    [["v2", "v7", "v8"], ["--cb-c2", "--cb-c1", "--cb-c3"]],
    [values, ["--cb-c1", "--cb-c2", "--cb-c3", "--cb-c4", "--cb-c5", "--cb-c6", null, null]],
  ];
  for (const [sent, colors] of rows) {
    const sums = sumsOf({ orders: [1] });
    sums.by = ["x"];
    sums.grains.day.series = [null, ...sent].map((value) => ({ key: [value], values: { orders: [1] } }));
    const { legend } = buildView(eight, sums, { ...plain, lines: "x" }, [0, 0]);
    // Past the six colours, a value is gray.
    assert.deepEqual(legend, sent.map((value, i) => ({ value, color: colors[i] ? `var(${colors[i]})` : "#8a8a8a" })));
  }
});

test("values containing a separator stay separate lines", () => {
  const odd = {
    ...spec,
    breakouts: [
      { name: "x", label: "X", values: ["a|b", "a"] },
      { name: "y", label: "Y", values: ["c", "b|c"] },
    ],
  };
  const sums = {
    by: ["x", "y"],
    columns: ["orders"],
    grains: {
      day: {
        dates: data.grains.day.dates,
        ends: data.grains.day.ends,
        whole: [true, true],
        series: [
          { key: [null, null], values: { orders: [4, 6] } },
          { key: ["a|b", "c"], values: { orders: [1, 2] } },
          { key: ["a", "b|c"], values: { orders: [3, 4] } },
        ],
      },
    },
  };
  const view = buildView(odd, sums, { ...state, measures: ["orders"], ...slots("x", "y", ""), share: false, focus: [] }, [0, 1]);
  assert.deepEqual(
    view.panels.map((panel) => panel.lines.map((line) => [line.name, line.values])),
    [[["a|b", [1, 2]]], [["a", [3, 4]]]],
  );
});

test("a horizontal line stretches the axis, and a log axis drops values it cannot show", () => {
  const sums = sumsOf({ orders: [1, 2] });
  const lined = { ...plain, hlines: { orders: { 10: "Cap", 0: "Floor" } } };
  const [linear] = buildView(spec, sums, lined, [0, 1]).panels;
  assert.deepEqual(linear.hlines, [{ value: 0, label: "Floor" }, { value: 10, label: "Cap" }]);
  assert.ok(linear.domain[1] > 10, String(linear.domain));
  const [log] = buildView(spec, sums, { ...lined, log_scale: true }, [0, 1]).panels;
  assert.deepEqual(log.hlines, [{ value: 10, label: "Cap" }]);
});

test("a shared measure has no horizontal line, since its line is a share of the total", () => {
  const hlines = { orders: { 0.5: "Half" }, rate: { 0.2: "Target" } };
  const { panels } = buildView(spec, data, { ...state, hlines }, [0, 1]);
  assert.deepEqual(
    panels.map((panel) => [panel.measure.name, panel.hlines.map(({ value }) => value)]),
    [
      ["orders", []],
      ["rate", [0.2]],
      ["orders", []],
      ["rate", [0.2]],
    ],
  );
});

test("a vertical line is drawn within the drawn periods, in date order", () => {
  const weeks = sumsOf({ orders: [2, 7, 5] }, "week", { ...threeWeeks, whole: [true, true, false] });
  const vlines = {
    "2026-06-20": "After",
    "2026-06-05": "Mid",
    "2026-05-20": "Before",
    "2026-05-28": "Early",
    "2026-06-10": "Partial week",
  };
  const drawn = (include_incomplete) =>
    buildView(spec, weeks, { ...plain, grain: "week", vlines, include_incomplete }, [0, 2]).vlines.map(({ label }) => label);
  assert.deepEqual(drawn(false), ["Early", "Mid"]);
  assert.deepEqual(drawn(true), ["Early", "Mid", "Partial week"]);
});

test("vertical line labels flip left at the right edge and stack only when they overlap", () => {
  const placed = placeLineLabels(
    [
      { x: 10, label: "Launch" },
      { x: 30, label: "Sale" },
      { x: 200, label: "Checkout release" },
      { x: 190, label: "" },
    ],
    220,
  );
  assert.deepEqual(
    placed.slice(0, 3).map(({ row, anchor, textX }) => [row, anchor, textX]),
    [
      [1, "start", 14],
      [0, "start", 34],
      [0, "end", 196],
    ],
  );
  assert.deepEqual(placed[3], { x: 190, label: "" });
  // Too long for either side of its line in a narrow chart: kept inside it.
  const [narrow] = placeLineLabels([{ x: 80, label: "Checkout release" }], 180);
  const end = narrow.textX + 16 * 6.8;
  assert.ok(narrow.anchor === "start" && narrow.textX >= 0 && end <= 180.001, JSON.stringify(narrow));
});

test("data is ready only for the placed breakouts, the ticked measures' columns and the filters", () => {
  const sent = (by, filters = {}) => ({ by, columns: ["orders"], filters });
  const byPlatform = sent(["platform"]);
  const filtered = sent(["platform"], { market: ["US"] });
  const onLines = slots("platform", "", "");
  const rows = [
    // [sums sent, measures, slots, filters, ready]
    [byPlatform, ["orders"], onLines, {}, true],
    [byPlatform, ["orders"], slots("platform", "market", ""), {}, false],
    [byPlatform, ["orders"], slots("", "", ""), {}, false],
    [byPlatform, ["orders"], slots("market", "", ""), {}, false],
    [byPlatform, ["rate"], onLines, {}, false],
    [sent(["platform", "market"]), ["orders"], slots("market", "platform", ""), {}, true],
    [filtered, ["orders"], onLines, { market: ["US"] }, true],
    [filtered, ["orders"], onLines, {}, false],
    [filtered, ["orders"], onLines, { market: { exclude: ["US"] } }, false],
    // A value ticked again goes to the end of its list.
    [sent(["platform"], { market: ["US", "UK"] }), ["orders"], onLines, { market: ["UK", "US"] }, true],
    [sent(["platform"], { market: { exclude: ["US", "UK"] } }), ["orders"], onLines, { market: { exclude: ["UK", "US"] } }, true],
    // A static export sorts the keys.
    [sent(["platform"], { market: ["US"], channel: ["ads"] }), ["orders"], onLines, { channel: ["ads"], market: ["US"] }, true],
  ];
  for (const [data, measures, placed, filters, expected] of rows) {
    const settings = { measures, ...placed, filters };
    assert.equal(isReady(data, spec, settings), expected, JSON.stringify({ data, settings }));
  }
});
