"""clone_score.py [--refs] <system> [system ...] -- score eval/clone/<system>/*.wav with a NEUTRAL speaker model.
clone_eval.py scores with Chatterbox's own VoiceEncoder, which flatters Chatterbox. This uses ERes2Net (3D-Speaker),
which neither system was conditioned on, so Mira checkpoints and OmniVoice can be compared fairly.
  sim - ERes2Net cosine, output vs the 10 s reference      cer - IndicCTC round-trip character error rate
--refs also writes eval/clone_refs/ref_text.json (ASR transcripts of the references, used by omni_gen.py)."""
import sys, json, os
from pathlib import Path
import numpy as np, librosa
D = Path(__file__).resolve().parent; R = D.parents[2]
sys.path[:0] = [str(R), str(D)]
from auto_eval import lev  # noqa: E402
from clone_eval import PARA  # noqa: E402

strip = lambda s: "".join(ch for ch in s if ch.isalnum() or "଀" <= ch <= "୿")


def main(args):
    from vaani.engine.enrollment import VoiceEnrollmentManager
    from vaani.engine.indic_asr import IndicCTC
    from huggingface_hub import snapshot_download
    asr = IndicCTC(os.path.join(snapshot_download("sachinmallick/openflow-odia-asr-int8"), "or"), threads=2)
    spk = VoiceEnrollmentManager()
    load = lambda p: librosa.load(str(p), sr=16000)[0]

    def emb(w):
        e = spk.extract_speaker_embedding(w); return e / np.linalg.norm(e)

    refs = sorted((D / "eval/clone_refs").glob("*.wav"))
    if args and args[0] == "--refs":
        args = args[1:]
        txt = {r.stem: asr.text(load(r), beam=False) for r in refs}
        json.dump(txt, open(D / "eval/clone_refs/ref_text.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
    remb = {r.stem: emb(load(r)) for r in refs}
    for sysname in args:
        rows = []
        for r in refs:
            p = D / "eval/clone" / sysname / r.name
            if not p.exists(): continue
            w = load(p)
            rows.append(dict(ref=r.stem, sim=round(float(emb(w) @ remb[r.stem]), 3),
                             cer=round(lev(strip(PARA), strip(asr.text(w, beam=False))) / len(strip(PARA)), 3)))
        for x in rows: print(sysname, x)
        print("SCORE", sysname, dict(n=len(rows), sim=round(float(np.mean([x["sim"] for x in rows])), 3),
                                     cer=round(float(np.mean([x["cer"] for x in rows])), 3)), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
