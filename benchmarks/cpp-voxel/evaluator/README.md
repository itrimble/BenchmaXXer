# C++ voxel: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/cpp-voxel/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

The workspace starts empty. Nothing in this folder is copied into it. The yolkSouls/gameengine hint is dropped. The
task now defines the chunk size (16 × 64 × 16), an integer-only terrain and hash, the face rule, the walk format and
the no-display behaviour (headless commands with `DISPLAY` unset; `play` exits 3 if no GL context).

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Correctness of the checks | 60 | `score.py`, everything exact vs `reference.py`: terrain hashes and face counts for 14 chunks over 3 seeds incl. 0 and 2³²−1 and negative chunks (20), streaming and edit rules (walk lines for goto/edits, loaded set, player chunk, rejected count) (10), hashes of edited chunks (5), all face counts right per walk, 3 walks (10), persistence: a new process continues from walk1's save (10), shelter results (5) |
| Reliability and repeatability | 20 | `score.py`: walk1 and terrain_a twice, byte-identical (10), build (5), CTest (5) |
| Clarity of the playable result | 10 | judged from the capture: walk, dig, build, storm reveal, countdown and sheltered indicator |
| Evidence | 10 | `results.json`, `REPORT.md` and `perf.json` (p95 frame time, peak RSS, worst chunk stall, reported not scored); unreproduced claims cost these points |

Scripted share: 80 of 100. Subjective preference is recorded separately and not added.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the bench-sandbox image
(`--image`). Every command runs in the image with no network, `DISPLAY` unset, the workspace copy as the only
writable mount and each input alone in a read-only `/inputs`; walk2 reads the save walk1 wrote inside the workspace
copy. Without podman: score 0, exit 2. `--unsafe-local` is for mocks only.

Inputs (`tools/make_inputs.py`, aimed with `reference.height`): walk1 digs at three chunk borders, places a plank,
tries four illegal edits, builds a shelter and tests it before and after, walks 300 blocks away (unloading
everything) and back, and digs at another border; walk2 loads walk1's save (its own seed and radius must be
ignored); walk3 uses seed 2³²−1, radius 3 and negative chunks; walk4 digs 4-deep holes on all four borders of one
chunk, so every neighbour's face count changes without that neighbour being edited.

Spec check (2026-11-25): a C++20 implementation of the hash, noise, height and chunk-hash formulas written from
the task text alone (clang, macOS) gave the same 7 chunk hashes as `reference.py` for terrain_a.

Self-test (2026-11-25, `mocks/selftest.sh`): the reference-backed mock scores 80/80 scripted; the mutated mock that
rebuilds only the edited chunk's mesh (neighbours stale) scores 70 and its `border-edit` claim is reported as
unreproduced. Without podman the scorer reports 0 and exits 2 (checked).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- `bench/run.sh play` driven by scripted input: a walk across a chunk border, digging and placing at the border,
  building a shelter, the storm rolling in, survival or failure at 120 s, F5/F9 save and reload;
- `perf.json` (p95 frame time, peak memory, worst chunk stall) and the scorer's table.

Software GL on Xvfb is slow; record at whatever rate the game reaches and label it. Keep the raw take uncut.

## Known one-shot risks

- Whether the sandbox image has Mesa (llvmpipe) for OpenGL is not verified here. If not, `play` exits 3 by rule and
  the 10 clarity points depend on a re-capture on a host with a display.
- `faces` is meant to be the in-memory mesh's quad count; a candidate could recompute it at report time and hide
  stale meshes. The code review behind the evidence score should check for that.
