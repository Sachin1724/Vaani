"""Prepare Captain's 48 Sambalpuri recordings for Chatterbox T3 LoRA fine-tuning.
Resamples to 24 kHz mono without stripping natural breaths/micro-prosody, transcribes with
Vaani's IndicCTC Odia ASR, and writes data/manifest_captain.json."""
import json
import os
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

D = Path(__file__).resolve().parent
R = D.parents[2]
sys.path[:0] = [str(R), str(D)]

SRC = R / "vaani" / "data" / "sambalpuri_captain"
OUT_WAV = D / "data" / "captain_24k"
OUT_MANIFEST = D / "data" / "manifest_captain.json"


def asr_conf(asr, audio_16k: np.ndarray) -> tuple[str, float]:
    from vaani.engine.indic_asr import ctc_greedy, features
    x = features(audio_16k)[None].astype(np.float32)
    lg = np.asarray(asr.sess.run(None, {"audio_signal": x, "length": np.array([x.shape[2]], dtype=np.int64)})[0])[0] + asr.mask
    pr = np.exp(lg - lg.max(-1, keepdims=True))
    pr /= pr.sum(-1, keepdims=True)
    am = pr.argmax(-1)
    blank = int(np.bincount(am).argmax())
    sp = am != blank
    return ctc_greedy(am, asr.vocab).strip(), float(pr.max(-1)[sp].mean()) if sp.any() else 0.0


def main():
    from huggingface_hub import snapshot_download
    from vaani.engine.indic_asr import IndicCTC

    asr = IndicCTC(os.path.join(snapshot_download("sachinmallick/openflow-odia-asr-int8"), "or"), threads=4)
    OUT_WAV.mkdir(parents=True, exist_ok=True)
    items = []
    for p in sorted(SRC.glob("*.wav")):
        w16, _ = librosa.load(str(p), sr=16000, mono=True)
        text, conf = asr_conf(asr, w16)
        if not text or conf < 0.40:
            print(f"SKIP {p.name}: conf={conf:.2f} text={text!r}")
            continue
        w24, _ = librosa.load(str(p), sr=24000, mono=True)
        peak = float(np.max(np.abs(w24)))
        if peak > 0.92:
            w24 = w24 / peak * 0.90
        dst = OUT_WAV / f"{p.stem}.wav"
        sf.write(dst, w24.astype(np.float32), 24000)
        items.append({"audio": str(dst), "text": text, "conf": round(conf, 3), "dur": round(len(w24) / 24000, 2)})
        print(f"OK   {p.name} ({items[-1]['dur']}s, conf={conf:.2f}): {text}")

    OUT_MANIFEST.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(items)} items -> {OUT_MANIFEST}")


if __name__ == "__main__":
    main()
