# H1: Halogen 0.20.7 hill-climb on strix2, one change per candidate, a control before and after each.
# Bench: 3 code + 3 prose prompts x 2 reps (greedy, thinking off, 384 tok), cold prefill ~2K/8K/32K, a 16K warm-turn check.
probe|h1-hwprobe-strix2
halogen|h1-ctl-a||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-pld37|HALOGEN_PLD=3,7|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-b||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-gate080|HALOGEN_MTP_GATE_P=0.80|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-c||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-adapt0|HALOGEN_SPEC_ADAPT=0|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-d||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-cknone|HALOGEN_CK_OVERLAY=none|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-e||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-pool262k|HALOGEN_KV_POOL_POSITIONS=262144|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-f||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-maxtok16k|HALOGEN_MAX_TOK=16384|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-g||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-keeptrunk|HALOGEN_PREFILL_KEEP_TRUNK=1|--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
halogen|h1-ctl-h||--reps 2 --prefill 2000,8000,32000 --cache-check 16000|
