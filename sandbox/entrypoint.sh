#!/usr/bin/env bash
# Start the virtual display the environment profile promises, then run the given command in /work.
set -euo pipefail
Xvfb :99 -screen 0 1920x1080x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
for _ in $(seq 1 50); do [[ -e /tmp/.X11-unix/X99 ]] && break; sleep 0.1; done
exec "$@"
