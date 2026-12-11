const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "../web/lab.html"), "utf8");
const source = html.slice(html.indexOf("    function renderChart("), html.indexOf("    async function loadHistory("));
const valueSource = html.slice(html.indexOf("    function displayValue("), html.indexOf("    async function loadSystem("));

class Element {
  constructor(tag) {
    this.tag = tag;
    this.attributes = {};
    this.children = [];
    this.clientWidth = 390;
    this.namespaceURI = "http://www.w3.org/2000/svg";
    this.textContent = "";
    this.dataset = {};
    this.events = {};
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  addEventListener(name, callback) { this.events[name] = callback; }
}

function render(points, smoothScale = false) {
  const chart = new Element("div");
  const context = {
    document: {createElementNS: (_, tag) => new Element(tag)},
    el: (tag, cls, text) => Object.assign(new Element(tag), {className: cls, textContent: text}),
    state: {selected: "pressure", smoothScale},
  };
  vm.runInNewContext(source, context);
  context.renderChart(chart, {points, unit: "Torr"});
  return chart;
}

test("chart labels values, engineering units and local time on narrow screens", () => {
  const chart = render([
    {time: "2026-11-20T12:00:00Z", value: 1.2e-7},
    {time: "2026-11-20T12:05:00Z", value: 2.4e-7},
  ]);
  const svg = chart.children[0];
  const labels = svg.children.filter(child => child.tag === "text").map(child => child.textContent);
  assert.equal(svg.attributes.viewBox, "0 0 374 280");
  assert.ok(labels.includes("Torr"));
  assert.ok(labels.includes("Local time"));
  assert.equal(labels.filter(label => /e-7/.test(label)).length, 5);
  assert.ok(svg.children.some(child => child.attributes.class === "axis-boundary"));
  assert.ok(svg.children.some(child => child.tag === "g" && child.children.some(item => item.tag === "polyline")));
  assert.match(svg.attributes["aria-label"], /Torr versus local time/);
});

test("pressure readings and chart axes use scientific notation", () => {
  const context = {};
  vm.runInNewContext(valueSource, context);
  assert.equal(context.displayValue(0.00438, "Torr"), "4.380e-3 Torr");
  assert.equal(context.displayValue(1.2e-8, "Torr"), "1.200e-8 Torr");
  assert.equal(context.displayValue(null, "Torr"), "— Torr");
  assert.equal(context.displayValue(4.2, "K"), "4.2 K");

  const chart = render([
    {time: "2026-11-20T12:00:00Z", value: 0.004},
    {time: "2026-11-20T12:05:00Z", value: 0.005},
  ]);
  const labels = chart.children[0].children.filter(child => child.attributes.class === "axis-label");
  assert.equal(labels.filter(label => /e-3/.test(label.textContent)).length, 5);
});

test("chart draws isolated values without bridging invalid gaps", () => {
  const chart = render([
    {time: "2026-11-20T12:00:00Z", value: 1},
    {time: "2026-11-20T12:01:00Z", value: null},
    {time: "2026-11-20T12:02:00Z", value: 2},
  ]);
  const elements = chart.children[0].children.find(child => child.tag === "g").children;
  assert.equal(elements.filter(child => child.tag === "circle").length, 2);
  assert.equal(elements.filter(child => child.tag === "polyline").length, 0);
});

test("chart reports when no compatible values exist", () => {
  const chart = render([{time: "2026-11-20T12:00:00Z", value: null}]);
  assert.equal(chart.children[0].textContent, "No compatible valid values in this time range.");
});

function pointsFor(values) {
  return values.map((value, index) => ({time: new Date(Date.UTC(2026, 11, 10, 0, index)).toISOString(), value}));
}

test("Smooth Scale keeps rare high and low spikes as marked, clipped data", () => {
  const points = pointsFor([739, -50, ...Array.from({length: 98}, (_, i) => 0.001 + (i % 5) * 0.0001)]);
  const chart = render(points, true);
  const svg = chart.children[0];
  const labels = svg.children.filter(child => child.attributes.class === "axis-label").map(child => child.textContent);
  assert.ok(labels.includes("1.400e-3"));
  assert.ok(labels.includes("1.000e-3"));
  const plot = svg.children.find(child => child.tag === "g");
  assert.equal(plot.attributes["clip-path"], "url(#history-plot-clip)");
  assert.equal(plot.children[0].attributes.points.split(" ").length, 100);
  const markers = svg.children.filter(child => child.attributes.class === "chart-overflow");
  assert.equal(markers.length, 2);
  assert.match(markers[0].attributes["aria-label"], /739 Torr/);
  assert.match(markers[1].attributes["aria-label"], /-50 Torr/);
  assert.match(chart.children[1].textContent, /100 valid buckets/);
  assert.match(chart.children[2].textContent, /2 values are beyond/);

  const full = render(points);
  assert.equal(full.children[0].children.filter(child => child.attributes.class === "chart-overflow").length, 0);
  assert.ok(full.children[0].children.some(child => child.textContent === "7.390e+2"));
});

test("Smooth Scale preserves full range for small sets and evenly split regimes", () => {
  const small = render(pointsFor([1, 1, 1, 100]), true);
  const sustained = render(pointsFor([...Array(50).fill(1), ...Array(50).fill(100)]), true);
  for (const chart of [small, sustained]) {
    assert.equal(chart.children[0].children.filter(child => child.attributes.class === "chart-overflow").length, 0);
    assert.ok(chart.children[0].children.some(child => child.textContent === "1.000e+2"));
  }
});

test("Smooth Scale handles more than 5% outliers like the long heater run", () => {
  const values = [
    ...Array(27).fill(3.9e-11), ...Array(12).fill(739),
    ...Array.from({length: 261}, (_, i) => 0.0016 + (i % 16) * 0.00001),
  ];
  const chart = render(pointsFor(values), true);
  const svg = chart.children[0];
  assert.equal(svg.children.filter(child => child.attributes.class === "chart-overflow").length, 39);
  const axisValues = svg.children.filter(child => child.attributes.class === "axis-label")
    .map(child => Number(child.textContent)).filter(Number.isFinite);
  assert.ok(Math.max(...axisValues) < 0.002);
  assert.ok(Math.min(...axisValues) > 0.0015);
  assert.equal(svg.children.find(child => child.tag === "g").children[0].attributes.points.split(" ").length, 300);
  assert.match(chart.children[2].textContent, /39 values are beyond/);
  const full = render(pointsFor(values));
  assert.ok(full.children[0].children.some(child => child.textContent === "7.390e+2"));
});

test("Smooth Scale handles a flat baseline and a single spike", () => {
  const chart = render(pointsFor([739, ...Array(99).fill(0.001)]), true);
  assert.equal(chart.children[0].children.filter(child => child.attributes.class === "chart-overflow").length, 1);
  assert.ok(chart.children[0].children.some(child => child.textContent === "1.0500e-3"));
  const zeroBaseline = render(pointsFor([0.01, ...Array(99).fill(0)]), true);
  assert.equal(zeroBaseline.children[0].children.filter(child => child.attributes.class === "chart-overflow").length, 1);
  assert.ok(zeroBaseline.children[0].children.some(child => child.textContent === "5.000e-4"));
});

test("Smooth Scale includes the latest valid bucket, even when it is an outlier", () => {
  for (const [latest, oldSpike] of [[100, 1000], [-100, -1000]]) {
    const points = pointsFor([oldSpike, ...Array(48).fill(1), latest, null]);
    points.push({time: "2026-12-10T00:01:30Z", value: 5000});
    const chart = render(points, true);
    const svg = chart.children[0];
    const axisValues = svg.children.filter(child => child.attributes.class === "axis-label")
      .map(child => Number(child.textContent)).filter(Number.isFinite);
    assert.ok(Math.min(...axisValues) <= latest && Math.max(...axisValues) >= latest);
    const markers = svg.children.filter(child => child.attributes.class === "chart-overflow");
    assert.ok(markers.some(marker => marker.attributes["aria-label"].includes(`${oldSpike} Torr`)));
    assert.ok(!markers.some(marker => marker.attributes["aria-label"].includes(`: ${latest} Torr`)));
  }
});

test("Smooth Scale toggle redraws cached history and survives sensor panel rerender", () => {
  const source = html.slice(html.indexOf("    function renderSystem()"), html.indexOf("    function renderChart("));
  const root = new Element("main");
  const find = (node, predicate) => {
    if (predicate(node)) return node;
    for (const child of node.children || []) {
      const match = find(child, predicate);
      if (match) return match;
    }
    return null;
  };
  const history = {points: []};
  const calls = [];
  const context = {
    root,
    state: {system: {id: "test", label: "Test"}, sensors: [], selected: null, smoothScale: false, history},
    document: {
      createTextNode: text => ({textContent: text}),
      getElementById: id => find(root, node => node.id === id),
    },
    el: (tag, cls, text) => Object.assign(new Element(tag), {className: cls, textContent: text || ""}),
    fillViewSelect: () => {},
    renderChart: (chart, data) => calls.push({chart, data}),
  };
  vm.runInNewContext(source, context);
  context.renderSystem();
  const toggle = find(root, node => node.tag === "input");
  assert.equal(toggle.checked, false);
  toggle.checked = true;
  toggle.events.change();
  assert.equal(context.state.smoothScale, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].data, history);
  assert.equal(calls[0].chart.id, "history-chart");
  context.renderSystem();
  assert.equal(find(root, node => node.tag === "input").checked, true);
});
