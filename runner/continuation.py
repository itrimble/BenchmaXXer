"""Continue from a saved workspace: a NEW run whose workspace starts as a copy of a paused run's workspace.

A paused run (runner killed, container removed by the operator) leaves its workspace on the model host in
~/.cache/bench-paused/<run-id>/work (plus egress.log), and its state.json/transcript on the controller in a runs
folder. `--continue-from <run-id>` (matrix model entry "continue_from") makes a new run that:
  - refuses unless the paused folder exists on the SAME host the new run uses (and that host matches the paused
    run's state.json, when found), and the benchmark matches;
  - copies <run-id>/work into the new run's work/ with `cp -a` before the harness starts (refused when <run-id> or
    <run-id>/work is a symlink or resolves outside the paused root; links inside the tree stay links, never followed);
  - gives the harness the original prompt bytes plus CONTINUE_NOTE (receipt prompt.continuation_note; prompt.sha256
    stays the original task's);
  - takes its budget from, in order: an explicit --budget (or the entry's "budget"), else the paused run's budget_s
    minus its elapsed_s rounded down to whole seconds and never below 10 minutes, else the default budget.
The paused folder is only read, never changed. Receipt: continued_from {...} (see runner/state.py).
"""
import json
import os
import shlex
import subprocess
from pathlib import Path

from runner.resume import parse_budget

PAUSED_DIR = ".cache/bench-paused"   # relative to $HOME on the host
MIN_CONTINUE_S = 600
CONTINUE_NOTE = ("You were stopped by the operator after {when}. The workspace /work already contains your earlier "
                 "work. Continue from there; do not start over. Finish the task and its bench/ deliverables.")


def check_id(run_id):
    from runner.session import RUN_ID
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise ValueError(f"continue_from: not a valid run id: {run_id!r}")
    return run_id


def note(elapsed_s):
    """The continuation note: N minutes from the paused run's elapsed_s, else "an earlier session"."""
    if isinstance(elapsed_s, (int, float)) and not isinstance(elapsed_s, bool) and elapsed_s > 0:
        minutes = max(1, int(round(elapsed_s / 60)))
        when = f"{minutes} minute{'s' if minutes != 1 else ''}"
    else:
        when = "an earlier session"
    return CONTINUE_NOTE.format(when=when)


def find_state(run_id, dirs):
    """(state dict, path) from the first <dir>/<run_id>/state.json whose run_id matches, else (None, None)."""
    for d in dirs:
        path = Path(d) / run_id / "state.json"
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("run_id") == run_id:
            return data, path
    return None, None


def derive_budget(explicit, prior, default):
    """(seconds, label, basis). explicit / default: budget values for parse_budget (explicit may be None)."""
    if explicit is not None:
        seconds, label = parse_budget(explicit)
        return seconds, label, "explicit"
    try:
        orig, used = float(prior["budget_s"]), float(prior["elapsed_s"])
    except (TypeError, KeyError, ValueError):
        seconds, label = parse_budget(default)
        return seconds, label, "default (the paused run's budget or elapsed time is unknown)"
    left = int(orig - used)
    seconds = max(MIN_CONTINUE_S, left)
    basis = f"original budget {int(orig)} s minus {used:.1f} s already used = {left} s"
    if seconds != left:
        basis += f", raised to the {MIN_CONTINUE_S} s minimum"
    return seconds, str(seconds), basis


