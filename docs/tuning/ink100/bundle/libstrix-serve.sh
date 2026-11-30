#!/usr/bin/env bash
# libstrix-serve: run Inkling 2 Mini on libstrix (asf0/strix-vllm, vLLM + gfx1151 kernels, MIT) rootless under podman,
# bound to 127.0.0.1 only and offline. One container per port, named libstrix-PORT, removed when stopped.
# Usage: libstrix-serve start [PORT] [MODEL_DIR] [SERVED_NAME] | stop [PORT] | status [PORT] | logs [PORT]
#   PORT defaults to 18130 (model library 18083-18099, StrixFold 18100-18120, Halogen 18102).
#   MODEL_DIR defaults to ~/models/libstrix/Inkling-2-Mini (thinkingmachines/Inkling-2-Mini, NVFP4/MXFP8, ~20 GB).
#   SERVED_NAME defaults to libstrix-inkling2-mini, the preset name the lab and the runner send as the model id.
# Recipe: libstrix v0.1.0's docker/recipes/inkling-2-mini.yaml (commit da27693, 23 Nov 2026), which matches the pinned
# 0.1.0 image: DSpark draft, bf16 KV (int8 KV needs a later image), GPU_UTIL 0.80, 131072 context, 8192 batched
# tokens. Not taken from the recipe: seccomp=unconfined and ipc=host (default seccomp, private --shm-size),
# and the 0.0.0.0 publish (loopback only). vLLM's usage reporting is off and Hugging Face is offline.
# LIBSTRIX_TUNED=1 (opt-in, 29 Nov 2026; ink100 hill-climb on strix1, ~/bench-data/ink100-20261129/PLAN.md). The
# target verifies every drafted token; tool and coding checks unchanged. Off by default so scored benchmark runs of
# this preset stay on the recipe until Ian decides otherwise:
#   - 4 drafts for one request (recipe: 2), 2 drafts for 2-16 requests (recipe: none);
#   - the draft proposes from a 32,939-token vocabulary (libstrix-ink100/: an overlay of the image's Inkling DSpark
#     speculator plus the token list, made from 22M tokens of code), so its head reads 152 MB instead of 463;
#   - 16 sequences (recipe: 4): parallel sessions share the expert reads.
#   Measured on code output (thinking closed, codeprobe.py, 29 Nov evening; both boxes): one request 71 -> 85 tok/s greedy;
#   total across parallel code requests 2: 67 -> 89, 4: 91 -> 113, 6: 83 -> 139, 8: 92 -> 164, 16: 247 tok/s
#   (recipe -> tuned). Tools 19/20 and code 10/10 alone and under load, as with the recipe. Without LIBSTRIX_TUNED=1 it
#   starts the plain 0.1.0 recipe (2 drafts, full draft vocabulary, 4 sequences).
# vLLM reserves GPU_UTIL of the GPU's memory cap (~96 GiB of 120), so nothing else should be loaded on the box.
# The first start compiles kernels into ~/bench-data/libstrix-cache/cache (minutes); later starts reuse it (~90 s).
# Image pinned by digest, or by image id where it was copied in with podman load (strix1). No host sysctls or limits
# are changed.
set -euo pipefail
IMAGE=ghcr.io/asf0/strix-vllm@sha256:f0471c69aa1e305de4a2e0682e14909b8433c3497eb4018675f832625e6cfa72  # 0.1.0 (23 Nov)
IMAGE_ID=1fc33c2a30f702540a8aded70d691a7bfd83f47847d35152b6c1b878ccb16eb7  # the same image, loaded without its digest
CACHE=$HOME/bench-data/libstrix-cache/cache
TUNE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/libstrix-ink100
SPEC_PY=/opt/venv/lib/python3.14/site-packages/vllm/models/inkling2/speculator.py
mode=${1:-status}; port=${2:-18130}
[[ $port =~ ^[0-9]{4,5}$ ]] || { echo "Bad port: $port" >&2; exit 2; }
name=libstrix-$port
case $mode in
  status) podman ps --filter name="^$name\$" --format '{{.Names}} {{.Status}}'
          curl -fsS --max-time 5 "http://127.0.0.1:$port/v1/models" 2>/dev/null && echo || echo "$name: not answering"; exit 0 ;;
  logs)   exec podman logs -f "$name" ;;
  stop)   podman stop -t 60 "$name" >/dev/null 2>&1 && echo "$name stopped." || echo "$name was not running."
          podman rm -f "$name" >/dev/null 2>&1 || true; exit 0 ;;
  start)  ;;
  *) echo 'Usage: libstrix-serve start [PORT] [MODEL_DIR] [SERVED_NAME] | stop [PORT] | status [PORT] | logs [PORT]' >&2; exit 2 ;;
