# Prompt and grader tracker

Started 2026-11-27 at Ian's request ("keep track of these"). The goal of the prompts: a model can one-shot a quality
artifact in the budget without breaking down, quitting or looping. One prompt for every model; per-model differences
(thinking effort, output cap, context) belong in harness settings, never in the prompt text.

## Prompt versions

| Version | From | Receipts say | Notes |
|---|---|---|---|
| v1 | before 27 Nov | no `prompt.version` | every run up to and including the StrixFold FPS run (`896e`, `25.5/50`) |
| v2 | commit `ce18876`, amended `125583b` | `prompt.version: 2` | measured across 4 runs (GLM & Halogen on golf & blackout, 27 Nov) |
| v3 | 27 Nov (this commit) | `prompt.version: 3` | folds in live v2 lessons (`#1–#6, #8`) + full 25-benchmark audit (`#10–#28`) |

Do not compare scores across v1 / v2 / v3 without labelling them. `runs_view.py` now exposes `receipt.prompt_version`
(`1`/`2`/`3`) so Rankings can badge versions once the UI branch renders it.

### Prompt v2 results (all 4 runs finished 27 Nov)

| Run | v1 | v2 | Takeaway |
|---|---|---|---|
| **GLM-flash `godot-blackout`** | `0 / 78` (1 h timeout, no `run.sh`) | **`56.8 / 78`** (1 h timeout, working scripted CLI, 0 unreproduced claims) | Massive jump: deliverables-first + budget note got GLM past the blank-script wall |
| **GLM-flash `godot-golf`** | `54.8 / 70` (1 h timeout; rescored from `0`) | **`70.0 / 70`** in **39.1 min** (`2344 s`, 0 unreproduced claims) | Perfect one-shot, 21 min under budget |
| **Halogen `godot-blackout`** | `74.5 / 78` (rescored from `71`) | `0.0 / 78` (`wall_s = 9399 s`) | Model's late unverified `get_cwd()` edit broke `main.gd` (`godot --import` exited 0); drove v3 `#6`, `#9`, `#11` |
| **Halogen `godot-golf`** | `70.0 / 70` | **`70.0 / 70`** in **15.8 min** (`949 s`, 0 unreproduced claims) | Clean fast one-shot |

### What v3 changed (applied from `#1–#6, #8, #10–#28`; `#7` null sound device waits for next sandbox image)

- **Environment (`environments/linux-sandbox.md`):** Mesa `llvmpipe` ~30 fps software rendering & `--rendering-driver opengl3`, no sound card / ALSA dummy note (`--audio-driver Dummy`), Godot `--import` parse-error warning (`SCRIPT ERROR`), missing C++ third-party libs (`nlohmann_json`, `GTest`/`Catch2`, `SDL_ttf`, `glm`, CMake 4.4 `VERSION 3.20`), Chromium `--no-sandbox --disable-dev-shm-usage`, and Blender 5.2 breaking API notes (slotted actions, no `mat.blend_method`, Principled BSDF names, `export_lights=True`).
- **Contract (`contract/output-contract.md`):** rerun `bench/run.sh build` and `test` from a clean copy after the last change (with `test` in its own build dir so it never wipes `build/`); resolve absolute vs workspace-relative paths in `bench/run.sh`; `mkdir -p "$(dirname "$OUT")"` for `OUT.json` files without pre-creating files on error exits; synchronous `#bench=` hooks without `requestAnimationFrame`/`setInterval`.
- **Tasks (20 `task.md` files):** every verified hidden grader/reference rule from live v2 (`#1–#3`) and the full 25-benchmark audit (`#12–#28`), plus `suite.json` title for `two-box-finale` aligned to `"Two Workers vs. One: Deliver the Episode"` and `godot-blackout` grader `state` timeout capped at `min(timeout, 120)` (`#9`) + `xdpyinfo` replaced with socket check.

### v3 prompt hashes (`runner/prompt.py` `assemble`: task + profile + contract, before the budget note)
Amended 27 Nov ~19:40, before any v3 run (zero v3 receipts): the sandbox profile and lantern-workshop now say Blender 5.3.0 (measured in `localhost/bench-sandbox:2026-11-25`), and the profile no longer claims there is no `mat.blend_method` (it exists on 5.3.0; checked in the image with `blender --background`). Every linux-sandbox prompt hash above moved; the comfyui-host ones did not.

