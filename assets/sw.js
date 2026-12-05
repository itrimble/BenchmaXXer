// BenchmaXXer service worker: makes the dashboard installable and lets its shell open offline.
// Only the app shell (the page, its CSS/JS and the images under /assets/) is cached, network first, so a fresh server
// always wins and the cached copy is used only when the lab cannot be reached. Live data (/catalog, /events, /runs,
// transcripts, media, artifacts) and every POST pass straight through: the dashboard never shows a cached reading.
const CACHE = "benchmaxxer-shell-v8";
const SHELL = [
  "/",
  "/manifest.webmanifest",
  "/assets/app.css", "/assets/live.css", "/assets/ui.css", "/assets/showcase.css",
  "/assets/plain.js", "/assets/app.js", "/assets/model.js", "/assets/model-traits.js", "/assets/outputs.js",
  "/assets/score-detail.js", "/assets/leaderboard.js", "/assets/overview.js", "/assets/charts.js",
  "/assets/splitter.js", "/assets/labmap.js", "/assets/session.js", "/assets/file-viewer.js", "/assets/judge.js", "/assets/showcase.js",
  "/assets/xterm.css", "/assets/xterm.js", "/assets/xterm-fit.js", "/assets/regular-terminal.js",
  "/assets/code-workspace.js",
  "/assets/breakdown.js",
  "/assets/serving.js",
  "/assets/command-lines.js",
  "/assets/benchmaxxer-logo.png", "/assets/benchmaxxer-mark.png", "/assets/benchmaxxer-favicon.png",
  "/assets/icon-192.png", "/assets/icon-512.png", "/assets/space-grotesk.ttf", "/assets/bosgame-m5.png",
  "/assets/fonts/barlow-400.woff2", "/assets/fonts/barlow-500.woff2", "/assets/fonts/barlow-700.woff2",
  "/assets/fonts/barlow-condensed-400.woff2", "/assets/fonts/barlow-condensed-600.woff2",
];

self.addEventListener("install", event => {
  // Best effort: a missing file must not stop the worker installing.
  event.waitUntil(caches.open(CACHE).then(cache => Promise.all(SHELL.map(url => cache.add(url).catch(() => null)))));
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

function isShell(url, request) {
  if (request.method !== "GET" || url.origin !== self.location.origin) return false;
  if (request.mode === "navigate") return url.pathname === "/";
  return url.pathname === "/manifest.webmanifest" || /^\/assets\/[A-Za-z0-9._-]+\.(css|js|png|svg|ttf|woff2)$/.test(url.pathname);
}

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (!isShell(url, event.request)) return;   // live data and actions: the browser handles them as if no worker existed
  const key = event.request.mode === "navigate" ? "/" : url.pathname;
  event.respondWith(fetch(event.request).then(response => {
    if (response.ok) {
      const copy = response.clone();
      caches.open(CACHE).then(cache => cache.put(key, copy));
    }
    return response;
  }).catch(() => caches.match(key).then(hit => hit || Response.error())));
});