def plan(continue_from, run_id, bench, host, dirs, explicit, default, warn=None, prompt_version=3):
    """Validate a continuation and decide its budget before any run folder is written. Returns a dict:
    run_id, prior_state, prior_harness_s, prior_budget_s, prior_host, prior_harness, prior_model, budget_s,
    budget_label, budget_basis, note."""
    check_id(continue_from)
    if run_id == continue_from:
        raise ValueError(f"continue_from: the new run id must differ from the paused run's ({run_id})")
    dirs = [str(d) for d in dict.fromkeys(str(Path(d)) for d in dirs if d)]
    prior, path = find_state(continue_from, dirs)
    if prior is None and warn:
        warn(f"continue_from {continue_from}: no state.json in {', '.join(dirs) or '(no runs folders)'}; the note says "
             f"'an earlier session' and the budget is not derived from it")
    if prior:
        if prior.get("host") and prior["host"] != host:
            raise ValueError(f"continue_from {continue_from}: it ran on {prior['host']}, this run is on {host}; the "
                             "paused workspace only exists on its own host")
        if prior.get("benchmark") and prior["benchmark"] != bench:
            raise ValueError(f"continue_from {continue_from}: it was benchmark {prior['benchmark']}, not {bench}")
        if prior.get("prompt_version", 3) != prompt_version:   # states before 27 Nov have no field: those were v3
            raise ValueError(f"continue_from {continue_from}: it ran prompt v{prior.get('prompt_version', 3)}, "
                             f"this run asks for v{prompt_version}")
    seconds, label, basis = derive_budget(explicit, prior or {}, default)
    elapsed = (prior or {}).get("elapsed_s")
    return {"run_id": continue_from, "prior_state": str(path) if path else None,
            "prior_harness_s": elapsed if isinstance(elapsed, (int, float)) else None,
            "prior_budget_s": (prior or {}).get("budget_s"), "prior_host": (prior or {}).get("host"),
            "prior_harness": (prior or {}).get("harness"), "prior_model": (prior or {}).get("model"),
            "budget_s": seconds, "budget_label": label, "budget_basis": basis, "note": note(elapsed)}


def receipt_entry(cont, prior_files=None, prior_symlinks=None):
    out = {k: cont[k] for k in ("run_id", "prior_harness_s", "prior_budget_s", "prior_host", "prior_harness",
                                "prior_model", "prior_state", "budget_s", "budget_basis")}
    out.update(prior_files=prior_files, prior_symlinks=prior_symlinks, source=f"~/{PAUSED_DIR}/{cont['run_id']}/work")
    return out


def host_script(run_id, dest=None, root=None):
    """Bash for the model host: check (dest None) or copy (cp -a) the paused workspace, then print one JSON line
    {"files": n, "symlinks": n} counted in the copy (or the source when only checking). `dest` is a shell word (it may
    use $HOME); `root` overrides the paused root (tests only). Exit 3 symlinked source, 4 missing, 5 outside root."""
    check_id(run_id)
    base = shlex.quote(root) if root else f'"$HOME/{PAUSED_DIR}"'
    target = dest if dest else '"$S/work"'
    copy = f"mkdir -p {dest} && cp -a \"$S/work/.\" {dest}/ || exit 6\n" if dest else ""
    return f"""P={base}
S="$P/{run_id}"
for d in "$S" "$S/work"; do
  if [ -L "$d" ]; then echo "paused folder is a symlink: $d" >&2; exit 3; fi
done
if [ ! -d "$S/work" ]; then echo "no paused workspace at $S/work" >&2; exit 4; fi
R=$(cd "$P" && pwd -P) && W=$(cd "$S/work" && pwd -P) || exit 4
case "$W" in "$R"/*) ;; *) echo "paused workspace resolves outside $R: $W" >&2; exit 5;; esac
{copy}printf '{{"files": %s, "symlinks": %s}}\\n' "$(find {target} -type f | wc -l | tr -d ' ')" \\
  "$(find {target} -type l | wc -l | tr -d ' ')"
"""


def parse_counts(stdout):
    lines = [l for l in stdout.strip().splitlines() if l.startswith("{")]
    try:
        data = json.loads(lines[-1])
        return int(data["files"]), int(data["symlinks"])
    except (IndexError, ValueError, KeyError, TypeError):
        raise RuntimeError(f"continue_from: could not read the copy's file count from {stdout[-200:]!r}")


def local_root():
    """--unsafe-local only: BENCH_TEST_PAUSED_ROOT (tests) or ~/.cache/bench-paused on this machine."""
    return os.environ.get("BENCH_TEST_PAUSED_ROOT") or str(Path.home() / PAUSED_DIR)


def seed_local(run_id, dest, root=None):
    """--unsafe-local: the same script on this machine (root: local_root())."""
    root = root or local_root()
    out = subprocess.run(["bash", "-c", host_script(run_id, shlex.quote(str(dest)), root)], capture_output=True,
                         text=True, timeout=1800)
    if out.returncode:
        raise RuntimeError(f"continue_from {run_id}: {out.stderr.strip() or f'exit {out.returncode}'}")
    return parse_counts(out.stdout)
