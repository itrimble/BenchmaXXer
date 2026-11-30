# Changelog

## 0.1.0, 30 Nov 2026: first public release

This is the first public snapshot of a lab whose repository started on 25 Nov 2026.

- **25 agent benchmark tasks** at prompt v3, 24 of them with a scripted scorer.
- **A sandboxed runner:**
  - adapters for Claude Code, Codex, opencode, Grok, dsh, MiniMax Code, pi, Antigravity and a mock;
  - an egress gate, smart resume, matrices and overnight schedules.
- **The dashboard:**
  - overview, live sessions and telemetry;
  - leaderboard and model library;
  - run a model, benchmarks and blind judging;
  - terminal workspace, Showcase and lab map.
- **The lab router:** one loopback endpoint for every coding CLI, in three request formats.
- **Tuning records:** Inkling 2 Mini on libstrix (29 Nov 2026), sixteen apps on two models, and four pinball rounds.
- **New in this release:**
  - Movie Trailer: Last Train Below refuses to start when its reference images are missing or changed. The images
    are not included in the public repository.
  - The model-NAS default is now an SSH alias (`BENCH_NAS_SSH`, default `nas`) instead of a fixed address.

Measured results so far, all single runs (28 Nov 2026, prompt v3, opencode agent):

| model | score on the 22 tasks both finished |
|---|---|
| Halogen Qwen3.8 Flash-Next | 99.2% |
| GLM-5.3 Flash | 90.2% |
