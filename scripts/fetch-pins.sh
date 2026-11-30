#!/bin/bash
# Usage: fetch-pins.sh hosts/media-pins.tsv [RATE]   (on a strix host). Each row: repo rev path sha256 size dest.
# Downloads at the pinned revision, checks the full SHA-256, then renames into place read-only. Skips verified files.
set -u
PINS=$1; RATE=${2:-60M}; fail=0
while IFS=$'\t' read -r repo rev path sha size dest; do
  case $repo in "#"*|"") continue ;; esac
  case $dest in
    kokoro) out=~/models/extras/kokoro-82m/$path ;;
    *) [[ $dest =~ ^[a-z0-9][a-z0-9.-]*$ && $path != *..* ]] || { echo "bad row $dest $path"; fail=1; continue; }
       out=~/models/media/$dest/$path ;;
  esac
  mkdir -p "$(dirname "$out")"
  if [ -f "$out" ] && echo "$sha  $out" | sha256sum -c --status -; then echo "ok (present) $path"; continue; fi
  url="https://huggingface.co/$repo/resolve/$rev/$path"
  if ! nice -n 15 ionice -c3 curl -fsSL --retry 5 --retry-delay 10 -C - --limit-rate "$RATE" -o "$out.part" "$url"; then
    echo "FAIL download $path"; fail=1; continue
  fi
  if echo "$sha  $out.part" | sha256sum -c --status -; then mv "$out.part" "$out"; chmod 444 "$out"; echo "ok $path"
  else echo "FAIL hash $path"; rm -f "$out.part"; fail=1; fi
done < "$PINS"
echo "done fail=$fail"
