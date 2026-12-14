"""WER of the shipped small-in vs the clean-data retrain (train_whisper_clean.py) on held-out Svarah.

    python -m vaani.compare_small_in [--n 200]

Eval clips are speaker-disjoint from training (eval.jsonl). Writes compare_small_in_results.md next to this file.
Run it after training: it needs the GPU the trainer is using.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = {"small-in (shipped, podcasts + Svarah)": ROOT / "models" / "whisper_small_in_ct2",
          "clean (Svarah only)": ROOT / "models" / "whisper_small_clean_ct2"}


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", t.lower())).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    n = ap.parse_args().n
    import jiwer
    import soundfile as sf
    from faster_whisper import WhisperModel
    rows = [json.loads(l) for l in open(ROOT / "data" / "indian_asr" / "eval.jsonl", encoding="utf-8") if l.strip()][:n]
    out = ["# small-in vs clean-data retrain", "", f"{len(rows)} held-out Svarah clips (speaker-disjoint), WER after lowercase + punctuation strip.", "",
           "| Model | WER | Clips |", "|---|---|---|"]
    for name, path in MODELS.items():
        if not path.exists():
            out.append(f"| {name} | model not found | 0 |")
            continue
        model = WhisperModel(str(path), device="cuda", compute_type="float16")
        refs, hyps = [], []
        for r in rows:
            audio, _ = sf.read(r["wav"], dtype="float32")
            segs, _ = model.transcribe(audio, language="en", beam_size=1, temperature=0.0, condition_on_previous_text=False)
            refs.append(norm(r["text"]))
            hyps.append(norm(" ".join(s.text for s in segs)))
        keep = [i for i, t in enumerate(refs) if t]
        wer = jiwer.wer([refs[i] for i in keep], [hyps[i] for i in keep])
        out.append(f"| {name} | {100 * wer:.2f}% | {len(keep)} |")
        print(out[-1], flush=True)
        del model
    (ROOT / "compare_small_in_results.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
