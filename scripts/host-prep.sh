#!/usr/bin/env bash
# Benchmark-only preparation of a model host (strix1, strix2), on top of the BOSGAME fleet guide
# (~/projects/bosgame/guide: setup-fleet.sh up, rocm-user, engines). Everything is user-level; no sudo.
#   install   whisper.cpp on the GPU (against ~/.local/opt/rocm) + its large-v3-turbo model, Playwright's
#             browsers, ComfyUI's Qwen-Image 2.1 text encoder and VAE, an offline npm cache for the fixtures
#   check     report each of them
#   remote HOST...   run `install` on each host from this Mac (the script is piped over SSH)
# Pins were verified on strix1 and strix2 on 2026-11-25 (sizes and SHA-256 as Hugging Face records them).
set -euo pipefail

if [[ ${1:-} == remote ]]; then
  shift; (( $# )) || { echo 'Usage: host-prep.sh remote HOST...' >&2; exit 2; }
  for h in "$@"; do
    [[ $h =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || { echo "Bad host: $h" >&2; exit 2; }
    echo "== $h"; BUILDFLEET_LOCAL=1 ssh -o BatchMode=yes "$h" 'bash -s -- install' < "$0"
  done
  exit 0
fi
[[ $(uname -s) == Linux && ${EUID} != 0 ]] || { echo 'Run on the model host as the desktop user (or: remote HOST).' >&2; exit 2; }

rocm=$HOME/.local/opt/rocm
state=$HOME/.local/state/bench-setup; mkdir -p "$state"
comfy=$HOME/.local/share/fleet-ai/ComfyUI
whisper_src=$HOME/.local/src/whisper.cpp
whisper_tag=v1.9.6 whisper_commit=96ec4d9823e9d0211944172da35f9f29134af990
whisper_model=$HOME/models/media/whisper.cpp-ggml/ggml-large-v3-turbo.bin
pw_ver=1.65.0 pw_dir=$HOME/.cache/bench-setup/playwright-$pw_ver
# repo revision path sha256 size destination
files=(
  "ggerganov/whisper.cpp 5359861c739e955e79d9a303bcbc70fb988958b1 ggml-large-v3-turbo.bin 1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69 1624555275 $whisper_model"
  "Comfy-Org/Qwen-Image-2.1 aacf31a6d48e707f352ecba714cee0680da3479b text_encoders/qwen3vl_8b_int8_convrot.safetensors 8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f 9350798360 $comfy/models/text_encoders/qwen3vl_8b_int8_convrot.safetensors"
  "Comfy-Org/Qwen-Image-2.1 aacf31a6d48e707f352ecba714cee0680da3479b vae/qwen_image_2.1_vae_bf16.safetensors bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9 675509688 $comfy/models/vae/qwen_image_2.1_vae_bf16.safetensors"
)
# Fixtures with an npm lockfile (suite.json hints), under ~/projects (Mutagen-synced from the Mac mini).
fixtures=(golfprompt/minimax sprout-clockwork-orchard product-diary tex-murphy-book/gumroad NotepadClone2)

fetch() {  # fetch REPO REV PATH SHA256 SIZE DEST: resumable, size and SHA-256 checked before it is moved into place
  local repo=$1 rev=$2 path=$3 sha=$4 size=$5 dest=$6 part
  if [[ -f $dest && $(stat -c %s "$dest") == "$size" ]]; then echo "present: $dest"; return 0; fi
  part=$HOME/.cache/bench-setup/dl/$(echo "$repo/$path" | tr '/' '_').part; mkdir -p "$(dirname "$part")" "$(dirname "$dest")"
  curl -fL --retry 5 --retry-delay 5 -C - -o "$part" "https://huggingface.co/$repo/resolve/$rev/$path"
  [[ $(stat -c %s "$part") == "$size" ]] || { echo "size mismatch for $path" >&2; return 1; }
  echo "$sha  $part" | sha256sum -c --quiet - || { echo "SHA-256 mismatch for $path; left at $part" >&2; return 1; }
  mv -n "$part" "$dest"; echo "fetched: $dest"
}

whisper() {
  [[ -x $rocm/bin/hipconfig ]] || { echo 'No user ROCm: run setup-fleet.sh rocm-user first.' >&2; return 1; }
  [[ -d $whisper_src/.git ]] || git clone --quiet --depth 1 --branch "$whisper_tag" https://github.com/ggml-org/whisper.cpp.git "$whisper_src"
  [[ $(git -C "$whisper_src" rev-parse HEAD) == "$whisper_commit" ]] || { echo "whisper.cpp is not at $whisper_commit" >&2; return 1; }
  local b=$whisper_src/build r; r=$(readlink -f "$rocm")
  if [[ $(cut -d' ' -f1 "$b/BUILT_ROCM" 2>/dev/null) != "$r" ]]; then
    [[ -d $b ]] && mv "$b" "$b-old-$(date +%Y%m%d%H%M%S)"
    HIPCXX="$("$r/bin/hipconfig" -l)/clang" ROCM_PATH=$r HIP_PATH=$r cmake -S "$whisper_src" -B "$b" -DGGML_HIP=ON \
      -DAMDGPU_TARGETS=gfx1151 -DGPU_TARGETS=gfx1151 -DBUILD_SHARED_LIBS=OFF -DCMAKE_BUILD_TYPE=Release \
      -DWHISPER_BUILD_TESTS=OFF -DCMAKE_PREFIX_PATH="$r" -DCMAKE_BUILD_RPATH="$r/lib" > "$state/whisper-build.log" 2>&1
    cmake --build "$b" -j 16 --target whisper-cli whisper-server whisper-bench >> "$state/whisper-build.log" 2>&1
    echo "$r $(cat "$r/.info/version" 2>/dev/null)" > "$b/BUILT_ROCM"
  fi
  mkdir -p "$HOME/.local/bin"; ln -sfn "$b/bin/whisper-cli" "$HOME/.local/bin/whisper-cli"
}

playwright() {
  mkdir -p "$pw_dir"; cd "$pw_dir"
  [[ -f package.json ]] || printf '{"name":"pw-install","private":true,"dependencies":{"playwright":"%s"}}\n' "$pw_ver" > package.json
  npm install --no-audit --no-fund --silent "playwright@$pw_ver" >/dev/null
  npx --no-install playwright install chromium chromium-headless-shell ffmpeg >/dev/null
}

npm_cache() {
  local f d
  for f in "${fixtures[@]}"; do
    [[ -f $HOME/projects/$f/package-lock.json ]] || { echo "npm: $f has no lockfile here (not synced yet?)"; continue; }
    d=$HOME/.cache/bench-npm/${f//\//-}; rm -rf "$d"; mkdir -p "$d"
    cp "$HOME/projects/$f/package.json" "$HOME/projects/$f/package-lock.json" "$d/"
    if (cd "$d" && npm ci --ignore-scripts --no-audit --no-fund >/dev/null 2>&1 && rm -rf node_modules &&
        npm ci --ignore-scripts --offline --no-audit --no-fund >/dev/null 2>&1); then echo "npm: $f cached (offline install OK)"
    else echo "npm: $f FAILED" >&2; fi
    rm -rf "$d/node_modules"
  done
}

check() {
  local r ok=0
  r=$(readlink -f "$rocm" 2>/dev/null || echo none)
  echo "$(uname -n): user ROCm $r"
  if [[ -x $HOME/.local/bin/whisper-cli && -f $whisper_model ]]; then echo "  whisper-cli: ROCm $(cut -d' ' -f2 "$whisper_src/build/BUILT_ROCM" 2>/dev/null || echo '?'), model present"
  else echo '  whisper-cli or model missing'; ok=1; fi
  local browsers=("$HOME"/.cache/ms-playwright/chromium*)
  if [[ -d ${browsers[0]} ]]; then echo "  Playwright browsers: $(basename -a "${browsers[@]}" | tr '\n' ' ')"
  else echo '  Playwright browsers missing'; ok=1; fi
  local line dest
  for line in "${files[@]:1}"; do
    dest=${line##* }
    if [[ -f $dest ]]; then echo "  ComfyUI: $(basename "$dest")"; else echo "  ComfyUI file missing: $dest"; ok=1; fi
  done
  echo "  npm cache: $(find "$HOME/.cache/bench-npm" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l) fixture lockfiles"
  return "$ok"
}

case ${1:-check} in
  check) check ;;
  install)
    rc=0
    for line in "${files[@]}"; do
      if [[ $line == *ComfyUI* && ! -d $comfy ]]; then echo "ComfyUI not installed (setup-fleet.sh runtimes): skipping $(basename "${line##* }")"; continue; fi
      # shellcheck disable=SC2086  # the six fields are split on purpose
      fetch $line || rc=1
    done
    whisper || rc=1
    playwright || rc=1
    npm_cache
    check || rc=1
    exit "$rc" ;;
  *) echo 'Usage: host-prep.sh install|check | remote HOST...' >&2; exit 2 ;;
esac
