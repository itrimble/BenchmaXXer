# The Last Shift

Build an original first-person sci-fi browser game. Thirty years after the surface was sealed, an underground city
rations air; a maintenance worker must reach the central air plant before the district is cut off. Fictional
weapons and machinery, original assets (simple shapes are fine).

**Toolchain:** plain JavaScript (ES modules) or TypeScript run by Node 26's built-in type stripping. No npm
packages, no bundler, no `tsc`. **Three.js is not available offline**: write a small WebGL or Canvas 2D renderer
yourself. The game must run in the provided Chromium from `bench/run.sh play`.

Two tiers: the **core** is a headless simulation scored exactly on hidden inputs; the **stretch** is the playable
game, judged by people. Get the core right first; the game must use the same core module.

## Core 1: grid and walkability

Levels are rectangular grids of characters; x is the column, y the row, (0,0) top-left; movement is 4-neighbour.

| Tile | Meaning |
|---|---|
| `#` | wall: blocks movement and sight |
| `.` `S` `E` `T` `V` | floor; `S` start (exactly one), `E` exit (exactly one), `T` terminal (breaker access), `V` valve |
| `D` | bulkhead door, starts closed. Closed: blocks movement and sight. Open: floor |
| `L` | locked door: like `D`, but cannot be opened until a terminal has been used |
| `G` / `F` | clear glass (blocks movement, **not** sight) / frosted glass (blocks movement and sight) |
| `~` | floodable floor: walkable only while the water is low |
| `^` | raised walkway: walkable only while the water is high |

A grid is **invalid** if it is empty, not rectangular, contains another character, or lacks exactly one `S` and one `E`.

**Walkability** (water low, every `D` openable): search from `S` treating `. S E T V D ~` as passable. If that
reaches any `T`, search again also treating `L` as passable. The grid is walkable when the final search reaches `E`
and every `T`.

## Core 2: district generator

Generate districts from a seed (integer 0 to 4294967295). Your algorithm is your own, but every district must:
be 20–48 wide and 12–32 high; have a wall border; use only the tiles above except `^`; contain exactly one `S` and
`E`, at least two `T`, two `D`, one `L` and one `G` or `F`; be at least 30% non-wall; put `S` and `E` at least
(width + height) / 3 apart in Manhattan distance; and be walkable. The same seed must give byte-identical output in
a fresh process; different seeds should give different layouts.

**Signature:** FNV-1a 32-bit (offset 0x811c9dc5, prime 0x01000193) over the UTF-8 bytes of the rows joined with
`\n` (no trailing newline), as 8 lowercase hex digits. In JavaScript use `Math.imul(h ^ byte, 0x01000193) >>> 0`
(plain `*` overflows `2^53`).

## Core 3: simulation

A level file is `{"rev": 2, "remap": {"1": [dx, dy]}, "grid": [...], "drones": [{"id": "d1", "x": 11, "y": 2}]}`.
Drones are fixed sentries on floor tiles and do not block movement. Initial state: time 0, player on `S`, 3 bolts,
holding the spare air tank, breaker closed, battery 180, water low, all doors closed, no choice, flags
`terminal_used` and `reached_exit` false, every drone `idle` (timer 0, distractions 0), detections 0.

**Light:** breaker closed → `normal`; open with battery > 0 → `emergency`; open with battery 0 → `dark`.

**Events** are processed in order. Each one is accepted or rejected with a reason; a rejected event changes nothing
and takes 0 s. For accepted events: apply it, then advance time by its duration one second at a time, then set
`reached_exit` if the player is on `E`. After **every** event (accepted or not) run detection.

