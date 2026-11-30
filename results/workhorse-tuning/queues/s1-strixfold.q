# S1: StrixFold (dsv41-hip 7260ac4, TP2, one cable) hill-climb. Every config carries CONTEXT explicitly.
# Bench: 3 code + 3 prose x 2 reps greedy thinking off 384 tok; cold prefill ~2K/8K/16K; a 16K warm-turn check.
s1-ctl8k-a|CONTEXT=8192|--reps 2 --prefill 2000,7000 --cache-check 6000|
s1-ctl32k-a|CONTEXT=32768|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-ctx63k|CONTEXT=63488|--reps 2 --prefill 2000,8000,16000 --cache-check 16000 --needle 60000|
s1-ctl32k-b|CONTEXT=32768|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-pcache8|CONTEXT=32768 PROMPT_CACHE_GIB=8|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-ctl32k-c|CONTEXT=32768|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-hcinline|CONTEXT=32768 HC_INLINE=1|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-ctl32k-d|CONTEXT=32768|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-l2pref|CONTEXT=32768 L2_PREFETCH=1|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-ctl32k-e|CONTEXT=32768|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-engaio|CONTEXT=32768 ENGRAM_AIO=1|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
s1-ctl32k-f|CONTEXT=32768|--reps 2 --prefill 2000,8000,16000 --cache-check 16000|
