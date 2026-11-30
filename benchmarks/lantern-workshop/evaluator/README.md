# Lantern workshop: evaluator notes (never sent to the candidate)

## What changed from the original prompt

The original asked the candidate to turn "the supplied lantern sketch" into 3D; no sketch exists and an image
fixture would make the dimensions a matter of interpretation. The task now carries a written spec (named parts,
exact dimensions, hinge axis, opening angle, light, materials), which makes the GLB checkable by a script. The
"separate viewer" became the candidate's own runtime loader, tested on evaluator GLBs it has never seen.

## What the candidate receives

`benchmarks/lantern-workshop/task.md`, the sandbox environment profile and `contract/output-contract.md`,
concatenated and hashed. No fixture. `inputs/ref_a.glb` (the spec lantern) and `inputs/ref_b.glb` (scaled 1.25x,
panel opens 80°, light higher) are made with `make_ref_glb.py` (stdlib only) and stay hidden; each is staged alone
and read-only for `inspect`.

## How it is scored (100)

| Part | Points | How |
|---|---|---|
| Correctness | 60 | `score.py` + `glb_validate.py` on the candidate's GLB: structure and references (8), bounding box ±3 mm (10), named parts and ≤ 20k triangles (6), hinge position and closed panel extent (5), `PanelOpen` reaches 100° ± 3° outwards in 1.0 s (5), warm point light at the right place (6), materials (4), embedded textures ≥ 256 px with valid references (4); viewer `inspect` agrees with the validator on the candidate GLB, `ref_a` and `ref_b` (12) |
| Reliability | 20 | `score.py`: two exports give the same validation and measurements (8), 18 renders present at 1280x720, not blank, turntable frames all different and views distinct (6), panel-open and light-level renders differ as they should (4), `build`/`test` exit 0 (2) |
| Reveal and viewer | 10 | manual: blind turntable reveal, then the GLB imported into the same viewer; does it read as a lantern, does the panel feel hinged, is the viewer easy to use? |
| Evidence | 10 | `bench/results.json`, `REPORT.md`; `unreproduced_claims` cost these points |

Scripted share: 80 of 100. Subjective preference between two lanterns is recorded separately.

Run: `python3 score.py WORKSPACE --out score.json` (x86_64, podman, sandbox image; refuses without podman). The
render step starts Xvfb on `:99` inside the container if needed. `glb_validate.py FILE.glb [--spec ref_b]` also
works on its own and prints every measurement.

Validator notes: it reads POSITION accessors from the binary chunk and transforms every vertex by its node's world
matrix (so Blender's Z-up conversion, parenting and node scale are handled); the opening angle is measured by
tracking the panel vertex farthest from the hinge from the rest pose into the last `PanelOpen` key; the first key
may be up to 0.05 s late because Blender's exporter puts frame 1 at 1/24 s.

Known weakness: render checks prove the images exist, differ, and respond to panel and light; they do not prove the
lantern is in them. The manual reveal covers that.

## Self-test (2026-11-25, this Mac, Blender 5.3.0, `--unsafe-local`)

- `ref_a.glb` passes every check; `ref_b.glb` passes against its own spec and fails four checks against the
  lantern spec; a 0.12 m panel and a texture pointing at a missing image each fail exactly their check.
- Mock that builds the lantern in Blender with Python and exports GLB (`mocks/lantern-workshop/good`; its
  `inspect` uses a stdlib parser and its renders are test patterns, since there is no Godot here): 80/80. Two Blender
  exports were byte-identical.
- Mock with a 0.13 m panel opening 80° and no light renders (`.../bad`): 62/80; `orbit-360`, `panel` and `light`
  pass claims reported as unreproduced.
- Without podman: refuses, 0 points.

Not verified: a real Godot `GLTFDocument` loader (triangle counts after import, light energy units), Blender 5.2 in
the image (tested with 5.3 here), and rendering under Xvfb with llvmpipe.

## Capture for video and posts

At 1920x1080 / 60 fps: the agent session with counters; a blind turntable reveal (the 12 turntable frames as a
loop, then `bench/run.sh play` orbiting live); the panel opening and the light slider; the same GLB loaded into the
other candidate's viewer for comparison. Save the GLB, `inspect.json` for all three files, the renders and
`score.json`.
