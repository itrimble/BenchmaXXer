#!/usr/bin/env bash
# Mock candidate for the godot-blackout scorer self-test (Python stand-in, not a Godot project).
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build|test) python3 -m py_compile src/sim.py ;;
  state) python3 src/sim.py "$2" "$3" ;;
  export) mkdir -p build/linux; printf '#!/usr/bin/env bash\nd=$(cd "$(dirname "$0")/../.." && pwd)\nwhile [ "$1" != "--state" ]; do shift; done\nexec python3 "$d/src/sim.py" "$2" "$3"\n' > build/linux/blackout.x86_64; chmod +x build/linux/blackout.x86_64 ;;
  route) mkdir -p "$3"; python3 -c "
import json,sys; o=sys.argv[2]; n=600
open(o+'/frametimes.csv','w').write('frame,ms\n'+''.join(f'{i},16.7\n' for i in range(n)))
json.dump({'engine_version':'4.7.2.stable','renderer':'gl_compatibility','resolution':[1280,720],'escaped':sys.argv[1],'frames':n,'frame_ms':{'mean':16.7,'p95':17.1,'max':20.0},'duration_s':10.0},open(o+'/route.json','w'))" "$2" "$3" ;;
  play) echo "mock" ;;
  *) exit 2 ;;
esac
