"""One benchmark run, end to end: lock, workspace, harness in the sandbox, collect, score, receipt.

Host layout for a run (removed afterwards unless --keep-remote): ~/.cache/bench-runs/<run-id>/
  work/   the candidate workspace, mounted rw at /work (starts empty, plus fixture/ when the benchmark ships one)
  ctl/    runner files, prompt, run.json, adapter config: mounted ro at /run/bench-runner
  sock/   the egress gate's Unix sockets, mounted at /run/bench-net (search.sock too for a search run)
  search/ the search gateway's stats.json and cache/ (search runs only; runner/search.py), never mounted
  eval/   benchmarks/<id>/evaluator and tools/ (never mounted into the harness container)
  pristine/  image benches: the scorer's --fixture copy (not mounted, and not work/fixture)
  hidden/    comfyui-damage-states: the scorer's --hidden inputs (not mounted, not under work/, not in the repo)
  tmp/    TMPDIR for the scorer; egress.log, score.json
A continuation (--continue-from, runner/continuation.py) starts work/ as a cp -a copy of
~/.cache/bench-paused/<paused-run-id>/work on the same host, and appends the continuation note to the prompt.
The harness phase may run as several segments (container invocations) in the same work/ folder: see runner/resume.py.
"""
import hashlib
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import time
from pathlib import Path

from runner import continuation, fixtures as fixturelib, harnesses, prompt as promptlib, resume, search as searchlib
from runner.comfyhost import BENCHES as COMFY_BENCHES, VIDEO_BENCHES
from runner.hostexec import ROOT, GpuLock, Host, fleet
import strixfold  # noqa: E402  (repo root is on sys.path via hostexec)
from runner.scrub import scrub
from runner.state import RunState, Ticker, write_json_atomic

IMAGE = "localhost/bench-sandbox:2026-11-25"
# pi 1.6.1 is not in this tag. sandbox/add-pi.Containerfile builds
# localhost/bench-sandbox:2026-11-27. Point IMAGE there only after that tag
# is loaded on both hosts and no container still uses 2026-11-25.
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,120}$")
CONTROLLER_GRACE = 300   # seconds past the budget before the runner kills the container itself
PROXY, MODEL_URL = "http://127.0.0.1:18080", "http://127.0.0.1:18081/v1"
COMFY_URL = "http://127.0.0.1:8188"
HIDDEN_BENCH = "comfyui-damage-states"
# Kokoro stays on the host. The container reaches it at 127.0.0.1:18082, which relay.py
# connects to voice.sock. Nothing on the host listens on 18082.
VOICE_BENCH = "last-train-below-trailer"
VOICE_URL = "http://127.0.0.1:18082"


def repo_commit():
    try:
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True).stdout.strip()
        return {"commit": head or None, "dirty": bool(dirty)}
    except OSError:
        return {"commit": None, "dirty": None}


def summarize_score(score):
    if not isinstance(score, dict):
        return {"scripted": None, "of": None, "file": "score.json"}
    key = next((k for k in score if k.startswith("scripted_total_of_")), None)
    if key is not None:
        return {"scripted": score[key], "of": int(key.rsplit("_", 1)[1]), "file": "score.json"}
    if isinstance(score.get("scripted_total"), (int, float)) and isinstance(score.get("scripted_max"), (int, float)):
        return {"scripted": score["scripted_total"], "of": score["scripted_max"], "file": "score.json"}
    return {"scripted": None, "of": None, "file": "score.json"}


class HostMarkedRegular(RuntimeError):
    """Preflight refusal: the host is marked for regular coding. No receipt is written, so a later pass runs it."""


def regular_mode_text(host):
    return (f"{host} is marked for regular coding, so no scored run starts there; "
            f"`python3 scripts/machine-mode.py bench --host {host}` marks it back")


def fixture_payload(bench):
    """Files under benchmarks/<bench>/fixture, staged at work/fixture. Hidden evaluator inputs stay out."""
    fix = ROOT / "benchmarks" / bench / "fixture"
    out = {}
    if not fix.is_dir():
        return out
    for path in fix.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            rel = path.relative_to(fix).as_posix()
            out[f"work/fixture/{rel}"] = path
    return out


def fixture_cache(root=None):
    """Where make_fixtures.py output lives. Never inside this repo."""
    if root is not None:
        base = Path(root)
    else:
        env = os.environ.get("BENCH_FIXTURE_ROOT")
        base = Path(env).expanduser() if env else Path.home() / ".cache" / "bench-fixtures"
    base = base.resolve()
    try:
        base.relative_to(ROOT.resolve())
    except ValueError:
        return base
    raise ValueError(f"fixture cache {base} is inside the repo; generated fixtures and hidden inputs stay outside it")


def _files_under(folder):
    found = []
    if not folder.is_dir():
        return found
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"refusing symlink in fixture inputs: {path.name}")
        if path.is_file() and "__pycache__" not in path.parts:
            found.append(path)
    return found


