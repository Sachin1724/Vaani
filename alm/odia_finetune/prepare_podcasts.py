"""prepare_podcasts.py -- multi-speaker Odia podcasts -> clean single-speaker training clips.
data/podcasts/raw/<episode>.wav (16 kHz mono) -> data/podcasts/clips/*.wav (24 kHz) + data/manifest_podcast.json

1. pause-based segmentation (speaker turns / sentence ends fall on pauses) -> 2.5-11 s clips
2. Chatterbox VoiceEncoder embedding per clip, clustered per episode = who is speaking
3. male/female per speaker from median pitch
4. MIRA Odia ASR transcript per clip; drop music, English, garbled, overlapped clips
5. cap minutes per speaker so no voice dominates
ponytail: energy VAD + agglomerative clustering, no pyannote/demucs; upgrade if clip purity proves poor."""
import json, sys, os, re
from pathlib import Path
import numpy as np, librosa, soundfile as sf
from sklearn.cluster import AgglomerativeClustering
D = Path(__file__).resolve().parent; R = D.parents[2]
sys.path[:0] = [str(R), str(D)]
RAW, OUT = D / "data/podcasts/raw", D / os.environ.get("CLIPS", "data/podcasts/clips")
MIN_S, MAX_S, CAP_MIN = 2.5, 11.0, 25
MIN_SPK_MIN = float(os.environ.get("MIN_SPK_MIN", 2.0))  # minutes; hosts often talk < 2 min
MIN_CONF = float(os.environ.get("MIN_CONF", 0.0))  # ASR confidence floor: bad transcripts = bad labels
DIST = float(os.environ.get("DIST", 0.30))  # cosine distance merging clips into one speaker


def segments(w, sr):
    iv = librosa.effects.split(w, top_db=32, frame_length=1024, hop_length=256)
    out, cur = [], None
    for s, e in iv:
        if cur and (s - cur[1]) / sr < 0.35 and (e - cur[0]) / sr <= MAX_S:
            cur[1] = e  # short gap: same breath group
        else:
            if cur: out.append(cur)
            cur = [s, e]
    if cur: out.append(cur)
    return [(s, e) for s, e in out if MIN_S <= (e - s) / sr <= MAX_S]


def asr_conf(asr, audio):
    """text + mean top-softmax over non-blank frames (blank = the dominant argmax)."""
    from vaani.engine.indic_asr import features, ctc_greedy
    x = features(audio)[None].astype(np.float32)
    lg = np.asarray(asr.sess.run(None, {"audio_signal": x, "length": np.array([x.shape[2]], dtype=np.int64)})[0])[0] + asr.mask
    pr = np.exp(lg - lg.max(-1, keepdims=True)); pr /= pr.sum(-1, keepdims=True)
    am = pr.argmax(-1); blank = np.bincount(am).argmax(); sp = am != blank
    return ctc_greedy(am, asr.vocab).strip(), float(pr.max(-1)[sp].mean()) if sp.any() else 0.0


def odia_ratio(t):
    letters = [c for c in t if c.isalpha()]
    return sum("଀" <= c <= "୿" for c in letters) / max(1, len(letters))


def main():
    from chatterbox.models.voice_encoder import VoiceEncoder
    from safetensors.torch import load_file
    from vaani.engine.indic_asr import IndicCTC
    from huggingface_hub import snapshot_download
    ve = VoiceEncoder(); ve.load_state_dict(load_file(str(D / "model_odia_init/ve.safetensors"))); ve.eval()
    asr = IndicCTC(os.path.join(snapshot_download("sachinmallick/openflow-odia-asr-int8"), "or"), threads=4)
    OUT.mkdir(parents=True, exist_ok=True)
    items, report = [], []
    for ep in sorted(RAW.glob("*.wav")):
        w, sr = librosa.load(str(ep), sr=16000)
        segs = segments(w, sr)
        clips = [w[s:e] for s, e in segs]
        E = ve.embeds_from_wavs(clips, sample_rate=16000)
        E = E / np.linalg.norm(E, axis=1, keepdims=True)
        lab = AgglomerativeClustering(n_clusters=None, distance_threshold=DIST, metric="cosine", linkage="average").fit_predict(E)
        for k in np.unique(lab):
            idx = np.flatnonzero(lab == k); mins = sum(len(clips[i]) for i in idx) / sr / 60
            if mins < MIN_SPK_MIN: continue  # jingles, one-off voices, overlap fragments
            cen = E[idx].mean(0); cen /= np.linalg.norm(cen)
            idx = [i for i in idx if E[i] @ cen > 0.80]  # outliers = overlap / music / wrong cluster
            f0 = [np.nanmedian(librosa.yin(clips[i], fmin=60, fmax=400, sr=sr)) for i in idx[:40]]
            sex = "M" if np.median(f0) < 165 else "F"
            spk = f"pod_{ep.stem}_{k}_{sex}"
            kept = used = 0
            for i in sorted(idx, key=lambda i: -(E[i] @ cen)):  # most typical clips first
                if used / 60 >= CAP_MIN: break
                c = clips[i]; dur = len(c) / sr
                t, conf = asr_conf(asr, c)
                cps = len(t.replace(" ", "")) / dur
                if odia_ratio(t) < 0.9 or not 6 <= cps <= 22 or conf < MIN_CONF:  # music / English / garbled / unsure
                    continue
                p = OUT / f"{spk}_{i:05d}.wav"
                sf.write(p, librosa.resample(c, orig_sr=sr, target_sr=24000), 24000)
                items.append({"audio": str(p), "text": t, "voice": spk}); kept += 1; used += dur
            report.append(dict(speaker=spk, cluster_min=round(mins, 1), kept=kept, kept_min=round(used / 60, 1), f0=round(float(np.median(f0)))))
            print(report[-1], flush=True)
        print(f"EPISODE {ep.stem} done", flush=True)
    json.dump(items, open(D / "data/manifest_podcast.json", "w", encoding="utf8"), ensure_ascii=False)
    json.dump(report, open(D / "data/podcasts/speakers.json", "w"), indent=1)
    print("PODCAST DONE", len(items), "clips", round(sum(r["kept_min"] for r in report) / 60, 2), "h", len(report), "speakers", flush=True)


if __name__ == "__main__":
    main()
