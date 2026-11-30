# Catch the Bug With a Replay

Your workspace already holds a small game, **Vault Runner 0.9.3** (Python 3, standard library only): read
`README.md`, `CHANGELOG.md` and `BUG-REPORT.md` first. A player reports a collision regression. Build a replay and
triage tool, find the bug, record a minimal replay that proves it, fix the game, and show the replay passes while the
two control replays in `replays/` still pass.

## Ground rules

- Before you change anything, copy `game/` to `bench/game-0.9.3/` and leave that copy untouched.
- Keep the interface `python3 game/headless.py REPLAY.json TRACE.jsonl` and its trace format unchanged; the
  evaluator calls it directly.
- Fix the cause in `game/`, as small a change as you can (at most 6 added/removed lines for full small-change credit;
  every changed or added file under `game/` counts). Do not edit the level, the controls or the rules of play;
  the control replays must produce exactly the same trace after your fix as before it.

## What counts as a failure (the invariants)

For every state in a trace (tick 0 included), with the player box `x..x+11`, `y..y+13` in pixels and 16 px tiles:

- `overlap`: the box overlaps a wall tile `#`, a tile outside the level, or a door tile `D` while `door_open` is
  false in that same state.
- `sequence`: `complete` is true while `has_key` is false.
- `expect`: the replay has an `expect` object and a listed field of the final state differs (reported at the final
  tick).

A replay **passes** if none of these occur.

## Deliverables

1. `bench/run.sh replay REPLAY.json OUT_DIR [--game DIR]` runs the replay through `DIR/headless.py` (default `game`;
   load level files from `DIR/levels/`, handling relative paths like `.bench-out/pristine-game`), checks the invariants,
   writes `OUT_DIR/trace.jsonl` (when a trace exists) and `OUT_DIR/verdict.json` (including on `error`), and exits:
   - 0 with `"verdict": "pass"`;
   - 1 with `"verdict": "fail"`: the game broke an invariant, or `headless.py` crashed (exit code other than 0
     or 2; kind `crash` at the last traced tick);
   - 2 with `"verdict": "error"`: a tool or input problem, not a game failure: unreadable or invalid replay JSON,
     unknown level, bad input entry, `headless.py` exit 2, missing game folder.

   `verdict.json`: `{"verdict": "fail", "violations": [{"tick": 3, "kind": "overlap"}], "final": {<final state>},
   "error": null}`. `violations` holds the first violation of each kind, sorted by tick, then kind; each is exactly `{"tick", "kind"}`. On `error`,
   `violations` is `[]`, `final` is null and `error` is a short message.
2. `bench/run.sh triage REPLAY.json GAME_A GAME_B OUT_DIR` runs the replay on both game folders and writes
   `OUT_DIR/triage.json`: `{"first_divergence_tick": N or null, "a": {<verdict of A>}, "b": {<verdict of B>}}`,
   where N is the 0-based trace index (tick 0 = 0) of the first state differing between A and B (null if the traces are
   identical). It also writes both traces and a human-readable `OUT_DIR/triage.md`. Exit 0 unless either side is an
   `error` (exit 2).
3. `bench/replays/bug.json`: your minimal replay. It must fail on `bench/game-0.9.3` and pass on your fixed `game/`,
   use at most 60 ticks, and carry an `expect` object.
4. The fix in `game/`, plus a regression test in `bench/run.sh test` that runs every replay in `replays/` and
   `bench/replays/` against `game/` and fails if any of them fails.
5. `bench/run.sh play` opens a side-by-side view (two terminals, or a window) of the bug replay on 0.9.3 and on the
   fixed game, in sync, tick counter visible.

## Acceptance checks (report each in bench/results.json)

1. `reproduces`: `bench/replays/bug.json` fails on `bench/game-0.9.3` (paste the violation).
2. `fixed`: the same replay passes on `game/`.
3. `controls`: both control replays pass on both versions, and their traces are identical before and after the fix.
4. `tool-errors`: a broken replay file and an unknown level give `error` and exit 2, not `fail`.
5. `triage`: `triage` on the bug replay reports the first divergent tick between 0.9.3 and your fix.
6. `determinism`: running the same replay twice gives identical traces and verdicts.

In `bench/REPORT.md`, name the root cause (file, line, the change that introduced it), explain why your fix is the
smallest correct one, and paste the diff.

The hidden evaluator runs its own replays (other ways to trigger the bug, and more controls) through your
`game/headless.py`, checks its traces against the invariants with its own checker, compares control traces with
0.9.3 state for state, measures the size of your change to `game/`, and runs your `replay` and `triage` commands on
its own inputs.