esac
dir=${3:-$HOME/models/libstrix/Inkling-2-Mini}
served=${4:-libstrix-inkling2-mini}
[[ $served =~ ^[a-z0-9][a-z0-9._-]{0,60}$ ]] || { echo "Bad served name: $served" >&2; exit 2; }
[[ -f $dir/config.json && -f $dir/mtp.safetensors ]] || { echo "No Inkling 2 Mini checkpoint (config.json + mtp.safetensors) in $dir" >&2; exit 2; }
[[ -r /dev/kfd ]] || { echo 'No GPU access (/dev/kfd).' >&2; exit 1; }
if ss -ltnH "( sport = :$port )" | grep -q .; then echo "Port $port is in use; refusing." >&2; exit 1; fi
if ! podman image exists "$IMAGE"; then
  [[ $(podman image inspect ghcr.io/asf0/strix-vllm:0.1.0 --format '{{.Id}}' 2>/dev/null) == "$IMAGE_ID" ]] \
    || { echo "strix-vllm 0.1.0 (image $IMAGE_ID) is not on this machine; refusing to pull." >&2; exit 1; }
  IMAGE=$IMAGE_ID
fi
tuned=()
if [[ ${LIBSTRIX_TUNED:-0} != 1 ]]; then
  drafts='[[1, 1, 2], [2, 64, 0]]'; seqs=4
else
  for f in speculator.py draft-vocab.json draft-vocab.json.always SHA256SUMS; do
    [[ -f $TUNE/$f ]] || { echo "Missing $TUNE/$f (or start the plain recipe without LIBSTRIX_TUNED=1)" >&2; exit 2; }
  done
  (cd "$TUNE" && sha256sum --quiet -c SHA256SUMS) || { echo "libstrix-ink100 files do not match SHA256SUMS" >&2; exit 2; }
  drafts='[[1, 1, 4], [2, 16, 2], [17, 64, 0]]'; seqs=16
  tuned=(-v "$TUNE/speculator.py:$SPEC_PY:ro" -v "$TUNE:/ink100:ro"
         -e INK_DRAFT_VOCAB=/ink100/draft-vocab.json -e INK_DRAFT_VOCAB_N=32768)
fi
mkdir -p "$CACHE"
podman rm -f "$name" >/dev/null 2>&1 || true
podman run -d --name "$name" -p "127.0.0.1:$port:8000" --device /dev/kfd --device /dev/dri --group-add keep-groups \
  --shm-size 16g -v "$(dirname "$dir"):/models:ro" -v "$CACHE:/cache" "${tuned[@]}" \
  -e MTP=0 -e STRIX_INKLING2_W4=1 -e "SERVED_MODEL_NAME=$served" \
  -e HF_HUB_OFFLINE=1 -e VLLM_NO_USAGE_STATS=1 -e DO_NOT_TRACK=1 \
  -e EXTRA_ARGS="--enable-per-request-metrics --enable-prompt-tokens-details" \
  -e STRIX_MIN_AVAIL_GB=9 -e STRIX_MIN_GPU_FREE_GB=14 \
  "$IMAGE" "/models/$(basename "$dir")" \
  '--speculative-config={"method": "dspark", "model": "/models/'"$(basename "$dir")"'", "num_speculative_tokens": 7, "num_speculative_tokens_per_batch_size": '"$drafts"'}' \
  --gpu-memory-utilization=0.80 --max-model-len=131072 --max-num-batched-tokens=8192 --max-num-seqs=$seqs \
  --enable-auto-tool-choice --tool-call-parser=inkling --reasoning-parser=inkling >/dev/null
echo "Loading $(basename "$dir") as $served in container $name on 127.0.0.1:$port ($([[ ${#tuned[@]} -gt 0 ]] && echo tuned || echo recipe)) ..."
for _ in $(seq 1 540); do
  if curl -fsS --max-time 3 "http://127.0.0.1:$port/v1/models" >/dev/null 2>&1; then
    if [[ ${#tuned[@]} -gt 0 ]] && ! podman logs "$name" 2>&1 | grep 'ink100: draft vocabulary pruned' >/dev/null; then  # no -q: pipefail + SIGPIPE
      echo "Warning: the pruned draft did not load (see: libstrix-serve logs $port); serving the full draft." >&2
    fi
    echo "Ready: http://127.0.0.1:$port/v1 (OpenAI)"; exit 0; fi
  [[ $(podman inspect -f '{{.State.Running}}' "$name" 2>/dev/null) == true ]] || {
    echo "Container exited; last log lines:" >&2; podman logs --tail 20 "$name" >&2; podman rm -f "$name" >/dev/null; exit 1; }
  sleep 5
done
echo "Not ready after 45 minutes; see: libstrix-serve logs $port" >&2; exit 1
