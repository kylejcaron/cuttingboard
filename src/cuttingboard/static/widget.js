// cuttingboard: a time series dashboard widget. Lines only, direct labels, small multiples.
//
// `_spec` says what is on offer and never changes. `_data` holds the sums for the breakouts in the
// slots. Every value from either is shown as a text node or an attribute, never as markup or code.

// ---------------------------------------------------------------- pure functions

// The colours themselves are in widget.css, with one shade for each theme.
const PALETTE = [1, 2, 3, 4, 5, 6].map((n) => `var(--cb-c${n})`);
const GRAY = "#8a8a8a";
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const DAYS = "Sun Mon Tue Wed Thu Fri Sat".split(" ");
const DAY_MS = 86400000;
const GRAIN_WORDS = { day: "Day", week: "Week", month: "Month" };
const SLOTS = ["lines", "rows", "columns"];
const SLOT_NAMES = { lines: "Lines", rows: "Rows", columns: "Columns" };
const SEARCH_FROM = 10; // a filter's list with more values than this has a search box

function smooth(values, kind, window) {
  if (kind === "rolling") {
    return values.map((_, i) => {
      if (i < window - 1) return null;
      let sum = 0;
      for (let j = i - window + 1; j <= i; j++) {
        if (values[j] == null) return null;
        sum += values[j];
      }
      return sum / window;
    });
  }
  // Otherwise "ewm".
  const alpha = 2 / (window + 1);
  let mean = null;
  return values.map((v) => {
    if (v == null) return null;
    mean = mean == null ? v : alpha * v + (1 - alpha) * mean;
    return mean;
  });
}

const finite = (v) => (Number.isFinite(v) ? v : null);

const OPERATORS = {
  "+": (a, b) => a + b,
  "-": (a, b) => a - b,
  "*": (a, b) => a * b,
  "/": (a, b) => a / b,
};

// The series of a metric's tree: a column name, a number, or `[operator, left, right]`.
// `columns` maps each column name in the tree to its array.
function evaluate(tree, columns) {
  // The value of a node at date `i`; a missing part or a division by zero is a gap.
  const at = (node, i) => {
    if (typeof node === "number") return node;
    if (typeof node === "string") return columns[node][i];
    const [operator, left, right] = node;
    const x = at(left, i);
    const y = at(right, i);
    return x == null || y == null ? null : finite(OPERATORS[operator](x, y));
  };
  return Array.from(Object.values(columns)[0], (_, i) => at(tree, i));
}

// 3-5 ticks inside [lo, hi] with steps of 1, 2 or 5 times a power of ten.
function niceTicks(lo, hi) {
  const ticksFor = (step) => {
    const ticks = [];
    for (let k = Math.ceil(lo / step); k * step <= hi; k++) ticks.push(k * step);
    return ticks;
  };
  let power = 10 ** Math.floor(Math.log10((hi - lo) / 10));
  let previous = [];
  for (;;) {
    for (const m of [1, 2, 5]) {
      const ticks = ticksFor(m * power);
      if (ticks.length <= 5) return ticks.length >= 3 ? ticks : previous;
      previous = ticks;
    }
    power *= 10;
  }
}

const UNITS = [[1, ""], [1e3, "k"], [1e6, "M"], [1e9, "B"], [1e12, "T"]];

const unitOf = (v) => UNITS.findLast(([unit]) => Math.abs(v) >= unit) ?? UNITS[0];

function formatValue(v, format) {
  if (v == null) return "–";
  if (Math.abs(v) < 1e-12) v = 0; // what is left of a difference that is really zero
  // A small value is shown with two significant digits, so that it does not read as zero.
  const twoDigits = (n) => n.toLocaleString("en-US", { maximumSignificantDigits: 2 });
  if (format === "percent") {
    const p = v * 100;
    return (p !== 0 && Math.abs(p) < 0.05 ? twoDigits(p) : p.toFixed(1)) + "%";
  }
  const sign = v < 0 ? "-" : "";
  const money = format === "currency" ? "$" : "";
  const a = Math.abs(v);
  if (a > 0 && a < (money ? 0.01 : 1)) return sign + money + twoDigits(a);
  // The first unit that the value, once rounded, stays under 1000 of: 999,960 is 1.0M.
  for (const [unit, suffix] of UNITS) {
    const digits = unit > 1 ? 1 : money ? 2 : a < 10 && !Number.isInteger(a) ? 1 : 0;
    const text = (a / unit).toFixed(digits);
    if (Number(text) < 1000 || suffix === "T") return sign + money + text + suffix;
  }
}

// A value the author gave: as it was written, not rounded as a measured one is.
function formatGiven(v, format) {
  const exact = (n) => String(Number(n.toPrecision(6)));
  if (format === "percent") return exact(v * 100) + "%";
  const [unit, suffix] = unitOf(v);
  return (v < 0 ? "-" : "") + (format === "currency" ? "$" : "") + exact(Math.abs(v) / unit) + suffix;
}

// Tick labels take as many decimals as the step needs.
function formatTick(v, format, step) {
  const decimals = (s) => Math.max(0, -Math.floor(Math.log10(s) + 1e-9));
  if (format === "percent") return (v * 100).toFixed(decimals(step * 100)) + "%";
  const sign = v < 0 ? "-" : "";
  const money = format === "currency" ? "$" : "";
  const [unit, suffix] = unitOf(v);
  const digits = money && unit === 1 ? Math.max(2, decimals(step)) : decimals(step / unit);
  return sign + money + (Math.abs(v) / unit).toFixed(digits) + suffix;
}

// Push label positions apart, keeping the stack above `bottom`. Returns them in input order.
function deoverlap(ys, bottom, gap = 15) {
  const order = ys.map((_, i) => i).sort((a, b) => ys[a] - ys[b]);
  const out = ys.slice();
  let min = -Infinity;
  for (const i of order) {
    out[i] = Math.max(out[i], min);
    min = out[i] + gap;
  }
  let max = bottom;
  for (const i of order.reverse()) {
    out[i] = Math.min(out[i], max);
    max = out[i] - gap;
  }
  return out;
}

// The labels to keep when not all fit, `gap` pixels apart, in `room` pixels between the first and last
// centre: focused lines first, then coloured ones, in their order.
function fitLabels(ends, room, gap = 15) {
  const most = Math.floor(room / gap) + 1;
  if (ends.length <= most) return ends;
  const rank = ({ line }) => (line.focused ? 0 : line.colored ? 1 : 2);
  const kept = new Set([...ends].sort((a, b) => rank(a) - rank(b)).slice(0, most));
  return ends.filter((end) => kept.has(end));
}

// The one place that maps a value to a pixel; null for values that cannot be drawn.
function yScale([lo, hi], [top, bottom], log) {
  const f = log ? Math.log10 : (v) => v;
  return (v) =>
    v == null || (log && v <= 0) ? null : bottom - ((f(v) - f(lo)) / (f(hi) - f(lo))) * (bottom - top);
}

// SVG path data for a series, broken at gaps; `x` maps an index and `y` a value to a pixel.
// `start` is added after the first point of each stretch.
function pathData(values, x, y, start = "") {
  let d = "";
  let pen = "M";
  values.forEach((v, i) => {
    const py = y(v);
    if (py == null) {
      pen = "M";
      return;
    }
    d += `${pen}${x(i).toFixed(1)},${py.toFixed(1)}`;
    if (pen === "M") d += start;
    pen = "L";
  });
  return d;
}

// 1, 2, 5 × 10ⁿ inside a positive domain; only powers of ten if that is more than 6.
function logTicks(lo, hi) {
  const ticks = [];
  for (let n = Math.floor(Math.log10(lo)); n <= Math.log10(hi); n++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** n;
      if (v >= lo && v <= hi) ticks.push({ v, m });
    }
  }
  return (ticks.length > 6 ? ticks.filter((t) => t.m === 1) : ticks).map((t) => t.v);
}

// ---------------------------------------------------------------- slots

const isBreakout = (item) => item !== "" && item !== "measures";

// A valid `{lines, rows, columns}` from any state.
function repairSlots(slots, measureCount, breakoutNames) {
  const out = { lines: "", rows: "", columns: "" };
  // At most two breakouts, each once; earlier slots win.
  const placed = [];
  for (const slot of SLOTS) {
    const item = slots[slot];
    if (item === "measures") {
      if (slot !== "lines" && measureCount > 1) out[slot] = item;
    } else if (breakoutNames.includes(item) && !placed.includes(item) && placed.length < 2) {
      out[slot] = item;
      placed.push(item);
    }
  }
  if (measureCount <= 1) return out;
  // Several measures sit in exactly one of rows and columns.
  if (out.rows === "measures") {
    if (out.columns === "measures") out.columns = "";
  } else if (out.columns !== "measures") {
    if (!out.rows) out.rows = "measures";
    else {
      if (out.columns) out.lines = out.columns;
      out.columns = "measures";
    }
  }
  return out;
}

