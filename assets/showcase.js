"use strict";
// Showcase: galleries of finished model-written apps (scripts/build_showcase.py -> runs/showcase/<slug>/).
// The gallery and the apps run on the lab's isolated preview server (its own 127.0.0.1 port, see showcase.py), shown
// here in an iframe; this origin only lists the showcases and serves their cover images. Strings use textContent.
(function () {
const lab = window.lab;
const { node, $ } = lab;
const enc = encodeURIComponent;
const st = { list: null, open: null, url: null, error: "" };

async function load() {
  try { st.list = (await lab.request("/showcase")).showcases || []; st.error = ""; }
  catch (e) { st.list = []; st.error = String(e.message || e); }
  render();
}

async function open(slug) {
  st.open = slug; st.url = null; st.error = ""; render();
  try {
    const res = await lab.post(`/showcase/${enc(slug)}/open`, {});
    if (st.open === slug) st.url = res.url;
  } catch (e) { st.error = String(e.message || e); }
  render();
}

function card(s) {
  const facts = node("ul", { className: "showcase-facts" }, ...s.facts.map((f) => node("li", { textContent: f })));
  const btn = node("button", { type: "button", className: "showcase-card" + (st.open === s.slug ? " active" : ""),
    onclick: () => open(s.slug) },
    s.cover ? node("img", { src: `/showcase/${enc(s.slug)}/cover.jpg`, alt: "", loading: "lazy", width: 320, height: 200 }) : "",
    node("span", { className: "showcase-card-text" },
      node("strong", { textContent: s.title }),
      node("span", { className: "hint", textContent: s.date }),
      node("span", { textContent: s.summary }),
      facts));
  btn.setAttribute("aria-pressed", String(st.open === s.slug));
  return btn;
}

function render() {
  const body = $("#showcase-body");
  if (!body) return;
  body.replaceChildren();
  if (st.list === null) { body.append(node("p", { className: "hint", textContent: "Loading showcases…" })); return; }
  if (!st.list.length) {
    body.append(node("p", { textContent: "No showcases built yet. Build one with: python3 scripts/build_showcase.py" }));
  } else {
    body.append(node("div", { className: "showcase-cards" }, ...st.list.map(card)));
  }
  if (st.error) body.append(node("p", { className: "error", textContent: st.error }));
  if (st.open && st.url) {
    const bar = node("div", { className: "showcase-bar" },
      node("span", { className: "hint", textContent: "Running on its own local port, apart from this dashboard. The apps are the models' files, unedited." }),
      node("a", { href: st.url, target: "_blank", rel: "noopener", className: "mini ghost", textContent: "Open in a new tab ↗" }));
    // allow-same-origin keeps the gallery's own origin (the preview port), not this one: it needs it to load the apps
    // and for their localStorage. Modals: several apps confirm a delete or alert on bad input. No top navigation.
    const frame = node("iframe", { className: "showcase-frame", src: st.url, title: "Showcase gallery",
      sandbox: "allow-scripts allow-same-origin allow-forms allow-modals allow-pointer-lock allow-downloads",
      allow: "autoplay; fullscreen" });
    body.append(bar, frame);
  } else if (st.open && !st.error) {
    body.append(node("p", { className: "hint", textContent: "Starting the gallery…" }));
  }
}

let loaded = false;
function maybeLoad() {
  if (loaded) return;
  const sec = $("#showcase");
  if (!sec || sec.getAttribute("data-view-hidden") === "true") return;
  loaded = true; load();
}
new MutationObserver(maybeLoad).observe(document.body, { attributes: true, subtree: true, attributeFilter: ["data-view-hidden"] });
addEventListener("hashchange", maybeLoad);
maybeLoad();
window.labShowcase = { load, open };
})();
