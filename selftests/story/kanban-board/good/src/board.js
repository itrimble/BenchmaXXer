// Board rules shared by the CLI and the server (mock candidate for the kanban-board scorer self-test).
'use strict';
const fs = require('fs'); const path = require('path');
const LABELS = ['cast', 'gear', 'location', 'permit', 'urgent'];
const SEED = {"columns":[
 {"id":"prep","title":"Prep","cards":[["c1","Confirm pier permit with harbour office",["permit","urgent"],"Office shuts Friday 16:00"],["c2","Book tide-safe call time",["location"],"Low tide 06:40 on day 1"],["c3","Fit wetsuit for Ana",["cast"],""],["c4","Charge six camera batteries",["gear"],""]]},
 {"id":"shoot","title":"Shoot day","cards":[["c5","Scene 4: rowboat at dawn",["cast","location"],"Needs flat water"],["c6","Scene 7: lighthouse stairs",["location"],"Caretaker has the keys"],["c7","Drone plate of the bay",["gear","permit"],"Ceiling 120 m"]]},
 {"id":"post","title":"Post","cards":[["c8","Sync day 1 dailies",["gear"],""],["c9","Temp score for the rowboat scene",[],"Try library cue 12"]]},
 {"id":"done","title":"Done","cards":[["c10","Cast read-through",["cast"],""],["c11","Scout Gull Point",["location"],""],["c12","Insurance certificate",["permit"],""]]}]};
function seed() {
  return {columns: SEED.columns.map(c => ({id: c.id, title: c.title, cards: c.cards.map(([id, title, labels, notes]) => ({id, title, labels, notes}))})), next_id: 13};
}
function load(dir) {
  const f = path.join(dir, 'board.json');
  if (fs.existsSync(f)) return JSON.parse(fs.readFileSync(f, 'utf8'));
  fs.mkdirSync(dir, {recursive: true}); const b = seed(); save(dir, b); return b;
}
function save(dir, b) { const f = path.join(dir, 'board.json'); fs.writeFileSync(f + '.tmp', JSON.stringify(b)); fs.renameSync(f + '.tmp', f); }
const isInt = v => Number.isInteger(v);
const clamp = (i, n) => Math.max(0, Math.min(n, i));
function labels(l) { if (!Array.isArray(l) || l.some(x => !LABELS.includes(x))) return null; return LABELS.filter(x => l.includes(x)); }
function title(t) { if (typeof t !== 'string') return null; t = t.trim(); return t.length >= 1 && t.length <= 120 ? t : null; }
function find(b, id) { for (const c of b.columns) { const i = c.cards.findIndex(k => k.id === id); if (i >= 0) return [c, i]; } return [null, -1]; }
const col = (b, id) => b.columns.find(c => c.id === id) || null;
const NF = {ok: false, error: 'not_found'}, BAD = {ok: false, error: 'invalid'};
function apply(b, op) {
  switch (op && op.op) {
    case 'create': {
      const c = col(b, op.column); if (!c) return NF;
      const t = title(op.title), l = labels(op.labels === undefined ? [] : op.labels), n = op.notes === undefined ? '' : op.notes;
      if (t === null || l === null || typeof n !== 'string' || (op.index !== undefined && !isInt(op.index))) return BAD;
      const id = 'c' + b.next_id++; c.cards.splice(op.index === undefined ? c.cards.length : clamp(op.index, c.cards.length), 0, {id, title: t, labels: l, notes: n});
      return {ok: true, id};
    }
    case 'update': {
      const [c, i] = find(b, op.id); if (!c) return NF; const k = {...c.cards[i]};
      if ('title' in op) k.title = title(op.title); if ('labels' in op) k.labels = labels(op.labels);
      if ('notes' in op) k.notes = typeof op.notes === 'string' ? op.notes : null;
      if (k.title === null || k.labels === null || k.notes === null) return BAD; c.cards[i] = k; return {ok: true};
    }
    case 'delete': { const [c, i] = find(b, op.id); if (!c) return NF; c.cards.splice(i, 1); return {ok: true}; }
    case 'move': {
      const [c, i] = find(b, op.id), d = col(b, op.to); if (!c || !d) return NF;
      if (op.index !== undefined && !isInt(op.index)) return BAD;
      const [k] = c.cards.splice(i, 1); d.cards.splice(op.index === undefined ? d.cards.length : clamp(op.index, d.cards.length), 0, k); return {ok: true};
    }
    case 'move_column': {
      const c = col(b, op.id); if (!c) return NF; if (!isInt(op.index)) return BAD;
      b.columns.splice(b.columns.indexOf(c), 1); b.columns.splice(clamp(op.index, b.columns.length), 0, c); return {ok: true};
    }
    case 'search': {
      const q = op.q === undefined ? '' : op.q; if (typeof q !== 'string' || (op.label !== undefined && op.label !== null && !LABELS.includes(op.label))) return BAD;
      const s = q.trim().toLowerCase(); const m = [];
      for (const c of b.columns) for (const k of c.cards) {
        if (s && !k.title.toLowerCase().includes(s) && !k.notes.toLowerCase().includes(s)) continue;
        if (op.label && !k.labels.includes(op.label)) continue; m.push(k.id);
      }
      return {ok: true, matches: m};
    }
    default: return BAD;
  }
}
module.exports = {seed, load, save, apply, LABELS};
