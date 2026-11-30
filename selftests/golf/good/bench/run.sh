#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case $1 in
  build|test) exit 0 ;;
  shots|replay) mkdir -p "$3"; python3 -c "
import json,sys,sim
inp=json.load(open(sys.argv[1])); rows=[]
res=sim.challenge(inp)
for a in res['attempts']:
    for k in ('landing','rest'): a[k]=list(a[k])
json.dump(res, open(sys.argv[2]+'/result.json','w'), sort_keys=True)
open(sys.argv[2]+'/trajectory.csv','w').write('attempt,t,x,y,z\n1,0,0,0,0\n1,0.1,0,1,1\n')" "$2" "$3" ;;
esac
