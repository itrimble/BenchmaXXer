# Kanban: Run My Actual Shoot. Evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/kanban-board/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

No fixture. The shoot schedule (*Low Tide at Gull Point*, 4 columns, 12 cards, 5 labels) is original and inline.
The original prompt's "existing Luke rubric" scored a different task (`hermesai/benchmarks/luke-coding`) and is
replaced by the explicit acceptance checks and the scripted checks below. Nothing in this folder reaches the candidate.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Operation results | 17 | `score.py`: every result of 5 hidden op lists (moves, CRUD, columns, search, errors) vs `reference_board.py` |
| Boards after ops | 8 | `score.py`: `result.json` board and `STATE_DIR/board.json` both equal the reference board |
| Errors change nothing | 5 | `score.py`: all 17 results of the error list exact and the board unchanged apart from the valid ops |
| Persistence across runs | 5 | `score.py`: two `ops` processes sharing STATE_DIR |
| Determinism, build | 10 | byte-identical repeat (5); `bench/run.sh build` exits 0 (5) |
| Browser checks | 25 | `ui_check.mjs` (Playwright) against `bench/run.sh serve`: load 3, drag 4, keyboard move/reorder/delete 5, column reorder 3, search + label filter 5, page reload 2, server restart + CLI edit visible 3 |
| Production-task clarity | 20 | judged: the same timed production task (below) on the capture; steps, wrong moves, state before/after reload |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; unreproduced claims cost these points |

Scripted share: **70 of 100**. Old split: correctness (60) = ops, boards, errors, browser checks (55) + build;
reliability (20) = persistence, determinism and the reload/restart browser checks. Preference is not scored.

Browser checks run in two sandbox containers: phase 1 on a fresh state (the scorer picks a free port), then `ops`
moves c1 to the top of Done while the server is down, then phase 2 restarts `serve` and checks the page equals
`board.json`. Playwright is resolved only from the image's global npm root (`npm root -g`, or
`BENCH_PLAYWRIGHT_ROOT`), never from the workspace. If it is missing the report carries `harness_problem` and the 25
browser points are 0 until re-run: fix the image, do not hand the points out.

Run `python3 score.py WORKSPACE --out score.json`. Candidate code runs only inside the sandbox image via podman
(`--network=none`, workspace copy the only writable mount, each hidden input, including `ui_check.mjs`, copied
alone into a read-only `/inputs`). Without podman or the image the scorer exits 3 with score 0. `--unsafe-local`
is for mock self-tests only.

## Self-test (2026-11-25, `--unsafe-local`, macOS, Node 26.13, Playwright 1.65.1 headless shell)

`mocks/kanban-board/good` is an independent Node implementation (rules module, CLI, HTTP server, one-page UI), not
a wrapper of the Python reference, so the self-test also cross-checks the reference.

| Mock | Scripted | Notes |
|---|---|---|
| `good` | **70 / 70** | all 48 op results and 5 boards match the reference; all 7 browser checks pass |
| `bad` (`make_bad.sh`: CLI search case-sensitive; page Delete removes the card from the DOM only) | **64.3 / 70** | op results 16.3, keyboard check 0 (delete not saved); claims `crud`, `move-card`, `search-filter` flagged |

The first self-test attempt hit an unrelated local process on port 8765; the scorer now picks free ports.
Fail-closed: without podman the scorer exits 3 and scores 0. Not verified: inside the real podman image, including
whether Playwright is installed globally there.

## The timed production task (judged, for the capture)

Same task for every build, timed from first input: "Day 1 slipped. Move the drone plate to Post, add an urgent card
'Re-book harbour slot' to Prep at the top, find every permit card, delete the insurance certificate, put Shoot day
first, reload." Record steps, wrong moves and the board before and after reload.

## Capture for video and posts

On the virtual display at 1920x1080 / 60 fps: the agent session with counters; the timed production task in
`bench/run.sh play` with a visible key overlay; the Playwright phase 1 run (headed, slowed) as a second clip.
Label harness, model, quantisation, hardware and repeat number on every clip.

## Remaining one-shot risk

The page contract is strict (test ids, Shift+Arrow keys, Delete). A good board with different shortcuts loses up to
13 browser points; that is the price of scripted UI checks and the task says so. HTML5 drag versus pointer-event
drag: Playwright's `dragTo` drives both in Chromium, but a canvas-only board would fail the drag check.
