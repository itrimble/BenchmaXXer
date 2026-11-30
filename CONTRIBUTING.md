# Contributing

Issues and pull requests are welcome. A few rules keep the results trustworthy.

## Before you open a pull request

```sh
python3 -m unittest discover -s selftests/runner
python3 -m unittest discover -s selftests/live
python3 -m unittest discover -s selftests/telemetry
```

All three suites use only the standard library, and need no GPU, podman or network. Changes to a scorer need a test in
`selftests/` that runs it against a good submission and a bad one.

## Rules that protect the results

- **Don't edit a prompt in `prompts/` as a side effect.** Its SHA-256 goes into every receipt, so a reformatted
  prompt is a different benchmark. If a prompt needs changing, say so in the pull request, and add an entry to
  [the prompt tracker](docs/PROMPTS-TRACKER.md).
- **Keep `probe_host.py` and `runner/egress.py` standard library only.** They run on whatever Python the model host
  has.
- **Loopback only.** Nothing may listen on `0.0.0.0`, open a tunnel or add a port between machines.
- **No estimated numbers.** A timing the server didn't report shows as an em dash, and a run that wasn't scored shows
  as unscored.
- **Never commit `runs/`, `artifacts/` or `receipts/`.** Transcripts and receipts can contain paths and account
  names.

[`AGENTS.md`](AGENTS.md) has the full set of rules for coding agents working in this repository. Most of them apply
to people too.
