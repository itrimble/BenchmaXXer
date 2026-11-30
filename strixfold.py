"""StrixFold (DeepSeek V4.1 Flash, tensor-parallel across both M5s) as a lab model and a runner target.

StrixFold is not a llama-server. bosgame's `strixfold-serve.sh` runs on node1 (strix1, the build box); its `up` starts
both ranks, rank 0 serves the OpenAI API on node0's loopback (strix2, 127.0.0.1:18100), and a user unit holds the lab GPU
lock ($XDG_RUNTIME_DIR/bench-gpu.lock) on BOTH boxes as owner "strixfold" until `down`. So:

- the lab shows the `strixfold` preset running on the host where rank 0 answers on PORT (attach);
- loading runs `up` and unloading runs `down`, over a fresh SSH connection with agent forwarding, because the script
  ssh-es from strix1 to strix2 and the shared control connection carries no agent (load / unload);
- a run against it does not take the lab lock (it is StrixFold's): it requires both locks to be held by "strixfold"
  and refuses otherwise (locks_ok), so nothing else can be on either GPU while it runs.

Never put the Thunderbolt link addresses in any file here; the serve script reads them on the boxes.
"""
import json
import subprocess

import fleet

PORT = fleet.STRIXFOLD_PORT   # 18100
NODE1 = "strix1"      # runs strixfold-serve.sh (rank 1)
NODE0 = "strix2"      # rank 0 serves the API
HOSTS = (NODE0, NODE1)
OWNER = "strixfold"
SCRIPT = ('s=~/projects/bosgame/guide/scripts/strixfold-serve.sh; '
          '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/strixfold-serve.sh; ')
# StrixFold refuses (400) an explicit max_tokens over the room left after the prompt, and OpenCode compacts at about
# context - output. Thinking does not shrink with reasoning_effort (27 Nov, one Godot design turn: 14.7K-18K thinking
# tokens, 15.4K-20.1K in all at low, medium and default), so 8,192 cut planning turns off; 24,576 fits them, and
# OpenCode then compacts near 39K prompt tokens of the 63,488 window.
OUTPUT_LIMIT = 24576
LOCK_PEEK = ('L="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock"; '
             'if flock -n "$L" true 2>/dev/null; then echo FREE; else head -c 600 "$L"; fi')


def is_strixfold(model):
    """True for a catalog model dict, a runner ctx['local'] dict, or an engine dict naming StrixFold."""
    if not isinstance(model, dict):
        return False
    engine = model.get("engine") if isinstance(model.get("engine"), dict) else model
    return model.get("recipe_engine") == "StrixFold" or (engine or {}).get("name") == "StrixFold"


def attach(models, extras):
    """Mark the StrixFold preset running on the host where rank 0 answers on PORT (a rank-1 worker has no port)."""
    serving = [ex for ex in extras if (ex.get("engine") or {}).get("name") == "StrixFold" and ex.get("port") == PORT]
    targets = [m for m in models if m.get("recipe_engine") == "StrixFold" and m["state"] not in ("running", "loading")]
    if len(serving) != 1 or len(targets) != 1:
        return
    extra, target = serving[0], targets[0]
    target.update(state="running", port=PORT, engine=extra.get("engine"),
                  running_ctx=extra.get("ctx") or target.get("running_ctx"),
                  vision_live=extra.get("vision_live"), thinking=extra.get("thinking"))


def owner_of(text):
    """'FREE', the lock body's owner, or 'unknown' from LOCK_PEEK's output."""
    text = (text or "").strip()
    if text == "FREE":
        return "FREE"
    try:
        return str(json.loads(text).get("owner") or "unknown")
    except ValueError:
        return "unknown"


def locks_ok(owners):
    """owners: {host: owner}. A StrixFold run may go only when every pair host's lock is StrixFold's."""
    missing = [h for h in HOSTS if owners.get(h) != OWNER]
    if missing:
        detail = ", ".join(f"{h}: {owners.get(h, 'unreachable')}" for h in missing)
        raise RuntimeError(f"StrixFold must hold the lab GPU lock on both boxes before a run ({detail}). "
                           f"Start it with strixfold-serve.sh up (the lab's Load does that).")
    return True


def peek_owners(run_on):
    """run_on(host, script) -> stdout. Returns {host: owner} for both pair hosts."""
    return {h: owner_of(run_on(h, LOCK_PEEK)) for h in HOSTS}


def _agent_ssh(host, command, timeout):
    """A fresh connection with the agent forwarded: the serve script ssh-es from node1 to node0."""
    args = ["ssh", "-A", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ControlPath=none",
            fleet.check_name(host, "host"), command]
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise OSError(f"strixfold-serve.sh on {host}: " + " ".join(detail[-8:] or [f"exit {result.returncode}"]))
    return result.stdout


def load(statuses):
    """Start StrixFold. Refuses while anything else is loaded on either box (its rank needs the whole machine)."""
    busy = []
    for st in statuses:
        busy += [f"{st['host']}: {m['preset']}" for m in st.get("models", [])
                 if m.get("state") in ("running", "loading") and not is_strixfold(m)]
        busy += [f"{st['host']}: {(ex.get('engine') or {}).get('name')}" for ex in st.get("extra_servers") or []
                 if (ex.get("engine") or {}).get("name") not in (None, "StrixFold")]
    if busy:
        raise ValueError("StrixFold needs both boxes to itself; unload first: " + ", ".join(busy))
    return _agent_ssh(NODE1, SCRIPT + 'exec bash "$s" up', timeout=2700)


def unload():
    return _agent_ssh(NODE1, SCRIPT + 'exec bash "$s" down', timeout=600)
