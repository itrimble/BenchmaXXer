# The benchmark method

What a BenchmaXXer result is, what goes into one, and what doesn't count.

## What a task is

Each of the 25 tasks is one Markdown prompt in [`prompts/`](../prompts), listed in order in
[`suite.json`](../suite.json). The whole file is what the agent receives. Its SHA-256 is recorded on every receipt,
so editing, re-wrapping or "fixing" a prompt creates a new benchmark. Prompt versions are tracked in
[the prompt tracker](PROMPTS-TRACKER.md), and scores from different versions are never compared without a label.

Every prompt asks for something you can run, not an answer to read. The prompts also share three things:

- **An output contract** ([`contract/output-contract.md`](../contract/output-contract.md)): a `bench/run.sh` with
  `build` and `test` verbs, a `REPORT.md`, and `#bench=` hooks that let a scorer drive a browser game.
- **An environment note** ([`environments/`](../environments)): what the sandbox has and lacks. For example: software
  rendering at about 30 fps, no sound card, and which C++ libraries are missing.
- **A time budget**, passed in by the runner and stated in the prompt.

## How a task starts

| starting point | tasks | how it's proven |
|---|---|---|
| an empty workspace | most tasks, including The Last Shift | nothing to hash |
| a snapshot of an existing project | `comfy-golf`, `gameplay-qa` | the fixture's tree hash on the receipt |
| frozen generated media | `ad-in-a-minute`, `two-box-finale`, `noisy-subtitles` | `fixture.lock.json`, checked before every run |
| frozen ComfyUI images | `comfyui-game-trailer`, `comfyui-damage-states` | `fixture.lock.json`; the run is refused before the GPU lock if anything differs |
| a repo fixture with reference images | `last-train-below-trailer` | `references/plates.json` hashes; see [running benchmarks](running-benchmarks.md#last-train-below) |

The tree hash is the same on every platform: SHA-256 over the sorted list of each file's path and SHA-256.

## What is recorded

Before launch, the receipt records:

- the benchmark ID, prompt hash and version;
- the fixture hash;
- the agent and model, with their versions;
- the engine and quantization, for local models;
- the host, the budget and the seed where there is one.

Private evaluator data stays outside the agent's workspace.

During and after the run, it records:

- wall time, tokens in and out, and every resume and why it happened;
- the transcript, the workspace archive, and the build and test output;
- the exit status.

The dashboard's live view streams the transcript as it happens.

## How it is scored

1. **Scripted checks first.** `benchmarks/<id>/evaluator/score.py` runs in its own sandbox with no network. It
   builds the artifact, runs its tests, drives it through its hooks and measures what the prompt asked for: frame
   time, file formats, durations, determinism.
   - Passes, failures, blocked checks and untested checks are recorded separately.
   - A claim in `REPORT.md` that the scorer can't reproduce is counted, not believed.
2. **Rubric items second.** Some qualities can't be scripted: is the trailer watchable, is the game fun. Those are
   rubric items, judged blind. People score them on the dashboard's Blind judging page. AI judges score them too, but
   only on the items where they have passed calibration (see
   [running benchmarks](running-benchmarks.md#blind-judging)).
3. **Audience preference is a separate result.** It is never folded into the score.

## What counts as a comparison

- **Hold the hardware fixed to compare models.** Hold the model, runtime, fixture and budget fixed to compare
  hardware.
- **Repeat before ranking:** at least three runs, with the run order varied. Results with a single run, which is
  everything published so far, say so.
- **Measure speed separately from filming.** A recording pass changes the timing.
- **Report power by where it was measured.** Socket power and wall-meter energy are labelled separately and never
  mixed.

## What doesn't count

- **A routing smoke test** sends a prompt with a 96-token cap to prove the request reaches the right model. It isn't
  a score.
- **A capture** asks a loaded model for up to 1,024 tokens and keeps the server's own timings. It isn't a score
  either.
- **No result is estimated.** Missing timings, unscored runs and failed runs are shown as what they are.

## Publishing results

Raw agent transcripts stay private by default. Before a clip, receipt or screenshot goes out, check it for paths,
secrets, identities, voices and asset rights.
