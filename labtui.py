"""The lab in a terminal: progress meters for running benchmark cells, then the gum model picker and smoke test.

    python3 bench.py tui            # meters, then machine mode or a smoke test (needs gum)
    python3 bench.py runs           # only the meters
    python3 bench.py runs --watch   # redraw the meters every 2 s until Ctrl-C

The meters read the same sources as the web page: runs/<run-id>/state.json for the phase and the elapsed/budget
time, and llama-server itself for tokens per second (/slots counter deltas between two samples, and the
print_timing line it logs for each finished request). A run on a hosted model gets no tokens per second here.
"""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import fleet
import runs_view
import telemetry

BAR = 24
# C0 controls except tab, DEL and C1 (which includes the 8-bit CSI/OSC introducers). ESC is \x1b, so a lone ESC is
# covered too. Model output (last_line) and anything else read from run files must never steer the terminal.
CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")


def clean(value, limit=200):
    """Every value from state.json, receipts, transcripts or a host goes through here before it is printed."""
    text = CONTROL.sub("?", "" if value is None else str(value))
    return text if len(text) <= limit else text[:limit - 1] + "…"


def clock(seconds):
    if not isinstance(seconds, (int, float)):
        return "-"
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def bar(fraction, width=BAR):
    fraction = max(0.0, min(1.0, fraction or 0.0))
    full = round(fraction * width)
    return "▕" + "█" * full + "░" * (width - full) + "▏"


def rate(value):
    return f"{value:.1f}" if isinstance(value, (int, float)) else "-"


def server_for(snapshot, run):
    """The llama-server that serves this run's local preset on its host (matched by alias), else None."""
    if not snapshot or not run.get("preset"):
        return None
    view = (snapshot.get("hosts") or {}).get(run.get("host")) or {}
    return next((s for s in view.get("servers") or [] if s.get("alias") == run["preset"]), None)


def meter_lines(runs, snapshot=None):
    import live
    lines = []
    for run in runs:
        title = clean(live.TITLES.get(run.get("benchmark"), run.get("benchmark")), 80)
        model = clean(run.get("preset") or run.get("model"), 60)
        lines.append(f"{clean(run.get('host', '?'), 40):7} {model} · {title}  ({clean(run.get('harness'), 30)}, {clean(run['status'], 20)})")
        budget, elapsed = run.get("budget_s"), run.get("elapsed_s")
        fraction = elapsed / budget if isinstance(budget, (int, float)) and budget and isinstance(elapsed, (int, float)) else 0
        phase = clean(run.get("phase") or "?", 20)
        detail = f"        {phase:9} {bar(fraction)} {clock(elapsed)} / {clock(budget)}"
        if run.get("error") or run.get("reason"):
            detail += "  " + clean(run.get("error") or run.get("reason"), 120)
        server = server_for(snapshot, run)
        if server:
            detail += f"  {clean(server.get('stage') or '-', 30)}: decode {rate(server.get('gen_tps'))}, prefill {rate(server.get('prompt_tps'))} tok/s"
            last = server.get("last_request") or {}
            if last:
                detail += f" · last request {rate(last.get('prompt_tps'))} / {rate(last.get('gen_tps'))} tok/s"
        elif run.get("preset"):
            detail += "  (no llama-server sample yet)"
        else:
            detail += "  (hosted model: no llama.cpp timings)"
        lines.append(detail)
        if run.get("tokens_in") is not None or run.get("tokens_out") is not None:
            lines.append(f"        harness tokens in {clean(run.get('tokens_in'), 20)}, out {clean(run.get('tokens_out'), 20)}"
                         f" · {clean(run.get('last_line'), 90)}")
    if not lines:
        lines.append("No benchmark cell is running.")
    return lines


def running():
    return [r for r in runs_view.list_runs() if r["status"] == "live"]


