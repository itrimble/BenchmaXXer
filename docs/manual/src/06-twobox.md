## Two-box serving

Column 6 equal to 2 is a preset that does not fit on one machine. The working copy has two such rows: `deepseek41-flash` and `glm-flash-2box`.

One host serves the API. The other runs `rpc-server` and lends its GPU. `fleet.pair_plan` keeps a pair that is already running. Otherwise it picks the host with the most free GTT that has the files. The arrangement described in `AGENTS.md` has strix2 serving and strix1 lending. The afternoon screenshot matches that sentence. A later plan can place the pair the other way. Read the card. Do not assume the afternoon direction forever.

![Figure. The two roles. Drawn 26 November 2026 from `AGENTS.md` and from `model-serve.sh`. No link address is printed.](assets/diagram-two-box.png)

`rpc-server` has no authentication. `fleet.load_pair` refuses to start the worker unless all of these are true:

1. The worker's ufw is active.
2. It is enabled at boot.
3. It drops incoming traffic by default.
4. The main host's link address is in the worker's allowed list for port 50052.

Do not weaken those checks. Do not bind the worker to anything except the Thunderbolt address. The allow rule is added once per pair by a person with sudo, using `rpc.sh link` in the guide, or the command `fleet.py` prints when the rule is missing. Agents do not run sudo. This manual does not contain that command, because the command contains the link address.

Two-box llama-server units go in `llama-large.slice`. systemd-oomd watches `app.slice` and killed a DeepSeek load there. The transcript below is that kill, and a later start that landed in `llama-large.slice` with `--lazy-mode on`.

![Figure. Transcript checked 25 November 2026 at 1:30 pm Central. At 11:47 am, systemd-oomd marked `llama-server-18083` for killing because `app.slice` stayed above 50 percent memory pressure. A later start the same day is in `llama-large.slice`, and the server command line includes `--lazy-mode on`. The preset's column 7 is that flag. Without it, the iGPU's mmap report turns lazy reading off and the Engram table is read into RAM.](assets/shot-oomd.png)

`Clear both and load` is `evict: true`. It unloads every other llama-server on both machines before the load. Use it only when the operator asked for that model in this session. Other people use these machines.

`load_pair` in the web-ui `fleet.py` checks the engine before it unloads anything. If the recipe engine is not llama.cpp, it raises: "`<preset>` is a `<engine>` preset. Two-box load only starts llama.cpp." Strata is one box in the current recipe, so that path is not how Strata starts.

While a pair is up, do not start a GPU test on either host unless the operator said to. Build work can proceed. A GPU job cannot.

### What is pooled, and what is not

Each machine keeps its own 120 GiB GTT ceiling. The cable does not add those ceilings into one 240 GiB device. `load_pair` places about half the weights on each side and still wants headroom free on both. The loader's own note says it peaks around 20 GiB of RAM on the main. `AGENTS.md` says about half the weights plus 20 GiB free on each host. The recorded DeepSeek load below is one run's split, 60.8 GiB and 57.3 GiB, not a formula that every preset will repeat.

The library start is `fleet.load_pair` in the checkout that is serving the page. It probes, chooses main and worker, and refuses a recipe engine other than llama.cpp before it unloads anything. It starts `llama-rpc-50052` on the worker only when that host's firewall is already on and the main host is already allowed to port 50052. The worker listens on the Thunderbolt address. It does not listen on `0.0.0.0`.

A direct `model-serve.sh start` of a two-box row exits 2 until `RPC` is set to `WORKER_IP:PORT`. The script's own error mentions `rpc.sh worker`. That mode binds the address of the route to the peer, which the script comment describes as the LAN path, and it can call sudo to add a firewall rule. The library path does not use it. The permanent cable rule is `rpc.sh link`, once per pair, by a person with sudo. This manual does not print that command: the command contains the link address. After the worker is up, the main host is:

```bash
RPC=<worker-address>:50052 bash ~/projects/bosgame/guide/scripts/model-serve.sh start PRESET
```

Type the address at the host. Leave it out of the manual, the receipt, and the screenshot.

Stopping a pair from the library unloads the llama-server on the main and stops `llama-rpc-50052` on the worker. `rpc.sh stop` also tries to delete a firewall rule that `rpc.sh worker` added. The permanent link rule is a different rule. Leave it in place. Before the next load, read free GTT and free RAM on both hosts. A worker unit that is still active is still holding that GPU.

### Recorded pair result, not a new run

`bosgame/docs/CHANGELOG.md` for 25 November 2026 records one `deepseek41-flash` load: about 110 seconds, 60.8 GiB GPU on strix1 and 57.3 GiB on strix2, then 130 tok/s prompt and 15.0 tok/s generation on a 297-token prompt. `glm-flash-2box` is in the same section as not loaded yet. This edition did not repeat the load.

The same changelog says the IQ1_M pack is the weight file for that preset. On the evening of 25 November the library showed the preset with the files missing on both hosts. This edition did not list the directories again. Leave the preset row in place. Restoring the pack is `models-sync.sh`, not a new recipe. Removing the pack drops llama.cpp serving of that file, image prompts that need its vision projector, and the RPC baseline recorded earlier that day.
