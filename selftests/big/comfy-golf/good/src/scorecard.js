export function scorecardRows(results) {
  let total = 0, par = 0;
  const rows = results.map((r) => { total += r.score; par += r.par; return { hole: r.hole, par: r.par, score: r.score, to_par: r.score - r.par }; });
  return { rows, total, par, to_par: total - par };
}

export function formatScorecard(results) {
  const card = scorecardRows(results);
  const sign = (n) => (n > 0 ? `+${n}` : n === 0 ? "E" : `${n}`);
  const lines = ["Hole        Par  Score  +/-"];
  for (const r of card.rows) lines.push(`${r.hole.padEnd(11)} ${String(r.par).padStart(3)}  ${String(r.score).padStart(5)}  ${sign(r.to_par).padStart(3)}`);
  lines.push(`${"Total".padEnd(11)} ${String(card.par).padStart(3)}  ${String(card.total).padStart(5)}  ${sign(card.to_par).padStart(3)}`);
  return lines.join("\n");
}