def _tree_problem(folder, missing_text, empty_text):
    if not folder.is_dir():
        return missing_text
    try:
        present = _files_under(folder)
    except ValueError as error:
        return str(error)
    if not present:
        return empty_text
    return None


def image_input_errors(bench, root=None):
    """Problems that stop an image score. Empty for every other benchmark.

    The pristine fixture and, for damage-states, the hidden inputs must already exist.
    This does not generate them and does not create the cache directory.
    """
    if bench not in COMFY_BENCHES:
        return []
    try:
        base = fixture_cache(root) / bench
    except ValueError as error:
        return [str(error)]
    fixture = base / "fixture"
    problems = []
    found = _tree_problem(
        fixture,
        f"missing pristine fixture {fixture} "
        "(make_fixtures.py --fixture-out; not the candidate work/fixture copy, and not a repo path)",
        f"pristine fixture {fixture} has no files")
    if found:
        problems.append(found)
    if bench == HIDDEN_BENCH:
        hidden = base / "hidden"
        found = _tree_problem(
            hidden,
            f"missing hidden inputs {hidden} "
            "(make_fixtures.py --hidden-out; never under work/ and never in the repo)",
            f"hidden inputs {hidden} have no files")
        if found:
            problems.append(found)
    if not problems:   # both trees are there: now every file must be the frozen one (benchmarks/<id>/fixture.lock.json)
        problems += fixturelib.image_lock_problems(bench, base)
    return problems


def image_fixture_files(bench, root=None):
    """Remote paths for one image bench.

    work/fixture/ is the candidate copy. pristine/ is the scorer's --fixture copy of the same files.
    hidden/ is damage-states only and is never placed under work/.
    """
    problems = image_input_errors(bench, root)
    if problems:
        raise FileNotFoundError("refusing to stage: " + "; ".join(problems))
    base = fixture_cache(root) / bench
    files = {}
    for path in _files_under(base / "fixture"):
        rel = path.relative_to(base / "fixture").as_posix()
        files[f"work/fixture/{rel}"] = path
        files[f"pristine/{rel}"] = path
    if bench == HIDDEN_BENCH:
        for path in _files_under(base / "hidden"):
            rel = path.relative_to(base / "hidden").as_posix()
            dest = f"hidden/{rel}"
            if dest.startswith("work/") or "/work/" in f"/{dest}":
                raise ValueError(f"hidden input would land under work/: {dest}")
            files[dest] = path
    return files


def image_score_flags(bench, remote, comfy_started):
    """score.py arguments for an image bench. remote is already a shell word.

    --fixture is <remote>/pristine, never work/fixture. --hidden is damage-states only.
    --comfy is the loopback server and only when this run started it.
    """
    if bench not in COMFY_BENCHES:
        return ""
    if COMFY_URL != "http://127.0.0.1:8188":
        raise ValueError("comfy score URL must be the loopback server")
    fixture = f"{remote}/pristine"
    if fixture.endswith("/work/fixture") or "/work/fixture" in fixture[len(remote):]:
        raise ValueError("scorer --fixture must be the pristine copy, not work/fixture")
    parts = ["--fixture", fixture]
    if bench == HIDDEN_BENCH:
        hidden = f"{remote}/hidden"
        if hidden[len(remote):].startswith("/work"):
            raise ValueError("scorer --hidden must stay outside work/")
        parts += ["--hidden", hidden]
    if comfy_started:
        parts += ["--comfy", COMFY_URL]
    return " ".join(parts)


def egress_model_args(local, candidate_host):
    """egress flags for the llama-server. --model-host only when it is a different machine."""
    if not local:
        return ""
    port = fleet.check_port(local["port"])
    args = f"--model-port {port}"
    peer = local.get("host")
    if peer and peer != candidate_host:
        args += f" --model-host {shlex.quote(fleet.check_name(peer, 'host'))}"
    return args


def preset_host(candidate_host, model_host):
    """The host whose llama-server this run dials. None means the candidate host."""
    if model_host and model_host != candidate_host:
        return model_host
    return candidate_host


def release_owned_lock(lock, own_lock):
    """Release a GPU lock this run acquired. A lock passed in by a batch stays held for the next cell."""
    if own_lock and lock is not None:
        lock.release()


