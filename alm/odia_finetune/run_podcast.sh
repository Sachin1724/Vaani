#!/usr/bin/env bash
# Podcast stage: many new Odia speakers so zero-shot cloning stops collapsing toward the 2 IndicTTS voices.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONIOENCODING=utf8
INIT=${INIT:-./checkpoints_v2/t3_odia_lora_upd1795365278_00435f.safetensors}  # override per run
POD_X=${POD_X:-2}; export LR_SCALE=${LR_SCALE:-1}

until [ "$(ls data/podcasts/raw/*.wav 2>/dev/null | wc -l)" -ge 5 ] && ! ls data/podcasts/raw/*.webm data/podcasts/raw/*.part >/dev/null 2>&1; do sleep 10; done
python -u prepare_podcasts.py >> prepare_pod.log 2>&1
MANIFEST=./data/manifest_podcast.json CACHE=./data/cache_pod.pt python -u precompute_cache.py >> precompute.log 2>&1
POD_X=$POD_X python -u - <<'EOF'
import torch, random
random.seed(2)
odia = torch.load("data/cache_t3.pt", weights_only=False); pod = torch.load("data/cache_pod.pt", weights_only=False)
en = torch.load("data/cache_new.pt", weights_only=False)  # keep the English fix from the last stage
mix = random.sample(odia, 4500) + pod * int(__import__("os").environ["POD_X"]) + random.sample(en, min(len(en), 600)); random.shuffle(mix)
torch.save(mix, "data/cache_podmix.pt"); print(len(odia), len(pod), len(en), "->", len(mix), flush=True)
EOF
CACHE=./data/cache_podmix.pt INIT=$INIT EPOCHS=1 python -u train_odia.py >> train_pod.log 2>&1
CK=$(ls -t ./checkpoints_v2/*f.safetensors | head -1)
python -u auto_eval.py "$CK" | tee -a eval/pod_eval.log
python -u clone_eval.py "$CK" >> eval/clone_eval.log 2>&1
echo "PODCAST STAGE DONE $CK"
