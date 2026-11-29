"""auto_eval.py <ckpt> -- CPU-only (training owns the GPU). Synthesises held-out Odia lines with a T3 checkpoint,
scores each: stop token emitted (clip not capped), duration sane, noise floor/SNR, ASR round-trip CER.
Appends one JSON line to eval/results.jsonl and keeps the wavs in eval/<ckpt>/."""
import sys, json, time, functools, os
from pathlib import Path
import numpy as np, torch, scipy.io.wavfile as W
D = Path(__file__).resolve().parent; R = D.parents[2]
sys.path[:0] = [str(R), str(D)]
from chatterbox.tts import ChatterboxTTS
from chatterbox.models.t3 import T3
from model_resize import resize_and_load_t3_weights
from safetensors.torch import load_file
from vaani.engine.indic_asr import IndicCTC
from huggingface_hub import snapshot_download

CAP = int(os.environ.get("CAP", 400))  # tokens (~16 s); a 5 s sentence that hits the cap = stop token not learned
TEXTS = ["ନମସ୍କାର, ମୁଁ ମୀରା। ଆପଣ କେମିତି ଅଛନ୍ତି?",
         "ଆରେ ଶୁଣନ୍ତୁ, ଆଜି ପାଗ ବହୁତ ସୁନ୍ଦର ଅଛି।",
         "ଆପଣଙ୍କ ଆଧାର କାର୍ଡର ଶେଷ ଚାରିଟି ଅଙ୍କ କୁହନ୍ତୁ।"]
REF = str(R / "vaani/models/female_voice_reference.wav")

def lev(a, b):
    p = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        c = [i]
        for j, y in enumerate(b, 1): c.append(min(p[j] + 1, c[-1] + 1, p[j - 1] + (x != y)))
        p = c
    return p[-1]

def noise(w, sr):
    f = int(sr * .05); n = len(w) // f
    r = np.sqrt((w[:n * f].reshape(n, f) ** 2).mean(1)) + 1e-9; db = lambda x: 20 * np.log10(x + 1e-9)
    return db(np.percentile(r, 10)), db(np.percentile(r, 90)) - db(np.percentile(r, 10))

def main(ck):
    ck = Path(ck); out = D / "eval" / ck.stem; out.mkdir(parents=True, exist_ok=True)
    m = ChatterboxTTS.from_local(ckpt_dir=str(D / "model_odia_init"), device="cpu")
    hp = m.t3.hp
    if hp.text_tokens_dict_size != 781:
        old = m.t3.state_dict(); hp.text_tokens_dict_size = 781
        m.t3 = resize_and_load_t3_weights(T3(hp=hp), old)
    m.t3.load_state_dict(load_file(str(ck)), strict=False); m.t3.eval()
    _inf = m.t3.inference
    def _capped(*a, **k):
        k["max_new_tokens"] = CAP  # generate() passes 1000 explicitly
        return _inf(*a, **k)
    m.t3.inference = _capped
    asr = IndicCTC(os.path.join(snapshot_download("sachinmallick/openflow-odia-asr-int8"), "or"), threads=2)
    import librosa
    rows = []
    for i, t in enumerate(TEXTS):
        t0 = time.time()
        with torch.inference_mode(): wav = m.generate(t, audio_prompt_path=REF)
        w = wav.squeeze().cpu().numpy().astype(np.float32); W.write(out / f"{i}.wav", m.sr, w)
        hyp = asr.text(librosa.resample(w, orig_sr=m.sr, target_sr=16000), beam=False)
        ref = t.replace("।", "").replace("?", "").replace(",", "").replace(" ", "")
        hy = hyp.replace(" ", "")
        fl, snr = noise(w, m.sr)
        rows.append(dict(sec=round(len(w) / m.sr, 1), floor=round(float(fl), 1), snr=round(float(snr)),
                         cer=round(lev(ref, hy) / max(1, len(ref)), 3), capped=len(w) / m.sr > CAP / 25 - 0.5, hyp=hyp))
        print(rows[-1], f"{time.time()-t0:.0f}s", flush=True)
    res = dict(ckpt=ck.name, time=time.strftime("%H:%M:%S"), cer=round(float(np.mean([r["cer"] for r in rows])), 3),
               floor=round(float(np.mean([r["floor"] for r in rows])), 1), snr=round(float(np.mean([r["snr"] for r in rows]))),
               capped=sum(r["capped"] for r in rows), rows=rows)
    res["ok"] = res["capped"] == 0 and res["floor"] < -45 and res["snr"] >= 30 and res["cer"] < 0.2
    with open(D / "eval/results.jsonl", "a", encoding="utf8") as f: f.write(json.dumps(res, ensure_ascii=False) + "\n")
    print("RESULT", {k: v for k, v in res.items() if k != "rows"}, flush=True)

if __name__ == "__main__": main(sys.argv[1])
