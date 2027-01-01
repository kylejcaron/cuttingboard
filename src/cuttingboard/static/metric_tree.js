// The live view of a metric tree: a row of controls above the tree that Python drew.
// The browser holds no rules: it sends what the reader picked and shows what Python answers.

const COMPARISONS = [["previous", "Previous period"], ["year", "A year earlier"]];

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
  const field = (label, control) => make("label", { className: "cb-field" }, make("span", {}, label), control);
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

  // The id of this view's last request. Each goes on from the last one any view of the widget
  // sent, so that no answer is taken for another's and every request is a change.
  let sent = 0;
  const send = (settings) => {
    sent = (model.get("_request")?.id ?? 0) + 1;
    tree.classList.add("cb-waiting");
    model.set("_request", { id: sent, settings });
    model.save_changes();
  };

  // A redraw replaces the menus. The one with focus is found again by its first option,
  // which Python fills with the path of the menu's own card.
  const cardOf = (select) => select.options[0].value;
  const show = () => {
    const view = model.get("_view");
    metric.replaceChildren(...options(view.metrics.map(({ name, label }) => [name, label])));
    metric.value = model.get("metric");
    metricField.hidden = view.metrics.length < 2;
    compare.value = model.get("compare");
    [from.min, from.max] = [to.min, to.max] = view.dates;
    [from.value, to.value] = model.get("date_range");

    const focused = el.getRootNode().activeElement;
    const card = focused?.tagName === "SELECT" && tree.contains(focused) ? cardOf(focused) : null;
    tree.innerHTML = view.html;
    if (card !== null) {
      [...tree.querySelectorAll("select")].find((select) => cardOf(select) === card)?.focus({ preventScroll: true });
    }
  };

  metric.addEventListener("change", () => send({ metric: metric.value }));
  compare.addEventListener("change", () => send({ compare: compare.value }));
  // A date being typed changes with every key, a year reading 0002 before it reads 2026,
  // so the dates are sent once they have stood still.
  let timer;
  const pickDates = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (from.value && to.value && from.value <= to.value) send({ date_range: [from.value, to.value] });
    }, 600);
  };
  from.addEventListener("change", pickDates);
  to.addEventListener("change", pickDates);
  tree.addEventListener("change", (event) => {
    if (event.target.tagName === "SELECT") send({ path: JSON.parse(event.target.value) });
  });

  const onView = () => {
    reason.hidden = true; // what was refused is not about what is drawn now
    show();
  };
  const onAnswer = () => {
    const answer = model.get("_refusal");
    if (answer.id !== sent) return; // an older request's: a newer one is on its way
    tree.classList.remove("cb-waiting");
    reason.textContent = answer.reason;
    reason.hidden = !answer.reason;
    show(); // the controls read what Python kept, which may not be what was picked
  };
  model.on("change:_view", onView);
  model.on("change:_refusal", onAnswer);
  show();

  return () => {
    clearTimeout(timer);
    model.off("change:_view", onView);
    model.off("change:_refusal", onAnswer);
  };
}

export default { render };
