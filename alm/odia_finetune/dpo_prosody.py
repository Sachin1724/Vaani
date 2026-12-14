"""DPO prosody alignment for Captain's T3 LoRA:
Pairs real human Captain utterances (chosen) against the SFT model's own flat synthetic
generations on the same texts (rejected), pushing T3 away from averaged synthetic prosody
and toward Captain's real micro-prosody and cadence.
"""
import json
import logging
import sys
import time
from pathlib import Path

import bitsandbytes as bnb
import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from safetensors.torch import load_file, save_file

D = Path(__file__).resolve().parent
R = D.parents[2]
sys.path[:0] = [str(R), str(D)]

from chatterbox.models.t3 import T3
from chatterbox.models.t3.modules.cond_enc import T3Cond
from chatterbox.tts import ChatterboxTTS
from model_resize import resize_and_load_t3_weights

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("dpo_prosody")

INIT_CKPT = D / "checkpoints_v2" / "t3_odia_lora_upd1797236426_00101f.safetensors"
OUT_CKPT = D / "checkpoints_v2" / "t3_captain_dpo.safetensors"


def avg_speech_logp(t3: T3, item: dict, device: torch.device) -> torch.Tensor:
    """Length-normalized log-prob of speech_tokens given text & speaker conditioning."""
    tt = item["text_tokens"].unsqueeze(0).to(device)
    tl = item["text_token_lens"].unsqueeze(0).to(device)
    st = item["speech_tokens"].unsqueeze(0).to(device)
    sl = item["speech_token_lens"].unsqueeze(0).to(device)
    cond = T3Cond(
        speaker_emb=item["t3_cond_speaker_emb"].unsqueeze(0).to(device),
        cond_prompt_speech_tokens=item["t3_cond_prompt_speech_tokens"].unsqueeze(0).to(device),
        cond_prompt_speech_emb=None,
        emotion_adv=item["t3_cond_emotion_adv"].unsqueeze(0).to(device),
    )
    out = t3.forward(t3_cond=cond, text_tokens=tt, text_token_lens=tl,
                     speech_tokens=st, speech_token_lens=sl, training=True)
    logits = out.speech_logits[:, :-1]
    tgt = st[:, 1:]
    valid = (torch.arange(tgt.size(1), device=device)[None] < (sl[:, None] - 1))
    lp = F.log_softmax(logits, dim=-1).gather(-1, tgt.unsqueeze(-1)).squeeze(-1)
    return (lp * valid).sum() / valid.sum().clamp(min=1)


def build_pairs(m: ChatterboxTTS, cap_items: list[dict], manifest: list[dict], limit: int = 16):
    """For top Captain clips, synthesize a flat SFT take (rejected) to pair with real Captain (chosen)."""
    _inf = m.t3.inference
    m.t3.inference = lambda *a, **k: _inf(*a, **{**k, "max_new_tokens": 160})
    pairs = []
    for item, meta in list(zip(cap_items, manifest)):
        if len(pairs) >= limit:
            break
        if meta.get("dur", 0) < 1.9:
            continue
        with torch.inference_mode():
            m.prepare_conditionals(meta["audio"], exaggeration=0.25)
            wav = m.generate(meta["text"], exaggeration=0.25, cfg_weight=0.55, temperature=0.55)
            w16 = wav.squeeze().cpu().numpy()
        import librosa
        w16 = librosa.resample(w16, orig_sr=m.sr, target_sr=16000)
        rej_toks, _ = m.s3gen.tokenizer.forward([w16], max_len=160)
        rej_toks = rej_toks.squeeze(0).cpu()
        sot, eot = m.t3.hp.start_speech_token, m.t3.hp.stop_speech_token
        rej_seq = torch.cat([torch.tensor([sot]), rej_toks, torch.tensor([eot])]).long()
        rej_item = {
            **item,
            "speech_tokens": rej_seq,
            "speech_token_lens": torch.tensor(len(rej_seq), dtype=torch.long),
        }
        pairs.append((item, rej_item, meta["text"]))
        logger.info(f"Pair {len(pairs)}/{limit}: chosen={len(item['speech_tokens'])}tok vs rej={len(rej_seq)}tok")
    m.t3.inference = _inf
    return pairs


def main():
    t0 = time.time()
    manifest = json.loads((D / "data" / "manifest_captain.json").read_text(encoding="utf-8"))
    cap_items = torch.load(D / "data" / "cache_captain.pt", weights_only=False)

    logger.info(f"Loading SFT model on CPU for pair generation: {INIT_CKPT.name}")
    m = ChatterboxTTS.from_local(ckpt_dir=str(D / "model_odia_init"), device="cpu")
    hp = m.t3.hp
    if hp.text_tokens_dict_size != 781:
        old = m.t3.state_dict()
        hp.text_tokens_dict_size = 781
        m.t3 = resize_and_load_t3_weights(T3(hp=hp), old)
    m.t3.load_state_dict(load_file(str(INIT_CKPT)), strict=False)
    m.t3.eval()

    pairs = build_pairs(m, cap_items, manifest, limit=16)
    del m.ve, m.s3gen
    t3 = m.t3

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    t3.tfmr.to(torch.bfloat16)
    t3.to(device)
    t3.eval()

    # Precompute frozen reference log-probs once so only one model lives in 6 GB VRAM.
    ref_scores = []
    with torch.no_grad(), torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
        for w_item, l_item, _ in pairs:
            ref_scores.append((avg_speech_logp(t3, w_item, device).item(),
                               avg_speech_logp(t3, l_item, device).item()))
    logger.info(f"Precomputed {len(ref_scores)} reference log-prob pairs in {time.time()-t0:.1f}s")

    for p in t3.parameters():
        p.requires_grad = False
    t3.tfmr.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    t3.tfmr = get_peft_model(t3.tfmr, LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    ))
    t3.train()
    opt = bnb.optim.AdamW8bit([p for p in t3.parameters() if p.requires_grad], lr=1e-4)

    beta, sft_w, epochs = 0.15, 0.15, 3
    for ep in range(epochs):
        tot_loss = tot_margin = 0.0
        for (w_item, l_item, _), (rw, rl) in zip(pairs, ref_scores):
            opt.zero_grad()
            with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
                pw = avg_speech_logp(t3, w_item, device)
                pl = avg_speech_logp(t3, l_item, device)
                margin = (pw - rw) - (pl - rl)
                loss = -F.logsigmoid(beta * margin) - sft_w * pw
            loss.backward()
            opt.step()
            tot_loss += float(loss.item())
            tot_margin += float(margin.item())
        logger.info(f"DPO epoch={ep} loss={tot_loss/len(pairs):.4f} avg_margin={tot_margin/len(pairs):+.4f}")

    t3.tfmr.merge_adapter()
    sd = {k.replace("base_model.model.", "").replace(".base_layer.", "."): v.detach().cpu().clone()
          for k, v in t3.state_dict().items() if "lora_" not in k}
    save_file(sd, str(OUT_CKPT))
    logger.info(f"Saved DPO checkpoint: {OUT_CKPT} ({time.time()-t0:.1f}s)")


if __name__ == "__main__":
    main()
