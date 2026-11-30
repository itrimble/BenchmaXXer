// Exercise pane state and reload recovery without opening real SSH sessions.
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

class Element {
  constructor(tag, props = {}) {
    Object.assign(this, { tag, children: [], dataset: {}, hidden: false, value: "" }, props);
    this.classList = { toggle() {} };
  }
  append(...children) {
    for (const child of children) if (child && typeof child === "object") {
      child.parent = this;
      this.children.push(child);
      if (this.tag === "select" && !this.value) this.value = child.value;
    }
  }
  replaceChildren(...children) { this.children = []; this.value = ""; this.append(...children); }
  setAttribute(key, value) { this[key] = value; }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
}
const node = (tag, props, ...children) => { const el = new Element(tag, props); el.append(...children); return el; };
const root = new Element("root");
const calls = [];
const store = {};
const sessionStorage = { getItem: key => store[key] || null, setItem: (key, value) => { store[key] = value; } };
let counter = 0;
async function post(path, body) {
  calls.push([path, body]);
  if (path === "/terminal/open") return { session: String(++counter) };
  if (path === "/terminal/poll") return { cursor: 0, data: "", closed: true };
  return {};
}
class Terminal {
  constructor() { this.cols = 80; this.rows = 24; }
  loadAddon() {} open() {} write() {} focus() {} clear() {} dispose() {} onData() {} onResize() {}
}
const context = {
  document: { querySelector: () => root },
  window: { lab: { node, post, request: async () => ({ available: true }),
    state: { data: { hosts: [{ host: "strix1" }, { host: "strix2" }] } } } },
  Terminal, FitAddon: { FitAddon: class { fit() {} } }, ResizeObserver: class { observe() {} disconnect() {} },
  setInterval: fn => fn(), requestAnimationFrame: fn => fn(), setTimeout, sessionStorage,
  navigator: { clipboard: { writeText: async () => {}, readText: async () => "" } },
  confirm: () => true, prompt: () => "coding agent", atob: value => value, console,
};
const source = fs.readFileSync("assets/regular-terminal.js", "utf8");
vm.runInNewContext(source, context);

(async () => {
  await new Promise(resolve => setImmediate(resolve));
  const [left, right] = root.children[1].children;
  assert.equal(left.children[0].children[1].value, "strix1");
  assert.equal(right.children[0].children[1].value, "strix2");
  await left.children[0].children[2].onclick();
  await right.children[0].children[2].onclick();
  await left.children[0].children[2].onclick();
  left.children[1].children[0].onclick();
  left.children[1].children[0].ondblclick();
  assert.equal(left.children[1].children[0].textContent, "strix1 · coding agent");
  assert.equal(left.children[3].children[0].hidden, false);
  assert.equal(left.children[3].children[1].hidden, true);
  assert.equal(right.children[3].children[0].hidden, false);

  const saved = JSON.parse(store["benchmaxxer.terminals.v1"]);
  assert.equal(saved.length, 3);
  assert.equal(saved.filter(entry => entry.active).length, 2);
  const second = new Element("root");
  context.document.querySelector = () => second;
  vm.runInNewContext(source, context);
  for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls.filter(([path]) => path === "/terminal/open").length, 3);
  const [restoredLeft, restoredRight] = second.children[1].children;
  assert.equal(restoredLeft.children[3].children.length, 2);
  assert.equal(restoredRight.children[3].children.length, 1);
  assert.equal(restoredLeft.children[1].children[0].textContent, "strix1 · coding agent");
  assert.equal(restoredLeft.children[3].children[0].hidden, false);
  assert.equal(restoredLeft.children[3].children[1].hidden, true);
  console.log("Independent panes, labels and reattachment: OK");
})().catch(error => { console.error(error); process.exitCode = 1; });
