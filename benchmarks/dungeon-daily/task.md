# Daily Dungeon: Same Seed, Different Escape

Build an original top-down procedural escape game for the browser, from an empty workspace. Every seed makes a
dungeon with three runes to collect, an exit, a torch that burns down, and two different routes to the exit; a
daily seed gives everyone the same dungeon each day. A full run should take a player about five minutes. Plain
HTML/CSS/JavaScript; assume no npm packages. Original art and sound only.

## Maps

A map is 48 columns by 32 rows of characters: `#` wall, `.` floor, `S` start, `E` exit, `r` rune, `o` oil. Row 0 is
the top; `U` is y - 1, `D` y + 1, `L` x - 1, `R` x + 1. Moves are 4-directional.

Your generator is your own design, but for **every** unsigned 32-bit seed it must produce a map that:

1. is exactly 48 x 32 using only those characters, with walls all around the border;
2. has exactly one `S`, one `E`, three `r` and two to six `o`;
3. lets the player reach every `E`, `r` and `o` from `S`;
4. has two routes from `S` to `E` that share no cell except `S` and `E`;
5. has a shortest `S`-to-`E` path of at least 30 moves;
6. has floor (every non-`#` cell inside the border) covering 35% to 65% of the 46 x 30 interior;
7. is a pure function of the seed: no `Math.random`, no clock. Different seeds give different maps: the evaluator
   checks that its own 20 seeds give 20 distinct maps.

Daily seed: the 32-bit FNV-1a hash of the UTF-8 date string `YYYY-MM-DD` (offset basis `0x811C9DC5`, prime
`0x01000193`; for each byte `h = (h XOR byte) * prime mod 2^32` — in JavaScript use
`Math.imul(h ^ byte, 0x01000193) >>> 0` because plain `*` overflows `2^53`).

## Rules (exact)

- The player starts on `S`. A move into `#` is a bump: no movement and no turn. Any other move takes one turn.
- Entering `r` collects it (the cell becomes `.`). Entering `o` refills the torch (the cell becomes `.`).
- Entering `E` with all three runes escapes. Before that `E` is ordinary floor. Moves after escaping (and any character
  in `moves` other than `U`, `D`, `L`, `R`) are ignored and counted in `ignored`.
- Torch radius = `max(2, 8 - floor(t / 25))`, where `t` is the number of turns since the last refill (or since the
  start).
- Field of view from the player at `(px, py)` with radius `r`: cell `(x, y)` is visible if
  `(x - px)^2 + (y - py)^2 <= r^2` and no cell strictly between the two ends of `line(px, py, x, y)` is a wall.
  Walls themselves can be visible. `line` is exactly:

```
dx = |x1 - x0|; dy = -|y1 - y0|; sx = x0 < x1 ? 1 : -1; sy = y0 < y1 ? 1 : -1; err = dx + dy
loop: emit (x0, y0); if x0 == x1 and y0 == y1: stop
      e2 = 2 * err; if e2 >= dy: err += dy; x0 += sx
                    if e2 <= dx: err += dx; y0 += sy
```

- Explored cells are every cell visible at the start or after any move (bumps do not change visibility).

Draw only explored cells; dim the ones not visible now. Walls block both light and movement. Make the two routes
feel different (for example one long and lit by oil, one short and dark), and show the daily seed and date.

## Scripted interface (required, used for scoring)

Headless in Node, JSON outputs, compact or pretty (all four `OUT.json` arguments are file paths, not directories;
write `"seed"` as a JSON integer, not a string):

- `bench/run.sh gen SEED OUT.json` writes `{"seed": n, "width": 48, "height": 32, "tiles": ["####...", ...]}`.
- `bench/run.sh daily YYYY-MM-DD OUT.json` writes the same object for that day's seed, plus `"date"`.
- `bench/run.sh fov IN.json OUT.json`: input `{"tiles": [...], "x": 5, "y": 7, "radius": 6}`; output
  `{"visible": [[x, y], ...]}` sorted by y, then x.
- `bench/run.sh replay IN.json OUT.json`: input `{"tiles": [...], "moves": "UURDL..."}` or
  `{"seed": n, "moves": "..."}` (your own map for that seed). Output: `{"turns", "bumps", "runes", "escaped",
  "ignored", "pos": [x, y], "radius", "visible", "explored"}`, where `visible` and `explored` are cell counts after
  the last move and `ignored` counts moves after escaping. Exactly these keys, e.g. `{"turns": 41, "bumps": 3,
  "runes": 3, "escaped": true, "ignored": 2, "pos": [12, 7], "radius": 7, "visible": 60, "explored": 400}`.

Browser hook: `bench/run.sh build` leaves `dist/index.html`, which runs from `file://` with no network. Opened as
`dist/index.html#bench=<base64url of {"cmd": "fov" | "replay" | "gen", "input": ...}>` (for `gen` the input is
`{"seed": n}`), it writes the same output object as the matching command as the text of
`<pre id="bench-result">`, no click needed. Otherwise it is the game.

## Acceptance checks (report each in bench/results.json)

1. `twenty-seeds`: 20 seeds of your choice all meet rules 1-6; list them.
2. `same-seed-twice`: `gen` twice per seed gives byte-identical output.
3. `daily`: `daily` uses the FNV-1a seed and matches `gen` for that seed.
4. `light-blocked`: a wall hides the cells behind it (show a `fov` case).
5. `movement-blocked`: moving into a wall is a bump.
6. `playable`: `bench/run.sh play` opens the game; a seed can be escaped by both routes.

The hidden evaluator checks rules 1-7 on its own seeds and compares `daily`, `fov` and `replay` exactly.
