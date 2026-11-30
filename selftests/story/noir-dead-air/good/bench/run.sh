#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
case $1 in
  build|test) exit 0 ;;
  play) echo "text mode"; exit 0 ;;
  case) mkdir -p "$3" "$4"; python3 - "$2" "$3" "$4" "$here" <<'PY'
import json, sys, os
sys.path.insert(0, sys.argv[4]); import engine
inp, out, sd = sys.argv[1:4]
class Disk(dict):
    def __contains__(self, k): return os.path.exists(os.path.join(sd, k + ".json"))
    def __getitem__(self, k): return json.load(open(os.path.join(sd, k + ".json")))
    def __setitem__(self, k, v): json.dump(v, open(os.path.join(sd, k + ".json"), "w"))
log, final = engine.run(json.load(open(inp))["commands"], Disk())
json.dump({"log": log, "final": final}, open(os.path.join(out, "result.json"), "w"), sort_keys=True)
PY
  ;;
esac
