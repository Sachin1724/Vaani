"""Hindi sanity gate: Whisper small-in (language='hi') WER vs IndicConformer-600M pseudo-references.

Usage:
    python vaani/calibrate_hindi.py
"""
import re
import sys
from pathlib import Path

import jiwer
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from vaani.config import load_config
from vaani.engine import hardware, model_manager
from vaani.engine.transcriber import _boost

PROBE_MD = Path("vaani/train/probe_600m_results.md")
OUT_MD = Path("vaani/calibrate_hindi_results.md")
CLIPS = [
    ("hi_clip_1.wav", Path("vaani/data/podcasts/hi_clip_1.wav")),
    ("hi_clip_2.wav", Path("vaani/data/podcasts/hi_clip_2.wav")),
]


def parse_pseudo_refs(md_path: Path) -> dict:
    text = md_path.read_text(encoding="utf-8")
    refs = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^##\s+`?(.+?)`?\s*$", line.strip())
        if m:
            current = Path(m.group(1).replace("\\", "/")).name
            continue
        if current and line.strip().startswith("- **hi**"):
            # Format: - **hi** (Devanagari): <transcript>
            _, _, val = line.partition(":")
            refs[current] = val.strip()
    return refs


def normalize_punct(s: str) -> str:
    # Strip Devanagari danda/double-danda and ASCII punctuation for punctuation-free WER comparison
    s = re.sub(r"[।॥.,?!;:\"'()\[\]\-–—]", " ", s)
    return " ".join(s.split())


def main() -> int:
    refs = parse_pseudo_refs(PROBE_MD)
    cfg = load_config()
    rt = hardware.resolve(cfg)
    device = "cpu" if rt["device"] == "npu" else rt["device"]
    compute_type = rt["compute_type"] if device == "cuda" else "int8"

    small_in = model_manager.cached_path("small-in")
    if not small_in:
        raise RuntimeError("small-in model not cached on disk")
    model = WhisperModel(small_in, device=device, compute_type=compute_type, cpu_threads=4)

    rows = []
    for name, wav_path in CLIPS:
        pseudo_ref = refs.get(name, "")
        if not pseudo_ref:
            raise RuntimeError(f"Missing IndicConformer-600M pseudo-reference for {name} in {PROBE_MD}")
        audio = _boost(decode_audio(str(wav_path), sampling_rate=16000))
        segs, _ = model.transcribe(
            audio,
            language="hi",
            task="transcribe",
            beam_size=1 if device == "cpu" else 4,
            temperature=0.0,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500, threshold=0.45),
            condition_on_previous_text=False,
            repetition_penalty=1.1,
            initial_prompt="हिंदी भाषा डिक्टेशन। शुद्ध देवनागरी लिपि या रोमन में लिखें।",
        )
        hyp = " ".join(s.text.strip() for s in segs).strip()
        raw_wer = float(jiwer.wer(pseudo_ref, hyp))
        norm_wer = float(jiwer.wer(normalize_punct(pseudo_ref), normalize_punct(hyp)))
        rows.append((name, pseudo_ref, hyp, raw_wer, norm_wer))
        print(f"{name}: raw_WER={raw_wer:.4f} ({raw_wer*100:.1f}%) | punct_norm_WER={norm_wer:.4f} ({norm_wer*100:.1f}%)")

    overall_raw = float(jiwer.wer([r[1] for r in rows], [r[2] for r in rows]))
    overall_norm = float(jiwer.wer([normalize_punct(r[1]) for r in rows], [normalize_punct(r[2]) for r in rows]))
    print(f"Overall pseudo-WER: raw={overall_raw:.4f} ({overall_raw*100:.1f}%) | punct_norm={overall_norm:.4f} ({overall_norm*100:.1f}%)")

    lines = [
        "# Hindi Sanity Gate (`small-in` vs IndicConformer-600M Pseudo-Reference)",
        "",
        "> **PSEUDO-REFERENCE NOTICE:** The reference texts below come from AI4Bharat **IndicConformer-600M** CTC output stored in `vaani/train/probe_600m_results.md`. They are a **PSEUDO-reference (automatic CTC output), NOT human ground truth** — IndicConformer-600M CTC has its own omissions/spelling artifacts and no punctuation.",
        "",
        "## Summary WER",
        "",
        "| Clip | Raw WER vs Pseudo-Ref | Punct-Normalized WER vs Pseudo-Ref |",
        "|---|---:|---:|",
    ]
    for name, _, _, raw_w, norm_w in rows:
        lines.append(f"| `{name}` | {raw_w*100:.1f}% ({raw_w:.4f}) | {norm_w*100:.1f}% ({norm_w:.4f}) |")
    lines.append(f"| **Overall (2 clips)** | **{overall_raw*100:.1f}% ({overall_raw:.4f})** | **{overall_norm*100:.1f}% ({overall_norm:.4f})** |")

    lines.extend(["", "## Side-by-Side Transcripts"])
    for name, ref, hyp, raw_w, norm_w in rows:
        lines.extend([
            "",
            f"### `{name}` (Raw WER: {raw_w*100:.1f}%, Punct-Normalized WER: {norm_w*100:.1f}%)",
            "",
            "| Source | Transcript |",
            "|---|---|",
            f"| **PSEUDO-reference** (IndicConformer-600M, NOT ground truth) | {ref} |",
            f"| **Hypothesis** (Whisper `small-in`, `language='hi'`) | {hyp} |",
        ])

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
