#!/usr/bin/env python3
"""Make both strix hosts hold the same pinned media weights (hosts/media-pins.tsv). Dry run unless --apply.

For each pin a host lacks, copy it from a host that has it, directly between the hosts (ssh from the source to the
target, so the bytes never cross the Mac), into <file>.part, check the full SHA-256 on the target, then rename it into
place read-only. A target whose GPU lock is held (a benchmark is running) is skipped unless --force, because a
multi-gigabyte copy competes with the run for disk. A pin that no host has is reported for scripts/fetch-pins.sh.

  scripts/sync-pins.py [--apply] [--force] [--only REGEX] [--host strix1 --host strix2]
"""
import argparse
import json
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fleet  # noqa: E402

PINS = ROOT / "hosts" / "media-pins.tsv"
STAT_PY = r'''
import json, os, sys
out = {}
for rel in json.load(sys.stdin):
    p = os.path.expanduser("~/" + rel)
    out[rel] = os.path.getsize(p) if os.path.isfile(p) and not os.path.islink(p) else None
lock = ""
try: lock = open("/run/user/%d/bench-gpu.lock" % os.getuid()).read().strip()
except OSError: pass
print(json.dumps({"sizes": out, "lock": lock}))
'''


def pins(path=PINS):
    rows = []
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        repo, rev, rel, sha, size, dest = line.split("\t")
        if (not re.fullmatch(r"[0-9a-f]{64}", sha) or ".." in rel or not re.fullmatch(r"[A-Za-z0-9._/-]+", rel)
                or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", dest)):
            raise SystemExit(f"bad pin row: {line[:120]}")
        home_rel = f"models/extras/kokoro-82m/{rel}" if dest == "kokoro" else f"models/media/{dest}/{rel}"
        rows.append({"rel": home_rel, "sha": sha, "size": int(size), "repo": repo})
    return rows


def plan(rows, state):
    """[(pin, source host, target host)] plus pins nobody has. state: {host: {"sizes": {rel: size|None}, "lock": str}}."""
    copies, missing = [], []
    for pin in rows:
        have = [h for h, s in state.items() if s["sizes"].get(pin["rel"]) == pin["size"]]
        lack = [h for h in state if h not in have]
        if not lack:
            continue
        if not have:
            missing.append(pin)
            continue
        copies += [(pin, have[0], target) for target in lack]
    return copies, missing


def copy_cmd(pin, target):
    """(command on the source host, command on the target host). Pin paths are [A-Za-z0-9._/-] only (checked in pins)."""
    q = shlex.quote
    rel = pin["rel"]
    remote = f"mkdir -p ~/{Path(rel).parent} && cat > ~/{rel}.part"
    send = f"ssh -o BatchMode=yes {q(target)} {q(remote)} < ~/{rel}"
    verify = (f"cd \"$HOME\" && echo {q(pin['sha'] + '  ' + rel + '.part')} | sha256sum -c --status - "
              f"&& mv {q(rel + '.part')} {q(rel)} && chmod 444 {q(rel)} || {{ rm -f {q(rel + '.part')}; exit 1; }}")
    return send, verify


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help="copy even to a host whose GPU lock is held")
    ap.add_argument("--only", help="regex on the pin path")
    ap.add_argument("--host", action="append")
    a = ap.parse_args()
    hosts = [fleet.check_name(h, "host") for h in (a.host or ["strix1", "strix2"])]
    rows = [p for p in pins() if not a.only or re.search(a.only, p["rel"])]
    state = {}
    for h in hosts:
        payload = json.dumps([p["rel"] for p in rows])
        script = STAT_PY.replace("json.load(sys.stdin)", f"json.loads({payload!r})")
        state[h] = json.loads(fleet.ssh(h, "python3 -", stdin=script, timeout=30))
    copies, missing = plan(rows, state)
    by_dir = {}
    for pin in missing:
        by_dir.setdefault(str(Path(pin["rel"]).parent), []).append(Path(pin["rel"]).name)
    for folder, names in sorted(by_dir.items()):
        shown = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
        print(f"MISSING on every host: ~/{folder}/ {shown}")
    if missing:
        print("  -> scripts/fetch-pins.sh hosts/media-pins.tsv on one host downloads and verifies them")
    if not copies:
        print(f"{len(rows)} pins checked: every host has every pin present" + ("" if not missing else ", except the missing ones above"))
        return 0
    failed = 0
    for pin, src, dst in copies:
        busy = state[dst]["lock"]
        label = f"{src} -> {dst}  {pin['rel']}  ({pin['size'] / 2**30:.2f} GiB)"
        if busy and not a.force:
            print(f"SKIP (GPU lock held on {dst}: {busy[:80]}) {label}")
            continue
        if not a.apply:
            print(f"would copy {label}")
            continue
        send, verify = copy_cmd(pin, dst)
        try:
            fleet.ssh(src, send, timeout=7200)
            fleet.ssh(dst, verify, timeout=1800)
            print(f"copied and verified {label}")
        except OSError as error:
            failed += 1
            print(f"FAILED {label}: {error}")
    if not a.apply:
        print("dry run; add --apply to copy")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