// The slots after the user picks `item` for `slot`; an item from another slot swaps places.
function assignSlot(slots, slot, item, measureCount, breakoutNames) {
  const previous = slots[slot];
  const from = item && SLOTS.find((other) => other !== slot && slots[other] === item);
  const next = { ...slots, [slot]: item };
  if (from) next[from] = from === "lines" && previous === "measures" ? "" : previous;
  return repairSlots(next, measureCount, breakoutNames);
}

// The breakout that gives series their colour: the one on lines, else the only one placed.
function colouredBreakout(slots) {
  const placed = SLOTS.map((slot) => slots[slot]).filter(isBreakout);
  return slots.lines || (placed.length === 1 ? placed[0] : "");
}

// ---------------------------------------------------------------- formatting and ranges

function formatDate(iso, grain = "day", weekday = false) {
  const d = new Date(iso);
  const month = `${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
  if (grain === "month") return month;
  const text = `${d.getUTCDate()} ${month}`;
  if (grain === "week") return `Week of ${text}`;
  return weekday ? `${DAYS[d.getUTCDay()]} ${text}` : text;
}

// `mean` names the plain method where no "Rolling mean" tick stands beside it.
function smoothingText(method, periods, grain, mean = "") {
  return `${periods}-${grain} ${method === "ewm" ? "EWM" : mean}`.trimEnd();
}

// First and last index of the periods that have a day inside `range`; everything if `range` is empty
// or no period does. `dates` and `ends` hold the first and last day of each period.
function selection(dates, ends, [start, end]) {
  const from = ends.findIndex((d) => d >= start);
  const to = dates.findLastIndex((d) => d <= end);
  return from >= 0 && to >= from ? [from, to] : [0, dates.length - 1];
}

// "A", "A and B" or "A + N more".
function listLabel([a, b, ...rest]) {
  if (rest.length) return `${a.label} + ${rest.length + 1} more`;
  return b ? `${a.label} and ${b.label}` : a.label;
}

// A filter's values in a few words: "US and UK", "not email", "US + 3 more".
function filterWords(filter) {
  const not = Array.isArray(filter) ? "" : "not ";
  return not + listLabel(pickedValues(filter).map((value) => ({ label: value })));
}

// A formula as a reader sees it: columns by their labels, and ÷ and × for the signs.
function formulaText(formula, labelOf) {
  return formula.replace(/`([^`]+)`|\b[A-Za-z_]\w*|[*/]/g, (found, quoted) => {
    if (found === "/") return "÷";
    if (found === "*") return "×";
    const column = quoted ?? found;
    return labelOf(column) ?? column;
  });
}

// A measure that is one column as it is adds up, so it can be a share; a formula cannot.
const isAdditive = (measure) => typeof measure.tree === "string";

// ---------------------------------------------------------------- DOM helpers

function fill(node, attrs, children) {
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

const h = (tag, attrs = {}, ...children) => fill(document.createElement(tag), attrs, children);
const s = (tag, attrs = {}, ...children) =>
  fill(document.createElementNS("http://www.w3.org/2000/svg", tag), attrs, children);

// ---------------------------------------------------------------- what to draw

// What follows from the settings alone, without any sums: the slots and the measures.
function layoutOf(spec, state) {
  const slots = { lines: state.lines, rows: state.rows, columns: state.columns };
  const breakoutByName = new Map(spec.breakouts.map((b) => [b.name, b]));
  const placed = SLOTS.map((slot) => breakoutByName.get(slots[slot])).filter(Boolean);
  const coloured = breakoutByName.get(colouredBreakout(slots));
  const rowBreakout = breakoutByName.get(slots.rows);
  const columnBreakout = breakoutByName.get(slots.columns);
  // Two breakouts across the grid leave no total to take a share of.
  const canShare = placed.length > 0 && !(rowBreakout && columnBreakout);

  const measures = state.measures
    .map((name) => spec.measures.find((m) => m.name === name))
    .map((m) => {
      const additive = isAdditive(m);
      const shared = Boolean(state.share && canShare && additive);
      return { ...m, additive, shared, shownFormat: shared ? "percent" : m.format };
    });

  return {
    slots,
    breakoutByName,
    placed,
    coloured,
    measures,
    canShare,
    faceted: Boolean(rowBreakout || columnBreakout),
  };
}

// The filter on a breakout, if there is one. A name such as "constructor" is also one that every
// object has, so only a key of its own counts.
const filterOf = (filters, name) => (Object.hasOwn(filters, name) ? filters[name] : undefined);

// The values of one filter, none without one.
const pickedValues = (filter = []) => (Array.isArray(filter) ? filter : filter.exclude);

// The same text for the same filters, in any order of their breakouts and values: a static export
// sorts keys, and a value ticked again goes to the end of its list.
const filtersText = (filters) =>
  JSON.stringify(
    Object.keys(filters)
      .sort()
      .map((name) => [name, Array.isArray(filters[name]), [...pickedValues(filters[name])].sort()]),
  );

// Whether `_data` holds what the settings ask for: the placed breakouts, the measures' columns and the filters.
function isReady(data, spec, state) {
  const by = spec.breakouts.filter((b) => SLOTS.some((slot) => state[slot] === b.name));
  const columns = new Set(data.columns);
  return (
    by.length === data.by.length &&
    by.every((b, i) => b.name === data.by[i]) &&
    filtersText(data.filters) === filtersText(state.filters) &&
    spec.measures.every((m) => !state.measures.includes(m.name) || m.components.every((c) => columns.has(c)))
  );
}

// The periods drawn: the complete ones, unless incomplete ones are asked for. `pick` takes their
// values out of a list with one for each period of the grain.
function drawnPeriods(grain, includeIncomplete) {
  const pick = (list) => list.filter((_, i) => includeIncomplete || grain.whole[i]);
  return { pick, dates: pick(grain.dates), ends: pick(grain.ends) };
}

// Everything that is drawn: the layout, the series and the grid of panels. `data` must be ready.
function buildView(spec, data, state, [from, to]) {
  const layout = layoutOf(spec, state);
  const { slots, breakoutByName, placed, coloured, measures } = layout;
  const grain = data.grains[state.grain];
  const { pick, dates, ends } = drawnPeriods(grain, state.include_incomplete);
  // Smoothing and the other transforms run on the drawn periods; only then is it cut to the selection.
  const series = new Map(
    grain.series.map(({ key, values }) => [
      JSON.stringify(key),
      Object.fromEntries(Object.entries(values).map(([name, ys]) => [name, pick(ys)])),
    ]),
  );
  const cut = (ys) => ys.slice(from, to + 1);
  const lineBreakout = breakoutByName.get(slots.lines);

  // Only values with sums are drawn: a filter can leave some of a breakout's values without any.
  const present = new Map(
    data.by.map((name, i) => {
      const found = new Set(grain.series.map(({ key }) => key[i]));
      return [name, breakoutByName.get(name).values.filter((value) => found.has(value))];
    }),
  );
  // The six largest values keep their colours; the others take the colours left free, in order.
  const shown = coloured ? present.get(coloured.name) : [];
  const own = (value) => PALETTE[coloured.values.indexOf(value)];
  const taken = new Set(shown.map(own));
  const free = PALETTE.filter((color) => !taken.has(color)).values();
  const legend = shown.map((value) => ({ value, color: own(value) ?? free.next().value ?? GRAY }));
  const colorOf = new Map(legend.map(({ value, color }) => [value, color]));
  const focus = state.focus.filter((value) => colorOf.has(value));

  // Raw columns for a list of fixed breakout values (none, one or two); undefined if absent.
  // A key has one entry per breakout in `data.by`; null means summed over it.
  const rawFor = (fixed) =>
    series.get(JSON.stringify(data.by.map((name) => fixed.find((f) => f.breakout.name === name)?.value ?? null)));
  const cache = new Map();
  const computed = (measure, fixed) => {
    const key = JSON.stringify([measure.name, ...fixed.map((f) => [f.breakout.name, f.value])]);
    if (!cache.has(key)) {
      const raw = rawFor(fixed);
      const own = raw && { values: evaluate(measure.tree, raw) };
      if (own && state.smooth) {
        // Smoothing applies to the parts, so a smoothed ratio is the ratio of smoothed parts.
        const parts = {};
        for (const c of measure.components) parts[c] = smooth(raw[c], state.smooth_method, state.smooth_window);
        own.smoothed = evaluate(measure.tree, parts);
      }
      cache.set(key, own);
    }
    return cache.get(key);
  };

  // One line, cut to the selection, as a share of `totalFixed` if the measure is shared.
  const line = (measure, fixed, totalFixed, attrs) => {
    const own = computed(measure, fixed);
    if (!own) return null;
    const whole = measure.shared ? computed(measure, totalFixed) : null;
    const asShown = (ys, denominator) =>
      cut(
        measure.shared
          ? ys.map((v, i) => (v == null || denominator?.[i] == null ? null : finite(v / denominator[i])))
          : ys,
      );
    return {
      ...attrs,
      values: asShown(own.values, whole?.values),
      smoothed: own.smoothed && asShown(own.smoothed, whole?.smoothed),
    };
  };
  const reference = (measure, fixed) => {
    const own = !measure.additive && computed(measure, fixed);
    if (!own) return [];
    const color = "var(--cb-muted)";
    return [{ name: "Total", color, stroke: color, width: 1.6, values: cut(own.values), reference: true }];
  };

  // `colored` lines get a smoothed companion and point dots; gray and reference lines do not.
  const gray = (series, width) => ({ ...series, stroke: "var(--cb-context)", width });
  const style = (series) => {
    const focused = focus.includes(series.name);
    if (focus.length && !focused) return gray(series, 1.2);
    return { ...series, stroke: series.color, width: focused ? 2.4 : 1.8, focused, colored: true };
  };
  const valueAttrs = (value) => ({ name: value, color: colorOf.get(value), focusable: true });

  const linesOf = (measure, fixed) => {
    if (lineBreakout) {
      const lines = present
        .get(lineBreakout.name)
        .map((value) => line(measure, [...fixed, { breakout: lineBreakout, value }], fixed, valueAttrs(value)))
        .filter(Boolean)
        .map(style);
      // Unfocused first, so focused lines sit on top.
      lines.sort((a, b) => !!a.focused - !!b.focused);
      return [...reference(measure, fixed), ...lines];
    }
    // One breakout across the grid: its own value, over the others when the axis is shared.
    if (placed.length === 1) {
      const [{ breakout, value }] = fixed;
      const main = line(measure, fixed, [], valueAttrs(value));
      const own = main ? [style(main)] : [];
      if (!state.shared_y) return own;
      const behind = present
        .get(breakout.name)
        .filter((other) => other !== value)
        .map((other) => line(measure, [{ breakout, value: other }], [], { name: other, context: true }))
        .filter(Boolean)
        .map((series) => gray({ ...series, color: "var(--cb-context)" }, 1));
      return [...behind, ...reference(measure, []), ...own];
    }
    // Nothing to colour by: one line in the text colour.
    const name = fixed.map((f) => f.value).join(" · ") || "Total";
    const only = line(measure, fixed, [], { name, color: "currentColor" });
    return only ? [style(only)] : [];
  };

  const axis = (slot) => {
    if (slots[slot] === "measures") return measures.map((measure) => ({ measure }));
    const breakout = breakoutByName.get(slots[slot]);
    return breakout ? present.get(breakout.name).map((value) => ({ breakout, value })) : [{}];
  };
  const rowKeys = axis("rows");
  const columnKeys = axis("columns");
  const columns = columnKeys.length;
  // A measure's horizontal lines are its own values, so a share of the total has none, and a log axis
  // cannot show a value of zero or less.
  const hlinesOf = (measure) =>
    measure.shared
      ? []
      : Object.entries(state.hlines[measure.name] ?? {})
          .map(([value, label]) => ({ value: Number(value), label }))
          .filter(({ value }) => !(state.log_scale && value <= 0));
  const panels = rowKeys.flatMap((rowKey) =>
    columnKeys.map((columnKey) => {
      const measure = rowKey.measure ?? columnKey.measure ?? measures[0];
      const fixed = [rowKey, columnKey].filter((key) => key.breakout);
      return {
        measure,
        rowKey,
        columnKey,
        lines: linesOf(measure, fixed),
        hlines: hlinesOf(measure),
        labels: columns === 1,
      };
    }),
  );

  // Y domains cover every line drawn, raw and smoothed: per panel, or per measure with a shared axis.
  // A smoothing window can reach back before the selection, so it can leave the raw values' range.
  const log = state.log_scale;
  const includeZero = state.include_zero;
  const extent = (group) => {
    let lo = Infinity;
    let hi = -Infinity;
    const lines = group.flatMap((panel) => panel.lines);
    const smoothed = lines.filter((line) => line.colored && line.smoothed).map((line) => line.smoothed);
    // A horizontal line is inside the axis, so that it can be seen.
    const refs = group.flatMap((panel) => panel.hlines.map((line) => line.value));
    for (const values of [...lines.map((line) => line.values), ...smoothed, refs]) {
      for (const v of values) {
        if (v == null || (log && v <= 0)) continue;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
    }
    if (lo > hi) return log ? [1, 10] : [0, 1];
    if (includeZero) {
      lo = Math.min(lo, 0);
      hi = Math.max(hi, 0);
    }
    // Float noise is no spread: ticks cannot be placed in a range that narrow.
    const flat = hi - lo <= 1e-9 * Math.max(Math.abs(lo), Math.abs(hi));
    if (log) {
      const pad = flat ? 0.04 : Math.log10(hi / lo) * 0.08;
      return [lo / 10 ** pad, hi * 10 ** pad];
    }
    const pad = (flat ? Math.abs(hi) * 0.08 : (hi - lo) * 0.08) || 1;
    return [lo - pad, hi + pad];
  };
  const groups = state.shared_y
    ? measures.map((measure) => panels.filter((panel) => panel.measure === measure))
    : panels.map((panel) => [panel]);
  for (const group of groups) {
    const domain = extent(group);
    let ticks = log ? logTicks(...domain) : [];
    // Each log tick takes its decimals from its own size; linear ticks share one step.
    const ownStep = ticks.length >= 2;
    if (!ownStep) ticks = niceTicks(...domain);
    const step = ticks[1] - ticks[0];
    const format = group[0].measure.shownFormat;
    const labelled = ticks.map((v) => [v, formatTick(v, format, ownStep ? v : step)]);
    for (const panel of group) Object.assign(panel, { domain, log, includeZero, ticks: labelled });
  }

  // A vertical line is drawn within the drawn periods: from the first one's date to the last one's end.
  const vlines = Object.entries(state.vlines)
    .filter(([day]) => day >= dates[from] && day <= cut(ends).at(-1))
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([day, label]) => ({ day, label }));

  return {
    ...layout,
    legend,
    focus,
    dates: cut(dates),
    incomplete: cut(pick(grain.whole.map((whole) => !whole))),
    sparkline: computed(measures[0], []).values,
    panels,
    vlines,
    columns,
  };
}

// ---------------------------------------------------------------- drawing

function timeTicks(first, last, xAt, dayWidth, grain) {
  // A single period is named whatever its weekday, to the right of its point at the left edge.
  if (first === last) {
    const text = formatDate(first, grain === "month" ? "month" : "day");
    return [{ x: xAt(first), text, anchor: "start" }];
  }
  const ticks = [];
  // Short spans of days or weeks tick on Mondays.
  if (grain !== "month" && last - first <= 70 * DAY_MS) {
    const every = Math.max(1, Math.ceil(48 / (7 * dayWidth)));
    const monday = first + ((8 - new Date(first).getUTCDay()) % 7) * DAY_MS;
    for (let time = monday; time <= last; time += every * 7 * DAY_MS) {
      const d = new Date(time);
      ticks.push({ x: xAt(time), text: `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}` });
    }
    return ticks;
  }
  // Every k-th month, aligned so that January is always one of them.
  const k = [1, 2, 3, 6].find((n) => n * 30 * dayWidth >= 48) ?? 12;
  const start = new Date(first);
  const month = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), 1));
  for (; month.getTime() <= last; month.setUTCMonth(month.getUTCMonth() + 1)) {
    const m = month.getUTCMonth();
    if (month.getTime() < first || m % k !== 0) continue;
    const text = !ticks.length || m === 0 ? `${MONTHS[m]} ${month.getUTCFullYear()}` : MONTHS[m];
    ticks.push({ x: xAt(month.getTime()), text });
  }
  return ticks;
}

