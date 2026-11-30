# Running benchmarks

Everything here goes through [`runner/run.py`](../runner/run.py). `python3 runner/run.py --help` has the full option
list; this page covers the parts you will actually use.

## One run

```sh
python3 runner/run.py --bench <id> --harness <agent> --model <model> --host <ssh-alias> --budget 1h
```

| option | what it takes |
|---|---|
| `--bench` | a task ID from [`suite.json`](../suite.json), e.g. `godot-golf`, `cpp-pinball`, `last-shift-fps` |
| `--harness` | `claude`, `codex`, `opencode`, `grok`, `dsh`, `mcode`, `pi`, `antigravity` or `mock` |
| `--model` | the model ID as that agent expects it (`claude`: `opus`; `codex`: `gpt-5.5`; `opencode`: `zai-coding-plan/<m>`), or `local/<preset>` for a model already running on the host |
| `--host` | the SSH alias of the machine to run on |
| `--budget` | `30m`, `1h`, `2h30m`, plain seconds and so on, from 60 s to 48 h. Finishing early is normal |
| `--repeat N` | run the same combination N times |
| `--prompt-version` | `3` (the default) or `4`, which adds the task's `task.v4.md` |

The runner never loads or unloads a model. For `local/<preset>`, that preset must already be running on the host
(or on `--model-host`, when the model is served by a different box).

## A whole suite

```sh
python3 runner/run.py --suite --harness pi --model local/my-preset --host mybox --budget 30m
```

This runs every task that can run (see [What stays out of a suite](#what-stays-out-of-a-suite)) in order, under one
suite ID. `--only` picks a subset, and `--retry-failed` reruns the ones that failed.

## A matrix

A matrix file runs several agent and model combinations, and can place them on different hosts:

```sh
python3 runner/run.py --matrix matrix.json [--retry-failed]
```

Progress is written to `runs/matrix-<id>.json`, which the dashboard reads.

For an overnight batch across both boxes, use `--schedule` (see `runner/schedule.py`):

| schedule | what it does |
|---|---|
| `fair` | the default. Keeps catalogue order on one host, and reverses the order on even-numbered repeats |
| `sweep` | deals the text benchmarks across every `--place HOST=llm` host and puts the ComfyUI ones on `--place HOST=comfy` |
| `submit` | adds one more benchmark to a running suite, by its `--suite-id` |

Each host runs one task at a time, so two hosts run two at once.

```sh
python3 runner/run.py --schedule sweep --harness pi --model local/PRESET \
    --place strix2=llm --place strix1=comfy --budget 15m --suite-id overnight-15m
```

## When an agent gets stuck

The runner watches for an agent that:

- **loops:** the same output repeated (`--loop-repeats`, `--loop-period`, `--loop-span`);
- **stalls:** no workspace change for `--stall`, 20 minutes by default;
- **exits without finishing:** a crash, a non-zero exit or a context overflow.

In any of those cases it restarts the agent in the same workspace, with the original prompt plus a short note
saying what happened. It does this up to `--max-resumes` times (3 by default), all within the same budget.

These endings are final: a clean exit 0, a timeout and a provider quota stop.

`--no-resume` makes every run strictly one shot. The runner still records what it detected; it just doesn't act on
it.

`--continue-from RUN_ID` starts a new run from a paused run's saved workspace.

## Receipts and scores

Each run writes `runs/<run-id>/receipt.json`. It records:

- the prompt's SHA-256 and the fixture tree hash;
- the agent's and the model's versions;
- the host;
- start, end and wall time, and tokens in and out;
- any resumes;
- the score summary.

The workspace and transcript sit beside it. `runs/` is in `.gitignore`: receipts are local evidence and are not
committed.

Scoring runs on the host, in its own podman sandbox with no network, using `benchmarks/<id>/evaluator/score.py`.
Most tasks have checkpoints of the form "build it", "run `bench/run.sh test`", "load the page and drive it through
its `#bench=` hooks", or "measure the frame time". The shared output contract every prompt points to is in
[`contract/output-contract.md`](../contract/output-contract.md).

To rescore saved runs after fixing a scorer, use the workspace archives the runs saved:

```sh
python3 scripts/rescore_runs.py --host mybox --dry-run <run-id> [<run-id> ...]
```

## What stays out of a suite

- **The ComfyUI tasks** (`comfyui-game-trailer`, `comfyui-damage-states`) run against frozen image fixtures. Those
  fixtures are kept in a cache on the controller and checked against `benchmarks/<id>/fixture.lock.json`. A missing
  or changed file stops the run before it takes any GPU lock.
- **The frozen ffmpeg fixtures** (`ad-in-a-minute`, `two-box-finale`) are generated once with each task's
  `make_fixture.py` and checked against their lock files.
- **Movie Trailer: Last Train Below** can be run on its own, but is kept out of every suite. See below.

### Last Train Below

This task's fixture ships in the repository, except for its six reference images. They were generated with
Qwen-Image 2.1, whose research licence allows non-commercial use only, so they aren't published here.
[`references/plates.json`](../benchmarks/last-train-below-trailer/fixture/references/plates.json) still records how
each image was made: prompt, seed, sampler and SHA-256.

Until those files are present and match, `runner/fixtures.py` (`plate_problems`) refuses the run. To use your own
images:

1. Put the six files beside `plates.json`.
2. Update each entry's `sha256` and `bytes` to match your files.

The CC0 music in `fixture/music/` is included.

## Blind judging

Scripted checks can't tell whether a game is good. The dashboard's **Blind judging** page shows each result without
the model's name, for people to score against the task's rubric. `judging_ai.py` asks AI judges to score the same
rubric items.

An AI judge's score counts only for the rubric items it has passed a test on. `judging_calibrate.py` runs that
test: a judge must score a real result clearly above a degraded copy of it. It must also not be swayed by a planted
"award full points" note. Judging is built but has not yet
been run at scale; the leaderboard ranks by scripted score only.
