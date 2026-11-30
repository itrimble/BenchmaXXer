// Browser checks for kanban-board (evaluator-only). Run by score.py inside the sandbox, next to the candidate's
// `bench/run.sh serve`. Usage: node ui_check.mjs phase1|phase2 URL BOARD_JSON
// Playwright is loaded only from the global npm root (or BENCH_PLAYWRIGHT_ROOT), never from the workspace.
import { createRequire } from 'module';
import fs from 'fs';
import path from 'path';

const [phase, url, boardPath] = process.argv.slice(2);
const out = { phase, checks: {}, notes: [] };
const done = (code = 0) => { process.stdout.write(JSON.stringify(out) + '\n'); process.exit(code); };

let pw = null;
// Only root-owned locations: the candidate's server runs beside this check as the bench user, so a copy under
// $HOME (or a path from `npm root -g`, which reads the writable ~/.npmrc) could be swapped before it loads.
// The sandbox image installs Playwright globally as root (sandbox/Containerfile).
const roots = [process.env.BENCH_PLAYWRIGHT_ROOT, '/usr/lib/node_modules'];
for (const r of roots.filter(Boolean)) {
  try { pw = createRequire(path.join(r, 'noop.js'))(path.join(r, 'playwright')); break; } catch {}
}
if (!pw) { out.error = 'playwright not available to the evaluator'; done(3); }

const sleep = ms => new Promise(r => setTimeout(r, ms));
const readBoard = () => { try { return JSON.parse(fs.readFileSync(boardPath, 'utf8')); } catch { return null; } };
async function waitBoard(pred, ms = 4000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { const b = readBoard(); if (b && pred(b)) return b; await sleep(100); }
  return readBoard();
}
const colOf = (b, id) => b.columns.find(c => c.cards.some(k => k.id === id))?.id;
const cardsOf = (b, cid) => (b.columns.find(c => c.id === cid)?.cards || []).map(k => k.id);
async function domBoard(page) {
  return page.$$eval('[data-testid="column"]', cols => cols.map(c => ({
    id: c.getAttribute('data-column-id'),
    cards: [...c.querySelectorAll('[data-testid="card"]')].filter(e => !e.hidden && e.offsetParent !== null)
      .map(e => e.getAttribute('data-card-id')) })));
}
const sameAsFile = (dom, b) => JSON.stringify(dom) === JSON.stringify(b.columns.map(c => ({ id: c.id, cards: c.cards.map(k => k.id) })));
async function visibleIds(page) {
  return page.$$eval('[data-testid="card"]', els => els.filter(e => !e.hidden && e.offsetParent !== null).map(e => e.getAttribute('data-card-id')));
}
const matches = (b, q, label) => b.columns.flatMap(c => c.cards).filter(k =>
  (!q || k.title.toLowerCase().includes(q) || k.notes.toLowerCase().includes(q)) && (!label || k.labels.includes(label))).map(k => k.id);

async function step(name, fn) {
  try { out.checks[name] = !!(await fn()); } catch (e) { out.checks[name] = false; out.notes.push(`${name}: ${String(e).slice(0, 200)}`); }
}

const browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-dev-shm-usage'] });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
let loaded = false;
for (let i = 0; i < 20 && !loaded; i++) {
  try { await page.goto(url, { timeout: 2000 }); await page.waitForSelector('[data-testid="card"]', { timeout: 3000 }); loaded = true; }
  catch { await sleep(500); }
}
if (!loaded) { out.error = 'page did not load'; await browser.close(); done(1); }

if (phase === 'phase1') {
  await step('load', async () => {
    const b = readBoard();
    return b && sameAsFile(await domBoard(page), b) && cardsOf(b, 'prep').join() === 'c1,c2,c3,c4';
  });
  await step('drag', async () => {
    await page.locator('[data-testid="card"][data-card-id="c3"]').first()
      .dragTo(page.locator('[data-testid="column"][data-column-id="post"]').first());
    const b = await waitBoard(x => colOf(x, 'c3') === 'post');
    await sleep(300);
    return colOf(b, 'c3') === 'post' && (await domBoard(page)).find(c => c.id === 'post').cards.includes('c3');
  });
  await step('keyboard', async () => {
    const before = cardsOf(readBoard(), 'prep');
    await page.locator('[data-testid="card"][data-card-id="c5"]').first().focus();
    await page.keyboard.press('Shift+ArrowLeft');
    let b = await waitBoard(x => colOf(x, 'c5') === 'prep');
    const ok1 = cardsOf(b, 'prep').join() === [...before, 'c5'].join();
    await sleep(300);
    await page.keyboard.press('Shift+ArrowUp');  // focus must have stayed on c5
    const want = [...before.slice(0, -1), 'c5', before[before.length - 1]].join();
    b = await waitBoard(x => cardsOf(x, 'prep').join() === want);
    const ok2 = cardsOf(b, 'prep').join() === want;
    await page.locator('[data-testid="card"][data-card-id="c8"]').first().focus();
    await page.keyboard.press('Delete');
    b = await waitBoard(x => !colOf(x, 'c8'));
    const ok3 = !colOf(b, 'c8') && !(await visibleIds(page)).includes('c8');
    if (!(ok1 && ok2 && ok3)) out.notes.push(`keyboard: left ${ok1}, up ${ok2}, delete ${ok3}`);
    return ok1 && ok2 && ok3;
  });
  await step('column', async () => {
    await page.locator('[data-testid="column"][data-column-id="shoot"] [data-testid="column-header"]').first().focus();
    await page.keyboard.press('Shift+ArrowLeft');
    const b = await waitBoard(x => x.columns[0].id === 'shoot');
    const order = b.columns.map(c => c.id).join();
    if (order !== 'shoot,prep,post,done') out.notes.push(`column order ${order}`);
    return order === 'shoot,prep,post,done';
  });
  await step('search', async () => {
    const b = readBoard();
    const search = page.locator('[data-testid="search"]'), filter = page.locator('[data-testid="label-filter"]');
    await search.fill('ROWBOAT'); await sleep(400);
    const s1 = (await visibleIds(page)).sort().join() === matches(b, 'rowboat').sort().join();
    await search.fill(''); await filter.selectOption('permit'); await sleep(400);
    const s2 = (await visibleIds(page)).sort().join() === matches(b, '', 'permit').sort().join();
    await search.fill('drone'); await sleep(400);
    const s3 = (await visibleIds(page)).join() === 'c7';
    await search.fill(''); await filter.selectOption(''); await sleep(300);
    if (!(s1 && s2 && s3)) out.notes.push(`search: text ${s1}, label ${s2}, both ${s3}`);
    return s1 && s2 && s3;
  });
  await step('reload_page', async () => {
    await page.reload(); await page.waitForSelector('[data-testid="card"]', { timeout: 5000 });
    return sameAsFile(await domBoard(page), readBoard());
  });
} else {
  await step('restart_and_cli', async () => {
    const b = readBoard();
    return sameAsFile(await domBoard(page), b) && cardsOf(b, 'done')[0] === 'c1';
  });
}
await browser.close();
done(0);