class Run:
    def __init__(self, bench, harness, model, host, budget_s, run_id, runs_dir, image=IMAGE, keep_remote=False,
                 on_change=None, probe=None, budget_label=None, policy=None, search=None, continue_from=None,
                 gpu_lock=None, model_host=None, prompt_version=None):
        if not RUN_ID.match(run_id) or not MODEL.match(model):
            raise ValueError("invalid run id or model id")
        if continue_from:   # never write over the paused run's own folder
            continuation.check_id(continue_from["run_id"])
            if continue_from["run_id"] == run_id:
                raise ValueError("a continuation needs a run id of its own")
        self.bench, self.model, self.budget = bench, model, int(budget_s)
        self.prompt_version = promptlib.check_version(bench, prompt_version)   # before any folder is written
        self.budget_label = budget_label or str(int(budget_s))
        self.policy = resume.for_model(policy or resume.ResumePolicy(), model)
        self.adapter = harnesses.get(harness)
        self.run_id, self.image, self.keep_remote = run_id, image, keep_remote
        self.dir = Path(runs_dir) / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.host_name = host
        self.state = RunState(self.dir, run_id, bench, harness, model, host, budget_s, on_change=on_change)
        self.state.update(write=True, prompt_version=self.prompt_version)   # a continuation must match it
        self.probe = probe or fleet.probe
        self.nonce = secrets.token_hex(8)
        self.container_base = f"bench-run-{secrets.token_hex(6)}"
        self.container = self.container_base
        self.remote = f'"$HOME/.cache/bench-runs/{run_id}"'
        self.remote_sock = f"/tmp/bsock-{secrets.token_hex(6)}"  # always well under Linux 108-byte AF_UNIX limit
        self.marks, self.usage = {}, {}
        self.search, self.search_stats, self.search_cache = search, None, None
        self.fixture = None
        self.receipt = {"schema": 1, "run_id": run_id, "benchmark": bench, "error": None}
        self.continue_from = continue_from
        self.gpu_lock = gpu_lock  # a batch's lock, already held; None means this run takes and releases its own
        self.comfy_started = False
        if model_host is not None:
            model_host = fleet.check_name(model_host, "host")
            if model_host == host:
                model_host = None  # same machine: egress connects to 127.0.0.1 and does not ssh -W
        self.model_host = model_host
        if continue_from:
            self.receipt["continued_from"] = continuation.receipt_entry(continue_from)
            self.state.update(write=True, continued_from=continue_from["run_id"])

    # ---- steps ------------------------------------------------------------------------------------------------
    def _probe_online(self, host):
        status = self.probe(host)
        if status.get("error") and not status.get("online", True):
            raise OSError(f"{host} did not answer the probe: {status['error']}")
        return status

    def preflight(self):
        self.fixture = fixturelib.resolve(self.bench, prompt_version=self.prompt_version)
        plates = fixturelib.plate_problems(self.bench)
        if plates:   # before any host contact or GPU lock
            raise RuntimeError("refusing to start: " + "; ".join(plates))
        candidate = self._probe_online(self.host_name)
        dial = preset_host(self.host_name, self.model_host)
        model_status = candidate if dial == self.host_name else self._probe_online(dial)
        for status, name in ((candidate, self.host_name), (model_status, dial)):
            if status.get("mode") == "regular":   # Ian is coding there: no run on it, and no requests to its model
                raise HostMarkedRegular(regular_mode_text(name))
        want = self.model[6:] if self.model.startswith("local/") else None
        seen = []
        for status, name in ((candidate, self.host_name), (model_status, dial)):
            if name in seen:
                continue
            seen.append(name)
            loading = [m["preset"] for m in status.get("models", []) if m["state"] == "loading" and m["preset"] != want]
            if loading:
                raise RuntimeError(f"refusing to start: {', '.join(loading)} is loading on {name}")
        local = None
        if want:
            found = fleet.find(model_status, want)
            if found["state"] != "running":
                raise RuntimeError(f"{want} is {found['state']} on {dial}; the runner never loads models")
            local = {"preset": want, "port": fleet.check_port(found["port"]), "ctx": found.get("running_ctx") or found["ctx"],
                     "engine": found.get("engine"), "arch": found.get("arch"), "gib": found.get("gib"), "host": dial}
        self.ctx = {"run_id": self.run_id, "model": self.model, "budget_s": self.budget, "local": local,
                    "host": self.host_name, "base_url": MODEL_URL if local else None, "proxy": PROXY,
                    "search": searchlib.ctx_entry(self.search)}
        self.adapter.check(self.ctx)
        if self.continue_from:   # before the GPU lock: refuse early when the paused workspace is not on this host
            self.seed_remote(copy=False)

    def seed_remote(self, copy=True):
        """Check (copy=False) or copy the paused workspace into work/ on the host; records the copy's counts."""
        rid = self.continue_from["run_id"]
        out = self.host.run(continuation.host_script(rid, f"{self.remote}/work" if copy else None), check=False,
                            timeout=1800, retries=0 if copy else 4)
        if out.returncode:
            detail = (out.stderr or out.stdout).decode("utf-8", "replace").strip()[-300:]
            raise RuntimeError(f"continue_from {rid} on {self.host_name}: {detail or f'exit {out.returncode}'}")
        files, links = continuation.parse_counts(out.stdout.decode("utf-8", "replace"))
        if copy:
            self.receipt["continued_from"] = continuation.receipt_entry(self.continue_from, files, links)
        return files, links

    def load_prompt(self):
        """The prompt bytes the harness gets: the benchmark prompt (hashed in the receipt) plus the time-budget note
        and, when enabled, the search/continuation notes (resumed segments start from these bytes too)."""
        data, sha, parts = promptlib.assemble(self.bench, version=self.prompt_version)
        self.receipt["prompt"] = {"version": self.prompt_version, "sha256": sha, "bytes": len(data), "parts": parts}
        bnote = promptlib.budget_note(self.budget)
        if bnote:
            self.receipt["prompt"]["budget_note"] = bnote.strip()
        note = searchlib.note(self.search)
        if note:
            self.receipt["prompt"]["search_note"] = note
        self.prompt_bytes = data + bnote.encode() + note.encode()
        if self.continue_from:   # the same shape as a resume note: original bytes, newline, note, newline
            text = self.continue_from["note"]
            self.receipt["prompt"]["continuation_note"] = text
            self.prompt_bytes += b"\n" + text.encode() + b"\n"
        self.receipt["prompt"]["delivered_sha256"] = hashlib.sha256(self.prompt_bytes).hexdigest()
        return self.prompt_bytes

    def stage(self):
        data = self.load_prompt()
        ad, ctx = self.adapter, self.ctx
        env = {"HTTPS_PROXY": PROXY, "https_proxy": PROXY, "HTTP_PROXY": PROXY, "http_proxy": PROXY,
               "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost", "NODE_USE_ENV_PROXY": "1",
               "NO_COLOR": "1", "TERM": "dumb"}
        if ctx["local"]:
            env.update(BENCH_MODEL_URL=MODEL_URL, OPENAI_BASE_URL=MODEL_URL, OPENAI_API_KEY="none")
        env.update(ad.env(ctx))
        creds = [[str(i), dest] for i, (_, dest) in enumerate(ad.credentials)]
        self.argv = ad.command(ctx)
        self.cfg = {"nonce": self.nonce, "argv": self.argv, "env": env, "prompt_on_stdin": ad.prompt_on_stdin,
                    "creds": creds, "installs": ad.installs(ctx), "cred_import": ad.cred_import_argv(ctx),
                    "version_cmd": ad.version_cmd, "budget_s": self.budget}
        files = {f"ctl/{k}": v.encode() for k, v in ad.files(ctx).items()}
        files.update({"ctl/run.json": json.dumps(self.cfg).encode(), "ctl/prompt.md": data})
        if self.bench in COMFY_BENCHES:
            # Candidate copy under work/fixture, scorer copy under pristine/, hidden outside both.
            files.update(image_fixture_files(self.bench))
        else:
            files.update(fixture_payload(self.bench))
        for name in ("inner.py", "relay.py", "egress.py", "scrub.py", "watch.py"):
            files[f"ctl/{name}"] = ROOT / "runner" / name
        if self.search:   # the gateway (host side) and the MCP server (mounted read-only into the container)
            files["ctl/searchgate.py"] = ROOT / "runner" / "searchgate.py"
            files["ctl/websearch_mcp.py"] = ROOT / "tools" / "websearch_mcp.py"
        if self.bench in COMFY_BENCHES or self.bench in VIDEO_BENCHES:
            files["ctl/comfyhost.py"] = ROOT / "runner" / "comfyhost.py"
        if self.bench == VOICE_BENCH:
            files["ctl/gen-vo.py"] = ROOT / "scripts" / "gen-vo.py"
        for name, body in searchlib.replay_files(self.search).items():
            files[f"search/cache/{name}"] = body
        ev = ROOT / "benchmarks" / self.bench / "evaluator"
        for p in list(ev.rglob("*")) + list((ROOT / "tools").rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                files[f"eval/{p.relative_to(ROOT)}"] = p
        if self.fixture is None:
            self.fixture = fixturelib.resolve(self.bench, prompt_version=self.prompt_version)
        if self.fixture:
            files.update(fixturelib.eval_files(self.fixture))
        h = self.host
        h.run(f"rm -rf {self.remote} && mkdir -p {self.remote}/work {self.remote}/sock {self.remote}/tmp")
        h.push(files, self.remote)
        if self.continue_from:
            self.seed_remote()
            if self.fixture:
                self.receipt["fixture"] = fixturelib.receipt_entry(self.fixture, staged=False, note="continued_from")
        elif self.fixture:
            h.run(fixturelib.remote_copy_cmd(self.fixture, self.remote))
            self.receipt["fixture"] = fixturelib.receipt_entry(self.fixture, staged=True)
        else:
            self.receipt["fixture"] = None
        missing = h.text(" ".join(f'[ -e "$HOME/{shlex.quote(src)}" ] || echo {shlex.quote(src)};'
                                  for src, _ in ad.credentials) or "true").split()
        if missing:
            raise RuntimeError(f"{ad.name} is not logged in on {self.host_name} (missing {', '.join(missing)}); "
                               "log in on the host first (the runner never creates logins)")
        for label, paths in searchlib.key_files(self.search):   # existence only: the runner never reads a key
            test = " || ".join(f'[ -e "$HOME/{shlex.quote(p)}" ]' for p in paths)
            if h.text(f"{test} || echo missing", check=False).strip():
                raise RuntimeError(f"search: no {label} key on {self.host_name} (~/{' or ~/'.join(paths)})")
        image_id = h.text(f"podman image inspect --format '{{{{.Id}}}}' {shlex.quote(self.image)} 2>/dev/null || true").strip()
        if not image_id:
            raise RuntimeError(f"image {self.image} not found on {self.host_name}; build sandbox/Containerfile there")
        self.receipt["image"] = {"name": self.image, "id": image_id}

    def harness_script(self, budget=None):
        """One segment's host script; `budget` is the segment's share (the budget left), default the whole budget."""
        budget = int(self.budget if budget is None else budget)
        ad, ctx, r = self.adapter, self.ctx, self.remote
        allow = " ".join(f"--allow {shlex.quote(h)}" for h in ad.provider_hosts(ctx))
        model_port = egress_model_args(ctx["local"], self.host_name)
        if ctx["local"]:
            model_port += f" --stream-log {r}/tmp/model_stream.jsonl"
        comfy_port = "--comfy-port 8188" if (self.bench in COMFY_BENCHES or self.bench in VIDEO_BENCHES) else ""
        search = " ".join(searchlib.egress_args(self.search, f"{r}/search"))
        voice = ""
        if self.bench == VOICE_BENCH:
            voice = f"""
PY="$HOME/.local/share/fleet-ai/venv/bin/python"
MODEL="$HOME/models/extras/kokoro-82m"
if [ ! -x "$PY" ] || [ ! -f "$MODEL/kokoro-v1_0.pth" ]; then
  echo "__BENCH__ {self.nonce} {{\\"error\\": \\"kokoro is not installed on this host\\"}}"
  exit 1
fi
if ! "$PY" ctl/gen-vo.py --check-voices --model-dir "$MODEL" >> voice.log 2>&1; then
  echo "__BENCH__ {self.nonce} {{\\"error\\": \\"pinned kokoro voices missing or changed on this host (voice.log)\\"}}"
  exit 1
fi
"$PY" ctl/gen-vo.py --serve "{self.remote_sock}/voice.sock" --model-dir "$MODEL" >> voice.log 2>&1 &
VOICE=$!
ok=
for i in $(seq 1 50); do
  [ -S {self.remote_sock}/voice.sock ] && ok=1 && break
  kill -0 "$VOICE" 2>/dev/null || break
  sleep 0.1
done
if [ -z "$ok" ]; then
  echo "__BENCH__ {self.nonce} {{\\"error\\": \\"kokoro socket did not start\\"}}"
  exit 1
fi
"""
        mounts = [f'-v {r}/work:/work:rw', f'-v {r}/ctl:/run/bench-runner:ro', f'-v {self.remote_sock}:/run/bench-net:rw']
        mounts += [f'-v "$HOME/{shlex.quote(src)}":/run/bench-cred/{i}:ro' for i, (src, _) in enumerate(ad.credentials)]
        mounts += [f"--tmpfs {shlex.quote(d)}:rw,size=1g,mode=1777" for d in ad.config_dirs]
        export = ad.cred_export_cmd(ctx)
        podman = (f"podman run --rm {'-i' if export else ''} --name {self.container} --network=none --userns=keep-id "
                  f"--memory=24g --cpus=8 --pids-limit=4096 --shm-size=2g --cap-drop=ALL "
                  f"--security-opt=no-new-privileges --ulimit=fsize=8589934592:8589934592 "
                  f"--timeout={budget + 180} {' '.join(mounts)} {shlex.quote(self.image)} "
                  f"python3 /run/bench-runner/inner.py")
        exact = " ".join(f'--exact-from "$HOME/{shlex.quote(src)}"' for src, _ in ad.credentials)
        pipeline = (f"{export} 2>/dev/null | {podman}" if export else f"{podman} < /dev/null") + f" 2>&1 | python3 -u {r}/ctl/scrub.py {exact}"
        idx = 1 if export else 0
        return f"""
export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"
cd {r}
mkdir -p -m 700 {self.remote_sock}
rm -f {self.remote_sock}/ready {self.remote_sock}/*.sock
GATE=
VOICE=
trap 'kill ${{GATE:-}} ${{VOICE:-}} 2>/dev/null; podman rm -f {self.container} >/dev/null 2>&1; rm -rf {self.remote_sock}' EXIT
{voice}python3 ctl/egress.py --dir {self.remote_sock} {allow} {model_port} {comfy_port} {search} --log {r}/egress.log --max-seconds {budget + 900} &
GATE=$!
for i in $(seq 1 100); do [ -e {self.remote_sock}/ready ] && break; sleep 0.1; done
[ -e {self.remote_sock}/ready ] || {{ echo "__BENCH__ {self.nonce} {{\\"error\\": \\"egress gate did not start\\"}}"; exit 1; }}
{pipeline}
echo "__BENCH__ {self.nonce} {{\\"podman_exit\\": ${{PIPESTATUS[{idx}]}}}}"
"""

    def run_harness(self):
        resume.run_segments(self, self.remote_segment, self.remote_fingerprint)

    def on_line(self, line):
        """One harness output line (already scrubbed): token counters and last_line for state.json."""
        try:
            text = self.adapter.parse(line, self.usage)
        except Exception:  # a parser bug must not stop the run
            text = line
        fields = {"tokens_in": self.usage.get("in"), "tokens_out": self.usage.get("out")}
        if text:
            fields["last_line"] = scrub(" ".join(str(text).split()))
        self.state.update(**fields)

    def remote_segment(self, n, prompt, remaining):
        """Start segment n in a fresh container on the same work/ folder, with `remaining` seconds of budget."""
        self.container = self.container_base if n == 1 else f"{self.container_base}-s{n}"
        seg_ctx = dict(self.ctx, budget_s=int(remaining))
        cfg = dict(self.cfg, argv=self.adapter.command(seg_ctx), budget_s=int(remaining))
        if n > 1:
            self.host.push({"ctl/run.json": json.dumps(cfg).encode(), "ctl/prompt.md": prompt}, self.remote)
        elif prompt != self.prompt_bytes:  # segment 1 keeps stage()'s run.json, but its prompt gains the deadline line
            self.host.push({"ctl/prompt.md": prompt}, self.remote)
        proc = self.host.popen(self.harness_script(remaining if n > 1 else self.budget))
        return RemoteSegment(self, proc, self.container, time.time() + remaining + CONTROLLER_GRACE)

    def remote_fingerprint(self):
        out = self.host.text(f"python3 {self.remote}/ctl/watch.py fingerprint {self.remote}/work", timeout=120,
                             check=False, retries=0)
        try:
            return json.loads(out)
        except ValueError:
            return None

    def collect(self):
        r, ad = self.remote, self.adapter
        exact = " ".join(f'--exact-from "$HOME/{shlex.quote(src)}"' for src, _ in ad.credentials)
        leak = json.loads(self.host.text(f"python3 {r}/ctl/scrub.py --scan {r}/work {exact}") or '{"hits": 0}')
        self.receipt["credential_leak_paths"] = leak.get("paths", [])
        if leak.get("hits"):
            self.receipt["workspace_tar"] = None
        else:
            self.host.pull_tar(f"{r}/work", self.dir / "workspace.tar.gz")
            self.receipt["workspace_tar"] = "workspace.tar.gz"
        log = self.host.text(f"cat {r}/egress.log 2>/dev/null || true")
        (self.dir / "network.log").write_text(log)
        stream_data = self.host.run(f"head -c 20971520 {r}/tmp/model_stream.jsonl 2>/dev/null || true", check=False).stdout
        if stream_data:
            (self.dir / "model_stream.jsonl").write_bytes(stream_data)
        local = self.ctx["local"]
        peer = local.get("host") if local else None
        self.receipt["network"] = {"allowlist": ad.provider_hosts(self.ctx),
                                   "model_port": local["port"] if local else None,
                                   "model_host": peer if peer and peer != self.host_name else None,
                                   "comfy_port": 8188 if (self.bench in COMFY_BENCHES or self.bench in VIDEO_BENCHES) else None,
                                   "voice_socket": self.bench == VOICE_BENCH,
                                   "search_socket": bool(self.search),
                                   "denied": sum(1 for l in log.splitlines() if " denied:" in l), "log": "network.log"}
        if self.search:
            try:
                self.search_stats = json.loads(self.host.text(f"cat {r}/search/stats.json", check=False) or "null")
            except ValueError:
                self.search_stats = None
            try:
                self.host.pull_tar(f"{r}/search/cache", self.dir / "search-cache.tar.gz")
                self.search_cache = "search-cache.tar.gz"
            except OSError:
                self.search_cache = None

    def score(self):
        problems = image_input_errors(self.bench)
        if problems:
            raise FileNotFoundError("refusing to score: " + "; ".join(problems))
        r = self.remote
        ev = f"{r}/eval/benchmarks/{self.bench}/evaluator/score.py"
        fx_arg = f"--fixture {fixturelib.remote_eval_dir(self.fixture, r)} " if (self.fixture and self.fixture.get("scorer_flag")) else ""
        flags = image_score_flags(self.bench, r, self.comfy_started)
        extra = f" {flags}" if flags else ""
        out = self.host.run(f"cd {r}/eval && TMPDIR={r}/tmp python3 {ev} {r}/work {fx_arg}--out {r}/score.json "
                            f"--image {shlex.quote(self.image)}{extra} > {r}/tmp/score.log 2>&1; echo EXIT $?; "
                            f"cat {r}/score.json 2>/dev/null", timeout=4 * 3600, check=False)
        text = out.stdout.decode("utf-8", "replace")
        head, _, body = text.partition("\n")
        score_log = self.host.text(f"tail -c 65536 {r}/tmp/score.log 2>/dev/null || true", check=False)
        if score_log:
            (self.dir / "score.log").write_text(scrub(score_log))
        try:
            score = json.loads(body)
        except ValueError:
            raise RuntimeError(f"scorer failed ({head}): {scrub(score_log[-1500:])}")
        write_json_atomic(self.dir / "score.json", score)
        return score

    # ---- driver -----------------------------------------------------------------------------------------------
    def execute(self):
        start = time.time()
        ticker = Ticker(self.state)
        ticker.start()
        lock = self.gpu_lock
        own_lock = lock is None
        try:
            self.host = Host(self.host_name)
            if own_lock:
                self.preflight()
                if strixfold.is_strixfold(self.ctx.get("local") or {}):
                    # StrixFold's `up` holds the lab lock on both boxes as owner "strixfold" until `down`: run under
                    # it, never take or release it, and refuse unless both boxes' locks are StrixFold's.
                    strixfold.locks_ok(strixfold.peek_owners(
                        lambda h, sc: Host(h).run(sc, check=False).stdout.decode("utf-8", "replace")))
                    own_lock, lock = False, None
                else:
                    lock = GpuLock(self.host, self.run_id, model_host=preset_host(self.host_name, self.model_host))
                    while (held := lock.try_acquire()) is not True:
                        if resume.STOP.is_set():
                            raise RuntimeError("stopped by the operator while waiting for the GPU lock")
                        self.state.phase("queued", reason=f"waiting for the GPU lock on {self.host_name}: {held}")
                        time.sleep(10)
            self.preflight()  # under the lock: a model may have started loading (or moved) while queued
            self.state.phase("workspace")
            self.stage()
            if self.bench in COMFY_BENCHES or self.bench in VIDEO_BENCHES:
                self.comfy_started = True
                video = " --video" if self.bench in VIDEO_BENCHES else ""
                self.host.run(f"python3 {self.remote}/ctl/comfyhost.py start{video} --run-dir {self.remote}",
                              timeout=180, retries=0)
            self.state.phase("harness")
            h_start = time.time()
            self.run_harness()
            h_end = time.time()
            self.state.phase("collect")
            self.collect()
            if (getattr(self, "final", None) or {}).get("outcome") == "stopped":
                self.receipt["score_skipped"] = self.final.get("detail") or resume.STOP_DETAIL   # workspace kept
            else:
                self.state.phase("score")
                score = self.score()
                self.receipt.update(score=score, score_summary=summarize_score(score))
                self.state.update(score=summarize_score(score))
            self.finish(start, h_start, h_end)
            self.state.phase("done")
        except HostMarkedRegular as error:   # nothing ran: no receipt.json, so the cell is not skipped later
            self.receipt["error"] = f"{type(error).__name__}: {error}"
            self.receipt["refused_regular"] = True
            self.state.fail(self.receipt["error"])
        except Exception as error:  # infrastructure failure: record it, never hide it
            self.receipt["error"] = f"{type(error).__name__}: {error}"
            self.finish(start, locals().get("h_start"), locals().get("h_end"))
            self.state.fail(self.receipt["error"])
        finally:
            ticker.stop()
            if hasattr(self, "host"):
                if self.comfy_started:
                    try:
                        self.host.run(f"python3 {self.remote}/ctl/comfyhost.py stop --run-dir {self.remote}",
                                      check=False, timeout=60, retries=0)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                cleanup = f"podman rm -f {self.container} >/dev/null 2>&1; "
                if not self.keep_remote:
                    cleanup += f"rm -rf {self.remote}"
                try:
                    self.host.run(cleanup, check=False, timeout=120)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            release_owned_lock(lock, own_lock)
        return self.receipt

    def host_marked_regular(self):
        """Read between segments (runner/resume.py). An unreachable host reads as not marked."""
        try:
            return fleet.host_mode(self.host_name) == "regular"
        except (OSError, subprocess.TimeoutExpired):
            return False

    def finish(self, start, h_start, h_end):
        end = time.time()
        ad, ctx = self.adapter, getattr(self, "ctx", {}) or {}
        local = ctx.get("local")
        self.receipt.update({
            "harness": {"name": ad.name, "cli": ad.cli, "version": self.marks.get("version"),
                        "argv": [("<prompt text>" if a == "{PROMPT_TEXT}" else a) for a in getattr(self, "argv", [])],
                        "prompt_on_stdin": ad.prompt_on_stdin},
            "model": {"id": self.model, "endpoint": ad.endpoint(ctx) if ctx else None,
                      "engine": local.get("engine") if local else None, "local": local},
            "host": self.host_name, "controller": socket.gethostname(),
            "started": start, "ended": end, "wall_s": round(end - start, 1),
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)),
            "ended_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end)),
            "harness_s": round(h_end - h_start, 1) if h_start and h_end else None, "budget_s": self.budget,
            "exit_status": self.marks.get("exit"), "timed_out": self.marks.get("timed_out"),
            "podman_exit": self.marks.get("podman_exit"), "killed_by_runner": self.marks.get("killed_by_runner", False),
            "tokens": {"in": self.usage.get("in"), "out": self.usage.get("out"), "cost_usd": self.usage.get("cost_usd"),
                       "source": ad.token_source if self.usage else "none reported"},
            "transcript": "transcript.jsonl" if (self.dir / "transcript.jsonl").exists() else None,
            "search": searchlib.summary(self.search, self.search_stats, self.search_cache),
            "runner": repo_commit(),
        })
        self.receipt["timing"] = self.timing(start, end, h_start, h_end)
        self.state.update(complete_s=self.receipt["timing"]["complete_s"])
        self.receipt["speed"] = self._summarize_stream_speed()
        self.receipt.setdefault("score", None)
        write_json_atomic(self.dir / "receipt.json", self.receipt)
        try:
            import bench_store
            bench_store.index_run(self.dir)
        except Exception:
            pass

    def _summarize_stream_speed(self):
        """Extract median decode & prefill tok/s reported by the inference server in model_stream.jsonl."""
        sp = self.dir / "model_stream.jsonl"
        if not sp.is_file() or sp.is_symlink():
            return None
        gens, pps = [], []
        try:
            for line in sp.read_text(errors="replace").splitlines():
                if '"done"' not in line and '"finish"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj.get("predicted_per_second"), (int, float)) and obj["predicted_per_second"] > 0:
                    gens.append(float(obj["predicted_per_second"]))
                if isinstance(obj.get("prompt_per_second"), (int, float)) and obj["prompt_per_second"] > 0:
                    pps.append(float(obj["prompt_per_second"]))
        except OSError:
            return None
        if not gens and not pps:
            return None
        med = lambda xs: round(sorted(xs)[len(xs) // 2], 2) if xs else None
        return {"gen_tps_median": med(gens), "prompt_tps_median": med(pps), "n_requests": max(len(gens), len(pps))}

    def timing(self, start, end, h_start, h_end):
        """Complete time and where the wall clock went. complete_s is the agent's own working time, counted only when
        it stopped by itself with a clean exit inside the budget; anything else is a DNF with the reason."""
        harness_s = round(h_end - h_start, 1) if h_start and h_end else None
        exit_status, timed_out = self.marks.get("exit"), bool(self.marks.get("timed_out"))
        killed = bool(self.marks.get("killed_by_runner"))
        outcome = (getattr(self, "final", None) or {}).get("outcome")
        if self.receipt.get("error"):
            dnf = "runner error"
        elif harness_s is None:
            dnf = "harness did not run"
        elif outcome in ("provider quota", "stopped"):   # a stop kills the segment: report the stop, not the kill
            dnf = resume.DNF_TEXT[outcome]
        elif timed_out:
            dnf = f"timed out at the {self.budget} s budget"
        elif killed:
            dnf = "killed by the runner"
        elif outcome in resume.DNF_TEXT:
            dnf = resume.DNF_TEXT[outcome]
        elif exit_status not in (0, "0"):
            dnf = f"harness exited {exit_status}"
        else:
            dnf = None
        out = {"wall_s": round(end - start, 1), "phase_s": self.state.timings(end), "harness_s": harness_s,
               "complete_s": harness_s if dnf is None else None, "completed": dnf is None, "dnf_reason": dnf,
               "budget_s": self.budget}
        out.update(resume.timing_fields(self, dnf))
        return out


class RemoteSegment:
    """One harness container on the host (see resume.run_segments for the interface)."""

    def __init__(self, run, proc, container, deadline):
        self.run, self.proc, self.container, self.deadline = run, proc, container, deadline
        self.marks, self.expired = {}, False

    def lines(self):
        marker = f"__BENCH__ {self.run.nonce} "
        for raw in self.proc.stdout:
            line = scrub(raw.decode("utf-8", "replace").rstrip("\n"))
            if line.startswith(marker):
                try:
                    self.marks.update(json.loads(line[len(marker):]))
                except ValueError:
                    pass
                continue
            yield line

    def kill(self):
        try:
            self.run.host.run(f"podman kill {self.container}; podman rm -f {self.container}", check=False, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def expire(self):
        if not self.expired:
            self.expired = True
            self.kill()

    def finish(self):
        self.proc.wait()
        if self.expired:
            self.marks["killed_by_runner"] = True
        return self.marks
