// Lab map section: the page at /lab-map (lab_map.py) in a same-origin frame, sized to its content.
(() => {
  const frame = document.getElementById("labmap-frame");
  const rescan = document.getElementById("labmap-rescan");
  if (!frame) return;
  const fit = () => {
    try {
      const doc = frame.contentDocument;
      if (doc?.documentElement) frame.style.height = `${doc.documentElement.scrollHeight + 8}px`;
    } catch (_) { /* same origin; nothing to measure until it has loaded */ }
  };
  frame.addEventListener("load", () => { fit(); setTimeout(fit, 400); });
  window.addEventListener("resize", () => requestAnimationFrame(fit));
  const badge = document.getElementById("nav-labmap-count");
  const watch = async () => {
    try {
      const w = await (await fetch("/lab-watch")).json();
      if (badge) { badge.textContent = String(w.count || ""); badge.hidden = !w.count; badge.title = `${w.count} lab warnings`; }
    } catch (_) { /* the badge is optional; the section still loads */ }
  };
  watch();
  setInterval(watch, 5 * 60 * 1000);
  rescan?.addEventListener("click", () => {
    rescan.disabled = true;
    rescan.textContent = "Scanning…";
    frame.addEventListener("load", () => { rescan.disabled = false; rescan.textContent = "Rescan hosts"; watch(); }, { once: true });
    const light = ["light", "industry"].includes(document.documentElement.dataset.theme);
    frame.src = `/lab-map?theme=${light ? "light" : "dark"}&force=1&t=${Date.now()}`;
  });
})();