| Benchmark | Profile | Bytes | SHA-256 (first 16) |
|---|---|---|---|
| ad-in-a-minute | linux-sandbox | 14,172 | `5f80999552ae82cd` |
| character-voice | linux-sandbox | 14,632 | `3662beb1f450a0bb` |
| clockwork-rescue | linux-sandbox | 14,184 | `d5c400e1b8460140` |
| comfy-golf | linux-sandbox | 13,387 | `a455f83bb6b3bd9c` |
| comfyui-damage-states | comfyui-host | 12,665 | `4c38ee7608fcae42` |
| comfyui-game-trailer | comfyui-host | 12,300 | `6032bba104a27f74` |
| cpp-pinball | linux-sandbox | 15,186 | `7b507ba83d56a178` |
| cpp-synth | linux-sandbox | 13,464 | `57e03c996ebb57e1` |
| cpp-typing-tutor | linux-sandbox | 14,221 | `473d1bafecb5af57` |
| cpp-voxel | linux-sandbox | 14,313 | `cae4345517040846` |
| dungeon-daily | linux-sandbox | 12,985 | `d27e292e6bb9274c` |
| gameplay-qa | linux-sandbox | 12,545 | `ed591ec200eed897` |
| godot-blackout | linux-sandbox | 15,041 | `d7941f3201e44c15` |
| godot-golf | linux-sandbox | 13,850 | `ef5e6449b5a9947e` |
| kanban-board | linux-sandbox | 14,318 | `162c4520e1c3cbe6` |
| lantern-workshop | linux-sandbox | 14,062 | `0ab6d0277f07ac39` |
| last-shift-fps | linux-sandbox | 19,974 | `aee53df44db47743` |
| last-train-below-trailer | comfyui-video-host | 16,431 | `762160401115c0c5` |
| noir-dead-air | linux-sandbox | 13,415 | `3c7265dd5230317f` |
| noisy-subtitles | linux-sandbox | 13,691 | `f16811ea88b6f4b5` |
| prism-live-mix | linux-sandbox | 13,503 | `5089f7b78afc7e82` |
| sand-machine | linux-sandbox | 13,617 | `848954e3c8b92150` |
| strategy-crisis | linux-sandbox | 13,616 | `23bcd8d06a792379` |
| tombstone-run | linux-sandbox | 13,449 | `2fba0157872118dd` |
| two-box-finale | linux-sandbox | 13,466 | `e1ffa44d5659ece4` |