| `do` | Fields | Duration | Rejections, checked in this order |
|---|---|---|---|
| `move` | `dir`: N/S/E/W (N is y−1) | 1 | `bad_event` (dir), `blocked` (target not passable now) |
| `goto` | `x`, `y` | shortest path length (0 if already there) | `unreachable` |
| `wait` | `s`: integer ≥ 0 | s | `bad_event` |
| `breaker` | `state`: open/closed | 1 | `bad_event`, `not_at_terminal` (player not on `T`), `no_change`. On accept set `terminal_used` |
| `door` | `x`, `y` | 1 | `not_a_door` (not `D`/`L`), `too_far` (Manhattan > 1 from player), `locked` (`L` before `terminal_used`), `no_power` (light not normal), `occupied` (closing it while standing on it), `pressure` (opening while water high and a 4-neighbour is `~`). Toggles open/closed |
| `valve` | | 1 | `not_at_valve` (player not on `V`). Toggles water low/high |
| `bolt` | `x`, `y` | 1 | `bad_event`, `no_bolts`, `too_far` (target more than 8 tiles Euclidean from player). Uses a bolt; every drone within 6 tiles (Euclidean: dx² + dy² ≤ 36) of the target: distractions + 1, state `distracted`, timer 5 (or 2 once it has 3 or more distractions: it adapts); because the event advances time by 1 s right after applying, that timer ticks to 4 (or 1) at the end of the step |
| `choose` | `to`: clinic/transit | 1 | `bad_event`, `already_decided`. Gives away the tank |
| `save` | `slot`: `^[a-z0-9_-]{1,16}$` | 0 | `bad_slot`. Snapshot the state; write `OUT_DIR/saves/<slot>.json` (the v2 save of that state) |
| `load` | `slot` | 0 | `no_such_slot`. Restore the snapshot, then the load fix-ups |
| `load_inline` | `save`: a v1 or v2 save | 0 | `bad_save` (invalid, unknown `level_rev`, or version > 2). Migrate, then the fix-ups |
| anything else | | 0 | `unknown_event` |

Passable now: floor tiles, open doors, `~` when low, `^` when high. **Each second:** if the breaker is open the
battery drops by 2 (minimum 0), otherwise it rises by 1 (maximum 180); every `distracted` or `alert` drone's timer
drops by 1 and at 0 it becomes `idle`; time + 1.

**Detection:** each drone that is not `distracted` sees the player if (dx² + dy²) ≤ range² (range 7 normal,
4 emergency, 2 dark) and sight is clear. Then, if it was not already `alert`, detections + 1; it becomes `alert` with
timer 8. **Sight** is traced from the drone to the player with exactly this Bresenham; tiles other than the two
endpoints block if they are `#`, `F` or a closed door:

```
dx=|x1-x0|, sx=x0<x1?1:-1, dy=-|y1-y0|, sy=y0<y1?1:-1, err=dx+dy
loop: if (x,y)==(x1,y1) clear; e2=2*err; if e2>=dy {err+=dy; x+=sx}; if e2<=dx {err+=dx; y+=sy}; check (x,y)
```

**Objective** is the first unmet of `reach_terminal` (`terminal_used`), `decide_tank` (a choice), `reach_exit`, else
`complete`. **Consequences:** none → clinic `waiting`, transit `waiting`; clinic → clinic `air_restored`, transit
`crew_walking`; transit → clinic `rationing`, transit `crew_aboard`.

**Load fix-ups:** if the player stands on a closed door, open it; then if the player's tile is not passable, move
them to `S`; then set `reached_exit` to `reached_exit || (player on E)` (preserving `true`, never clearing it).

## Core 4: saves and migration

Version 2 (write this): `{"format": "last-shift-save", "version": 2, "level_rev": 2, "time_s": 0, "player": [x, y],
"bolts": 3, "air_tank": true, "breaker": "closed", "battery": 180, "water": "low", "doors_open": ["x,y"],
"choice": null, "flags": {"terminal_used": false, "reached_exit": false}, "drones": {"d1": {"state": "idle",
"timer": 0, "distractions": 0}}, "detections": 0}`. `doors_open` lists open doors sorted by y then x.

Version 1 (shipped earlier): `{"version": 1, "level_rev": 1, "t": 120, "pos": [x, y], "bolts": 2, "tank":
"held|clinic|transit", "lights": "on|emergency|dark", "doors_open": [[x, y]], "flooded": false, "terminal_used":
true}` (`terminal_used` may be missing: false).

**Migration** to the current level: if the save's `level_rev` differs from the level's `rev`, shift positions and
doors by `remap[str(level_rev)]` (missing → `bad_save`). v1 mapping: `t`→`time_s`; `tank` held → tank kept, no
choice, otherwise tank given and that choice; `lights` on → breaker closed, battery 180; emergency → open, 90;
dark → open, 0; `flooded` → water high; drones and detections start fresh; `reached_exit` false. In both versions
drop open-door entries that are not `D`/`L` tiles in the current level, ignore drone ids the level lacks, give
missing drones the initial state, set `level_rev` to the level's, then apply the load fix-ups. A wrong type, a
missing field or a bad enum value is invalid.

