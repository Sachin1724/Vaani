"""prepare_indicvoices.py -- IndicVoices Odia parquet shards -> many-speaker training clips with HUMAN transcripts.
data/indicvoices/odia/*.parquet -> data/indicvoices/clips/*.wav (24 kHz) + data/manifest_indic.json
Keeps Read/Extempore 2.5-11 s clips, caps minutes per speaker so hundreds of voices each get a little.
IndicVoices is CC-BY-4.0 (AI4Bharat) -- credit it if the model ships."""
import io, json, os, re, collections
from pathlib import Path
import numpy as np, librosa, soundfile as sf, pyarrow.parquet as pq
D = Path(__file__).resolve().parent
SRC, OUT = D / "data/indicvoices/odia", D / "data/indicvoices/clips"
SPK_MIN = float(os.environ.get("SPK_MIN", 3.0))
MAX_CLIPS = int(os.environ.get("MAX_CLIPS", 6000))


def odia_ratio(t):
    letters = [c for c in t if c.isalpha()]
    return sum("଀" <= c <= "୿" for c in letters) / max(1, len(letters))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    items, used = [], collections.defaultdict(float)
    shards = sorted(SRC.glob("*.parquet"))
    for sh in shards:
        t = pq.read_table(sh, columns=["audio_filepath", "text", "duration", "speaker_id", "scenario", "gender"]).to_pylist()
        for r in t:
            if len(items) >= MAX_CLIPS: break
            dur, txt = r["duration"], re.sub(r"\[[^\]]*\]|<[^>]*>", " ", r["text"] or "").strip()
            txt = re.sub(r"\s+", " ", txt)
            spk = f"iv_{r['speaker_id']}_{(r['gender'] or 'U')[0]}"
            if r["scenario"] == "Conversation" or not 2.5 <= dur <= 11 or used[spk] / 60 >= SPK_MIN: continue
            if odia_ratio(txt) < 0.9 or not 6 <= len(txt.replace(" ", "")) / dur <= 22: continue
            w, sr = sf.read(io.BytesIO(r["audio_filepath"]["bytes"]), dtype="float32")
            if w.ndim > 1: w = w.mean(1)
            if sr < 16000: continue  # telephone-band audio would teach muffled voices
            p = OUT / f"{spk}_{len(items):05d}.wav"
            sf.write(p, librosa.resample(w, orig_sr=sr, target_sr=24000), 24000)
            items.append({"audio": str(p), "text": txt, "voice": spk}); used[spk] += dur
        print(f"SHARD {sh.stem} done clips={len(items)} speakers={len(used)}", flush=True)
    json.dump(items, open(D / "data/manifest_indic.json", "w", encoding="utf8"), ensure_ascii=False)
    m = sum(k.endswith("_M") for k in used)
    print(f"INDIC DONE {len(items)} clips {sum(used.values()) / 3600:.2f} h {len(used)} speakers ({m} M, {len(used) - m} F)", flush=True)


if __name__ == "__main__":
    main()
