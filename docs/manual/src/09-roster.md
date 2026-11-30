## Appendix: where a size comes from

The preset table in the presets chapter is the roster: seventeen rows, engine, boxes, and context, from `presets.tsv` opened for this edition. That file has no byte size. `model-serve.sh presets` on a host prints present or missing. It does not print bytes. This build did not stat the hosts.

These are the sizes already written in a caption or a changelog row above. They are that source's number on that date.

| Preset | What was written | Source |
| --- | --- | --- |
| `flash-next` | 88.1 GiB, and the screen labeled 64K | Library crop, 25 November 2026, 1:30 pm. The preset file lists context 131072 |
| `qwen27b-q6k` | 256K on that same screen | Matches context 262144 in the preset file. The crop's GiB was not copied into a caption |
| `deepseek41-flash` | 113.3 GiB on the loaded row. Changelog: 60.8 GiB GPU on strix1 and 57.3 GiB on strix2 | Afternoon crop, and `bosgame/docs/CHANGELOG.md`. Evening catalog: files missing. Not re-listed |
| `glm-flash-2box` | Not loaded | Changelog, 25 November 2026 |
| `flash-next-strata` | GTT 52.1 GiB and MemAvailable 47.3 GiB on the preset cache setting | Changelog cache test on idle strix1. The rejected `auto` setting left 1.2 GiB |
| `halogen-qwen3.8-flash-next` | 112.6 GiB on the library row | Evening crop, 25 November 2026. That figure is the resident set the page summed. This edition did not re-stat the four files |

Peak RAM for the other rows is not in those sources. The live catalog is the place to read it, on the day you load.