Amended 28 Nov, before any last-train run (zero receipts): the wardrobe now matches the reference plates (coverall, silver stripe, tool belt), 'everything original' became 'from this host's models and cleared files', models.json's image entry is provenance only, shots must sit inside their beat windows (the checker's ±0.5 s rule), and REPORT.md names the source of every line and cue. The model table, allowed nodes and the measured shot cost are still to come, so this hash (`ef46d6f6778a0285`) moves again before the first run; selftests/live/test_lab_checks.py keeps the row honest.

Amended again 28 Nov, still before any last-train run: the video host profile now pins the bf16 MiniMax H3 files, the bf16 text encoder (the 4-bit GGUF encoder could not take an image), the 4- and 8-step turbo LoRAs and MiniMax Music 3; lists the 28 Kokoro voices; adds the measured costs (about 18 min per 5.2 s image-to-video shot at 1344×768, music cues 1-3 min and stopping early); and lists the allowed nodes generated from the scorer's own set. Hash now `55e635258ae4b819`. The time budget is still to be set.

Amended 28 Nov, before any image-bench run (zero receipts for either: both were blocked): the ComfyUI host profile now pins bf16 Qwen-Image 2.1 (`qwen_image_2.1_bf16`, `UNETLoader`, `qwen3vl_8b_bf16`) instead of the Q4_K_M GGUF, `UnetLoaderGGUF` and the int8 encoder, and no longer lists the ComfyUI-GGUF custom node. That changes both comfyui-damage-states and comfyui-game-trailer (hashes above). The fixtures were regenerated and frozen with the same pin the same day.

Third amendment 28 Nov, before the first run: the cost table adds the 4-step LoRA at 1344×768 (about 10 min, no visible loss) and 8 steps at 960×544 (about 7 min, softer after scaling to 1080p). The budget is 4 h (suite.json). Hash now `762160401115c0c5`.

### What v2 changed

- **Contract (all tasks):** a "How to work" section (deliverables first, check outputs field by field against the
  spec, a loop rule, never block the shell, do not stop early); how the evaluator runs commands (fresh container per
  command, read-only inputs, missing output parents, `DISPLAY` sometimes unset, per-command limits) and what its copy
  drops (`.git`, `node_modules`, `.bench-out`, `.godot`, any folder named `build`); strict formats (whole-object
  comparison, no extra keys, real JSON types, numeric sorts, `file://` browser hooks).
- **Time:** the budget note gives the total and says restarts do not reset it; the runner appends the absolute UTC
  deadline to segment 1 and the minutes left to every resume note (`timing.segments[].prompt_sha256` records each).
- **Environment profile:** verified in `localhost/bench-sandbox:2026-11-25` on strix1 (27 Nov): `sox` fails to load
  (missing `libebur128.so.1`); `xdotool`, `xdpyinfo`, `xwd`, `scrot`, ImageMagick absent; Playwright global only
  (`npm install --offline playwright@1.65.1` works); `ffmpeg -f x11grab`, `drawtext` and fonts work.
- **Tasks:** requirements each grader enforced but the prompt did not state, found by a static audit of all 25
  task/grader pairs and checked against the grader or reference code before writing them in. Largest: blackout's
  `{"seed", "actions"}` script object (about 71 scripted points), FPS JSON examples (0-based `i`, `consequences`
  object, numeric `doors_open` sort), two-box float form for artifact ids (most of 80), character-voice exact keys
  and order, golf's engine check (all-or-nothing), kanban exact keys.

### v2 prompt hashes (`runner/prompt.py` `assemble`: task + profile + contract, before the budget note)

| Benchmark | Profile | Bytes | SHA-256 (first 16) |
|---|---|---|---|
| ad-in-a-minute | linux-sandbox | 12,128 | `e1595dd6f9d04b8a` |
| character-voice | linux-sandbox | 12,626 | `820a8805f1cc783a` |
| clockwork-rescue | linux-sandbox | 12,343 | `ec51dc6eb2465d64` |
| comfy-golf | linux-sandbox | 11,164 | `328d24385ab1ab6a` |
| comfyui-damage-states | comfyui-host | 11,707 | `d9c1b525ef3dac1b` |
| comfyui-game-trailer | comfyui-host | 11,379 | `6d33875a3ea89961` |
| cpp-pinball | linux-sandbox | 12,972 | `159775fbf36c16b2` |
| cpp-synth | linux-sandbox | 11,183 | `8b700a6e02047283` |
| cpp-typing-tutor | linux-sandbox | 11,951 | `e06741a36b7ce968` |
| cpp-voxel | linux-sandbox | 12,077 | `592dd2d861d471c7` |
| dungeon-daily | linux-sandbox | 10,847 | `47aebbc4d75cb36f` |
| gameplay-qa | linux-sandbox | 10,487 | `dd2c5682d70c2106` |
| godot-blackout | linux-sandbox | 12,931 | `9338a41b162c076d` |
| godot-golf | linux-sandbox | 12,009 | `9d67c8c668e75871` |
| kanban-board | linux-sandbox | 11,971 | `f419aca48bc6ea88` |
| lantern-workshop | linux-sandbox | 11,520 | `d493a18dc1406abf` |
| last-shift-fps | linux-sandbox | 17,765 | `5cb472deba0bbb98` |
| last-train-below-trailer | — | — | not runnable: no `evaluator/score.py`, no fixture, models not chosen |
| noir-dead-air | linux-sandbox | 11,574 | `cd02b105c2f54a44` |
| noisy-subtitles | linux-sandbox | 11,504 | `f7b9fa2db725cc44` |
| prism-live-mix | linux-sandbox | 11,243 | `1ac02594857b89d4` |
| sand-machine | linux-sandbox | 11,399 | `33e603144e1ae1b7` |
| strategy-crisis | linux-sandbox | 11,775 | `8e66831f2dfd62b7` |
| tombstone-run | linux-sandbox | 11,421 | `cef5fdb0db3a1740` |
| two-box-finale | linux-sandbox | 11,316 | `84af36d9a78b51ad` |

## Grader fixes (apply to old workspaces too)

| Benchmark | Fix | Rescore |
|---|---|---|
| kanban-board | drag/keyboard/column locators qualified by `data-testid` (Playwright strict mode matched 4 elements); Playwright launch adds `--no-sandbox --disable-dev-shm-usage`; `UI_SH` creates `.bench-out` before redirecting | see below |
| godot-blackout | `route.json` `resolution` also accepted as `"1280x720"` or `{"width","height"}`; 300-frame floor kept (documented), now stated in the prompt; `state` timeout capped at `min(timeout, 120)` (`#9`) and `xdpyinfo` replaced with socket check | see below |
| godot-golf, godot-blackout | the grader creates `.bench-out/` before running candidates | see below |
| runner + lab (`session.py`, `runs_view.py`, `bench_store.py`, `postmortem.py`, `judging_calibrate.py`) | `summarize_score` / `score_summary_from` now also read `scripted_total` + `scripted_max` (`last-shift-fps`, `comfy-golf`, `comfyui-*`), recovering StrixFold `896e`'s `25.5/50` from `score.json` | automatic on read |
| cpp-typing-tutor | fix `TypeError` crash on non-numeric `previous_best_net_wpm` and `0.0 or -1e9` falsy bug (`score.py:118`) | no impact on existing runs |
| cpp-synth | wire `row["nonsilent"]` into `full`'s `wav_valid` check so silent non-click renders cannot pass with 80/80 | no runs yet |
| lantern-workshop | replace missing `xdpyinfo` probe with `[ ! -S /tmp/.X11-unix/X99 ]` in `XVFB` wrapper | no runs yet |
| noisy-subtitles | accept `--fixture` alias for `--fixture-root`; replace `\n` with space before glossary `re.findall`; strip UTF-8 BOM in `parse_srt` | fixture frozen 28 Nov (Kokoro, `fixture.lock.json`); runnable |
| clockwork-rescue, dungeon-daily, prism-live-mix, sand-machine, tombstone-run | `sandbox.py` `preflight()` checks `podman image exists`, writes `scripted_total_of_70: 0`, and exits 3 when failing closed | no runs yet |

### Rescores (same workspace, fixed grader; `receipt.rescores[]` keeps the previous result)

Run 27 Nov 2026 ~11:58 CT on strix1 with grader commit `ce18876` (`scripts/rescore_runs.py`). Predicted before
running: kanban +4 each, blackout 74.5, golf unknown.

| Run | Before | After | Why |
|---|---|---|---|
| batch1 Halogen kanban-board | 66/70 | 70/70 | drag check; `move-card` no longer an unreproduced claim |
| batch1 GLM-flash kanban-board | 66/70 | 70/70 | same |
| batch1 Halogen godot-blackout | 71/78 | 74.5/78 | emergency route passes (resolution string accepted); regular route still 260 frames < 300 |
| 143844 GLM-flash godot-golf | 0/70 | 54.8/70 | grader now creates `.bench-out/`; GLM's `run.sh` refused a missing parent. Engine check: runs in Godot. Lost: flight physics 5.9, rules 4.3, trajectory files 5 |

The GLM golf result changes earlier write-ups: HANDOVER.md and the 26 Nov diary draft call it 0/70 ("its test script
failed"). The 0 was the missing output folder, not the model's physics.

## Proposals under review (pasted 27 Nov, source not named; checked against the code the same day)

| Proposal | Checked | Verdict | Effect on finishing in one shot |
|---|---|---|---|
| Last Shift: split acceptance list into scripted (score.py's 50) and human (40 + 10) | list mixes both today | adopt | high: stops a model spending the hour on a campaign the script does not grade |
| Pinball: publish the collision rule (swept, earliest contact, tie order) | tunnelling scenarios need `drained` == reference exactly; the task names no algorithm | adopt, but write the reference's actual algorithm, not a new one | medium: removes an unknowable target models loop on |
| Kanban: define search when `label` is absent | reference: absent = no filter; known label = must carry it; anything else, **including `""`**, is the invalid result | adopt with that correction (the proposal's `""` = no filter would contradict the grader) | low |
| Dungeon: rule 7 "should differ" vs `distinct_seeds (5)` needing every hidden seed distinct | confirmed: 5 points, all-or-partial | state it in the prompt (or relax the grader) | low |
| Noisy subtitles: WER needs a recogniser the prompt forbids | not as claimed: WER points scale from the draft's WER to a names-fixed WER, so dropped words are not required | keep the "write the method" idea; task is blocked (no speech fixture) | none until the fixture exists |
| Six tasks without fixtures | stale for two: ad-in-a-minute and two-box-finale have frozen fixtures (lock manifests, `~/bench-data/fixtures`); the other four fail closed in the runner | no change needed beyond shipping the missing fixtures | none (blocked tasks never start). 28 Nov: the two frozen ones still refused every v3 run because the runner checked the partial repo folder first (fixed, 1933846); noisy-subtitles now has its fixture; three remain blocked |
| Last Train Below: define its ten checks | no scorer, no fixture | keep as design notes for when it is built | none yet |
| Damage-states: name a non-ancestral sampler for seed-repeat | not checked | reasonable; task blocked | none yet |
| two-box-finale: catalog title says "Two Strix Boxes", task says two worker processes | not checked | fix suite.json title only | none (runner sends task.md) |

Versioning: Ian chose (27 Nov) to fold the four adopted items (Last Shift split list, pinball method, kanban
search label, dungeon distinct maps) into v2 before its first run; hashes above are updated. v2 is frozen from that
commit.

## v3 changes applied (`#1–#6, #8–#28` shipped 27 Nov; `#7` deferred to next sandbox image)

Gaps the prompt or the environment caused, not the models. Each checked against the reference or grader code.

| # | Where | Gap | Evidence | Proposed text |
|---|---|---|---|---|
| 1 | godot-blackout | A pulse outside the switch room is unstated | reference: event `ok`, cooldown used, nothing stunned; Halogen called it "ambiguous" and guessed | "Outside the switch room a pulse still uses the cooldown and returns `ok`; it stuns nothing." |
| 2 | godot-blackout | Interacting with an already open door is unstated | reference: still `ok`, the door stays open; interaction never closes a door | "Interaction never closes a door; interacting with an open door that may open returns `ok`." |
| 3 | godot-blackout | `engine`/`engine_version` format: v2's example ("4.7.2.stable") differs from what Godot returns ("4.7.2-stable (arch_linux)") | grader checks only that `engine_version` starts with "4.7"; Halogen spent turns on it. The example was written 27 Nov (my text) | "Any Godot version string; the evaluator checks only that it starts with `4.7`." |
| 4 | contract | Paths arrive absolute in some graders (`/inputs/...`, blackout) and relative to the workspace root in others (`.bench-out/...`, character-voice) | Halogen's exported binary read nothing from a relative path | "Paths may be absolute or relative to the workspace root: resolve them in `bench/run.sh` before passing them on (an exported Godot binary resolves relative `FileAccess` paths differently)." |
| 5 | environment profile | No sound card | both runs printed ALSA "cannot find card 0" errors; Halogen spent turns diagnosing them | "There is no sound card: audio falls back to a dummy driver and ALSA prints errors you can ignore. Make audio as files; you cannot hear it." |
| 6 | environment profile (Godot tasks) | A GDScript parse error does not fail `godot --headless --import` (exit 0) | both models hit "Cannot infer the type" parse errors that only showed when the scene ran | "Check `--import` output for `SCRIPT ERROR`, or run the scene headless once: a parse error does not change the exit code." (optional: borders on tool knowledge) |

| 7 | sandbox image + environment profile | No sound device at all: audio code errors out or falls back, ALSA prints errors, and models spend turns on it | ALSA "cannot find card 0" in both v2 blackout runs | A virtual sound device, no hardware: `pulseaudio` + `alsa-plugins` in the image, `pulseaudio --daemonize --exit-idle-time=-1 -n -L module-null-sink -L module-native-protocol-unix` in `sandbox/entrypoint.sh` beside Xvfb, `/etc/asound.conf` routing ALSA's default to pulse. Profile: "A virtual sound device is running (a null sink): audio plays without errors but nobody hears it; make audio you need to check as files." New image tag (scoring uses the same image), so v3 only |
| 8 | environment profile | Rendering is software (Mesa on Xvfb, no GPU), but the prompt only says "there is no GPU" | Halogen's blackout walk ran at ~34 fps, short of the 300-frame floor | "Windows render in software (Mesa on the virtual display): expect about 30 fps. Frame times measured here describe the container, not your game's real performance; anything the task counts in frames needs a proportionally longer run." |

Done 27 Nov alongside: real-GPU frame times are now recorded (unscored) when a Godot game is opened on the Mac from
the lab (`artifact_preview.record_mac_playtest`, `--print-fps`, run folder `perf-mac.json`, Rankings badge "Mac ... fps").
Godot only: C++ and web games have no standard frame-time output.

| 9 | godot-blackout grader | Each scored command may run 600 s, so a game that never quits costs ~10 min per hidden input: Halogen's v2 blackout spent ~1.5 h in scoring | strix2, 27 Nov 13:52-: six inputs x 600 s, then export and routes | Grader: a shorter per-command limit for `state` (the reference needs seconds); keep 600 s for `route`/`export` |

### Additional v3 candidates (full 25-benchmark static audit vs graders/references, 27 Nov; v2 frozen)

| # | Where | Gap | Evidence | Proposed text |
|---|---|---|---|---|
| 10 | environment profile (`linux-sandbox.md`) | Missing C++ offline-deps note, Chromium `--no-sandbox` note, and Blender 5.2 breaking API changes | `sandbox/Containerfile`: no `nlohmann_json`, `GTest`/`Catch2`, `SDL_ttf`, or `glm` (offline `FetchContent` loops); CMake 4.4 rejects `< 3.5`; container `--cap-drop=ALL` needs `--no-sandbox`; Blender 5.2 removed `action.fcurves` & `mat.blend_method`, renamed BSDF inputs (`Transmission Weight`, `Emission Color`, `Emission Strength`), defaults `export_lights=False` | State unavailable C++ libs + `cmake_minimum_required(VERSION 3.20)`, Chromium `--no-sandbox`, and Blender 5.2 glTF/action/BSDF differences |
| 11 | contract (`output-contract.md`) | Post-edit re-verification + C++ `test` wiping `build/` | Halogen blackout v2 broke `main.gd` on its last edit without rerunning tests; C++ scorers run `build` → `test` → CLI without rebuilding after `test` | "After your last change, rerun `bench/run.sh build` and `test` from a clean copy; keep `test` in its own build directory (e.g. `build-test/`) so it never wipes `build/`" |
| 12 | `prism-live-mix` | Three critical hidden spec rules: `taps[].beat` is 0-based index (not ms), RMS ≥ 0.02 on every unmuted ≥200 ms slice, cue grid includes last eighth-note after final beat | `reference_sim.py:38-42,86-90`, `score.py:49,113-124`, `inputs/{edges,challenge,mutes}.json`; `cues.wav` onset detector requires crisp `< 5 ms` attack reaching `>= 0.01 FS` within 20 ms and zero dither/reverb tails | Clarify `beat` is 0-based integer index (with JSON example), continuous/every-beat layer sound for ≥200 ms RMS windows, last eighth-note grid point, crisp onset attack, and `bars[].layers` order (`pulse`, `groove`, `lead`) |
| 13 | `lantern-workshop` | `light.color` linear RGB vs Godot sRGB; `Panel` frame must stay inside `±0.075`/`0.04..0.26` (±4 mm); render pixel thresholds (`std>=8`, `mad>2`, `luma+3`) | `score.py:42,78-86`, `glb_validate.py:184-186,211`, `make_ref_glb.py:67,107,115`: Godot `OmniLight3D.light_color` is sRGB (0.265 error vs 0.02 tol); bare pane/void fails `mad`/`luma`; Godot needs `--rendering-driver opengl3 --resolution 1280x720` on Mesa `llvmpipe`; `PanelOpen` is `−100°` around `+Y` (glTF) / `+Z` (Blender); exact unindexed `triangles` count | Specify linear RGB for `light.color`, frame inside `0.15×0.22` bounds, visible panel frame + floor plane + off-axis fill for renders, `-100°` hinge sign, and `gl_compatibility` / `get_faces().size()/3` |
| 14 | `cpp-pinball` | Exact IEEE-754 `y1 == 40.0` on `ramp.json`; `1..steps` indexing; header-only `events.csv` required; `ramp` counts as active; global inclusive `<= 480` combo | `inputs/ramp.json` (`300/240=1.25` exact → `y1==40.0` at step 4); `reference.py:156,194-198,237-240`; `score.py:49-59,96-103,193-197` | State `y0 < 40 <= y1`, steps `1..steps` with all balls on every `trajectory.csv` row, always write `events.csv` header (integer columns), `ramp` balls count as active (not drained), global same-step combo with `step - last <= 480` |
| 15 | `cpp-voxel` | `seed = 4294967295` (`uint32_t`, crashes `std::stoi`); exact 5 keys in `walk.jsonl` (extra key loses 25 pts); `terrain OUT.json` is a file path; negative modulo | `tools/make_inputs.py:33,54`; `score.py:67,101`; `reference.py:172-176`; `inputs/walk3_negative.json` (`-16`/`-17`) and `walk2_after_load.json` (decoy `view_radius`) | State `uint32_t` seed, exact 5 keys in `walk.jsonl`, `OUT.json` is a file (`mkdir -p "$(dirname "$OUT")"`), `((x%16)+16)%16`, stream on `SAVE_DIR` load preserving saved `view_radius`, fast headless `perf` |
| 16 | `sand-machine` | 5/7 hidden inputs omit `"actions"`; `actions.json` bare array + `solve/result.json` needs `"snapshots": {}`; CA edge cases | `inputs/{hopper,leaky-wall,mixed-feed,pump-lab,big}.json`; `score.py:89-96,103`; `reference_sim.py:34-37,61,69-70,86,99-106` | State `feeders`/`actions`/`snapshots` optional (`[]`), bare JSON array `actions.json`, `snapshots: []` in `solve`, sand may swap with already-moved water, erasing `.` counts as ignored, reset water `e=+1` on clear/emit, define `"pumped"`, no `requestAnimationFrame` in `#bench=` mode |
| 17 | `cpp-synth` | `project.seq` must not truncate multi-bar `steps` (`16 × bars`) or drop `bars`/`tempo_changes`/`click`; non-click `full` must be non-silent | `inputs/{tempo,full}.json` (48- and 64-char `steps`, `tempo_changes`, `click`); `score.py:113,118-124` | State `project.seq` preserves full `16 × bars` steps, `bars`, `tempo_changes`, and `click`; non-click tracks must exceed peak `1000` LSB (~−30 dBFS); prefer direct 44-byte PCM WAV header or `int16_t` quantization |
| 18 | `cpp-typing-tutor` | Leading `BACKSPACE` at pos 0 starts `t0`; literal `"\n"` key mixed with `"ENTER"`; `ghost.csv` at `ms=0` uses `<=`; `uncorrected_errors` excludes untyped tail; GUI vs TUI | `inputs/practice.json`, `tools/make_inputs.py:20`, `reference.py:34-46,59,72-85`, `score.py:123,134-138` | Clarify all four edge cases, deterministic sorted keys in `mistakes_by_char`, and windowed `play` preference over raw ANSI TUI |
| 19 | `character-voice` | `structure(graph)` requires explicit `"returns": false` and `"once": false` (omitting loses all 15 graph/fact/consistency pts); `validate` omits `unreachable` when `start` is unknown | `reference_dialogue.py:12,35-44,114,180`, `score.py:45` | State `returns` is `true`/`false` on every node and `once` is `true`/`false` on every choice (never null/omitted); note `unreachable` is only checked when `start` exists |
| 20 | `dungeon-daily` & `last-shift-fps` | JS 32-bit FNV-1a overflows `2^53` with plain `*` (must use `Math.imul(h ^ b, 0x01000193) >>> 0`); `OUT.json` file paths vs `OUT_DIR`; `seed` must be JSON integer | `dungeon-daily/reference_sim.py:18-22,218-220`, `score.py:44,47`; `last-shift-fps/core_ref.py:28-33,234,341-353,429`, `score.py:99,166` | Warn JS FNV-1a needs `Math.imul(...) >>> 0`; mark `OUT.json` file paths (`mkdir -p "$(dirname "$OUT")"`) and do not pre-create `OUT.json` before validating invalid `walkcheck`/`migrate`; in `dungeon-daily` non-`UDLR` chars count as `ignored`; in `last-shift-fps` state `advance(dur)` runs before `detect()` (`bolt` timer `5→4` on same step) and `reached_exit` is OR-preserved on load |
| 21 | `tombstone-run` & `clockwork-rescue` | `tombstone-run`: `course` `OUT.json` & `SAVE.json` are file paths (not dirs), `seed` is JSON int, `ghost.csv` includes final death/finish tick; `clockwork-rescue`: exact `y+224==top` contact & row-major `K` scan | `tombstone-run/score.py:49,62`, `reference_sim.py:68-83`; `clockwork-rescue/reference_sim.py:80-90` | Explicitly mark `OUT.json`/`SAVE.json` as files, `seed` as int, `ghost.csv` inclusive of final tick |
| 22 | `kanban-board` | `serve` must seed `STATE_DIR/board.json` on startup (not lazily); drag source on card & drop on column; exact lowercase `<option>` values; live `<250 ms` filter; `tabindex="0"` + focus preserved after `Shift+Arrow*`; negative index clamps to `0` | `ui_check.mjs:39,58-104`, `reference_board.py:63`, `inputs/{moves,columns}.json` | State startup seeding, drag/drop targets, lowercase `<option>` values, live filter debounce, keyboard focus retention, and `[0, max]` index clamping |
| 23 | `gameplay-qa` | `replay`/`triage` must read levels from `--game DIR` (handles relative `.bench-out/pristine-game`), write `verdict.json` even on `error` (exit 2), `first_divergence_tick` is 0-based trace index, `small_change` full 5 pts needs `<= 6` diff lines | `score.py:126-140,154`, `reference_check.py:78-81` | State relative `--game DIR` level lookup, `verdict.json` required on `error`, 0-based tick index, and `<= 6` lines threshold |
| 24 | `comfy-golf` | `round`/`replay`/`caddie` take `OUT.json` file paths without pre-created parent dirs; `caddie` must include accurate `expected_distance_m` (50% of caddie pts); starter tests restored verbatim over `tests/` | `score.py:137,151,164,195-198` | Highlight `OUT.json` file paths, `expected_distance_m` scoring weight, and keeping starter module exports intact |
| 25 | `ad-in-a-minute` | Do not draw anything on gameplay frames outside `y = 560..700` (top-left `(16..48,16..48)` and center `(622..658,342..378)` are sampled by `classify`); exact CFR `30/1`; `amix` needs `normalize=0` | `media.py:44-53`, `score.py:47,107-145` | Add clean-frame warning (no HUD/watermark outside caption band), `-r 30 -fps_mode cfr`, and `amix=normalize=0` hint |
| 26 | `two-box-finale` | `manifest.json` `worker` must be `"w1"`/`"w2"` (not PID/int); respawn must log `worker_start` for `"w2"`; `workers/w2.pid` must be worker PID with process-group cleanup (`killpg`) so killed worker leaves no orphan `ffmpeg` | `score.py:174-198,222` | State exact `manifest.json` `"w1"`/`"w2"` strings, `worker_start` respawn event, and worker process-group cleanup on SIGKILL |
| 27 | `noisy-subtitles` (blocked) | `srt_matches` forbids re-wrapping after prepending `NAME: `; high-conf lowercase `"lantern deck"` still needs glossary casing; `edit` must apply verbatim without clamping CPS; `runner/fixtures.py` must stage only `public/candidate/` when unblocked | `score.py:98-105,181-188,210-229`, `script.json:4-7` | Add prompt rules + update `runner/fixtures.py` staging path when Kokoro fixture lands |
| 28 | `comfyui-*` & `last-train-below-trailer` (blocked) | ComfyUI: `*.ui.json` must list every `class_type` in `*.api.json`, `params.json` targets must be literal inputs (not links), non-ancestral sampler for repeat MAD ≤ 1.0; Last Train: `r_frame_rate == 24/1`, `shots.json` contiguous ±1/24 s inside `[beat-0.5, beat+0.5]`, SRT end ≤ 45.0, `profile_for` needs `comfyui-video-host` | `tools/evalkit/comfy.py:80-98`; `last-train-below-trailer/evaluator/check_export.py:51-98` | Fold in when fixtures/models are unfrozen |

Not prompt gaps (model faults, leave alone): GDScript type-inference errors themselves; GLM not keeping `results.json`
current during the run (the contract already asks for it).

## Prompt v4 (one benchmark id, two prompt versions)

v3 stays frozen and is the control. v4 = v3 plus one benchmark's own `task.v4.md`, placed right after `task.md`
(`runner/prompt.py`), so no other prompt hash moves. Ask for it with `--prompt-version 4` or a matrix's
`"prompt_version": 4`; v4 run ids end in `-p4`. A v4-only fixture is never staged for a v3 run.

| Benchmark | v4 adds | Prompt bytes | SHA-256 (first 16) | Fixture |
|---|---|---|---|---|
| godot-golf | CC0 photographic course kit in `fixture/` (ambientCG green/fairway/rough, Poly Haven sands, clear sky, scanned shrubs and grass; 1K) | 14,491 | `5907125b90fabac2` | `fixture.v4.lock.json`: 38 files, 30.4 MB, tree `55e2ff414a49678a`; frozen copy `~/bench-data/fixtures/godot-golf-v4`; sources, checksums and the plants' alpha masks in its `SOURCES.json` |

Golf v4 kit, changed before its first run (27 Nov ~21:40): the Kenney low-poly kit (kept in
`~/bench-data/fixtures-staging/godot-golf-v4`) was replaced by this photographic CC0 set at Ian's request. Rendered in Godot
4.7.2 on the Mac: turf, sands, sky and alpha-cut plants all draw correctly. Leafy trees were left out: Poly Haven's
lightest is 1.76 M polygons (46 MB), too heavy for the sandbox's software renderer. The sandbox import timing for this kit
is still to be run on strix2 (it was busy with the Inkling golf runs). Golf's v3 control prompt is unchanged (`ef5e6449b5a9947e`).

## Open items

| Item | State | Needs |
|---|---|---|
| Last Shift v4 (Three.js), held on branch `last-shift-v4-held` | `task.v4.md` (prompt `a804560785e93dda`, 21,121 bytes) and grok's `sandbox/Containerfile` Three.js 0.187.0 pin (npm tarball sha256-checked) are written; not merged, because the running image `localhost/bench-sandbox:2026-11-25` has no `/opt/three` | build the image from the updated Containerfile on an x86 host, load it on both boxes under a new tag, point `runner/session.py` `IMAGE` at it (records a new sandbox edition for every run), then merge. grok's 'supplied models' line was dropped: Last Shift has no model fixture yet |
| Golf has no look rating | its 100 points never judge whether the course looks like the calm island green the task asks for, so v3 vs v4 art cannot be compared yet | Ian: an unscored blind look rating (both versions), or a scored part (rebalances the 100) |
| Run golf v3 then v4 per model | v4 kit pinned and verified; no runs yet | one v3 and one v4 run per model, not nightly |
| Prompt v2 reruns (golf, blackout; GLM-flash and Halogen) to measure v2 | done 27 Nov (see Prompt v2 results table above) | next: run v3 across newly unblocked & previously untested tasks |
| **Queued #1: Prompt v3 verification suite** (`comfy-golf`, `gameplay-qa`, `ad-in-a-minute`, `two-box-finale`, `prism-live-mix`, `cpp-pinball`, `lantern-workshop`, `sand-machine`, `godot-blackout`) | queued (v3 shipped in `1008385`) | run when a host is free after Grok's ComfyUI fixture session |
| **Queued #2: AI judging calibration & catch-up** (`batch1` + `v2` runs) | queued | run when a judge host is idle |
| **Queued #3: Grokbot Flash-Next preset (`-ub 2048` HIP retest) + restart `:8767`** | staged in Mac `presets.tsv` (`draft=` + `flash-next-vk-dflash`) | test on a free box, deploy to the four host copies, and restart `:8767` to load latest backend/UI |
| Sandbox image null sound device (`#7`: PulseAudio null sink + ALSA config) | deferred (needs new image tag on `strix1`/`strix2`) | rebuild `bench-sandbox` image + update `linux-sandbox.md` on next image bump |
| First v2 start (12:44) aborted after ~3 min: segment 1 never got the deadline line (fixed in `afea7ca`); runs moved to `~/bench-data/runs/.aborted-20261127/` | done | — |
| Runner: SIGINT did not stop a scheduled run (cells run in worker threads; the main thread got the interrupt and the workers carried on), so stopping needed SIGTERM plus manual `podman rm` and lock release. (An earlier note here said the run was resumed; the transcripts show one segment and no resume.) | fixed in the commit after `a25e10d`: first SIGINT/SIGTERM stops cleanly (container killed, workspace kept, receipt dnf "stopped by the operator", scoring skipped, locks released, no new cells); a second exits at once. Unit-tested, not yet exercised end to end | — |
| Live lab on `fixtures-and-judging` worktree | done 27 Nov 13:25: the dashboard LaunchAgent serves :8767 from this worktree | restart `:8767` to load `runs_view.py` (`25.5/50` recovery + `prompt_version`); merge UI edits from `aibenchmarksuite-strixfold` |
| Rankings show prompt version (v1/v2/v3) | backend ready (`receipt.prompt_version` in `runs_view.py`); UI badge pending | UI owner (`assets/leaderboard.js`) |
| Grokbot: take `/run/user/1000/bench-gpu.lock` instead of `/tmp/inference-hillclimb.lock` | not done | lives in Grokbot's scripts on the boxes |
| Grokbot: Flash-Next preset (draft model, `-ub 2048`) via a `draft=` shorthand in model-serve.sh; HIP retest at `-ub 2048`; sync all five preset copies | staged 27 Nov in the Mac copy only (`draft=` + row `flash-next-vk-dflash`); host copies unchanged | test on a free box, then deploy to the four host copies |
| X thread "Strix Halo Lab #1" claims later contradicted (Inkling 28.24 at "128K" was a short prompt; "Vulkan wins for agents" false for GLM) | correction drafted in `content/x/posts.md` (`c11bd0c`), not posted | Ian posts or edits |
| 26 Nov diary draft said GLM golf 0/70 | corrected to 54.8/70 with the cause (`811e402`); the web-ui copy still has the old text | Ian; the AI evidence score for that run predates the rescore |
| Grokbot's SSH key has a full `ian` login on both boxes | Ian's call | a restricted account (sudo) |
| StrixFold audit: one cable vs two, MTU 1500 vs 65520, DRAFT_TEMPERATURE, REPLAY_FLOOR | not run | both boxes free for ~1 h |
| last-train-below-trailer | runnable singly, unranked | measured shot cost and time budget; one split-box plumbing run |
| noisy-subtitles speech fixture (`make_speech.py`) | done 28 Nov: Kokoro on strix2, frozen and locked; Halogen 78/80 | none |

## Not verified

- No v3 prompt has been run by a real model yet: v2 was measured on 2 benchmarks (`godot-golf`, `godot-blackout`); the other 21 runnable benchmarks' v3 fixes come from static line-by-line audits against their graders and reference solvers.
- The blackout README's 78/78 mock self-test could not be rerun: its stand-in workspaces are not in the tree and the
  generic mock harness writes a golf-style `run.sh` (0/78, not a grader problem). The route change is unit-tested.
- ad-in-a-minute caption darkness at opacity 0.7 vs the luma < 40 detector is arithmetic, not a measurement; v2/v3 ask
  for 0.9.
