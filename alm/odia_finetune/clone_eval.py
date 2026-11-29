"""clone_eval.py <ckpt> [ckpt ...] -- the product goal: clone ANY voice from a short sample and read an Odia PARAGRAPH.
For each reference voice: speak a paragraph through ChatterboxEngine (same code path the app uses), then score
  sim_ref  - speaker similarity, output vs the reference voice (higher = better clone)
  sim_trn  - similarity to the nearest training speaker (or_F / or_M centroid)
  collapse - sim_trn > sim_ref: the fine-tune is pulling every voice toward its 2 training speakers
  cer      - ASR round-trip character error rate on the whole paragraph
Similarity uses Chatterbox's own VoiceEncoder (already local). Caveat: that is also the encoder that conditions
generation, so absolute sim_ref is optimistic; compare checkpoints against each other, not against a fixed bar.
Appends to eval/clone_results.jsonl, keeps wavs in eval/clone/<ckpt>/."""
import sys, json, os, random, time
from pathlib import Path
import numpy as np, librosa, soundfile as sf
D = Path(__file__).resolve().parent; R = D.parents[2]
sys.path[:0] = [str(R), str(D)]
from auto_eval import lev  # noqa: E402

REFS = ["vaani/models/smita_mohanty_pure_female_speech.wav", "vaani/models/female_voice_reference.wav",
        "vaani/scratch/odia_segment_30s.wav", "vaani/scratch/segment_hi_30s.wav", "vaani/scratch/segment_60s.wav"]
PARA = ("ନମସ୍କାର, ମୁଁ ମୀରା। ଆଜି ଆମେ ଓଡ଼ିଶାର ପାଗ ବିଷୟରେ କଥା ହେବା। ସକାଳୁ ଆକାଶ ମେଘୁଆ ଥିଲା, କିନ୍ତୁ ଦିନ ବେଳକୁ ଖରା ହେଲା। "
        "ଆପଣ ବାହାରକୁ ଯିବା ଆଗରୁ ଛତା ନେଇଯାଆନ୍ତୁ। ଧନ୍ୟବାଦ।")


def emb(ve, w, sr):
    w16 = librosa.resample(w.astype(np.float32), orig_sr=sr, target_sr=16000) if sr != 16000 else w.astype(np.float32)
    e = ve.embeds_from_wavs([w16], sample_rate=16000)[0]
    return e / np.linalg.norm(e)


def main(cks):
    from vaani.alm.chatterbox_engine import ChatterboxEngine
    from vaani.engine.indic_asr import IndicCTC
    from huggingface_hub import snapshot_download
    asr = IndicCTC(os.path.join(snapshot_download("sachinmallick/openflow-odia-asr-int8"), "or"), threads=2)
    refdir = D / "eval/clone_refs"; refdir.mkdir(parents=True, exist_ok=True)
    refs = []
    for r in REFS:  # 10 s slice: what a user would record when enrolling
        w, sr = librosa.load(str(R / r), sr=24000, offset=2.0, duration=10.0)
        p = refdir / (Path(r).stem + ".wav"); sf.write(p, w, sr); refs.append(p)
    for ck in cks:
        ChatterboxEngine._best_odia_ckpt = lambda self, ck=ck: Path(ck)
        eng = ChatterboxEngine(); ve = eng.model.ve
        man = json.load(open(D / "data/manifest.json", encoding="utf8")); random.seed(0)
        cent = {}
        for spk in ("or_F", "or_M"):
            es = [emb(ve, *librosa.load(str(D / "data/wavs" / Path(x["audio"]).name), sr=16000))
                  for x in random.sample([x for x in man if x["voice"] == spk], 20)]
            c = np.mean(es, 0); cent[spk] = c / np.linalg.norm(c)
        out = D / "eval/clone" / Path(ck).stem; out.mkdir(parents=True, exist_ok=True)
        rows = []
        for ref in refs:
            t0 = time.time()
            w, sr, rtf = eng.synthesize(PARA, audio_prompt_path=str(ref))
            sf.write(out / ref.name, w, sr)
            e, er = emb(ve, w, sr), emb(ve, *librosa.load(str(ref), sr=16000))
            sim_ref = float(e @ er); sims = {k: float(e @ v) for k, v in cent.items()}
            hyp = asr.text(librosa.resample(w, orig_sr=sr, target_sr=16000), beam=False)
            strip = lambda s: "".join(ch for ch in s if ch.isalnum() or "଀" <= ch <= "୿")
            row = dict(ref=ref.stem, sec=round(len(w) / sr, 1), rtf=round(rtf, 2), sim_ref=round(sim_ref, 3),
                       sim_trn=round(max(sims.values()), 3), nearest=max(sims, key=sims.get),
                       ref_to_trn=round(max(float(er @ v) for v in cent.values()), 3),
                       collapse=max(sims.values()) > sim_ref, cer=round(lev(strip(PARA), strip(hyp)) / len(strip(PARA)), 3))
            rows.append(row); print(row, f"{time.time() - t0:.0f}s", flush=True)
        res = dict(ckpt=Path(ck).name, time=time.strftime("%H:%M:%S"), rows=rows,
                   sim_ref=round(float(np.mean([r["sim_ref"] for r in rows])), 3),
                   collapse=sum(r["collapse"] for r in rows), cer=round(float(np.mean([r["cer"] for r in rows])), 3))
        with open(D / "eval/clone_results.jsonl", "a", encoding="utf8") as f: f.write(json.dumps(res, ensure_ascii=False) + "\n")
        print("CLONE", {k: v for k, v in res.items() if k != "rows"}, flush=True)
        del eng; import torch; torch.cuda.empty_cache()


if __name__ == "__main__":
    main(sys.argv[1:])
