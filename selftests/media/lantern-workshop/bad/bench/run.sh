#!/usr/bin/env bash
# Mock candidate for the lantern-workshop scorer self-test (Blender export is real; viewer and renders are stand-ins).
set -euo pipefail
cd "$(dirname "$0")/.."
BUGARG=""; [ -f src/BUG ] && BUGARG="--bug"
case "${1:-}" in
  build) command -v blender >/dev/null ;;
  test) python3 -m py_compile src/measure.py ;;
  export) mkdir -p "$2"; blender -b --factory-startup -P src/build_lantern.py -- "$2/lantern.glb" $BUGARG >/dev/null 2>&1 ;;
  inspect) python3 src/inspect_mock.py "$2" "$3" ;;
  render) mkdir -p "$3"; i=0
    for v in front three_quarter top panel_open turntable_00 turntable_01 turntable_02 turntable_03 turntable_04 turntable_05 turntable_06 turntable_07 turntable_08 turntable_09 turntable_10 turntable_11; do
      ffmpeg -v error -y -f lavfi -i "testsrc2=s=1280x720:r=10:d=20" -vf "select=eq(n\,$((i*7)))" -frames:v 1 "$3/$v.png"; i=$((i+1)); done
    if [ -z "$BUGARG" ]; then
      ffmpeg -v error -y -i "$3/three_quarter.png" -vf eq=brightness=-0.3 "$3/light_20.png"; cp "$3/three_quarter.png" "$3/light_100.png"; fi ;;
  play) echo mock ;;
  *) exit 2 ;;
esac
