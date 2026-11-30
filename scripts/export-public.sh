#!/usr/bin/env bash
# Export the public BenchmaXXer tree from a commit of this repository, minus the paths in scripts/public-exclude.txt
# (unpublished drafts and media whose licences do not allow redistribution). The private repository keeps its full
# history; the public one gets one commit per release.
#   scripts/export-public.sh REV DEST     e.g. scripts/export-public.sh public-release ~/projects/BenchmaXXer-publish
# DEST must be an existing git repository (the public clone). Everything in it except .git is replaced by the export,
# then the script stops. Check `git -C DEST status`, run the tests there, and commit and push by hand.
set -euo pipefail
rev=${1:?usage: export-public.sh REV DEST}; dest=${2:?usage: export-public.sh REV DEST}
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
[[ -d $dest/.git ]] || { echo "$dest is not a git repository" >&2; exit 2; }
git -C "$here" rev-parse --verify --quiet "$rev^{commit}" >/dev/null || { echo "unknown revision: $rev" >&2; exit 2; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
git -C "$here" archive "$rev" | tar -x -C "$tmp"
while IFS= read -r pat; do
  [[ -z $pat || $pat == \#* ]] && continue
  # shellcheck disable=SC2086  # the pattern is a glob on purpose
  (cd "$tmp" && rm -rf -- $pat)
done < "$here/scripts/public-exclude.txt"
find "$dest" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -a "$tmp"/. "$dest"/
echo "Exported $(git -C "$here" rev-parse --short "$rev") to $dest ($(find "$dest" -path "$dest/.git" -prune -o -type f -print | wc -l | tr -d ' ') files)."
