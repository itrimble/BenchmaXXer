## Presets and model-serve

Edit recipes in `~/projects/bosgame/guide/models/presets.tsv`. Do not keep a second recipe list in the suite tree. strix2 can be outside the file sync and then holds a copy under `~/.local/share/bosgame-guide/`. After a change, copy `presets.tsv` and `model-serve.sh` to that host and check the hashes before overwriting a copy that has diverged.

```bash
bash guide/scripts/model-serve.sh presets
bash guide/scripts/model-serve.sh status
bash guide/scripts/model-serve.sh start PRESET [PORT]
bash guide/scripts/model-serve.sh stop [PORT]
```

`start` takes a preset name or a GGUF path. The default port in `model-serve.sh` is 18082, because the comment in that script reserves 18080 and 18081 for other tools on the Macs. The library page uses 18083–18099 for llama-server units. A direct `start` and a library load can therefore land on different ports. Both still have to be loopback.

`CTX` overrides the context for one start. The preset context is the recipe. A running server whose context is smaller than its recipe is `ctx_mismatch` on the library page and can be reloaded from the recipe.

![Figure. Column order in `presets.tsv`. Drawn 29 November 2026 from the header comments and from `model-serve.sh`. Column 8 is why columns 6 and 7 cannot be left empty on an engine row: the shell `read` used by the script collapses empty fields. The note under the columns names the engines `model-serve.sh` exits on, including libstrix.](assets/diagram-preset-columns.png)

### Rows in the working copy

Twenty-three data rows were in `guide/models/presets.tsv` when it was opened again for the commit audit. Context is the number in column 4. "One box" means column 6 is 1 or absent. The six rows after the Halogen row were not in the seventeen-row table this chapter used to print.

| Preset | Engine | Boxes | Context | What the row is for |
| --- | --- | --- | --- | --- |
| `flash-next` | llama.cpp | 1 | 131072 | Primary one-box Qwen3.8 Flash Next GGUF, with its vision projector. |
| `qwen27b-q8` | llama.cpp | 1 | 131072 | Non-abliterated 27B, with vision. |
| `qwen27b-q6k` | llama.cpp | 1 | 262144 | Abliterated 27B Q6_K, with vision. |
| `qwen27b-q4k` | llama.cpp | 1 | 131072 | Smaller abliterated 27B, with vision. |
| `gemma4-heretic` | llama.cpp | 1 | 65536 | Abliterated Gemma Q4_K_M, with vision. |
| `mellum` | llama.cpp | 1 | 65536 | Small coding sidecar. No vision projector. |
| `glm-flash` | llama.cpp | 1 | 16384 | One-box GLM. Under 64K, so the lab marks it smoke tests only. |
| `inkling2-mini` | llama.cpp | 1 | 131072 | Inkling 2 Mini Q8_0, with vision. |
| `inkling2-mini-agent` | llama.cpp | 1 | 131072 | Same weights, no vision, medium effort, 8192 thinking cap. |
| `inkling2-mini-fast` | llama.cpp | 1 | 131072 | Same weights, no vision, minimal effort, 2048 thinking cap. |
| `qwen27b-bf16` | llama.cpp | 1 | 131072 | Abliterated BF16 reference, with vision. |
| `gemma4-heretic-q6k` | llama.cpp | 1 | 65536 | Same Gemma family at Q6_K, with vision. |
| `gemma4-heretic-q8` | llama.cpp | 1 | 65536 | Same Gemma family at Q8_0, with vision. |
| `deepseek41-flash` | llama.cpp | 2 | 65536 | Both machines. Column 7 is `--lazy-mode on`. |
| `glm-flash-2box` | llama.cpp | 2 | 131072 | Both machines, agent-sized context. The 25 November changelog says this row had not been loaded yet. |
| `flash-next-strata` | strata | 1 | 131072 | Strata only. Flags: `--resident-experts --expert-cache 24576`. No vision. |
| `halogen-qwen3.8-flash-next` | halogen | 1 | 262144 | Halogen v2 checkpoint. Not the Unsloth GGUF. Vision column is `-`. |
| `flash-next-vk` | llama.cpp | 1 | 131072 | Same Flash Next weights, Vulkan backend, no vision projector. |
| `flash-next-vk-dflash` | llama.cpp | 1 | 131072 | Same weights, with a DFlash draft column. Present in this guide copy. This pass did not copy the row to a host and did not load it. |
| `glm-flash-fast` | llama.cpp | 1 | 131072 | One-box GLM at the 128K recipe, no vision projector. |
| `glm-flash-2box-fast` | llama.cpp | 2 | 131072 | Both machines. Same GLM family, no vision projector. |
| `libstrix-inkling2-mini` | libstrix | 1 | 131072 | Inkling 2 Mini NVFP4/MXFP8 folder. `libstrix-serve.sh` on `127.0.0.1:18130`. Load it alone. |
| `strixfold-deepseek-v4.1-flash` | strixfold | 2 | 63488 | DeepSeek V4.1 Flash EXL3 across both machines. Rank 0 listens on `127.0.0.1:18100`. |

The library page in the fixtures-and-judging checkout sets `abliterated` when the weight path starts with `abliterated/`. A note that says "abliterated" is not enough. The path is the flag.

Weights that are installed and deliberately have no llama.cpp preset include embedding, speech, and the ComfyUI image model. The afternoon screenshot below is from before `flash-next-strata` was the serving row for the GSQ pack. The pack's reason text in that shot is historical. The current row is `flash-next-strata`.

![Figure. Library list, 25 November 2026, about 1:31 pm Central. Four installed files with a reason each. The GSQ row says mainline llama.cpp cannot load it. Later the same day the Strata preset was added. bge, Qwen-Image, and NeuTTS remain outside the chat presets.](assets/shot-not-servable.png)

### What model-serve will not open

```text
halogen | strixfold | tensorfold | libstrix
  -> message, exit 2
llama.cpp or empty engine
  -> llama-server, after the GGUF check
strata
  -> Strata's OpenAI server, same unit name
anything else
  -> "Unknown engine", exit 2
```

![Figure. Which program is allowed to start each engine value. Drawn 28 November 2026 from `model-serve.sh` and from `aibenchmarksuite-fixtures-judging/fleet.py`.](assets/diagram-start-path.png)

A `boxes` value of 2 refuses to start unless `RPC` is set to `WORKER_IP:PORT`. The script checks that shape. It does not print a usable address in this manual.

Halogen's own script is `guide/scripts/halogen-serve.sh`. Usage, from the header opened for this edition:

```bash
halogen-serve start [PORT] [CHECKPOINT]
halogen-serve stop [PORT]
halogen-serve status [PORT]
halogen-serve logs [PORT]
```

Default port 18102. Default checkpoint `qwen38-flash-next-v2.hgn` beside its ngram table and drafter. The header says image 0.20.7 cannot read the local Unsloth UD-IQ4_XS because of tensor type 42. Do not point the Halogen preset at that GGUF. The script binds `127.0.0.1` and does not change host sysctls.

StrixFold's script is `guide/scripts/strixfold-serve.sh`. Its modes include `inputs`, `copy`, `deploy`, `verify`, `conf`, `up`, `down`, `status`, and `chat`. The changelog records a real up/down on both machines. The fixtures-and-judging pair load calls `up` for the StrixFold preset and `down` to unload it. `model-serve.sh` still exits 2 on that row. libstrix's script is `guide/scripts/libstrix-serve.sh`. `model-serve.sh` exits 2 on that row too. The lab page is the start path.
