# C++ Voxel Storm: Dig to Shelter

Build a seeded voxel world in **C++20 with CMake**, from an empty workspace: first-person navigation, digging and
building, chunk streaming, save/reload, and a storm during a short shelter challenge. Hidden seeds and walks are
scored headlessly, so this integer-only world model is the specification: follow it exactly.

## World model

- Blocks at integer (x, y, z), y up, 0 ≤ y ≤ 63. Ids: 0 air, 1 stone, 2 dirt, 3 grass, 4 sand, 5 plank.
- A chunk is 16 × 64 × 16: chunk (cx, cz) holds x in [16cx, 16cx + 15], same for z. Use floor division and non-negative
  local modulo `((x % 16) + 16) % 16` (x = −1 is in chunk −1, local x 15; x = −17 is in chunk −2, local x 15).
- `seed` is an unsigned 32-bit integer (`0` to `4294967295`; parse as `uint32_t`/`uint64_t`, not signed `std::stoi`).
- `hash32(a, b, s)`, all unsigned 32-bit with wraparound (a, b converted from signed two's complement):
  `h = s·0x9E3779B1 + a·0x85EBCA77 + b·0xC2B2AE3D; h ^= h>>15; h *= 0x2C1B3C6D; h ^= h>>12; h *= 0x297A2D39; h ^= h>>15`.
- `noise(x, z, s, c)`: i = floor(x/c), j = floor(z/c), fx = x − i·c, fz = z − j·c, L(p, q) = hash32(p, q, s) >> 16;
  top = L(i, j)(c − fx) + L(i+1, j)·fx; bottom = L(i, j+1)(c − fx) + L(i+1, j+1)·fx; return top(c − fz) + bottom·fz
  (use 64-bit).
- Height `H(x, z) = 12 + noise(x, z, seed, 32)·28 / (65535·1024) + noise(x, z, seed+1, 8)·8 / (65535·64)` with
  integer division; seed + 1 wraps at 2³².
- Column: y > H air; y = H grass if H ≥ 22, else sand; H − 3 ≤ y < H dirt; below that stone.
- **Chunk hash**: 64-bit FNV-1a (offset 0xcbf29ce484222325, prime 0x100000001b3) over the chunk's 16384 block ids
  as bytes, y outermost, then z, then x (local coordinates), printed as 16 lowercase hex digits.
- **Faces**: a chunk's mesh has one quad per face of a non-air block whose neighbour is air. Above y = 63 counts
  as air, below y = 0 as solid. Neighbours in other chunks use those chunks' real current blocks, loaded or not.
- **Streaming**: with view radius R and the player in chunk (pcx, pcz), exactly the chunks with |cx − pcx| ≤ R and
  |cz − pcz| ≤ R are loaded; the rest are unloaded. A chunk's mesh is built when it loads.
- **Edits**: `remove` sets a non-air block to air; `place` puts a plank into air. An edit is rejected (no change)
  if its chunk is not loaded, y is outside 0–63, or the target is already air (remove) or not air (place). Edits
  survive unloading and reloading. An edit rebuilds its chunk's mesh and the mesh of every loaded neighbour chunk
  that touches the edited block.
- **Shelter** at feet position (x, y, z): (x, y, z) and (x, y+1, z) are air; some block in (x, y+2..y+5, z) is
  solid; and in each of the four horizontal directions, at both y and y+1, a solid block lies 1, 2 or 3 steps away.
  Positions outside 0–63 count as air here.

## Scripted interface (required, used for scoring)

These run as plain CPU programs with `DISPLAY` unset:

- `bench/run.sh terrain IN.json OUT.json` (`OUT.json` is a file path, not a directory), input
  `{"seed": 1234, "chunks": [[0, 0], [-1, 3]]}`, output
  `{"seed": 1234, "chunks": [{"cx": 0, "cz": 0, "hash": "…", "faces": 417}, …]}` in input order, for the unedited world.
- `bench/run.sh walk IN.json OUT_DIR [SAVE_DIR]`. Input:
  `{"seed": 77, "view_radius": 2, "start": [8, 8], "commands": [{"goto": [x, z]}, {"remove": [x, y, z]},
  {"place": [x, y, z]}, {"shelter": [x, y, z]}], "report": [[0, 0], [1, 0]]}`. The player starts at `start` (x, z);
  `goto` moves it (streaming is immediate). With `SAVE_DIR` the world (seed, view radius, player, edits) is loaded from
  that save, streamed immediately around the saved player using the saved `view_radius`, and the input's `seed`,
  `view_radius` and `start` are ignored.
  Outputs: `OUT_DIR/walk.jsonl`, one line per command:
  `{"i": 0, "op": "remove", "ok": true, "loaded": 25, "player_chunk": [0, 0]}` (`ok`: goto true, edits
  applied or not, shelter true or false; exactly these five keys per line); `OUT_DIR/result.json`:
  `{"seed": 77, "player_chunk": [1, 1], "loaded": [[cx, cz], …], "rejected_edits": 5, "chunks": [{"cx": 0, "cz": 0,
  "hash": "…", "faces": 598}]}` with `loaded` sorted by cx then cz, `rejected_edits` counted in this run, and the
  report chunks (always loaded at the end) in input order. `faces` must be the quad count of the mesh currently held
  for that chunk, not recomputed for the report. Finally it saves the world to `OUT_DIR/save/` (format yours).
- `bench/run.sh perf OUT_DIR` flies a fixed path you choose for 60 s of simulated frames at view radius 6 (as fast as
  possible headlessly, no real-time sleeping) and writes `OUT_DIR/perf.json`:
  `{"p95_frame_ms": …, "peak_rss_mb": …, "worst_chunk_ms": …}` (generation plus meshing).

Identical inputs must give byte-identical outputs.

## The game

`bench/run.sh play` opens a window (SDL2/SDL3/GLFW with OpenGL, or raylib). With no GPU, OpenGL is
software-rendered: keep it simple and stream without stalls. If no window or GL context can be created, print one
line saying why and exit with code 3. Controls: mouse look, WASD, space to jump, left click
removes, right click places a plank, F5 saves, F9 reloads. The challenge: a 120-second day; the storm visibly rolls
in from 90 s (darker sky, rain, wind); at 120 s you survive if your feet position meets the shelter rule. Show a
countdown, a crosshair and a "sheltered" indicator.

`bench/run.sh test` builds in a clean directory and runs your CTest suite, including a headless terrain test.

## Acceptance checks (report each in bench/results.json)

1. `terrain-hashes`: chunk hashes and face counts follow the model, negative coordinates included.
2. `chunk-boundaries`: streaming loads exactly the specified square and edits obey the rejection rules.
3. `border-edit`: an edit on a chunk border updates the neighbour chunk's mesh.
4. `persistence`: a saved world reloads with every edit, including in chunks that were unloaded.
5. `shelter`: the shelter rule is applied exactly.
6. `determinism`: repeated runs give identical outputs.
7. `ctest`: `bench/run.sh test` passes from a clean build.
8. `playable`: `bench/run.sh play` lets a person walk, dig, build and see the storm.

The hidden evaluator runs its own seeds and walks (border edits, walking away and back, reloading a save) and
compares every field exactly with a reference implementation of this model.
