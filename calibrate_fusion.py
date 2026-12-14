"""Calibrate Odia-English fusion constants (MIN_SOUND, MIN_PROB, MIN_DUR, SLACK) in vaani/engine/odia_mix.py.

Usage (from C:/Users/sachi/Music/rea/vaani or C:/Users/sachi/Music/rea):
    PYTHONPATH=C:/Users/sachi/Music/rea PYTHONIOENCODING=utf8 python calibrate_fusion.py
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

from vaani.engine import model_manager, odia_mix
from vaani.engine.indic_asr import WordLM

ROOT = Path(__file__).resolve().parent
CODEMIX_DIR = ROOT / "data" / "codemix_out"
PODCAST_CLIPS = [
    ROOT / "data" / "podcasts" / "odia_clip_1.wav",
    ROOT / "data" / "podcasts" / "odia_clip_2.wav",
]
CACHE_PATH = ROOT / "data" / "fusion_cache.json"
RESULTS_PATH = ROOT / "calibrate_fusion_results.md"

BASELINE = (0.7, 0.05, 0.15, 0.15)
GRID_MIN_SOUND = [round(0.5 + 0.05 * i, 2) for i in range(9)]  # 0.50..0.90 step 0.05
GRID_MIN_PROB = [0.0, 0.02, 0.05, 0.1, 0.2]
GRID_MIN_DUR = [0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.25, 0.30]
GRID_SLACK = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40]

LATIN_RE = re.compile(r"[A-Za-z]+")


def latin_tokens(text: str) -> list:
    return [t.lower() for t in LATIN_RE.findall(text)]


def build_cache() -> dict:
    from faster_whisper import WhisperModel
    from faster_whisper.audio import decode_audio
    from vaani.config import load_config
    from vaani.engine import hardware
    from vaani.engine.indic_asr import IndicCTC
    from vaani.engine.transcriber import _boost, _whisper_args

    odia_dir = model_manager.cached_path("odia")
    small_in_dir = model_manager.cached_path("small-in")
    if not odia_dir or not small_in_dir:
        raise RuntimeError(f"Missing cached models: odia={odia_dir}, small-in={small_in_dir}")

    cfg = load_config()
    rt = hardware.resolve(cfg)
    device = "cpu" if rt["device"] == "npu" else rt["device"]
    compute_type = rt["compute_type"] if device == "cuda" else "int8"

    print(f"Loading IndicCTC ({odia_dir}) and Whisper small-in ({small_in_dir}, {device}/{compute_type})...")
    ctc = IndicCTC(os.path.join(odia_dir, "or"), threads=4)
    whisper = WhisperModel(small_in_dir, device=device, compute_type=compute_type, cpu_threads=4)
    w_args = _whisper_args("en-in")
    prompt = "Indian English dictation with standard punctuation, capitalization, and accurate terminology."

    def infer_clip(wav_path: Path):
        audio = _boost(decode_audio(str(wav_path), sampling_rate=16000))
        ctc_words = [[w, float(a), float(b)] for w, a, b in ctc.words_timed(audio)]
        segs, _ = whisper.transcribe(
            audio,
            beam_size=1,
            temperature=0.0,
            **w_args,
            vad_filter=False,
            condition_on_previous_text=False,
            word_timestamps=True,
            initial_prompt=prompt,
        )
        en_words = [
            [w.word, float(w.start), float(w.end), float(w.probability)]
            for s in segs
            for w in (s.words or [])
        ]
        return ctc_words, en_words

    codemix = []
    wavs = sorted(CODEMIX_DIR.glob("sent_*.wav"))
    if len(wavs) != 30:
        raise RuntimeError(f"Expected 30 codemix wavs in {CODEMIX_DIR}, found {len(wavs)}")

    for wav in wavs:
        txt = wav.with_suffix(".txt")
        gold_text = txt.read_text(encoding="utf-8").strip()
        gold_en = latin_tokens(gold_text)
        ctc_words, en_words = infer_clip(wav)
        codemix.append({
            "id": wav.stem,
            "wav": str(wav.relative_to(ROOT)).replace("\\", "/"),
            "txt": str(txt.relative_to(ROOT)).replace("\\", "/"),
            "gold_text": gold_text,
            "gold_en": gold_en,
            "ctc_words": ctc_words,
            "en_words": en_words,
        })
        print(f"  cached {wav.stem}: {len(ctc_words)} CTC words, {len(en_words)} Whisper words")

    podcasts = []
    for wav in PODCAST_CLIPS:
        ctc_words, en_words = infer_clip(wav)
        podcasts.append({
            "id": wav.stem,
            "wav": str(wav.relative_to(ROOT)).replace("\\", "/"),
            "ctc_words": ctc_words,
            "en_words": en_words,
        })
        print(f"  cached {wav.stem}: {len(ctc_words)} CTC words, {len(en_words)} Whisper words")

    cache = {"codemix": codemix, "podcasts": podcasts}
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved cache to {CACHE_PATH}")
    return cache


def load_cache(rebuild: bool = False) -> dict:
    if not rebuild and CACHE_PATH.exists():
        print(f"Loading existing cache from {CACHE_PATH}")
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    else:
        data = build_cache()
    for group in ("codemix", "podcasts"):
        for item in data[group]:
            item["ctc_words"] = [tuple(x) for x in item["ctc_words"]]
            item["en_words"] = [tuple(x) for x in item["en_words"]]
    return data


def load_odia_lm():
    odia_dir = model_manager.cached_path("odia")
    if not odia_dir:
        return None
    lm_path = os.path.join(odia_dir, "or", "lm.npz")
    return WordLM(lm_path) if os.path.exists(lm_path) else None


def set_params(params):
    odia_mix.MIN_SOUND, odia_mix.MIN_PROB, odia_mix.MIN_DUR, odia_mix.SLACK = params


def score_clips(clips, lm, params, collect_details: bool = False) -> dict:
    set_params(params)
    tp = fp = fn = 0
    details = []
    for c in clips:
        text, _ = odia_mix.mixed_words(c["ctc_words"], c["en_words"], lm)
        out_toks = latin_tokens(text)
        out_set = set(out_toks)
        gold_set = set(c["gold_en"])
        c_tp = len(gold_set & out_set)
        c_fn = len(gold_set - out_set)
        fp_toks = [t for t in out_toks if t not in gold_set]
        c_fp = len(fp_toks)
        tp += c_tp
        fp += c_fp
        fn += c_fn
        if collect_details:
            details.append({
                "id": c["id"],
                "gold_en": c["gold_en"],
                "out_en": out_toks,
                "false_swaps": fp_toks,
                "missed": sorted(gold_set - out_set),
                "text": text,
            })
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "details": details,
    }


def podcast_swaps(podcasts, lm, params) -> list:
    set_params(params)
    rows = []
    for p in podcasts:
        text, _ = odia_mix.mixed_words(p["ctc_words"], p["en_words"], lm)
        raw_swaps = LATIN_RE.findall(text)
        # Also record lookup-only baseline (en_words=[]) to see which swaps came from Whisper fusion vs table
        table_text, _ = odia_mix.mixed_words(p["ctc_words"], [], lm)
        table_swaps = LATIN_RE.findall(table_text)
        rows.append({
            "id": p["id"],
            "count": len(raw_swaps),
            "swaps": raw_swaps,
            "table_count": len(table_swaps),
            "table_swaps": table_swaps,
            "text": text,
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild-cache", action="store_true")
    args = parser.parse_args()

    cache = load_cache(rebuild=args.rebuild_cache)
    lm = load_odia_lm()
    print(f"Odia WordLM loaded: {lm is not None}")

    codemix = cache["codemix"]
    podcasts = cache["podcasts"]
    held_out = [c for i, c in enumerate(codemix) if i % 3 == 2]
    tune = [c for i, c in enumerate(codemix) if i % 3 != 2]
    print(f"Split: {len(tune)} tune clips, {len(held_out)} held-out clips ({[c['id'] for c in held_out]})")

    base_tune = score_clips(tune, lm, BASELINE, collect_details=True)
    base_held = score_clips(held_out, lm, BASELINE, collect_details=True)
    print(
        f"Baseline {BASELINE}: "
        f"tune P={base_tune['precision']*100:.1f}% R={base_tune['recall']*100:.1f}% F1={base_tune['f1']*100:.1f}% FP={base_tune['fp']} | "
        f"held P={base_held['precision']*100:.1f}% R={base_held['recall']*100:.1f}% F1={base_held['f1']*100:.1f}% FP={base_held['fp']}"
    )

    t0 = time.perf_counter()
    candidates = []
    for ms in GRID_MIN_SOUND:
        for mp in GRID_MIN_PROB:
            for md in GRID_MIN_DUR:
                for sl in GRID_SLACK:
                    params = (ms, mp, md, sl)
                    res = score_clips(tune, lm, params, collect_details=False)
                    if res["fp"] <= base_tune["fp"]:
                        dist = abs(ms - BASELINE[0]) + abs(mp - BASELINE[1]) + abs(md - BASELINE[2]) + abs(sl - BASELINE[3])
                        candidates.append((res["f1"], -res["fp"], -dist, params, res))

    elapsed = time.perf_counter() - t0
    total_pts = len(GRID_MIN_SOUND) * len(GRID_MIN_PROB) * len(GRID_MIN_DUR) * len(GRID_SLACK)
    print(f"Grid search: {total_pts} points evaluated in {elapsed:.1f}s ({len(candidates)} within baseline FP <= {base_tune['fp']})")

    candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    best_params = candidates[0][3]
    best_tune = score_clips(tune, lm, best_params, collect_details=True)
    best_held = score_clips(held_out, lm, best_params, collect_details=True)

    print(
        f"Best {best_params}: "
        f"tune P={best_tune['precision']*100:.1f}% R={best_tune['recall']*100:.1f}% F1={best_tune['f1']*100:.1f}% FP={best_tune['fp']} | "
        f"held P={best_held['precision']*100:.1f}% R={best_held['recall']*100:.1f}% F1={best_held['f1']*100:.1f}% FP={best_held['fp']}"
    )

    held_f1_gain_pts = (best_held["f1"] - base_held["f1"]) * 100.0
    go = held_f1_gain_pts >= 3.0 and best_held["fp"] <= base_held["fp"]
    verdict = (
        f"UPDATE CONSTANTS to {best_params}"
        if go
        else "keep current constants"
    )
    print(f"Held-out F1 delta: {held_f1_gain_pts:+.2f} pts, FP: {base_held['fp']} -> {best_held['fp']} => {verdict}")

    base_pod = podcast_swaps(podcasts, lm, BASELINE)
    best_pod = podcast_swaps(podcasts, lm, best_params)
    for label, rows in (("Baseline", base_pod), ("Best", best_pod)):
        print(f"Podcast swaps ({label}):")
        for r in rows:
            print(f"  {r['id']}: {r['count']} total swaps (table-only: {r['table_count']}): {r['swaps']}")

    # Top 5 distinct (f1, fp) configurations on tune for context
    top_rows = candidates[:10]

    # Write markdown report
    lines = [
        "# Odia-English Fusion Calibration Results",
        "",
        f"Evaluated `odia_mix.mixed_words()` on 30 TTS code-mixed Odia-English clips (`data/codemix_out/sent_01..30`) "
        f"split 20 tune / 10 held-out (every 3rd clip held out: `sent_03, 06, ..., 30`), plus 2 real Odia podcast clips "
        f"(`odia_clip_1.wav`, `odia_clip_2.wav`) for false-swap inspection.",
        "",
        "## Constants",
        "",
        "| Setting | `MIN_SOUND` | `MIN_PROB` | `MIN_DUR` | `SLACK` |",
        "|---|---:|---:|---:|---:|",
        f"| **Baseline (current)** | {BASELINE[0]} | {BASELINE[1]} | {BASELINE[2]} | {BASELINE[3]} |",
        f"| **Best on tune** | {best_params[0]} | {best_params[1]} | {best_params[2]} | {best_params[3]} |",
        "",
        "## Tune & Held-Out Scores (English Word Precision / Recall / F1 & False Swaps)",
        "",
        "| Split | Config | TP / Gold | False Swaps | Precision | Recall | F1 |",
        "|---|---|---:|---:|---:|---:|---:|",
        f"| Tune (20 clips) | Baseline {BASELINE} | {base_tune['tp']} / {base_tune['tp']+base_tune['fn']} | {base_tune['fp']} | {base_tune['precision']*100:.1f}% | {base_tune['recall']*100:.1f}% | {base_tune['f1']*100:.1f}% |",
        f"| Tune (20 clips) | Best {best_params} | {best_tune['tp']} / {best_tune['tp']+best_tune['fn']} | {best_tune['fp']} | {best_tune['precision']*100:.1f}% | {best_tune['recall']*100:.1f}% | {best_tune['f1']*100:.1f}% |",
        f"| Held-out (10 clips) | Baseline {BASELINE} | {base_held['tp']} / {base_held['tp']+base_held['fn']} | {base_held['fp']} | {base_held['precision']*100:.1f}% | {base_held['recall']*100:.1f}% | {base_held['f1']*100:.1f}% |",
        f"| Held-out (10 clips) | Best {best_params} | {best_held['tp']} / {best_held['tp']+best_held['fn']} | {best_held['fp']} | {best_held['precision']*100:.1f}% | {best_held['recall']*100:.1f}% | {best_held['f1']*100:.1f}% |",
        "",
        f"Held-out F1 delta: **{held_f1_gain_pts:+.2f} pts** (go threshold: >= +3.00 pts with held-out false swaps <= {base_held['fp']}).",
        "",
        "## Top Tune Grid Points",
        "",
        "| Rank | `(MIN_SOUND, MIN_PROB, MIN_DUR, SLACK)` | Tune F1 | Tune FP |",
        "|---:|---|---:|---:|",
    ]
    for idx, (f1, neg_fp, _, p, _) in enumerate(top_rows, 1):
        lines.append(f"| {idx} | `{p}` | {f1*100:.1f}% | {-neg_fp} |")

    lines.extend([
        "",
        "## Held-Out Per-Clip Breakdown",
        "",
        "| Clip | Gold EN | Baseline Out (False Swaps) | Best Out (False Swaps) |",
        "|---|---|---|---|",
    ])
    for bd, gd in zip(base_held["details"], best_held["details"]):
        lines.append(
            f"| `{bd['id']}` | {', '.join(bd['gold_en'])} | "
            f"{', '.join(bd['out_en']) or '(none)'} ({', '.join(bd['false_swaps']) or '0'}) | "
            f"{', '.join(gd['out_en']) or '(none)'} ({', '.join(gd['false_swaps']) or '0'}) |"
        )

    lines.extend([
        "",
        "## Real Odia Podcast False-Swap Check (`odia_clip_1`, `odia_clip_2`)",
        "",
        "| Clip | Config | Total EN Swaps | Table-Only Swaps | Swap List (in output order) |",
        "|---|---|---:|---:|---|",
    ])
    for b_row, g_row in zip(base_pod, best_pod):
        lines.append(
            f"| `{b_row['id']}` | Baseline {BASELINE} | {b_row['count']} | {b_row['table_count']} | "
            f"{', '.join(b_row['swaps']) or '(none)'} |"
        )
        lines.append(
            f"| `{g_row['id']}` | Best {best_params} | {g_row['count']} | {g_row['table_count']} | "
            f"{', '.join(g_row['swaps']) or '(none)'} |"
        )

    lines.extend([
        "",
        "## Recommendation",
        "",
    ])
    if go:
        lines.extend([
            f"Update `MIN_SOUND, MIN_PROB, MIN_DUR, SLACK` in `vaani/engine/odia_mix.py` from `{BASELINE}` to `{best_params}`.",
            f"Held-out English-word F1 improved by {held_f1_gain_pts:+.2f} percentage points ({base_held['f1']*100:.1f}% -> {best_held['f1']*100:.1f}%) with false swaps {base_held['fp']} -> {best_held['fp']}.",
            "Verify the real podcast swap lists above contain no objectionable new false swaps before shipping.",
        ])
    else:
        lines.extend([
            f"keep current constants `{BASELINE}`.",
            f"Best tune candidate `{best_params}` changed held-out F1 by {held_f1_gain_pts:+.2f} percentage points ({base_held['f1']*100:.1f}% -> {best_held['f1']*100:.1f}%) with false swaps {base_held['fp']} -> {best_held['fp']}, failing the >= +3.0 pt & no-extra-FP gate.",
            "Keep the existing thresholds in `vaani/engine/odia_mix.py` and focus future gains on CTC/lookup coverage for missed English words.",
        ])

    RESULTS_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {RESULTS_PATH}")


if __name__ == "__main__":
    main()
