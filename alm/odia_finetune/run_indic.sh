#!/usr/bin/env bash
# IndicVoices stage: hundreds of Odia speakers with human transcripts -> better cloning without hurting Odia accuracy.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONIOENCODING=utf8
INIT=${INIT:-./checkpoints_v2/t3_odia_lora_upd1795365278_00435f.safetensors}
export LR_SCALE=${LR_SCALE:-1}

[ -f data/cache_indic.pt ] || python -u - <<'EOF' >> data/indicvoices/download.log 2>&1
from huggingface_hub import hf_hub_download
for i in range(4):
    hf_hub_download("ai4bharat/IndicVoices", f"odia/train-{i:05d}-of-00080.parquet", repo_type="dataset", local_dir="data/indicvoices")
    print(f"SHARD {i} downloaded", flush=True)
EOF
[ -f data/cache_indic.pt ] || python -u prepare_indicvoices.py >> prepare_indic.log 2>&1
[ -f data/cache_indic.pt ] || MANIFEST=./data/manifest_indic.json CACHE=./data/cache_indic.pt python -u precompute_cache.py >> precompute.log 2>&1
IV_N=${IV_N:-6000} python -u - <<'EOF'
import torch, random
random.seed(3)
odia = torch.load("data/cache_t3.pt", weights_only=False); iv = torch.load("data/cache_indic.pt", weights_only=False)
en = torch.load("data/cache_new.pt", weights_only=False)
mix = random.sample(odia, 4500) + random.sample(iv, min(len(iv), int(__import__("os").environ["IV_N"]))) + random.sample(en, min(len(en), 600)); random.shuffle(mix)
torch.save(mix, "data/cache_indicmix.pt"); print(len(odia), len(iv), len(en), "->", len(mix), flush=True)
EOF
CACHE=./data/cache_indicmix.pt INIT=$INIT EPOCHS=1 python -u train_odia.py >> train_indic.log 2>&1
CK=$(ls -t ./checkpoints_v2/*f.safetensors | head -1)
python -u auto_eval.py "$CK" | tee -a eval/indic_eval.log
python -u clone_eval.py "$CK" >> eval/clone_eval.log 2>&1
echo "INDIC STAGE DONE $CK"
