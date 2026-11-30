# Local AI Lab and BOSGAME M5 technical manual

Operator manual for `~/projects/aibenchmarksuite`, `~/projects/bosgame`, and the BenchmaXXer page in `~/projects/aibenchmarksuite-fixtures-judging`. Edition 28 November 2026.

Edit the chapters in `src/`. Diagrams are drawn by `render_figures.py`. Screenshots are copied by the build from the existing blog crops, plus `assets/shot-overview-28nov.png`. The build does not open the lab and does not load a model.

```bash
bash docs/manual/check-sources.sh
BUILDFLEET_LOCAL=1 bash docs/manual/build-manual.sh
```

`check-sources.sh` does not SSH and does not load a model. `build-manual.sh` stamps the git branch and `git describe --always --dirty` from the suite, bosgame, and fixtures-and-judging checkouts into the header. A dirty tree still builds. The script name matches Build Fleet's `build*.sh` hook, so this Mac runs it with `BUILDFLEET_LOCAL=1` as the first word: the job reads the local repositories and the Mac toolchain.

Outputs, in this directory and copied to `~/projects/bosgame/docs/manual/`:

| File | Format |
| --- | --- |
| `local-ai-lab-and-m5-manual.md` | Markdown |
| `local-ai-lab-and-m5-manual.html` | HTML, images embedded |
| `local-ai-lab-and-m5-manual.epub` | EPUB 3 |
| `local-ai-lab-and-m5-manual.pdf` | PDF |

The manual is not a benchmark report. Numbers in the charts are copied from `HANDOVER.md` and from `bosgame/docs/CHANGELOG.md`.
