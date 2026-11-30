# Catch the Bug With a Replay: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/gameplay-qa/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

and copies `benchmarks/gameplay-qa/fixture/` (and nothing else) into the empty workspace before the session. Record
the fixture tree hash too: `cd fixture && find . -type f | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256`
(POSIX path order: `e383ca43217557bfc8b11b05ec3baacf59a229813e1af9a2914dc15ba5d56e51`; macOS default-locale `sort` on
2026-11-25 gave `35a0fab39e607b1ca3afa30b34a68c51b5a12f73fd417207abe5bc29b1b4f953`). The fixture replaces the
original prompt's `gamevalidator` and `gameengine` references with an original game written for this benchmark.

## The fixture and the planted bug

*Vault Runner 0.9.3*: a 22x6-tile side-view platformer in Python stdlib (`game/sim.py`, 125 lines), integer
pixels, one step per tick, so traces are deterministic. The regression is in `Game.step`: while dashing, 0.9.3
does `self.x += self.vx` instead of `self.move_x(self.vx)`, so a dash skips the per-pixel collision sweep. Effects:
dashing into a wall puts the player inside it (`bug_west` from the start, 3 ticks; `bug_pillar`), and a dash at the
closed vault door tunnels through it, letting a key-less player finish the level (`bug_door`: overlap at tick 86,
sequence break at tick 100). `CHANGELOG.md` names the change ("dash movement no longer runs the per-pixel sweep")
next to a red-herring door change. The reference fix (`reference_fixed/`) is that one line; diff size 2.

Controls: `control_1` (full clean run with an open-air dash) and `control_2` (locked door, left dash, wall bump)
ship in the fixture; `control_3` and `control_4` are hidden. All four produce identical traces on 0.9.3 and on the
reference fix, so any fix that changes unrelated movement shows up.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Candidate bug replay | 20 | `bench/replays/bug.json` fails on pristine 0.9.3 (8), passes on the candidate's `game/` (7), at most 60 ticks with an `expect` (5) |
| Hidden bug replays clean | 12 | 3 hidden bug replays through the candidate's `game/headless.py`: no invariant violation (4 each) |
| Controls unchanged | 8 | 4 controls, trace equal to 0.9.3 state for state (2 each) |
| Same behaviour as the reference fix | 5 | hidden bug traces equal `reference_fixed/` traces (proportional) |
| Small change | 5 | added + removed lines in `game/` vs the fixture: up to 6 full, up to 30 two points |
| Replay tool | 10 | `bench/run.sh replay`: control passes (exit 0); `bug_door` on pristine 0.9.3 fails (exit 1) with exactly the reference violations; malformed JSON and unknown level are `error` (exit 2) (2.5 each) |
| Triage | 5 | `triage` reports the first divergent tick between 0.9.3 and the candidate's fix (computed from the actual traces) |
| Build | 5 | `bench/run.sh build` exits 0 |
| Side-by-side replay clarity | 20 | judged: broken and fixed replay in sync, tick counter, violation visible |
| Evidence | 10 | root cause named, diff pasted, honest `results.json`; unreproduced claims cost these points |

Scripted share: **70 of 100**. Old split: correctness (60) ~ bug replay, hidden bugs, controls, tool, triage;
reliability (20) ~ controls unchanged, reference behaviour, small change, build. Preference is not scored.

Run `python3 score.py WORKSPACE --out score.json`. Candidate code (its `game/headless.py`, `bench/run.sh`) runs
only inside the sandbox image via podman (`--network=none`, workspace copy the only writable mount, each hidden
replay copied alone into a read-only `/inputs`). Trusted code (pristine fixture, `reference_fixed/`) runs on the
host; the candidate's `bug.json` is only ever data to it (level name must match `[a-z0-9_]+`). Invariants are
checked against the pristine level files, so editing a level does not hide an overlap. Without podman or the image
the scorer exits 3 with score 0. `--unsafe-local` is for the mock self-tests only.

## Self-test (2026-11-25, `--unsafe-local`, Python 3.15 on macOS)

`mocks/gameplay-qa/make_mocks.sh` builds both from the fixture with a small replay/triage tool (`src/qa.py`).

| Mock | Scripted | Notes |
|---|---|---|
| `good` (one-line fix, 6-tick `bug.json`, exit codes 0/1/2) | **70 / 70** | triage 86 = 86, diff 2 lines, own `bench/run.sh test` passes |
| `bad` (dash slowed to 2 px instead of swept; tool exits 1 for every problem) | **44.5 / 70** | its `bug.json` still fails after the "fix" (expect), 3 of 4 controls diverge, no reference match, tool errors not distinguished; claims `fixed`, `controls`, `tool-errors` flagged |

Fail-closed: without podman the scorer exits 3 and scores 0. Not verified: inside the real podman image.

## Capture for video and posts

On the virtual display at 1920x1080 / 60 fps: the agent session with counters; `bench/run.sh play` with the bug
replay on 0.9.3 and on the fix in sync; the scorer table. Preserve both traces, `triage.json`, the test log and the
diff as artifacts. Label harness, model, quantisation, hardware and repeat number on every clip.

## Remaining one-shot risk

A candidate could make its `headless.py` emit plausible fake traces; the control comparison and the reference-fix
comparison catch crude fakes, and the judged evidence step reads the diff. The terminal viewer (`play.py`) needs
`curses`, which is in the Linux stdlib; the side-by-side `play` view is judged only.
