#!/usr/bin/env bash
# English-mix stage: stops the Odia-finetuned T3 from reading Latin words with Odia phonetics.
# Every step is resumable (gen skips existing clips), so rerunning after a crash is safe.
set -euo pipefail
cd "$(dirname "$0")"
BEST=./checkpoints_v2/t3_odia_lora_final.safetensors  # CER 0.071, best in eval/STATUS.md

python -u gen_english.py 420 >> gen_en.log 2>&1
MANIFEST=./data/manifest_mix.json CACHE=./data/cache_new.pt python -u precompute_cache.py >> precompute.log 2>&1
python -u mix_cache.py
CACHE=./data/cache_mix.pt INIT=$BEST EPOCHS=1 python -u train_odia.py >> train_mix.log 2>&1
CK=$(ls -t ./checkpoints_v2/*f.safetensors | head -1)
PYTHONIOENCODING=utf8 python -u auto_eval.py "$CK" | tee -a eval/mix_eval.log
echo "MIX DONE $CK"
