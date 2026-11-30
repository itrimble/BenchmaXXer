"use strict";
// Rankings: why a run got its score. Points per scripted check (earned / max) from score.json, the points no script
// can award (manual or blind review), and the benchmark prompt's own rubric sentence. textContent only.
(function () {
const lab = window.lab;
const { node } = lab;
const fmt = n => Number.isInteger(n) ? String(n) : n.toFixed(1);

function scoreDetail(checks, blind) {
  if (!checks) return null;
  const pts = checks.points || [];
  const manual = checks.manual || [];
  const scripted = pts.reduce((a, p) => a + p.max, 0);
  const manualMax = manual.reduce((a, m) => a + m.max, 0);
  const rows = pts.map(p => node("tr", { className: p.got >= p.max ? "ok" : p.got > 0 ? "part" : "miss" },
    node("td", { textContent: p.name }),
    node("td", { className: "num", textContent: `${fmt(p.got)} / ${fmt(p.max)}` }),
    node("td", { className: "small muted", textContent: "scripted (score.py)" })));
  for (const m of manual) {
    const key = m.name.replace(/ /g, "_");
    const ai = blind?.ai?.items?.[key];
    const human = blind?.human?.items?.[key];
    if (ai && ai.median != null) {
      rows.push(node("tr", { className: "ai" },
        node("td", { textContent: m.name }),
        node("td", { className: "num", textContent: `${fmt(ai.median)} / ${fmt(m.max)}` }),
        node("td", { className: "small muted", textContent:
          `AI-judged blind · median of ${ai.samples} scores from ${ai.judges} judge${ai.judges === 1 ? "" : "s"}` +
          (ai.min !== ai.max_seen ? ` (range ${fmt(ai.min)}–${fmt(ai.max_seen)})` : "") +
          (ai.judge_spread != null ? ` · judge spread ${fmt(ai.judge_spread)}` : "") +
          (ai.injection ? " · a judge flagged text aimed at the judge" : "") })));
    } else {
      rows.push(node("tr", { className: "pending" },
        node("td", { textContent: m.name }),
        node("td", { className: "num", textContent: `— / ${fmt(m.max)}` }),
        node("td", { className: "small muted", textContent: `pending: ${ai?.pending || "not AI-judged yet"} — not in the score` })));
    }
    if (human != null) {
      rows.push(node("tr", { className: "ok" },
        node("td", { textContent: m.name + " (people)" }),
        node("td", { className: "num", textContent: `${fmt(human)} / ${fmt(m.max)}` }),
        node("td", { className: "small muted", textContent: `human blind review (${blind.human.judges})` })));
    }
  }
  // Unscored look ratings (e.g. golf's course look 0-10): shown after the points, never added to any total above.
  for (const l of checks.look || []) {
    const ai = blind?.ai?.look?.[l.key];
    const human = blind?.human?.look?.[l.key];
    rows.push(node("tr", { className: "look" + (ai?.median != null ? " ai" : " pending") },
      node("td", { textContent: `${l.name} (unscored)` }),
      node("td", { className: "num", textContent: `${ai?.median != null ? fmt(ai.median) : "—"} / ${fmt(l.max)}` }),
      node("td", { className: "small muted", textContent: ai?.median != null
        ? `AI-judged blind rating · median of ${ai.samples} from ${ai.judges} judge${ai.judges === 1 ? "" : "s"} · not points`
        : `rating pending: ${ai?.pending || "not AI-judged yet"} · not points` })));
    if (human != null) {
      rows.push(node("tr", { className: "look ok" },
        node("td", { textContent: `${l.name} (unscored, people)` }),
        node("td", { className: "num", textContent: `${fmt(human)} / ${fmt(l.max)}` }),
        node("td", { className: "small muted", textContent: "human blind rating · not points" })));
    }
  }
  return node("div", { className: "score-detail" },
    node("div", { className: "score-detail-head" },
      node("strong", { textContent: "Why this score" }),
      node("span", { className: "small muted", textContent:
        `Scripted checks award ${fmt(scripted)} points.` + (manualMax ? ` ${fmt(manualMax)} more are judged blind by AI models that are never told which model made the entry, never judge their own model family, and only count after passing calibration.` : "") })),
    rows.length ? node("table", { className: "score-detail-table" },
      node("thead", {}, node("tr", {}, ...["Rubric item", "Points", "Graded by"].map(h => node("th", { textContent: h })))),
      node("tbody", {}, ...rows)) : null,
    checks.rubric ? node("p", { className: "small muted rubric-line", textContent: "Benchmark rubric (from its prompt): " + checks.rubric }) : null);
}

function when(run) {
  const t = Number(run.started);
  if (!t) return "—";
  const d = new Date(t * 1000);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

// One line under the score: what the number covers, so 70/70 is not read as a perfect grade.
function scoreNote(checks, blind) {
  const manualMax = (checks?.manual || []).reduce((a, m) => a + m.max, 0);
  if (!manualMax) return null;
  const ai = blind?.ai;
  const judgedMax = (checks?.manual || []).filter(m => ai?.items?.[m.name.replace(/ /g, "_")]?.median != null)
    .reduce((a, m) => a + m.max, 0);
  const text = ai?.total != null
    ? `scripted · + ${fmt(ai.total)}/${fmt(judgedMax)} AI-judged` + (judgedMax < manualMax ? ` · ${fmt(manualMax - judgedMax)} pending` : "")
    : `scripted only · ${fmt(manualMax)} pts await AI judging`;
  return node("div", { className: "small muted lb-score-note", textContent: text });
}

// Small badges for unscored look ratings, e.g. "Look 7.5/10 (unscored)". Never part of the score or its note.
function lookBadges(checks, blind) {
  const out = [];
  for (const l of checks?.look || []) {
    const ai = blind?.ai?.look?.[l.key];
    const human = blind?.human?.look?.[l.key];
    if (ai?.median != null) {
      out.push(node("span", { className: "pm-badge dim lb-look",
        title: `${l.name}: blind AI rating, median of ${ai.samples} scores from ${ai.judges} judge${ai.judges === 1 ? "" : "s"}. Not part of the score.`,
        textContent: `Look ${fmt(ai.median)}/${fmt(l.max)} (unscored)` }));
    }
    if (human != null) {
      out.push(node("span", { className: "pm-badge dim lb-look",
        title: `${l.name}: mean blind rating from people (${blind.human.judges}). Not part of the score.`,
        textContent: `Look ${fmt(human)}/${fmt(l.max)} people (unscored)` }));
    }
  }
  return out.length ? node("div", { className: "lb-look-badges" }, ...out) : null;
}

lab.scoreDetail = scoreDetail;
lab.lookBadges = lookBadges;
lab.scoreNote = scoreNote;
lab.runWhen = when;
})();