// Where the labels of vertical lines go, in rows above the plot. A label takes the lowest row where it
// overlaps no label already there; they are placed from the last back, so that a line rising to its label
// does not cross a later one. A label stands right of its line, or left where it would pass `right`, or
// over it where neither side has room. Returns marks in input order.
function placeLineLabels(marks, right) {
  const rows = [];
  const place = (mark) => {
    if (!mark.label) return mark;
    const width = mark.label.length * 6.8;
    const fits = mark.x + 4 + width <= right;
    const flip = !fits && mark.x - 4 - width >= 0;
    const from = fits ? mark.x + 4 : flip ? mark.x - 4 - width : Math.max(0, right - width);
    const to = from + width;
    let row = rows.findIndex((held) => held.every(([a, b]) => to + 6 <= a || b + 6 <= from));
    if (row < 0) row = rows.push([]) - 1;
    rows[row].push([from, to]);
    return { ...mark, row, anchor: flip ? "end" : "start", textX: flip ? to : from };
  };
  return [...marks].reverse().map(place).reverse();
}

function drawPanel(panel, { times, grain, width, height, left, showX, noName, vlines, topRow, toggleFocus }) {
  const { measure, lines, domain, ticks, log, hlines } = panel;
  // A log chart needs room above its top tick for the word "log".
  const top = log ? 22 : 8;
  const bottom = height - (showX ? 22 : 8);
  const y = yScale(domain, [top, bottom], log);
  const labelled = (panel.labels ? lines.filter((line) => !line.context) : [])
    .map((line) => ({ line, value: line.values.findLast((v) => y(v) != null) }))
    .filter((end) => end.value != null);
  const ends = fitLabels(labelled, bottom - top).map((end) => {
    const formatted = formatValue(end.value, measure.shownFormat);
    return { ...end, text: noName ? formatted : `${end.line.name} ${formatted}` };
  });
  // The right margin fits the longest end label.
  const labelWidth = Math.max(0, ...ends.map((end) => end.text.length)) * 6.8 + 14;
  const right = panel.labels ? Math.min(Math.max(60, labelWidth), width * 0.45) : 14;
  const plotWidth = width - left - right;
  const first = times[0];
  const span = times.at(-1) - first || DAY_MS;
  const xAt = (time) => left + ((time - first) / span) * plotWidth;
  const x = (i) => xAt(times[i]);
  // Labels stand above the top row only, in height added there, so every plot keeps the same size.
  const marks = placeLineLabels(
    vlines.map(({ day, label }) => ({ x: xAt(Math.min(Date.parse(day), times.at(-1))), label: topRow ? label : "" })),
    width,
  );
  const band = 15 * Math.max(0, ...marks.map((mark) => (mark.label ? mark.row + 1 : 0)));
  const svg = s("svg", { width, height: height + band, viewBox: `0 ${-band} ${width} ${height + band}` });

  for (const [v, text] of ticks) {
    svg.append(
      s("line", {
        class: panel.includeZero && v === 0 ? "cb-gridline cb-zeroline" : "cb-gridline",
        x1: left,
        x2: left + plotWidth,
        y1: y(v),
        y2: y(v),
      }),
      s("text", { class: "cb-axis", x: left - 6, y: y(v), "text-anchor": "end", "dominant-baseline": "central" }, text),
    );
  }
  if (log && ticks.length) {
    const [v, text] = ticks.at(-1);
    svg.append(s("text", { class: "cb-axis", x: left - 6 - text.length * 7, y: y(v) - 11 }, "log"));
  }
  if (showX) {
    for (const { x, text, anchor = "middle" } of timeTicks(first, times.at(-1), xAt, (plotWidth * DAY_MS) / span, grain)) {
      svg.append(s("text", { class: "cb-axis", x, y: bottom + 16, "text-anchor": anchor }, text));
    }
  }

  // Reference lines sit over the gridlines and under the data; their labels go over the data.
  for (const mark of marks) {
    const from = mark.label ? -15 * (mark.row + 1) + 2 : top;
    svg.append(s("line", { class: "cb-refline", x1: mark.x, x2: mark.x, y1: from, y2: bottom }));
  }
  for (const { value } of hlines) {
    svg.append(s("line", { class: "cb-refline", x1: left, x2: left + plotWidth, y1: y(value), y2: y(value) }));
  }

  const dot = (i, v, r, line) => s("circle", { cx: x(i), cy: y(v), r, style: `fill: ${line.stroke}` });

  for (const line of lines) {
    const style = `stroke: ${line.stroke}; stroke-width: ${line.width}`;
    // A stroke of no length, so that a value between two gaps is painted as a dot by its round cap.
    const d = pathData(line.values, x, y, "h0");
    svg.append(s("path", { class: "cb-line", d, style, ...(line.reference && { "stroke-dasharray": "1.5 3.5" }) }));
    if (line.colored && times.length <= 40) {
      line.values.forEach((v, i) => {
        if (y(v) != null) svg.append(dot(i, v, 2.5, line));
      });
    }
  }
  // Smoothed lines go above every raw line, each on a background-coloured halo that cuts through them.
  for (const line of lines) {
    if (!line.colored || !line.smoothed) continue;
    // No dot for a lone smoothed value: the halo's would paint over the raw value's.
    const d = pathData(line.smoothed, x, y);
    svg.append(
      s("path", { class: "cb-line cb-halo", d }),
      s("path", { class: "cb-line cb-smoothed", d, style: `stroke: ${line.stroke}` }),
    );
  }

  const refLabel = (x, y, anchor, text) =>
    svg.append(s("text", { class: "cb-reflabel", x, y, "text-anchor": anchor, "dominant-baseline": "central" }, text));
  for (const mark of marks) if (mark.label) refLabel(mark.textX, -15 * mark.row - 7, mark.anchor, mark.label);
  // A horizontal line's label sits just above it, or just below where the top of the plot would clip it.
  const hlineYs = deoverlap(hlines.map(({ value }) => (y(value) - 8 < top + 6 ? y(value) + 9 : y(value) - 8)), bottom);
  hlines.forEach(({ value, label }, n) =>
    refLabel(left + 4, hlineYs[n], "start", `${label} ${formatGiven(value, measure.shownFormat)}`.trim()),
  );

  const ys = deoverlap(ends.map((end) => y(end.value)), bottom);
  ends.forEach(({ line, text }, n) => {
    // Gray lines are too faint as text, so unfocused labels use the muted colour.
    const color = line.stroke === "var(--cb-context)" ? "var(--cb-muted)" : line.stroke;
    const label = s(
      "text",
      {
        x: left + plotWidth + 6,
        y: ys[n],
        "dominant-baseline": "central",
        style: `fill: ${color}; font-weight: ${line.focused ? 700 : 400}`,
      },
      text,
    );
    if (line.focusable) {
      label.classList.add("cb-clickable");
      label.addEventListener("click", () => toggleFocus(line.name));
    }
    svg.append(label);
  });

  const hover = s("g", { class: "cb-hover" });
  svg.append(hover);

  // The date nearest to a pixel position.
  const indexAt = (px) => {
    let best = 0;
    for (let i = 1; i < times.length; i++) {
      if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
    }
    return best;
  };
  const mark = (i) => {
    if (i == null) return hover.replaceChildren();
    const dots = lines.filter((line) => y(line.values[i]) != null).map((line) => dot(i, line.values[i], 3, line));
    hover.replaceChildren(s("line", { class: "cb-rule", x1: x(i), x2: x(i), y1: top, y2: bottom }), ...dots);
  };

  return { svg, indexAt, mark };
}

