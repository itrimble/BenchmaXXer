# Documentation

## Start here

| page | read it when |
|---|---|
| [Getting started](getting-started.md) | you've just cloned the repo |
| [Running benchmarks](running-benchmarks.md) | you want budgets, suites, batches, resuming and rescoring |
| [Architecture](architecture.md) | you want to know what talks to what, and why the sandbox can't reach your LAN |
| [The benchmark method](benchmark-method.md) | you want to know what a score means, and what doesn't count as one |

## Reference

| page | what it is |
|---|---|
| [Prompt tracker](PROMPTS-TRACKER.md) | prompt versions v1 to v3, what changed in each, and per-task scorer notes |
| [`contract/output-contract.md`](../contract/output-contract.md) | the deliverables every prompt asks for: `bench/run.sh`, `REPORT.md` and the `#bench=` hooks |
| [`environments/`](../environments) | the sandbox and ComfyUI hosts, described from the agent's side |
| [`AGENTS.md`](../AGENTS.md) | the rules a coding agent follows when it works on this repository, including the safety rules for shared machines |
| [`DESIGN.md`](../DESIGN.md) | the dashboard's design system: colours, type and components |

## Records

| folder | what's in it |
|---|---|
| [`tuning/`](tuning) | speed tuning write-ups, with the harness to reproduce each one. Start with [Inkling 2 Mini on libstrix](tuning/2026-11-29-inkling2-mini-libstrix.md) |
| [`tuning/ink100/apps16/`](tuning/ink100/apps16) | sixteen app prompts sent at once to two models (29 Nov 2026) |
| [`tuning/ink100/pinball-rounds/`](tuning/ink100/pinball-rounds) | four rounds of pinball prompts, with play-test traces (29–30 Nov 2026) |
| [`manual/`](manual) | the operator manual for the two-machine lab (HTML, PDF, EPUB and Markdown), edition of 26 Nov 2026 |
| [`history/`](history) | dated working notes: a merge plan (25 Nov) and a performance review (26 Nov) |
| [`images/`](images) | the screenshots used in these docs, all captured 30 Nov 2026 |

The manual and the history notes are dated records, not current instructions. Paths in them such as
`~/projects/bosgame` refer to the author's own machines.
