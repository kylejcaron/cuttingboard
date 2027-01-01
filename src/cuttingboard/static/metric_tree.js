// The live view of a metric tree: a row of controls above the tree that Python drew.
// The browser holds no rules: it sends what the reader picked and shows what Python answers.

const COMPARISONS = [["previous", "Previous period"], ["year", "A year earlier"]];
// Without Python, as in an exported page, no request is ever answered.
const PATIENCE = 10000;
const NO_ANSWER = "Python has not answered. In an exported page the tree cannot be changed.";

function make(tag, attrs = {}, ...children) {
  const node = Object.assign(document.createElement(tag), attrs);
  node.append(...children);
  return node;
}

const options = (pairs) => pairs.map(([value, text]) => make("option", { value }, text));

function render({ model, el }) {
  const metric = make("select");
  const compare = make("select", {}, ...options(COMPARISONS));
  const from = make("input", { type: "date" });
  const to = make("input", { type: "date" });
  const field = (label, control) => make("label", { className: "cb-tree-field" }, make("span", {}, label), control);
  const metricField = field("Metric", metric);
  const reason = make("p", { className: "cb-reason", role: "status", hidden: true });
  const controls = make(
    "div",
    { className: "cb" },
    make("div", { className: "cb-controls" }, metricField, field("Compared with", compare), field("From", from), field("To", to)),
    reason,
  );
  // Beside the controls, not inside them, so that no dashboard style reaches the tree.
  const tree = make("div", { className: "cb-tree" });
  el.append(controls, tree);

  const say = (text) => {
    reason.textContent = text;
    reason.hidden = !text;
  };

  // Once a date is edited, a redraw leaves both date fields as the reader has them, until Python
  // accepts a range or changes `date_range` itself.
  let edited = false;
  let waiting = null; // the timer of edited dates not yet sent
  const showDates = () => {
    if (!edited) [from.value, to.value] = model.get("date_range");
  };
  const inOrder = () => Boolean(from.value && to.value && from.value <= to.value);

  // The id of this view's last request. Each goes on from the last one any view of the widget
  // sent, so that no answer is taken for another's and every request is a change.
  let sent = 0;
  let patience = null;
  const send = (settings) => {
    if (waiting !== null && inOrder()) {
      // A pick must not lose the dates that were about to be sent.
      clearTimeout(waiting);
      waiting = null;
      settings = { date_range: [from.value, to.value], ...settings };
    }
    // Python may be busy, and marimo then keeps only the newest request, so one that has no
    // answer yet goes with the next.
    const last = model.get("_request");
    if (last && model.get("_refusal")?.id !== last.id) {
      const unanswered = { ...last.settings };
      if ("metric" in settings) delete unanswered.path; // it was a path of the metric before
      settings = { ...unanswered, ...settings };
    }
    sent = (last?.id ?? 0) + 1;
    tree.classList.add("cb-waiting");
    model.set("_request", { id: sent, settings });
    model.save_changes();
    clearTimeout(patience);
    patience = setTimeout(() => {
      tree.classList.remove("cb-waiting");
      edited = false;
      show();
      say(NO_ANSWER);
    }, PATIENCE);
  };

  // A redraw replaces the menus and the element that scrolls them. The menu with focus is found
  // again by its first option, which Python fills with the path of the menu's own card.
  const cardOf = (select) => select.options[0].value;
  const show = () => {
    const view = model.get("_view");
    metric.replaceChildren(...options(view.metrics.map(({ name, label }) => [name, label])));
    metric.value = model.get("metric");
    metricField.hidden = view.metrics.length < 2;
    compare.value = model.get("compare");
    [from.min, from.max] = [to.min, to.max] = view.dates;
    showDates();

    const focused = el.getRootNode().activeElement;
    const card = focused?.tagName === "SELECT" && tree.contains(focused) ? cardOf(focused) : null;
    const scrolled = tree.firstElementChild?.scrollLeft ?? 0;
    tree.innerHTML = view.html;
    tree.firstElementChild.scrollLeft = scrolled;
    if (card !== null) {
      [...tree.querySelectorAll("select")].find((select) => cardOf(select) === card)?.focus({ preventScroll: true });
    }
  };

  metric.addEventListener("change", () => send({ metric: metric.value }));
  compare.addEventListener("change", () => send({ compare: compare.value }));
  // A date being typed changes with every key, a year reading 0002 before it reads 2026,
  // so the dates are sent once they have stood still.
  const pickDates = () => {
    edited = true;
    clearTimeout(waiting);
    waiting = setTimeout(() => {
      waiting = null;
      if (inOrder()) send({ date_range: [from.value, to.value] });
      else if (from.value && to.value) say("From is after To.");
    }, 600);
  };
  from.addEventListener("change", pickDates);
  to.addEventListener("change", pickDates);
  tree.addEventListener("change", (event) => {
    if (event.target.tagName === "SELECT") send({ path: JSON.parse(event.target.value) });
  });

  const onView = () => {
    say(""); // what was refused is not about what is drawn now
    show();
  };
  const onDates = () => {
    if (waiting !== null) return; // the reader is still at the fields
    edited = false;
    showDates();
  };
  const onAnswer = () => {
    const answer = model.get("_refusal");
    // An id below this view's last is an older request's. A higher one is another view's,
    // whose request took this one's along.
    if (answer.id < sent) return;
    clearTimeout(patience);
    tree.classList.remove("cb-waiting");
    say(answer.reason);
    const request = model.get("_request");
    if (!answer.reason && request?.id === answer.id && "date_range" in request.settings && waiting === null) {
      edited = false; // accepted, though the range kept may be the one there was
    }
    show(); // the controls read what Python kept, which may not be what was picked
  };
  model.on("change:_view", onView);
  model.on("change:date_range", onDates);
  model.on("change:_refusal", onAnswer);
  show();

  return () => {
    clearTimeout(waiting);
    clearTimeout(patience);
    model.off("change:_view", onView);
    model.off("change:date_range", onDates);
    model.off("change:_refusal", onAnswer);
  };
}

export default { render };