def show_meters(hosts, watch=False):
    runs = running()
    sampler = None
    if any(r.get("preset") for r in runs) or watch:
        sampler = telemetry.Telemetry(tuple(hosts), interval=1.5)
        sampler.poll_all()
        time.sleep(1.5)
        sampler.poll_all()
    if not watch:
        print("\n".join(meter_lines(runs, sampler.snapshot(max_points=1) if sampler else None)), flush=True)
        return
    sampler.start()
    try:
        while True:
            lines = meter_lines(running(), sampler.snapshot(max_points=1))
            sys.stdout.write("\033[H\033[J" + time.strftime("%H:%M:%S ") + "running benchmark cells\n" + "\n".join(lines) + "\n")
            sys.stdout.flush()
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        sampler.stop()


def choose(header, options):
    result = subprocess.run(["gum", "choose", "--header", header, *options], check=True, stdout=subprocess.PIPE, text=True)
    return result.stdout.strip()


def tui(hosts):
    import bench
    benchmark = choose("Choose a benchmark", [entry["id"] for entry in bench.CATALOG])
    labels = {}
    for status in bench.survey(hosts):
        if status["error"]:
            print(f"{clean(status['host'], 40)}: {clean(status['error'], 400)}")
        free = status.get("gtt_total_gib", 0) - status.get("gtt_used_gib", 0)
        for m in status["models"]:
            notes = [m["state"], f"{m['gib']} GiB", f"{m['ctx'] // 1024}K"]
            if m["ctx_mismatch"]:
                notes.append(f"running at {m['running_ctx'] // 1024}K, reload")
            if not m["agent_ready"]:
                notes.append("smoke tests only")
            label = clean(f"{m['preset']} · {status['host']} · " + " · ".join(str(n) for n in notes), 160)
            labels[label] = (status["host"], m, free)
    if not labels:
        raise ValueError("No host answered.")
    host, model, free = labels[choose("Choose a model (stopped models load first)", list(labels))]
    if model["state"] != "running":
        question = clean(f"Load {model['preset']} on {host}? About {model['gib'] + fleet.HEADROOM_GIB:.0f} GiB needed, {free:.0f} GiB free.", 300)
        if subprocess.run(["gum", "confirm", question]).returncode:
            return
        print(clean(f"Loading {model['preset']} on {host}. Large models take a few minutes.", 300), flush=True)
        fleet.load(host, model["preset"])
    elif model["ctx_mismatch"]:
        question = clean(f"{model['preset']} on {host} runs with {model['running_ctx']} tokens of context; its recipe says {model['ctx']}. Reload it?", 300)
        if not subprocess.run(["gum", "confirm", question]).returncode:
            print(clean(f"Reloading {model['preset']} on {host}.", 300), flush=True)
            fleet.reload(host, model["preset"])
    # json.dumps with ensure_ascii (the default) writes every control character as a \u escape.
    print(json.dumps(bench.smoke(hosts, benchmark, model["key"]), indent=2))


def machine_mode():
    path = Path(__file__).resolve().parent / "scripts" / "machine-mode.py"
    spec = importlib.util.spec_from_file_location("machine_mode", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(mode, hosts, watch=False):
    """bench.py prints the text of OSError/ValueError/KeyError; host errors carry SSH stderr, so clean it first."""
    try:
        show_meters(hosts, watch and mode == "runs")
        if mode == "tui":
            if not shutil.which("gum"):
                raise ValueError("The model picker needs gum (https://github.com/charmbracelet/gum).")
            print()
            action = choose("What do you want to do?", [
                "Switch bench mode or regular coding",
                "Smoke-test a benchmark",
            ])
            if action.startswith("Switch"):
                machine_mode().interactive(hosts, choose, lambda question: subprocess.run(
                    ["gum", "confirm", question]).returncode == 0)
            else:
                tui(hosts)
    except (OSError, ValueError, KeyError) as error:
        raise ValueError(clean(error, 600)) from None