// `smoothedHeading` is null when smoothing is off; otherwise it heads a second value column.
function tooltipContent(panel, date, i, smoothedHeading) {
  const format = (v) => formatValue(v, panel.measure.shownFormat);
  // The second column appears only if some row has a value for it.
  const heading = panel.lines.some((line) => line.colored && line.smoothed?.[i] != null) ? smoothedHeading : null;
  const row = (line) =>
    h(
      "div",
      { class: line.focused ? "cb-tip-row cb-focused" : "cb-tip-row" },
      h("span", { class: "cb-swatch", style: `background: ${line.color}` }),
      h("span", {}, line.name),
      h("span", { class: "cb-tip-value" }, format(line.values[i])),
      ...(heading
        ? [h("span", { class: "cb-tip-value cb-muted" }, line.colored && line.smoothed ? format(line.smoothed[i]) : "")]
        : []),
    );
  const size = (line) => line.values[i] ?? -Infinity;
  const series = panel.lines.filter((line) => !line.reference).sort((a, b) => size(b) - size(a) || 0);
  const references = panel.lines.filter((line) => line.reference);
  const table = h("div", { class: heading ? "cb-tip-table cb-tip-smoothed" : "cb-tip-table" });
  if (heading) {
    table.append(h("span", { class: "cb-tip-heading cb-muted" }, heading));
  }
  table.append(...[...series, ...references].map(row));
  return [h("div", { class: "cb-tip-date" }, date), table];
}

