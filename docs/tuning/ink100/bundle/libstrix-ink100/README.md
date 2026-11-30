# libstrix-ink100: pruned DSpark draft vocabulary for Inkling 2 Mini (29 Nov 2026)

Mounted by `libstrix-serve.sh` over the strix-vllm 0.1.0 image (id 1fc33c2a30f7, digest f0471c69...).

- `speculator.py`: the image's `vllm/models/inkling2/speculator.py` (Apache-2.0, sha256 of the original:
  0ac9f1d78137d268c86032b8e88868af676271f34df908b4adec6f6781882337) plus `_prune_draft_vocab`. With `INK_DRAFT_VOCAB` set, the DSpark draft computes its base
  logits and Markov bias for the kept rows only and maps its argmax back to target ids. The target verifies every
  drafted token with its full head, so outputs are the target's; only which tokens the draft can propose changes.
  Only for greedy drafting (`draft_sample_method` not probabilistic); otherwise it does nothing.
- `draft-vocab.json`: token ids by frequency in 17.7M tokens of source code and Markdown (7,791 files across 22
  languages from ~/projects and ~/src on strix1, 80 % of the files; 4.9M tokens held out). The first 32,768 cover
  99.74 % of the held-out tokens.
- `draft-vocab.json.always`: ids 0-255 and the 60 added tokens (199998-200057), always kept.
- Only valid for this image: a different strix-vllm needs the overlay rebuilt from its own speculator.py.

Measurements: `~/bench-data/ink100-20261129/` on strix1 (PLAN.md, THEORY.md, out/).
