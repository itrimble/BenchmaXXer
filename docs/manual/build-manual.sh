#!/usr/bin/env bash
# Rebuild the Local AI Lab and BOSGAME M5 technical manual.
# Writes Markdown, HTML, EPUB, and PDF here, then copies those files to bosgame.
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")" && pwd)
assets=$root/assets
bosgame=${BOSGAME_MANUAL:-$HOME/projects/bosgame/docs/manual}
suite=$(cd -- "$root/../.." && pwd)
bosgame_repo=${BOSGAME_ROOT:-$HOME/projects/bosgame}
webui=${WEBUI_ROOT:-$HOME/projects/aibenchmarksuite-fixtures-judging}
name=local-ai-lab-and-m5-manual
cd "$root"

for repo in "$suite" "$bosgame_repo" "$webui"; do
  if [[ -n $(git -C "$repo" status --porcelain 2>/dev/null || true) ]]; then
    echo "warning: dirty worktree, the header will say -dirty: $repo"
  fi
done

python3 "$root/render_figures.py"

mkdir -p "$assets"
for svg in "$assets"/*.svg; do
  rsvg-convert -w 1600 "$svg" -o "${svg%.svg}.png"
done

copy() { cp "$1" "$assets/$2"; }

blog_lab=$HOME/projects/aibenchmarksuite/content/blog/2026-11-25-local-ai-lab-halogen-checkpoint/assets
blog_two=$HOME/projects/bosgame/blog/2026-11-25-two-m5s-one-model/assets
blog_night=$HOME/projects/bosgame/blog/2026-11-24-strix1-first-night/assets

copy "$blog_lab/lab-engine-cards.png" shot-engine-cards.png
copy "$blog_lab/lab-memory-bars.png" shot-memory-bars.png
copy "$blog_lab/lab-strixfold-no-preset.png" shot-strixfold-empty.png
copy "$blog_two/model-library-moe-dense-labels.png" shot-moe-rows.png
copy "$blog_two/model-library-two-box-deepseek-glm.png" shot-two-box-rows.png
copy "$blog_two/model-library-not-servable.png" shot-not-servable.png
copy "$blog_two/rocm-10-2-engines-both-m5s.png" shot-rocm-engines.png
copy "$blog_two/strix1-lending-gpu-to-strix2.png" shot-lending.png
copy "$blog_two/strix2-oomd-kill-and-lazy-mode.png" shot-oomd.png
copy "$blog_night/bench-tui-vulkan-flash-next.png" shot-bench-tui.png

# The captured row has the name against the left edge. Pad with the row's own background.
magick "$blog_lab/lab-halogen-row.png" -background '#131a23' -gravity west -splice 36x0 \
  "$assets/shot-halogen-row.png"

# A blank line between chapters, so a heading at the top of a file stays a heading.
: > "$root/$name.md"
for chapter in "$root"/src/*.md; do
  cat "$chapter" >> "$root/$name.md"
  printf '\n\n' >> "$root/$name.md"
done

python3 - "$root/$name.md" "$suite" "$bosgame_repo" "$webui" << 'PY'
import subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

dest, suite, bosgame, webui = sys.argv[1:5]

def rev(path):
    def run(*args):
        done = subprocess.run(["git", "-C", path, *args], text=True, capture_output=True)
        if done.returncode != 0:
            return None
        return done.stdout.strip()
    if run("rev-parse", "--is-inside-work-tree") != "true":
        return "unknown"
    branch = run("rev-parse", "--abbrev-ref", "HEAD") or "unknown"
    desc = run("describe", "--always", "--dirty") or "unknown"
    text = f"{branch} {desc}"
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

built = datetime.now(timezone.utc).strftime("%d %B %Y, %H:%M UTC")
text = Path(dest).read_text()
repl = {
    "{{BUILT_AT}}": built,
    "{{SUITE_REV}}": rev(suite),
    "{{BOSGAME_REV}}": rev(bosgame),
    "{{WEBUI_REV}}": rev(webui),
}
for token, value in repl.items():
    if token not in text:
        raise SystemExit(f"missing stamp token {token}")
    text = text.replace(token, value)
Path(dest).write_text(text)
print("stamped " + ", ".join(f"{key}={value}" for key, value in repl.items()))
PY

pandoc "$root/$name.md" \
  --standalone --embed-resources --toc --toc-depth=2 \
  --css="$root/manual.css" --resource-path="$root" \
  --metadata lang=en-US \
  -o "$root/$name.html"

pandoc "$root/$name.md" \
  --to=epub3 --toc --toc-depth=2 --split-level=1 \
  --epub-title-page=false \
  --css="$root/manual.css" --resource-path="$root" \
  --metadata lang=en-US \
  --metadata title="Local AI Lab and BOSGAME M5" \
  --metadata subtitle="Technical manual" \
  --metadata author="Ian Trimble" \
  --metadata date="28 November 2026" \
  -o "$root/$name.epub"

pandoc "$root/$name.md" \
  --pdf-engine=weasyprint --toc --toc-depth=2 \
  --css="$root/manual.css" --resource-path="$root" \
  --metadata lang=en-US \
  -o "$root/$name.pdf"

epubcheck "$root/$name.epub"

mkdir -p "$bosgame/assets"
cp "$root/$name.md" "$root/$name.html" "$root/$name.epub" "$root/$name.pdf" "$root/manual.css" "$bosgame/"
cp "$assets"/*.png "$assets"/*.svg "$bosgame/assets/"
cat > "$bosgame/README.md" << 'EOF'
# Local AI Lab and BOSGAME M5 technical manual

Built copy. Edition 28 November 2026.

The editable chapters and the build script live in `~/projects/aibenchmarksuite/docs/manual/`. Rebuild there with `BUILDFLEET_LOCAL=1 bash docs/manual/build-manual.sh`. That script refreshes this directory.

| File | What it is |
| --- | --- |
| `local-ai-lab-and-m5-manual.md` | The manual. Images are in `assets/`. |
| `local-ai-lab-and-m5-manual.html` | One HTML file, images embedded. |
| `local-ai-lab-and-m5-manual.epub` | EPUB 3. |
| `local-ai-lab-and-m5-manual.pdf` | Letter-size PDF. |

This is an operator manual. It is not a benchmark report.
EOF

echo "Wrote $root/$name.{md,html,epub,pdf}"
echo "Copied to $bosgame"