// ---------------------------------------------------------------- widget

function render({ model, el }) {
  const spec = model.get("_spec");
  const traits = [
    "measures", "lines", "rows", "columns", "grain", "smooth", "smooth_method", "smooth_window",
    "share", "shared_y", "log_scale", "include_zero", "include_incomplete", "focus", "title",
    "subtitle", "date_range", "vlines", "hlines", "show_settings", "filters",
  ];
  const set = (values) => {
    for (const [name, value] of Object.entries(values)) model.set(name, value);
    model.save_changes();
  };
  // The measure that plots one raw column of a formula.
  const partFor = (column) => spec.measures.find((m) => m.tree === column);
  const selected = () => model.get("measures");

  const breakoutByName = new Map(spec.breakouts.map((b) => [b.name, b]));
  const breakoutNames = spec.breakouts.map((b) => b.name);
  const labelOf = (item) => (item === "measures" ? "Measures" : breakoutByName.get(item)?.label);
  const modelSlots = () => Object.fromEntries(SLOTS.map((slot) => [slot, model.get(slot)]));
  // Focus belongs to the breakout that colours the lines, so it goes when that changes.
  const withFocus = (slots) =>
    colouredBreakout(slots) === colouredBreakout(modelSlots()) ? slots : { ...slots, focus: [] };
  const writeSlots = (slots) => {
    if (SLOTS.some((slot) => slots[slot] !== model.get(slot))) set(withFocus(slots));
  };
  const assign = (slots, slot, item) =>
    writeSlots(assignSlot(slots, slot, item, selected().length, breakoutNames));
  // The number of measures decides the slots, so both go in one message.
  const setMeasures = (measures) =>
    set({ measures, ...withFocus(repairSlots(modelSlots(), measures.length, breakoutNames)) });
  const toggleFocus = (value) => {
    // Charts waiting for new sums may still offer values of the breakout that coloured them.
    if (!breakoutByName.get(colouredBreakout(modelSlots()))?.values.includes(value)) return;
    const focus = model.get("focus");
    set({ focus: focus.includes(value) ? focus.filter((v) => v !== value) : [...focus, value] });
  };

  // An empty list is no filter, so its breakout's key goes; Python takes no empty list.
  const writeFilter = (name, values, exclude) => {
    const next = { ...model.get("filters") };
    if (values.length) next[name] = exclude ? { exclude: values } : values;
    else delete next[name];
    set({ filters: next });
  };

  let openMenu = null; // the name of the popover that is open
  // The breakout whose values the filter menu shows. It and the search box outlive the menu's redraws.
  let openFilter = breakoutNames.length === 1 ? breakoutNames[0] : null;
  // The settings card is built once; only the placement controls are rebuilt on each draw.
  // `data-menu` marks a button that opens the popover; `data-key` lets focus survive a redraw.
  const chevron = () =>
    s("svg", { class: "cb-chevron", width: 10, height: 10, viewBox: "0 0 10 10" }, s("path", { d: "M2 3.5 5 6.5 8 3.5" }));
  const opens = (name) => ({
    type: "button",
    "data-menu": name,
    "data-key": `pick:${name}`,
    onclick: () => toggleMenu(name),
  });
  const dropdown = (name, ...content) =>
    h("button", { ...opens(name), class: "cb-select" }, h("span", {}, ...content), chevron());
  // `also` returns further traits to set along with the ticked one.
  const checkbox = (name, text, also = () => ({})) => {
    const onchange = (e) => set({ [name]: e.target.checked, ...also(e.target.checked) });
    const input = h("input", { type: "checkbox", onchange });
    return [input, h("label", { class: "cb-check-label" }, input, text)];
  };
  const field = (label, ...controls) =>
    h(
      "div",
      { class: "cb-field" },
      h("div", { class: "cb-field-label" }, label),
      h("div", { class: "cb-field-controls" }, ...controls),
    );
  const group = (...fields) => h("div", { class: "cb-group" }, ...fields);

  // In a fixed order: a static export sorts the keys of `_spec.grains`.
  const grains = Object.keys(GRAIN_WORDS).filter((grain) => grain in spec.grains);
  const grainButtons = grains.map((grain) => {
    const onclick = () => {
      if (grain !== model.get("grain")) set({ grain, smooth_window: spec.grains[grain][0] });
    };
    return h("button", { type: "button", "data-key": `grain:${grain}`, onclick }, GRAIN_WORDS[grain]);
  });
  const measuresPick = dropdown("measures");
  measuresPick.classList.add("cb-wide");
  const smoothingPick = dropdown("smoothing");
  const [smoothBox, smoothLabel] = checkbox("smooth", "Rolling mean");
  const [shareBox, shareLabel] = checkbox("share", "Share of total");
  const [sharedYBox, sharedYLabel] = checkbox("shared_y", "Shared");
  const [logBox, logLabel] = checkbox("log_scale", "Log scale", (on) => on && { include_zero: false });
  const [zeroBox, zeroLabel] = checkbox("include_zero", "Include zero");
  const [incompleteBox, incompleteLabel] = checkbox("include_incomplete", "Incomplete periods");

  const filtersPick = dropdown("filters", "None");

  const measuresField = field("Measures", measuresPick);
  const filtersField = field("Filters", filtersPick);
  filtersField.hidden = !breakoutNames.length;
  const grainField = field("Grain", h("span", { class: "cb-seg" }, ...grainButtons));
  grainField.hidden = grains.length < 2;
  const row = (...groups) => h("div", { class: "cb-settings-row" }, ...groups);

  const swapSlots = () => {
    const { lines, rows, columns } = modelSlots();
    writeSlots({ lines, rows: columns, columns: rows });
  };
  const swapButton = () =>
    h(
      "button",
      { type: "button", class: "cb-swap", title: "Swap rows and columns", "data-key": "swap", onclick: swapSlots },
      "⇄",
    );

  const squiggle = () =>
    s(
      "svg",
      { class: "cb-squiggle", viewBox: "0 0 100 40", preserveAspectRatio: "none" },
      ...[
        "M4 14 C20 4 32 20 50 12 S80 6 96 10",
        "M4 24 C22 16 34 30 52 22 S82 18 96 22",
        "M4 34 C18 28 36 38 54 32 S80 28 96 33",
      ].map((d) => s("path", { d })),
    );

  // The layout map: a small diagram of the grid whose three areas are the slots.
  const placementRow = (slots) => {
    const cell = (slot, ...extra) => {
      const item = slots[slot];
      const text = item
        ? [
            h("span", { class: "cb-cell-name" }, SLOT_NAMES[slot]),
            h("span", { class: "cb-cell-dot" }, "·"),
            h("span", {}, labelOf(item)),
          ]
        : [h("span", { class: "cb-cell-name" }, `+ ${SLOT_NAMES[slot]}`)];
      return h(
        "button",
        {
          ...opens(slot),
          class: `cb-cell cb-cell-${slot}${item ? " cb-filled" : ""}`,
          ...(item && { title: `${SLOT_NAMES[slot]}: ${labelOf(item)}` }),
        },
        ...extra,
        h("span", { class: "cb-cell-text" }, ...text),
      );
    };
    const map = h("div", { class: "cb-map" }, swapButton(), cell("columns"), cell("rows"), cell("lines", squiggle()));
    return [row(group(measuresField, grainField, filtersField), h("div", { class: "cb-group cb-map-group" }, map))];
  };

  const optionGroup = (name, ...controls) =>
    h(
      "div",
      { class: "cb-option-group", role: "group", "aria-label": name },
      h("span", { class: "cb-field-label" }, name),
      h("div", { class: "cb-option-controls" }, ...controls),
    );

  const placement = h("div");
  const settings = h(
    "div",
    { class: "cb-settings" },
    placement,
    h(
      "div",
      { class: "cb-options" },
      optionGroup("Data", smoothLabel, smoothingPick, shareLabel, incompleteLabel),
      optionGroup("Y axis", sharedYLabel, logLabel, zeroLabel),
    ),
  );

  const title = h("h3", { class: "cb-title" });
  const subtitle = h("div", { class: "cb-sub" });
  const settingsToggle = h("button", {
    type: "button",
    class: "cb-toggle",
    onclick: () => set({ show_settings: !model.get("show_settings") }),
  });
  const headtext = h("div", { class: "cb-headtext" }, title, subtitle);
  const chips = h("div", { class: "cb-chips" });
  const keys = h("div", { class: "cb-keys" });
  const legend = h("div", { class: "cb-legend" }, chips, keys);
  const grid = h("div", { class: "cb-grid" });
  const filterLine = h("div", { class: "cb-filters" });
  const empty = h("div", { class: "cb-empty" }, "No rows match these filters.");

  // The time range slider: a track with a sparkline, the selected band and two handles.
  const spark = s("path", { class: "cb-spark" });
  const band = h("div", { class: "cb-band" });
  const handle = (label) =>
    h("div", { class: "cb-handle", role: "slider", tabindex: 0, "aria-label": label });
  const startHandle = handle("Start");
  const endHandle = handle("End");
  const track = h(
    "div",
    { class: "cb-track" },
    s("svg", { viewBox: "0 0 1000 100", preserveAspectRatio: "none" }, spark),
    band,
    startHandle,
    endHandle,
  );
  const startLabel = h("span");
  const endLabel = h("span");
  const rangeLabels = h("div", { class: "cb-range-labels" }, startLabel, endLabel);
  const reset = h("button", { type: "button", class: "cb-reset", onclick: () => set({ date_range: [] }) }, "Reset");
  const range = h(
    "div",
    { class: "cb-range" },
    h("div", { class: "cb-range-row" }, track, h("div", { class: "cb-reset-slot" }, reset)),
    rangeLabels,
  );

  const menu = h("div", { class: "cb-menu" });
  const tip = h("div", { class: "cb-tip" });
  // The legend and the slider stay out of sight until there are sums to draw them from.
  menu.hidden = tip.hidden = legend.hidden = range.hidden = empty.hidden = true;

  const root = h(
    "div",
    { class: "cb" },
    h("div", { class: "cb-head" }, headtext, settingsToggle),
    settings,
    filterLine,
    legend,
    empty,
    grid,
    range,
    menu,
    tip,
  );
  el.append(root);

  // ------------------------------------------------------------ popover menu

  // A single-choice row: picking it closes the menu.
  const choice = (text, current, pick, note) =>
    h(
      "button",
      {
        type: "button",
        class: "cb-item",
        onclick: () => {
          closeMenu();
          if (!current) pick();
        },
      },
      h("span", { class: "cb-check" }, current ? "✓" : ""),
      text,
      ...(note ? [h("span", { class: "cb-muted" }, note)] : []),
    );

  const tickMeasure = (name, input) => {
    const list = selected();
    if (input.checked) setMeasures([...list, name]);
    else if (list.length > 1) setMeasures(list.filter((n) => n !== name));
    else input.checked = true;
  };

  const measureRows = () => {
    const list = selected();
    const rows = [];
    const firstPart = spec.measures.find((measure) => !measure.is_metric);
    for (const measure of spec.measures) {
      if (measure === firstPart) rows.push(h("hr"), h("div", { class: "cb-caption cb-muted" }, "Formula parts"));
      const input = h("input", {
        type: "checkbox",
        "data-key": `measure:${measure.name}`,
        onchange: (e) => tickMeasure(measure.name, e.target),
      });
      input.checked = list.includes(measure.name);
      const text = h("span", {}, measure.label);
      const row = h("div", { class: "cb-item" }, h("label", {}, input, text));
      if (!isAdditive(measure)) {
        const formula = formulaText(measure.formula, (column) => partFor(column)?.label);
        text.append(h("span", { class: "cb-hint cb-muted" }, `= ${formula}`));
        const missing = measure.components
          .map((column) => partFor(column)?.name)
          .filter((name) => name && !list.includes(name));
        if (missing.length) {
          const addParts = () => {
            const next = list.includes(measure.name) ? [...list] : [...list, measure.name];
            next.splice(next.indexOf(measure.name) + 1, 0, ...missing);
            setMeasures(next);
          };
          row.append(
            h("button", { type: "button", class: "cb-parts", "data-key": `parts:${measure.name}`, onclick: addParts }, "+ parts"),
          );
        }
      }
      rows.push(row);
    }
    return rows;
  };

  // What can go in one slot.
  const slotRows = (slot) => {
    const slots = modelSlots();
    const current = slots[slot];
    const pick = (item) => () => assign(slots, slot, item);
    const rows = [];
    if (current !== "measures") rows.push(choice("None", !current, pick("")));
    if (slot !== "lines" && selected().length > 1) {
      rows.push(choice("Measures", current === "measures", pick("measures")));
    }
    // With two breakouts in the other slots, only those two can come here.
    const full = SLOTS.filter((other) => other !== slot && isBreakout(slots[other])).length >= 2;
    for (const { name, label } of spec.breakouts) {
      const elsewhere = SLOTS.find((other) => other !== slot && slots[other] === name);
      if (full && !elsewhere) continue;
      rows.push(choice(label, current === name, pick(name), elsewhere && `in ${SLOT_NAMES[elsewhere]}`));
    }
    if (full && spec.breakouts.length > 2) rows.push(h("div", { class: "cb-caption cb-muted" }, "Two breakouts at most"));
    return rows;
  };

  const smoothingRows = () => {
    const grain = model.get("grain");
    const current = `${model.get("smooth_method")}:${model.get("smooth_window")}`;
    const options = ["rolling", "ewm"].flatMap((method) => spec.grains[grain].map((n) => `${method}:${n}`));
    if (!options.includes(current)) options.push(current);
    return options.map((value) => {
      const [method, periods] = value.split(":");
      return choice(smoothingText(method, periods, grain), value === current, () =>
        set({ smooth_method: method, smooth_window: Number(periods) }),
      );
    });
  };

  const tickRow = (key, text, checked, onchange, disabled = false) => {
    const input = h("input", { type: "checkbox", "data-key": key, onchange });
    input.checked = checked;
    input.disabled = disabled;
    return h("div", { class: "cb-item" }, h("label", {}, input, h("span", {}, text)));
  };

  // The open breakout's values in the order of the charts, then those filtered on that the table lacks.
  const filterValues = () => {
    const { values } = breakoutByName.get(openFilter);
    const picked = pickedValues(filterOf(model.get("filters"), openFilter));
    return [...values, ...picked.filter((value) => !values.includes(value))];
  };
  const filterTicks = h("div");
  // Apart from the rest of the menu, so that typing redraws the list and leaves the search box alone.
  const fillTicks = () => {
    const name = openFilter;
    const picked = pickedValues(filterOf(model.get("filters"), name));
    const typed = searchBox.value.toLowerCase();
    const onchange = (value) => (e) => {
      const filter = filterOf(model.get("filters"), name);
      const others = pickedValues(filter).filter((other) => other !== value);
      writeFilter(name, e.target.checked ? [...others, value] : others, filter !== undefined && !Array.isArray(filter));
    };
    filterTicks.replaceChildren(
      ...filterValues()
        .filter((value) => value.toLowerCase().includes(typed))
        .map((value) => tickRow(`filter-value:${value}`, value, picked.includes(value), onchange(value))),
    );
  };
  const searchAttrs = { type: "search", class: "cb-search", placeholder: "Search", "data-key": "filter-search" };
  const searchBox = h("input", { ...searchAttrs, oninput: fillTicks });

  const openBreakout = (name) => {
    openFilter = openFilter === name ? null : name;
    searchBox.value = "";
    renderMenu();
    menu.querySelector(`[data-key="${CSS.escape(`filter:${name}`)}"]`).focus();
  };

  // Every breakout, with the values of the open one under its name.
  const filterRows = () => {
    const filters = model.get("filters");
    const rows = spec.breakouts.flatMap(({ name, label }) => {
      const open = name === openFilter;
      const attrs = { type: "button", class: "cb-item cb-filter-name", "data-key": `filter:${name}` };
      const filter = filterOf(filters, name);
      const heading = h(
        "button",
        { ...attrs, "aria-expanded": open, onclick: () => openBreakout(name) },
        chevron(),
        h("span", {}, label),
        ...(filter ? [h("span", { class: "cb-filter-picked cb-muted" }, filterWords(filter))] : []),
      );
      if (!open) return [heading];
      searchBox.setAttribute("aria-label", `Search ${label}`);
      const picked = pickedValues(filter);
      const excluded = picked.length > 0 && !Array.isArray(filter);
      const onExclude = (e) => writeFilter(name, pickedValues(filterOf(model.get("filters"), name)), e.target.checked);
      const exclude = tickRow("filter-exclude", "Exclude these", excluded, onExclude, !picked.length);
      fillTicks();
      // A box with text in it stays, or nothing on screen would say why the list is short.
      const searchable = filterValues().length > SEARCH_FROM || searchBox.value;
      const search = searchable ? [h("div", { class: "cb-search-bar" }, searchBox)] : [];
      return [heading, h("div", { class: "cb-filter-values" }, ...search, exclude, h("hr"), filterTicks)];
    });
    return [h("div", { class: "cb-filter-menu" }, ...rows)];
  };

  const menuRows = { measures: measureRows, smoothing: smoothingRows, filters: filterRows };

  const renderMenu = () => {
    // A menu whose button has disappeared closes with it.
    let button = openMenu && root.querySelector(`[data-menu="${openMenu}"]`);
    if (!button || button.closest("[hidden]")) openMenu = button = null;
    for (const node of root.querySelectorAll("[data-menu]")) {
      node.setAttribute("aria-expanded", node.dataset.menu === openMenu);
    }
    menu.hidden = !openMenu;
    // What is typed in the search box lasts as long as the filter menu is open.
    if (openMenu !== "filters") searchBox.value = "";
    if (!openMenu) return;
    // Re-rendering must keep the scroll position, and the caret in the search box, which loses it
    // when it leaves the page.
    const scroll = menu.scrollTop;
    const { selectionStart, selectionEnd, selectionDirection } = searchBox;
    menu.replaceChildren(...(menuRows[openMenu]?.() ?? slotRows(openMenu)));
    menu.scrollTop = scroll;
    searchBox.setSelectionRange(selectionStart, selectionEnd, selectionDirection);

    const anchor = button.getBoundingClientRect();
    const box = root.getBoundingClientRect();
    menu.style.minWidth = `${anchor.width}px`;
    // The width is measured from the left edge, not from where the last menu stood.
    menu.style.left = "0";
    // Kept inside the widget, where its button stands near the right edge.
    menu.style.left = `${Math.max(0, Math.min(anchor.left - box.left, box.width - menu.offsetWidth))}px`;
    menu.style.top = `${anchor.bottom - box.top + 4}px`;
  };

  const closeMenu = () => {
    openMenu = null;
    renderMenu();
  };
  const toggleMenu = (name) => {
    openMenu = openMenu === name ? null : name;
    menu.replaceChildren();
    renderMenu();
  };
  const onKeyDown = (e) => {
    if (openMenu && e.key === "Escape") closeMenu();
  };
  const onPointerDown = (e) => {
    if (!openMenu) return;
    const path = e.composedPath();
    if (!path.includes(menu) && !path.some((node) => node.dataset?.menu === openMenu)) closeMenu();
  };
  document.addEventListener("keydown", onKeyDown);
  document.addEventListener("pointerdown", onPointerDown);

  // ------------------------------------------------------------ time range

  let dragged = null; // [from, to] while dragging; the model is written on release
  let frame = 0;

  const periods = () => drawnPeriods(model.get("_data").grains[model.get("grain")], model.get("include_incomplete"));
  const currentRange = () => {
    if (dragged) return dragged;
    const { dates, ends } = periods();
    return selection(dates, ends, model.get("date_range"));
  };
  const writeRange = ([from, to]) => {
    const { dates, ends } = periods();
    const everything = from === 0 && to === dates.length - 1;
    set({ date_range: everything ? [] : [dates[from], ends[to]] });
  };
  // Keeps the handles in order (both may hold one period) and inside the data.
  const moveRange = (kind, [from, to], steps) => {
    const last = periods().dates.length - 1;
    const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
    if (kind === "start") return [clamp(from + steps, 0, to), to];
    if (kind === "end") return [from, clamp(to + steps, from, last)];
    const shift = clamp(steps, -from, last - to);
    return [from + shift, to + shift];
  };

  for (const [node, kind] of [[startHandle, "start"], [endHandle, "end"], [band, "band"]]) {
    let origin = null;
    node.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      node.setPointerCapture(e.pointerId);
      origin = { x: e.clientX, range: currentRange() };
    });
    node.addEventListener("pointermove", (e) => {
      if (!origin) return;
      // The handles' own width (10px each) is not part of the time scale.
      const periodWidth = (track.clientWidth - 20) / (periods().dates.length - 1);
      dragged = moveRange(kind, origin.range, Math.round((e.clientX - origin.x) / periodWidth));
      frame ||= requestAnimationFrame(() => {
        frame = 0;
        draw();
      });
    });
    const release = () => {
      origin = null;
      if (!dragged) return;
      cancelAnimationFrame(frame);
      frame = 0;
      writeRange(dragged);
      dragged = null;
      schedule();
    };
    node.addEventListener("pointerup", release);
    node.addEventListener("lostpointercapture", release);
    if (kind === "band") continue;
    node.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
      if (!step) return;
      e.preventDefault();
      writeRange(moveRange(kind, currentRange(), step));
    });
  }

  // ------------------------------------------------------------ redraw

  const drawTitle = ({ placed, measures }) => {
    const by = placed.map((b) => b.label.toLowerCase()).join(" and ");
    const automatic = listLabel(measures) + (by ? ` by ${by}` : "");
    title.textContent = model.get("title") || automatic;
    subtitle.textContent = model.get("subtitle");
    subtitle.hidden = !model.get("subtitle");
  };

  const drawSettings = (view) => {
    const open = model.get("show_settings");
    settingsToggle.textContent = open ? "Settings ⌃" : "Settings ⌄";
    settingsToggle.setAttribute("aria-expanded", open);
    settings.hidden = !open;

    const { slots, measures } = view;
    measuresPick.firstChild.textContent = listLabel(measures);
    grainButtons.forEach((button, i) => button.setAttribute("aria-pressed", grains[i] === model.get("grain")));

    placement.replaceChildren(...placementRow(slots));

    smoothBox.checked = model.get("smooth");
    smoothingPick.hidden = !model.get("smooth");
    // The tick names the method, so the button beside it only gives the window.
    smoothLabel.lastChild.data = model.get("smooth_method") === "ewm" ? "EWM" : "Rolling mean";
    smoothingPick.firstChild.textContent = `${model.get("smooth_window")}-${model.get("grain")}`;
    shareLabel.hidden = !view.canShare || !measures.some((m) => m.additive);
    shareBox.checked = model.get("share");
    sharedYLabel.hidden = !view.faceted;
    sharedYBox.checked = model.get("shared_y");
    logBox.checked = model.get("log_scale");
    zeroLabel.hidden = logBox.checked;
    zeroBox.checked = model.get("include_zero");
    incompleteLabel.hidden = model.get("_data").grains[model.get("grain")].whole.every(Boolean);
    incompleteBox.checked = model.get("include_incomplete");
  };

  // A chip removed by keyboard hands its focus on, before the chip goes.
  const removeFilter = (name, { currentTarget: chip, detail }) => {
    if (detail === 0) {
      const button = settings.hidden ? settingsToggle : filtersPick;
      (chip.nextElementSibling ?? chip.previousElementSibling ?? button).focus();
    }
    writeFilter(name, []);
  };

  // One chip for each filter in force; a click removes it.
  const drawFilters = () => {
    const filters = model.get("filters");
    const filtered = spec.breakouts.filter(({ name }) => filterOf(filters, name) !== undefined);
    const chips = filtered.map(({ name, label }) => {
      const filter = filterOf(filters, name);
      const not = Array.isArray(filter) ? "" : "not ";
      const short = `${label}: ${filterWords(filter)}`;
      return h(
        "button",
        {
          type: "button",
          class: "cb-filter-chip",
          "data-key": `filter-chip:${name}`,
          title: `${label}: ${not}${pickedValues(filter).join(", ")}`,
          "aria-label": `Remove filter ${short}`,
          onclick: (e) => removeFilter(name, e),
        },
        short,
      );
    });
    filterLine.replaceChildren(...chips);
    filterLine.hidden = !chips.length;
    filtersPick.firstChild.textContent = filtered.length ? listLabel(filtered) : "None";
  };

  const drawLegend = ({ coloured, legend: values, focus, panels }) => {
    chips.hidden = !coloured;
    if (coloured) {
      const buttons = values.map(({ value, color }) =>
        h(
          "button",
          {
            type: "button",
            class: "cb-chip",
            "aria-pressed": focus.includes(value),
            style: `--cb-chip: ${color}`,
            onclick: () => toggleFocus(value),
          },
          h("span", { class: "cb-swatch" }),
          value,
        ),
      );
      const clear = h("button", { type: "button", class: "cb-clear", onclick: () => set({ focus: [] }) }, "Clear");
      chips.replaceChildren(h("span", {}, "Focus:"), ...buttons, ...(focus.length ? [clear] : []));
    }

    // Line-style keys, only for the kinds of line that are drawn.
    const drawn = (test) => panels.some((panel) => panel.lines.some(test));
    const key = (attrs, text) =>
      h(
        "span",
        { class: "cb-key" },
        s("svg", { width: 22, height: 8 }, s("line", { x1: 0, x2: 22, y1: 4, y2: 4, ...attrs })),
        text,
      );
    const entries = [];
    if (drawn((line) => line.colored && line.smoothed?.some((v) => v != null))) {
      const method = model.get("smooth_method");
      const text = smoothingText(method, model.get("smooth_window"), model.get("grain"), "rolling mean");
      entries.push(key({ class: "cb-smoothed", style: "stroke: currentColor" }, text));
    }
    if (drawn((line) => line.reference)) entries.push(key({ class: "cb-total-key" }, "Total"));
    keys.replaceChildren(...entries);
    legend.hidden = !coloured && !entries.length;
  };

  const drawRange = ({ sparkline: total }) => {
    const { dates } = periods();
    range.hidden = dates.length < 2;
    if (range.hidden) return;
    const [from, to] = currentRange();
    const last = dates.length - 1;

    const present = total.filter((v) => v != null);
    const lo = Math.min(...present);
    const spread = Math.max(...present) - lo || 1;
    const y = yScale([lo, lo + spread], [10, 90], false);
    spark.setAttribute("d", pathData(total, (i) => (i / last) * 1000, y));

    // Positions run between the two handle widths, so the handles never overlap.
    const inner = (fraction) => `(100% - 20px) * ${fraction}`;
    startHandle.style.left = `calc(${inner(from / last)})`;
    endHandle.style.left = `calc(10px + ${inner(to / last)})`;
    band.style.left = `calc(10px + ${inner(from / last)})`;
    band.style.width = `calc(${inner((to - from) / last)})`;

    const label = (i) => formatDate(dates[i], model.get("grain")).replace("Week", "week");
    for (const [node, text, i] of [[startHandle, startLabel, from], [endHandle, endLabel, to]]) {
      text.textContent = label(i);
      node.setAttribute("aria-valuetext", label(i));
      node.setAttribute("aria-valuemin", 0);
      node.setAttribute("aria-valuemax", last);
      node.setAttribute("aria-valuenow", i);
    }
    reset.style.visibility = from === 0 && to === last ? "hidden" : "visible";
    placeRangeLabels(from / last, to / last);
  };

  // Each label sits centred under its handle, inside the track's width; close labels merge into one.
  const placeRangeLabels = (start, end) => {
    const width = track.offsetWidth;
    const scale = track.clientWidth - 20;
    // Handle centres: the track's 1px border, then half a 10px handle.
    const startCentre = 6 + scale * start;
    const endCentre = 16 + scale * end;
    const place = (node, centre) => {
      const left = Math.max(0, Math.min(width - node.offsetWidth, centre - node.offsetWidth / 2));
      node.style.left = `${left}px`;
      return left;
    };
    endLabel.hidden = false;
    const startLeft = place(startLabel, startCentre);
    const endLeft = place(endLabel, endCentre);
    if (endLeft - (startLeft + startLabel.offsetWidth) >= 8) return;
    // Both handles on one period: one label names it.
    if (start !== end) startLabel.textContent += ` – ${endLabel.textContent}`;
    endLabel.hidden = true;
    place(startLabel, (startCentre + endCentre) / 2);
  };

  const drawGrid = (view) => {
    const { panels, columns, slots } = view;
    const rows = panels.length / columns;
    const height = rows > 1 ? 190 : columns > 1 ? 250 : 340;
    const available = grid.clientWidth || 800;
    const width = Math.max(180, Math.floor((available - 16 * (columns - 1)) / columns));
    // One left margin for every panel, so that plots line up.
    const longest = Math.max(0, ...panels.flatMap((p) => p.ticks.map(([, text]) => text.length)));
    const left = 12 + longest * 7;
    const times = view.dates.map((iso) => Date.parse(iso));
    const grain = model.get("grain");
    const smoothedHeading = model.get("smooth")
      ? smoothingText(model.get("smooth_method"), model.get("smooth_window"), grain, "mean")
      : null;

    const drawn = [];
    const markAll = (i) => drawn.forEach((d) => d.mark(i));
    grid.style.gridTemplateColumns = `repeat(${columns}, ${width}px)`;
    tip.hidden = true;

    // The text for a row or column key: a measure, or a breakout value (in its colour if it has one).
    const keyName = ({ measure, breakout, value }) => {
      if (measure) {
        const name = [measure.label + (measure.shared ? " · share of total" : "")];
        if (model.get("share") && view.canShare && !measure.additive) {
          name.push(h("span", { class: "cb-muted" }, " · no share"));
        }
        return name;
      }
      if (breakout !== view.coloured) return [value];
      const muted = view.focus.length && !view.focus.includes(value);
      const color = muted ? "var(--cb-muted)" : view.legend.find((entry) => entry.value === value).color;
      return [h("span", { style: `color: ${color}` }, value)];
    };
    // With rows and columns both in use, rows are named once, in a heading across the grid.
    const rowHeads = Boolean(slots.rows && slots.columns);
    const panelTitle = ({ rowKey, columnKey }) => {
      if (slots.columns) return keyName(columnKey);
      return slots.rows ? keyName(rowKey) : null;
    };

    const cards = panels.flatMap((panel, n) => {
      const plot = drawPanel(panel, {
        times,
        grain,
        width,
        height,
        left,
        showX: n >= panels.length - columns,
        noName: !view.placed.length,
        vlines: view.vlines,
        topRow: n < columns,
        toggleFocus,
      });
      drawn.push(plot);
      plot.svg.addEventListener("pointermove", (e) => {
        const i = plot.indexAt(e.clientX - plot.svg.getBoundingClientRect().left);
        markAll(i);
        const date = formatDate(view.dates[i], grain, true) + (view.incomplete[i] ? " · incomplete" : "");
        tip.replaceChildren(...tooltipContent(panel, date, i, smoothedHeading));
        tip.hidden = false;
        const box = root.getBoundingClientRect();
        let x = e.clientX - box.left + 14;
        if (x + tip.offsetWidth > box.width) x -= tip.offsetWidth + 28;
        tip.style.left = `${Math.max(0, x)}px`;
        tip.style.top = `${e.clientY - box.top + 14}px`;
      });
      plot.svg.addEventListener("pointerleave", () => {
        markAll(null);
        tip.hidden = true;
      });
      const heading = panelTitle(panel);
      const card = h("div", { class: "cb-panel" });
      if (heading) card.append(h("div", { class: "cb-panel-title" }, ...heading));
      card.append(plot.svg);
      if (!rowHeads || n % columns) return [card];
      return [h("div", { class: "cb-rowhead" }, ...keyName(panel.rowKey)), card];
    });
    grid.replaceChildren(...cards);
  };

  const draw = () => {
    const data = model.get("_data");
    const state = Object.fromEntries(traits.map((name) => [name, model.get(name)]));
    // While the sums for a new cut are on their way, only the settings change; the rest is dimmed.
    const ready = isReady(data, spec, state);
    const focusKey = root.getRootNode().activeElement?.dataset?.key;
    const layout = layoutOf(spec, state);
    drawSettings(layout);
    drawFilters();
    // With no row to sum there is nothing to draw but the filters, which are the way back.
    const noRows = ready && !data.grains[state.grain].series.length;
    if (ready) empty.hidden = !noRows;
    if (noRows) {
      drawTitle(layout);
      grid.replaceChildren();
      legend.hidden = range.hidden = tip.hidden = true;
    } else if (ready) {
      const view = buildView(spec, data, state, currentRange());
      drawTitle(view);
      drawLegend(view);
      drawGrid(view);
      drawRange(view);
    }
    for (const node of [headtext, legend, empty, grid, range]) node.classList.toggle("cb-waiting", !ready);
    renderMenu();
    if (focusKey) root.querySelector(`[data-key="${CSS.escape(focusKey)}"]`)?.focus({ preventScroll: true });
  };

  // One redraw per batch of trait changes.
  let pending = false;
  const schedule = () => {
    if (pending) return;
    pending = true;
    queueMicrotask(() => {
      pending = false;
      draw();
    });
  };
  const changes = ["_data", ...traits].map((name) => `change:${name}`);
  for (const change of changes) model.on(change, schedule);

  let drawnWidth = 0;
  const observer = new ResizeObserver(() => {
    root.classList.toggle("cb-narrow", root.clientWidth < 520);
    if (grid.clientWidth === drawnWidth) return;
    drawnWidth = grid.clientWidth;
    draw();
  });
  observer.observe(root);
  draw();

  return () => {
    observer.disconnect();
    cancelAnimationFrame(frame);
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("pointerdown", onPointerDown);
    for (const change of changes) model.off(change, schedule);
  };
}

export {
  evaluate, formatGiven, formatValue, smooth, niceTicks, logTicks, deoverlap, fitLabels, selection, repairSlots, assignSlot, isReady, buildView, timeTicks, placeLineLabels, formulaText,
};
export default { render };
