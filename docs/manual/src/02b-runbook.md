## Daily operation

Run a model server on the host that should hold the weights. Run the lab page on the machine where you will open the browser. Check free GTT and free RAM on both hosts, and check `/run/user/1000/bench-gpu.lock`, before a start. Ask before stopping a unit this session did not start.

### See what is already up

`model-serve.sh status` with no port looks at 18082 only. The library's llama-server units use 18083–18099. List the units:

```bash
ssh strix1 'systemctl --user list-units "llama-server-*" "llama-rpc-50052*" --all --no-pager'
ssh strix2 'systemctl --user list-units "llama-server-*" "llama-rpc-50052*" --all --no-pager'
ssh strix2 'bash ~/projects/bosgame/guide/scripts/halogen-serve.sh status'
```

On the Mac, against the lab process you mean:

```bash
curl -s -H 'Host: 127.0.0.1:8765' http://127.0.0.1:8765/catalog
```

Use that process's port in both the URL and the Host header. The catalog is read-only.

### One box

On the host, for a llama.cpp or Strata row:

```bash
bash ~/projects/bosgame/guide/scripts/model-serve.sh start PRESET
bash ~/projects/bosgame/guide/scripts/model-serve.sh start PRESET 18084
```

The default port is 18082. A library Load uses the next free port in 18083–18099 and is a different start. Both bind `127.0.0.1`. When the script is ready it prints `http://127.0.0.1:<port>/v1`. From the host:

```bash
curl -fsS --max-time 5 http://127.0.0.1:18082/health
curl -fsS --max-time 5 http://127.0.0.1:18082/v1/models
```

Use the port the start printed. Stop that same port:

```bash
bash ~/projects/bosgame/guide/scripts/model-serve.sh stop 18082
```

`stop` is `systemctl --user stop llama-server-<port>`. Strata uses that same unit name. The script refuses `halogen`, `strixfold`, `tensorfold`, and `libstrix` before it opens the file.

Halogen, on the host that has the checkpoint:

```bash
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh start
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh stop
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh status
```

The default port is 18102. Load on the fixtures-and-judging page is the path that applies the Halogen fit check and then calls this script. The suite checkout's `fleet.py` has no Halogen start. Confirmed by search on 28 November 2026.

StrixFold is `guide/scripts/strixfold-serve.sh`. The fixtures-and-judging library starts that preset as a pair, and only when both machines are otherwise empty. libstrix is `guide/scripts/libstrix-serve.sh` on port 18130, alone on one machine. Leave both down unless the operator asked for that run. The suite checkout's `fleet.py` starts neither.

### The lab page, and which checkout

On the evening of 28 November 2026 four lab processes were already listening. This pass did not start them and does not stop them. Port 8765 was this suite checkout, started with `--watch-only`. Ports 8766, 8767, and 8768 were BenchmaXXer from `~/projects/aibenchmarksuite-fixtures-judging`: 8766 with `--watch-only`, 8767 with `--no-recorder`, and 8768 with `--no-recorder --no-autoplay`. The directory `~/projects/aibenchmarksuite-web-ui` is not on disk. Do not start a server from that path, and do not bind a second process to a port that is already taken.

Start another BenchmaXXer only when you have a free port. It can load Halogen. Give it its own SSH control socket:

```bash
cd ~/projects/aibenchmarksuite-fixtures-judging
BENCH_SSH_CONTROL=~/.ssh/bench-cm-ui python3 bench.py web --port 8769 --no-recorder
```

`--no-recorder` leaves manual Load, Quick check, and Capture enabled and turns the background recorder off. `--watch-only` refuses every POST. This suite checkout is the catalog and the runner. Its default page is:

```bash
cd ~/projects/aibenchmarksuite
python3 bench.py web --port 8765
```

A second process needs its own port and its own SSH control socket. `BENCH_SSH_CONTROL` keeps it off the shared `~/.ssh/bench-cm` master. A read-only window refuses every POST:

```bash
cd ~/projects/aibenchmarksuite
BENCH_SSH_CONTROL=~/.ssh/bench-cm-t python3 bench.py web --port 8766 --watch-only
```

One recorder is enough. Two recorders will both try to load models on the same hosts.

### A full task, after the model is already running

From the suite checkout. The runner does not load or unload. `local/<preset>` must already be serving on `--host`. `pi` accepts only that local form. The limit is a clock budget, not a `max_tokens` value:

```bash
cd ~/projects/aibenchmarksuite
python3 runner/run.py --bench godot-golf --harness pi --model local/PRESET --host strix2 --budget 30m
```

Smoke stays at 96 tokens. Capture stays at 1024 tokens and does not load a model. Neither one is a score.

### Put a public receipt on the site tree

`receipts/` and `artifacts/` in the suite tree are gitignored. `artifacts/` holds reply text. Leave both uncommitted.

A smoke save in the suite's `bench.py` writes the public fields locally and, when the site tool is present, copies them through `~/projects/aimodels-site/tools/agent_benchmarks.py` into `data/agent-runs/`. The saver drops the reply and refuses an unknown benchmark, a bad host, or a prompt hash that does not match the site catalog. To save one JSON file by hand, from that site repo:

```bash
python3 tools/agent_benchmarks.py self-test
python3 tools/agent_benchmarks.py save receipt.json
```

`self-test` uses a temporary directory. `save` writes `data/agent-runs/`. That directory is still not the live site. `https://aimodels.remnantsecurity.com` changes when `aimodels-site` `main` is pushed. This manual does not merge that branch and does not push. Read `Merge.md` in the suite tree before either step.
