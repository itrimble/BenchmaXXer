"""Install a new lab router in an order that cannot leave a machine with a router its boxes cannot serve.

A router calls peer commands on each box (lab_router_peer.sh: probe, state, and whatever a newer router adds, such
as claim). If a router is upgraded before the peer scripts it calls, every request fails. So:

  0. check:   every peer command the new router's source calls is in the new peer script, or stop here;
  1. peers:   install the peer script and probe_host.py on every box (the old router keeps working: a newer peer
              still answers the old commands);
  2. verify:  from every machine that runs a router, run each command against each box over the same path that
              machine's router uses (strix1 reaches strix2 with its restricted router key), or stop here;
  3. routers: one machine at a time, keep the old lab_router.py as .prev, install, restart, and health-check;
              a router that does not come back healthy is put back from .prev and the rollout stops.

lab-agents.py router --apply runs this; without --apply it runs steps 0 and 2 against what is installed now.
"""
import json
import re
from pathlib import Path

ROUTER_DIR = ".local/share/lab-router"
PEER_PATH = f"~/{ROUTER_DIR}/lab_router_peer.sh"
BOXES = ("strix1", "strix2")
PEER_FILES = ("lab_router_peer.sh", "probe_host.py", "lab_status.py")


def router_verbs(router_src):
    """Peer commands a lab_router.py calls: f"{PEER} probe", PEER + " claim", or the local ["sh", ..., "claim"]."""
    found = set(re.findall(r'\{PEER\} (\w+)', router_src))
    found |= set(re.findall(r'PEER \+ " (\w+)"', router_src))
    found |= set(re.findall(r'lab_router_peer\.sh"\)?\s*,\s*"(\w+)"', router_src))
    return sorted(found)


def peer_verbs(peer_src):
    """Commands a lab_router_peer.sh answers: the labels of its case statement (not the * fallback)."""
    labels = set()
    for pattern in re.findall(r"^\s*([\w|]+)\)\s*$", peer_src, flags=re.M):
        labels.update(pattern.split("|"))
    return sorted(labels)


def missing_verbs(router_src, peer_src):
    return sorted(set(router_verbs(router_src)) - set(peer_verbs(peer_src)))


def check_reply(verb, out):
    """True when the peer's reply shows the command works: probe gives JSON, state its LOCK line, claim LOCKED or
    BUSY (BUSY means a benchmark holds the lock: the command exists and works)."""
    lines = out.strip().splitlines()
    if verb == "probe":
        try:
            return isinstance(json.loads(out[out.index("{"):]), dict)
        except ValueError:
            return False
    if verb == "state":
        return bool(lines) and lines[0].startswith("LOCK")
    if verb == "claim":
        return bool(lines) and lines[0] in ("LOCKED", "BUSY")
    return bool(lines) and "only" not in lines[-1]


def verify_cmd(machine, box, verb):
    """The shell command, run on `machine`, that calls `verb` on `box` the way that machine's router does."""
    if machine == box:
        return f"sh {PEER_PATH} {verb} </dev/null"
    key = (f'k=$HOME/.ssh/lab-router_ed25519; o=""; [ -f "$k" ] && o="-i $k -o IdentitiesOnly=yes"; '
           f'ssh $o -o BatchMode=yes -o ConnectTimeout=8 {box} "sh {PEER_PATH} {verb}" </dev/null')
    return key


def verify(sh, machines, verbs, log=print):
    """[(machine, box, verb, ok)] for every pair; sh(machine, cmd) runs a command on a machine."""
    results = []
    for m in machines:
        for box in BOXES:
            for verb in verbs:
                try:
                    out = sh(m, f"timeout 60 sh -c {json.dumps(verify_cmd(m, box, verb))} 2>&1")
                except Exception as error:   # an unreachable machine is a failed check, not a crash
                    out = f"error: {error}"
                ok = check_reply(verb, out)
                results.append((m, box, verb, ok))
                if not ok:
                    log(f"  {m} -> {box} {verb}: FAILED ({out.strip().splitlines()[-1][:120] if out.strip() else 'no reply'})")
    return results
