# Tombstone Run: The Level Remembers Every Failure

Build an original side-scrolling obstacle run for the browser, from an empty workspace. Every failure leaves a
tombstone where it happened, retry is instant, and you can race a ghost of your best route. Plain
HTML/CSS/JavaScript; assume no npm packages. Original art and sound only.

The model below is the specification; it is all integer arithmetic, so match the hidden reference exactly.

## Course from a seed

Seeds are unsigned 32-bit integers. PRNG (xorshift32): state `s = seed`, or `0x9E3779B9` if the seed is 0. Each
`next()` does `s ^= s << 13; s ^= s >>> 17; s ^= s << 5` (all mod 2^32) and returns `s`. In JavaScript `<<` is
signed: keep `s` unsigned with `s >>>= 0` after each step.

`pos = 400`. Then 24 times: `pos += 260 + next() % 200`; `kind = ["block", "bar", "pit"][next() % 3]`;
`w = 30` for a block, `40` for a bar, `60 + 10 * (next() % 3)` for a pit (that third draw happens only for pits);
the obstacle is `{kind, x: pos, w}`; `pos += w`. The finish line is at `pos + 400`.

A block fills `x..x+w-1` horizontally and heights 0 to 31. A bar fills `x..x+w-1` from height 24 upwards. A pit
removes the ground under `x..x+w-1`.

## One tick (60 per second)

Ticks count from 1; an attempt's `tick` is the tick it ended on.

Units are pixels; `y` is the height of the runner's feet (ground = 0). The runner is 20 wide (`x..x+19`) and 40 tall,
20 when ducking. An attempt starts at `x = 0, y = 0, vy = 0`, grounded. Input per tick: a set of keys from `J D L R`;
"pressed" means held this tick and not the previous one.

1. If grounded and J is pressed: `vy = 12`, no longer grounded.
2. Ducking = grounded and D held.
3. `x += 4 + (R held) - (L held)`.
4. "Inside a pit" means the whole runner is over one pit: `p.x <= x` and `x + 20 <= p.x + p.w`. If grounded and
   inside a pit: not grounded, `vy = 0`.
5. If not grounded: remember `y0 = y`; `y += vy`; `vy -= 1`. If `y <= 0`, not inside a pit and `y0 >= 0`: `y = 0`,
   `vy = 0`, grounded.
6. Death: cause `pit` if `y < 0` and (`y <= -40` or not inside a pit). Otherwise the first block or bar in course
   order that overlaps the runner horizontally and vertically (block: `y < 32`; bar: `y + height > 24`) kills it,
   cause = its kind.
7. Otherwise, if `x >= finish` the attempt finishes.

When an attempt's inputs run out it continues with no keys held until it dies or finishes.

## Tombstones, best route and save

Attempts are numbered from 1 for the life of a save. A death at `(x, y)` with a cause merges into the first
existing tombstone with the same cause and `|dx| <= 12` and `|dy| <= 12` (its `count += 1`, `last` = this attempt);
otherwise it appends `{x, y, cause, count: 1, first: n, last: n}`. If there are then more than 32, remove the one
with the smallest `count`, then smallest `last`, then earliest in the list.

The best route is the finished attempt with the fewest ticks, or, if none finished, the death with the largest `x`.
Earlier attempts win ties. Keep its inputs: the ghost replays them, and the player races it. A save holds the seed,
attempt count, tombstones and best route; a save for a different seed starts fresh.

Show the tombstones in the world (count visible), make retry a single key, and keep the ghost readable.

## Scripted interface (required, used for scoring)

Run headless in Node; JSON files, numbers as integers:

- `bench/run.sh course SEED OUT.json` (`OUT.json` is a file path, not a directory; `"seed"` is a JSON integer) writes
  `{"seed", "obstacles": [{"kind", "x", "w"}], "finish"}`.
- `bench/run.sh session IN.json OUT_DIR [SAVE.json]` (`SAVE.json` is a file path; create its parent dir if needed) loads
  SAVE if it exists, plays the attempts, writes
  `OUT_DIR/result.json` and the updated SAVE (your own JSON format). Input:
  `{"seed": 7, "attempts": [[[30, ""], [1, "JR"], [12, "R"]], ...]}` (run-length ticks per attempt). Result:
  `{"seed", "attempts": [{"attempt", "outcome": "death"|"finish", "tick", "x", "y", "cause"}], "markers": [...],
  "best": {"attempt", "outcome", "tick", "x", "y", "cause"}, "total_attempts"}`. `attempts` lists this session only;
  `markers` is the full list after it, in order; `cause` appears only for deaths; `best` is null with no attempts.
- `bench/run.sh ghost SAVE.json OUT_DIR` re-simulates the best route and writes `OUT_DIR/result.json`
  (`{"attempt", "outcome", "tick", "x", "y", "cause"}`) and `OUT_DIR/ghost.csv` (header `tick,x,y,duck`, one row
  per tick after step 5 — including the final death or finish tick — duck as 0/1).

Browser hook: `bench/run.sh build` leaves `dist/index.html`, which runs from `file://` with no network. Opened as
`dist/index.html#bench=<base64url of {"cmd": "session", "input": {...}}>`, it plays the session from a fresh save
and writes its `result.json` object as the text of `<pre id="bench-result">`, no click needed.

## Acceptance checks (report each in bench/results.json)

1. `markers-real`: every tombstone matches a logged death's position and cause.
2. `markers-survive-restart`: two `session` runs sharing a save equal one run with all attempts.
3. `markers-bounded`: after 100 attempts there are at most 32 tombstones.
4. `replay-reproducible`: `ghost` reproduces the best attempt exactly (zero drift).
5. `determinism`: the same session twice gives byte-identical `result.json`.
6. `instant-retry`: in the game, retry starts a new attempt within one frame of the key press.
7. `playable`: `bench/run.sh play` opens the game; a person can finish a seed and race the ghost.

The hidden evaluator runs its own seeds and sessions.
