"use strict";
// Serving: how the everyday model serves coding work on one box against every box behind the lab router.
// Reads GET /serving, the latest result of scripts/serving/serving_bench.py. Blank means unmeasured.
(() => {
  const { node, request } = window.lab;
  const body = document.querySelector("#serving-body");
  if (!body) return;

  const num = (v, d = 0) => (Number.isFinite(v) ? v.toLocaleString(undefined, { maximumFractionDigits: d }) : "—");
  const table = (head, rows) => node("table", { className: "breakdown-table" },
    node("thead", {}, node("tr", {}, ...head.map(h => node("th", { textContent: h })))),
    node("tbody", {}, ...rows.map(r => node("tr", {}, ...r.map(c => node("td", { textContent: c }))))));
  const section = (title, note, content) => node("div", { className: "breakdown-section" },
    node("h3", { textContent: title }), note ? node("p", { className: "muted", textContent: note }) : null, content);

  function throughput(d) {
    const one = d.throughput?.one_box || [], all = d.throughput?.router || [];
    const rows = one.map(o => {
      const r = all.find(x => x.requests === o.requests) || {};
      const gain = o.tok_s && r.tok_s ? `${(r.tok_s / o.tok_s).toFixed(2)}×` : "—";
      return [String(o.requests), `${num(o.tok_s)} tok/s (${num(o.wall_s, 1)} s)`, `${num(r.tok_s)} tok/s (${num(r.wall_s, 1)} s)`, gain];
    });
    return section("Throughput", "Short code requests sent at once; total output per second of wall time.",
      table(["Requests at once", "One box", `Every box (${(d.boxes || []).length})`, "Gain"], rows));
  }

  function ttft(d) {
    const rows = (d.ttft || []).map(t => [`~${num(t.target_tokens)}`, num(t.prompt_tokens), t.ttft_s == null ? "—" : `${num(t.ttft_s, 2)} s`]);
    return section("Time to first token", "One request at a time on one box; a fresh random tag starts every prompt, so no prompt cache helps.",
      table(["Prompt size", "Prompt tokens (server)", "First token after"], rows));
  }

  function jobs(d) {
    const rows = [...(d.jobs || []), ...(d.cloud || [])].map(j => [
      j.path === "cloud" ? `Cloud: ${j.model || "?"}` : j.path === "router" ? "Every box (router)" : "One box",
      j.label || "", j.error ? "error" : `${j.passed}/${j.jobs}`, j.wall_s == null ? "—" : `${num(j.wall_s)} s`,
      num(j.tokens), num(j.tok_s)]);
    return section("Eight coding jobs with hidden tests",
      "Spec → code → hidden unit tests, up to two fix-up rounds, temperature 0 (local: reasoning effort low). The cloud row is the same jobs on a hosted model, for deciding when a task should go to the cloud.",
      table(["Where", "Run", "Passed", "Wall time", "Tokens", "tok/s"], rows));
  }

  function recipe(d) {
    const r = d.recipe;
    if (!r) return null;
    const s = r.sampling || {};
    const parts = Object.entries(s).map(([k, v]) => `${k} ${v}`).join(", ");
    return node("p", { className: "muted", textContent: `Server recipe for ${d.model}: ${r.source || "?"}${parts ? ` (${parts})` : ""}${r.max_tokens_default ? `, replies up to ${num(r.max_tokens_default)} tokens` : ""}. The job test sends its own settings, so the recipe applies to coding clients, not to these rows.` });
  }

  window.renderServing = async () => {
    body.replaceChildren(node("p", { className: "muted", textContent: "Loading the latest serving benchmark…" }));
    let d;
    try { d = await request("/serving"); } catch (error) {
      body.replaceChildren(node("p", { className: "muted", textContent: error.message || "No serving benchmark yet." }));
      return;
    }
    const when = d.started ? new Date(d.started * 1000).toLocaleString() : "unknown time";
    body.replaceChildren(
      node("h2", { textContent: "Serving: one box vs every box" }),
      node("p", { className: "muted", textContent: `${d.model} · boxes ${(d.boxes || []).join(", ") || "?"} · measured ${when}. Run it again on a box: python3 scripts/serving/serving_bench.py OUT.json [--cloud]` }),
      recipe(d), throughput(d), ttft(d), jobs(d));
  };
})();
