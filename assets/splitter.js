"use strict";
// Draggable, keyboard-operable splitters whose positions are remembered in localStorage (per browser, best effort).
(function () {
const lab = window.lab;

function store(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem(key));
    localStorage.setItem(key, JSON.stringify(value));
  } catch (error) {
    /* private window or storage blocked: sizes are simply not remembered */
  }
  return null;
}

// opts: { axis: "x" | "y", key, label, initial, min, max, container: () => Element, apply: percent => void }
function splitter(opts) {
  const handle = lab.node("div", { className: "splitter " + opts.axis, tabIndex: 0, title: opts.label + " (drag; double-click resets)" });
  handle.setAttribute("role", "separator");
  handle.setAttribute("aria-label", opts.label);
  handle.setAttribute("aria-orientation", opts.axis === "x" ? "vertical" : "horizontal");
  handle.setAttribute("aria-valuemin", String(opts.min));
  handle.setAttribute("aria-valuemax", String(opts.max));
  let pct = store(opts.key);
  if (typeof pct !== "number" || !Number.isFinite(pct)) pct = opts.initial;
  const set = value => {
    pct = Math.max(opts.min, Math.min(opts.max, value));
    opts.apply(pct);
    handle.setAttribute("aria-valuenow", String(Math.round(pct)));
  };
  set(pct);
  handle.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    handle.classList.add("drag");
    document.body.classList.add("dragging-" + opts.axis);
    const move = ev => {
      const rect = opts.container().getBoundingClientRect();
      set(opts.axis === "x" ? 100 * (ev.clientX - rect.left) / rect.width : 100 * (ev.clientY - rect.top) / rect.height);
    };
    const up = () => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
      handle.classList.remove("drag");
      document.body.classList.remove("dragging-" + opts.axis);
      store(opts.key, pct);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  });
  handle.addEventListener("keydown", event => {
    const step = { ArrowLeft: -2, ArrowUp: -2, ArrowRight: 2, ArrowDown: 2 }[event.key];
    if (!step) return;
    event.preventDefault();
    set(pct + step);
    store(opts.key, pct);
  });
  handle.addEventListener("dblclick", () => { set(opts.initial); store(opts.key, pct); });
  return handle;
}

Object.assign(lab, { splitter, store });
})();