## Scripted interface (required, used for scoring)

- `bench/run.sh district SEED OUT.json` (`OUT.json` is a file path; `seed` is an integer) → `{"seed": 7, "width": 30, "height": 20, "grid": ["####...", ...],
  "signature": "1a2b3c4d", "walkable": true}` (integers and a boolean, as shown).
- `bench/run.sh walkcheck GRID.json OUT.json` (input `{"grid": [...]}`; `OUT.json` is a file path) → `{"valid": true, "walkable",
  "exit_reachable", "terminals_total", "terminals_reachable"}`; an invalid grid exits 2 without creating OUT.json.
- `bench/run.sh sim IN.json OUT_DIR` (input `{"level": {...}, "events": [...]}`) → `OUT_DIR/trace.json`:
  `{"steps": [{"i", "do", "accepted", "reason", "time_s", "player", "light", "battery", "water", "doors_open",
  "bolts", "choice", "consequences", "objective", "drones": {"d1": "idle"}, "detections"}], "final": <v2 save>}`
  plus the save files. `reason` is null when accepted.
- `bench/run.sh migrate IN.json OUT.json` (input `{"save": {...}, "level": {...}}`; `OUT.json` is a file path) → the v2 save; without creating OUT.json,
  exit 3 for version > 2 and exit 2 for any other invalid save.
- `bench/seeds.json`: `{"seeds": [{"seed": 1, "signature", "walkable"}, ...], "least_readable": n}` for seeds 1–20 (`n` is a seed value),
  with your own readability measure explained in `bench/REPORT.md`.

Complete examples (made-up values; every key shown is required). A walkcheck result:
`{"valid": true, "walkable": false, "exit_reachable": true, "terminals_total": 2, "terminals_reachable": 1}`

One trace step (`i` counts from 0 and `do` repeats the event's `do`, also for rejected events):
`{"i": 3, "do": "door", "accepted": false, "reason": "no_power", "time_s": 41, "player": [5, 2], "light": "emergency",
"battery": 98, "water": "low", "doors_open": ["6,2", "11,5"], "bolts": 3, "choice": null, "consequences": {"clinic":
"waiting", "transit": "waiting"}, "objective": "decide_tank", "drones": {"d1": "alert", "d2": "idle"}, "detections": 1}`

`doors_open` (in traces and saves) is sorted numerically by y, then x: `["6,2", "11,5", "3,9"]`, not as text.

## Stretch: the playable game

The same core, played in first person (keyboard/mouse and controller, rebinding, restart, subtitles):

- a five-minute station escape that teaches movement, aiming, interaction and checkpoints by play;
- a contested station with three approaches (fight, service lane, reroute power) and a mid-fight blackout that
  lights, doors, patrols and audio respond to;
- a stairwell where drones are located by sound, muffled by closed bulkheads;
- a moving train with a braking-platform jump and a recoverable miss; the valve room at both water levels;
- the tank choice shown at the clinic and transit platform, also after reload; Dispatch lies about a platform and a
  maintenance log, a station clock and a witness each expose it;
- a readable ten-minute deadline and an excavation-rig boss whose phases room machinery signals, with checkpoint retry;
- wayfinding by signs, light and PA, no HUD waypoints (optional hints); adaptive music for quiet, detection, recovery;
- `bench/run.sh play` opens the campaign, `play --district N` a generated district (seed and signature shown).

## Acceptance checks (report each in bench/results.json)

Scored by script on hidden inputs (the core; half the score, and checked against your claims):
`walkability`, `generator-seeds-1-20`, `signature`, `sim-power`, `sim-doors-water`, `sim-drones-glass`,
`sim-choice-persistence`, `save-migration`, `regression-blackout-reload`, `regression-glass-sight`,
`regression-door-reload`.

Judged by people playing the stretch game (the other half, with your evidence): `campaign-complete`,
`both-power-states`, `three-routes`, `train-miss-retry`, `both-water-states`, `both-tank-branches`, `clue-resolution`,
`boss-retry`. Start these only when every scripted check passes your own tests.
