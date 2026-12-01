## Failure modes

These rows are the cases the opened files and the 25 November notes already describe. A row is a procedure. It is not a new measurement.

| What you see | Where it is written | What to do |
| --- | --- | --- |
| The GPU busy meter sits at 100 while the machine is idle | `AGENTS.md`. The lab dropped that counter | Read package power, edge temperature, and GTT. The bench TUI crop in the next chapter prints the old counter during a real llama-bench run. That run's watts are not a cap |
| systemd-oomd kills `llama-server-*` in `app.slice` | The 25 November transcript. Two-box units belong in `llama-large.slice` | Stop the failed unit if this session started it. The next two-box start has to land in `llama-large.slice`. `deepseek41-flash` also needs `--lazy-mode on` |
| Strata's `auto` cache leaves about 1.2 GiB MemAvailable, then swap | `bosgame/docs/CHANGELOG.md`, 25 November, idle strix1. The preset row is the other setting: 47.3 GiB left, GTT 52.1 GiB | Keep `--resident-experts --expert-cache 24576`. A second model on that host has to fit in what is actually free. `fleet.load` refuses a llama.cpp or Strata load when the weight size plus 10 GiB exceeds free GTT |
| Halogen Load refuses even though the 10 GiB allowance would have fit | Fixtures-and-judging `fleet.py`. Halogen headroom is 0 | The row's GiB is the resident files. Free GTT has to cover that figure alone |
| `model-serve.sh` exits 2 on a Halogen, StrixFold, TensorFold, or libstrix row | The engine case in `model-serve.sh` | Halogen, libstrix, and StrixFold start from the fixtures-and-judging page. TensorFold still has no preset |
| libstrix Load names another engine, or says GPU memory is already in use | `fleet._load_libstrix`. Alone on the box, and at most 8 GiB of GTT already used | Unload the other engine first. The row's GiB is 80 percent of the GPU cap |
| A one-host unload of port 18100 | `fleet.unload` | StrixFold unloads as `both/<preset>`, which runs `strixfold-serve.sh down` |
| A second engine beside Halogen | `bench.halogen_sharing_warning` | The page warns and waits. On 26 November that arrangement stalled Halogen. Confirm only when that load is the request |
| Smoke, capture, or a scored run on a host marked for local coding | `bench.py` and `runner/session.py` | Benchmarks wait. Load and unload ask again, because a coding CLI may be using the model |
| A two-box start exits 2 and names `rpc.sh worker` | `model-serve.sh` when `RPC` is empty | Use the library load, or set `RPC` to the Thunderbolt worker that is already allowed on 50052. `rpc.sh worker` is the LAN path and can take sudo |
| `/health` never answers | `model-serve.sh` waits about 10 minutes, then points at `journalctl --user -u llama-server-<port>` | Read those lines. Stop that unit if this session started it. A reboot is not the first step |
| A second page and this one both change models | Two checkouts, two processes | One recorder. The other window is `--watch-only` on another port, with its own `BENCH_SSH_CONTROL` |
| A smoke or capture stops in the first sentence | Smoke is 96 tokens. Capture is 1024. The runner's limit is `--budget` | Leave those caps. A full task is `runner/run.py` against a model that is already up |
| Someone proposes `GGML_CUDA_ENABLE_UNIFIED_MEMORY=1` | Not set in `model-serve.sh`, `presets.tsv`, or either `fleet.py` opened for this edition | Leave it unset. The 120 GiB ceiling is `ttm.pages_limit=31457280`. `docs/manual/check-sources.sh` fails if that variable is added on the serve path |
| Someone proposes `amd_iommu=off`, or switching IOMMU off in BIOS | Measured on strix2 on 30 November 2026: no gain for Halogen or llama.cpp on ROCm, 2 to 6% for Vulkan. It costs the NPU and Thunderbolt DMA protection, and the BIOS switch broke both Thunderbolt links | Keep IOMMU Enabled in BIOS and `iommu=pt` on the boot line, as both boxes run now. See `docs/tuning/2026-11-30-iommu-on-vs-off.md` |

::: guardrail
Bind model servers to `127.0.0.1`. Bind `rpc-server` to the Thunderbolt address, never to `0.0.0.0`. Keep the link address out of files, receipts, and screenshots. Leave `GGML_CUDA_ENABLE_UNIFIED_MEMORY` unset.
:::

### A unit that is hung

On the host, for a llama.cpp or Strata unit this session started:

```bash
systemctl --user status llama-server-PORT --no-pager
journalctl --user -u llama-server-PORT -n 20 --no-pager
bash ~/projects/bosgame/guide/scripts/model-serve.sh stop PORT
```

For the RPC worker this session started, stop the unit and leave the permanent cable rule:

```bash
systemctl --user stop llama-rpc-50052
```

`rpc.sh stop` also removes a firewall rule that `rpc.sh worker` added. Use that only when this session added the worker that way. Halogen's stop is `halogen-serve.sh stop`, default port 18102. After any of these, read free GTT and free RAM on both hosts before the next start. Units outside `llama-server-*`, `llama-rpc-50052`, and that Halogen port stay untouched.
