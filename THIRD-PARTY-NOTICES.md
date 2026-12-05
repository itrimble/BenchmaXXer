# Third-party notices

BenchmaXXer's own code and documentation are covered by [LICENSE](LICENSE). The files below come from other people
and keep their own terms. Every licence text named here ships beside the file it covers.

## Software and fonts in the dashboard (`assets/`)

| file | project | licence |
|---|---|---|
| `xterm.js`, `xterm.css` | [xterm.js](https://github.com/xtermjs/xterm.js) | MIT, `assets/xterm-LICENSE.txt` |
| `xterm-fit.js` | xterm.js fit add-on | MIT, `assets/xterm-fit-LICENSE.txt` |
| icon paths in the page | [Lucide](https://lucide.dev) | ISC, `assets/lucide-LICENSE.txt` |
| Markdown rendering | [markdown-it](https://github.com/markdown-it/markdown-it) | MIT, `assets/markdown-it-LICENSE.txt` |
| `space-grotesk.ttf` | [Space Grotesk](https://github.com/floriankarsten/space-grotesk) | SIL Open Font License 1.1, `assets/space-grotesk-OFL.txt` |
| `assets/fonts/barlow-*.woff2` | [Barlow](https://github.com/jpt/barlow) | SIL Open Font License 1.1, `assets/fonts/OFL.txt` |
| `assets/fonts/barlow-condensed-*.woff2` | [Barlow Condensed](https://github.com/jpt/barlow) | SIL Open Font License 1.1, `assets/fonts/OFL.txt` |

## Logos, icons and photos

These are trademarks or copyrighted images belonging to their owners. They are used only to identify the model, the
hardware or the operating system the dashboard is showing. No endorsement is implied.

| file | what it is | owner |
|---|---|---|
| `assets/icon-qwen.png` | Qwen's Hugging Face avatar | Alibaba Cloud (Qwen) |
| `assets/icon-gemma.png` | Google's Hugging Face avatar | Google |
| `assets/icon-deepseek.png` | DeepSeek's Hugging Face avatar | DeepSeek |
| `assets/icon-glm.png` | Z.ai's Hugging Face avatar | Zhipu AI (Z.ai) |
| `assets/icon-mellum.png` | JetBrains' Hugging Face avatar | JetBrains |
| `assets/icon-inkling.png` | Thinking Machines' Hugging Face avatar | Thinking Machines Lab |
| `assets/bosgame-m5.png` | BOSGAME M5 product photo, from bosgamepc.com | BOSGAME |
| `assets/omarchy-icon.png`, `assets/omarchy-logo.svg` | the Omarchy Linux mark | the Omarchy project |

The BenchmaXXer logo, mark and app icons (`assets/benchmaxxer-*`, `assets/icon-192.png`, `assets/icon-512.png`,
`assets/icon-maskable-512.png`, `assets/apple-touch-icon.png`) belong to this project.

## Benchmark media

| path | source | licence |
|---|---|---|
| `media/cc0-music/` | OpenGameArt | CC0 1.0. Provenance in `media/cc0-music/LICENSE.md` |
| `benchmarks/last-train-below-trailer/fixture/music/` | OpenGameArt, "30 CC0 SFX loops" and "CC0 Music" | CC0 1.0. Provenance in that folder's `LICENSE.md` |
| `benchmarks/last-train-below-trailer/fixture/licenses/` | the licence texts for the models this task names (Qwen-Image 2.1, MiniMax H3, MiniMax Music 3) | reproduced for reference. They govern those models and their outputs, not this repository |

**Not included:** the six reference images in `benchmarks/last-train-below-trailer/fixture/references/`. They were
generated with Qwen-Image 2.1 under its research licence (non-commercial use only). `plates.json` records how each
one was made, so you can generate your own; see [running benchmarks](docs/running-benchmarks.md#last-train-below).

## Model weights

No model weights are included. Every model named in this repository is licensed separately by its makers.
