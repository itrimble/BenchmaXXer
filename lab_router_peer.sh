#!/bin/sh
# lab-router-peer: the only commands another machine's lab-router runs on this box (installed beside lab_router.py in
# ~/.local/share/lab-router/). strix1's router key on strix2 is restricted to this script by authorized_keys
# command=, so its request arrives in SSH_ORIGINAL_COMMAND; an ordinary login (the Mac's router) passes it as $1.
what=${SSH_ORIGINAL_COMMAND:+${SSH_ORIGINAL_COMMAND##* }}
what=${what:-$1}
d=$(dirname "$0")
case "$what" in
  probe)
    exec python3 "$d/probe_host.py" ;;
  state)
    L="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock"
    echo "LOCK $(head -c 600 "$L" 2>/dev/null | tr -d '\n')"
    echo "BENCH $(podman ps --filter name=bench-run --format '{{.Names}}' 2>/dev/null | tr '\n' ' ')" ;;
  *)
    echo "lab-router-peer: only 'probe' and 'state' are allowed" >&2
    exit 2 ;;
esac
