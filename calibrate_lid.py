"""Calibrate and evaluate 3-way language ID (lid3.pick vs LogisticRegression) with leave-one-source-out.

Usage:
    python vaani/calibrate_lid.py [--eval-only]
"""
import argparse
import csv
import glob
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import List, Tuple

import numpy as np

from vaani.engine import lid3

SR = 16000
LABELS = ["or", "hi", "en"]
CSV_PATH = Path("vaani/lid_features.csv")
MD_PATH = Path("vaani/calibrate_lid_results.md")


def _slice_clip(path: str, lang: str, source: str, win_s: float = 3.0) -> List[dict]:
    from faster_whisper.audio import decode_audio
    audio = decode_audio(path, sampling_rate=SR)
    win = int(round(win_s * SR))
    rows = []
    n = len(audio) // win
    for i in range(n):
        seg = audio[i * win:(i + 1) * win]
        if len(seg) >= int(3.0 * SR):
            rows.append({
                "audio": seg,
                "true_lang": lang,
                "source": source,
                "clip": os.path.basename(path),
                "start_s": i * win_s,
                "end_s": (i + 1) * win_s,
                "dur_s": len(seg) / SR,
            })
    return rows


def _collect_wavs(pattern: str, lang: str, source: str, max_files: int = None) -> List[dict]:
    from faster_whisper.audio import decode_audio
    files = sorted(glob.glob(pattern))
    rows = []
    for path in files:
        if max_files is not None and len(rows) >= max_files:
            break
        try:
            audio = decode_audio(path, sampling_rate=SR)
        except Exception:
            continue
        dur = len(audio) / SR
        if dur < 3.0:
            continue
        if dur > 6.0:
            audio = audio[:int(6.0 * SR)]
            dur = len(audio) / SR
        rows.append({
            "audio": audio,
            "true_lang": lang,
            "source": source,
            "clip": os.path.basename(path),
            "start_s": 0.0,
            "end_s": dur,
            "dur_s": dur,
        })
    return rows


def build_dataset() -> List[dict]:
    windows: List[dict] = []
    # Odia
    windows.extend(_collect_wavs("vaani/data/OdiaTTS_Data/*.wav", "or", "odiatts", max_files=60))
    windows.extend(_slice_clip("vaani/data/podcasts/odia_clip_1.wav", "or", "odia_clip_1", win_s=3.0))
    windows.extend(_slice_clip("vaani/data/podcasts/odia_clip_2.wav", "or", "odia_clip_2", win_s=3.0))
    windows.extend(_collect_wavs("vaani/data/codemix_out/*.wav", "or", "codemix"))
    # English
    windows.extend(_slice_clip("vaani/data/podcasts/en_clip_1.wav", "en", "en_clip_1", win_s=3.0))
    windows.extend(_slice_clip("vaani/data/podcasts/en_clip_2.wav", "en", "en_clip_2", win_s=3.0))
    windows.extend(_collect_wavs("vaani/data/indian_asr/wavs/*.wav", "en", "svarah", max_files=60))
    # Hindi (only 2 clips -> 20 x 3s windows)
    windows.extend(_slice_clip("vaani/data/podcasts/hi_clip_1.wav", "hi", "hi_clip_1", win_s=3.0))
    windows.extend(_slice_clip("vaani/data/podcasts/hi_clip_2.wav", "hi", "hi_clip_2", win_s=3.0))
    return windows


def extract_features(windows: List[dict]) -> List[dict]:
    from faster_whisper import WhisperModel
    from vaani.config import load_config
    from vaani.engine import hardware, model_manager, odia_mix
    from vaani.engine.indic_asr import IndicCTC
    from vaani.engine.transcriber import _boost

    cfg = load_config()
    rt = hardware.resolve(cfg)
    device = "cpu" if rt["device"] == "npu" else rt["device"]
    compute_type = rt["compute_type"] if device == "cuda" else "int8"

    odia_dir = model_manager.cached_path("odia")
    small_in_dir = model_manager.cached_path("small-in")
    if not odia_dir or not small_in_dir:
        raise RuntimeError(f"Missing cached models: odia={odia_dir}, small-in={small_in_dir}")

    ctc = IndicCTC(os.path.join(odia_dir, "or"), threads=4)
    whisper = WhisperModel(small_in_dir, device=device, compute_type=compute_type, cpu_threads=4)

    records = []
    for idx, item in enumerate(windows):
        audio = _boost(item["audio"].astype(np.float32, copy=False))
        _, _, allp = whisper.detect_language(audio)
        probs = dict(allp)
        p_hi = float(probs.get("hi", 0.0))
        p_odia_like = float(sum(probs.get(k, 0.0) for k in lid3.ODIA_LIKE))
        p_en = float(probs.get("en", 0.0))

        ctc_words = ctc.words_timed(audio)
        ctc_conf, ctc_blank_share = ctc.last_conf

        segs, _ = whisper.transcribe(
            audio,
            beam_size=1,
            temperature=0.0,
            language="en",
            task="transcribe",
            vad_filter=False,
            condition_on_previous_text=False,
            word_timestamps=True,
            initial_prompt="Indian English dictation with standard punctuation, capitalization, and accurate terminology.",
        )
        en_words = [(w.word, w.start, w.end, w.probability) for s in segs for w in (s.words or [])]
        odia_text, _ = odia_mix.mixed_words(ctc_words, en_words, ctc.lm)
        words = odia_text.split()
        raw_latin = sum(bool(re.fullmatch(r"[A-Za-z'.,?!-]+", w)) for w in words) / len(words) if words else 0.0
        latin_ratio = raw_latin if len(words) >= 3 else 0.0

        records.append({
            "true_lang": item["true_lang"],
            "source": item["source"],
            "clip": item["clip"],
            "start_s": round(item["start_s"], 3),
            "end_s": round(item["end_s"], 3),
            "dur_s": round(item["dur_s"], 3),
            "p_hi": p_hi,
            "p_odia_like": p_odia_like,
            "p_en": p_en,
            "ctc_conf": float(ctc_conf),
            "ctc_blank_share": float(ctc_blank_share),
            "latin_ratio": float(latin_ratio),
            "raw_latin_ratio": float(raw_latin),
            "n_words": len(words),
            "odia_text": odia_text,
        })
        if (idx + 1) % 40 == 0:
            print(f"Processed {idx + 1}/{len(windows)} windows...", flush=True)

    return records


def save_csv(records: List[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(records[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(records)


def load_csv(path: Path) -> List[dict]:
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def evaluate_loso(rows: List[dict]) -> Tuple[dict, dict, List[dict]]:
    # Import scikit-learn only in the evaluation phase (kept separate from CTranslate2 to avoid Windows OpenMP DLL clashes)
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, f1_score, recall_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    y_true = np.array([r["true_lang"] for r in rows], dtype=object)
    sources_arr = np.array([r["source"] for r in rows], dtype=object)
    unique_sources = list(dict.fromkeys(r["source"] for r in rows))
    X = np.array(
        [[float(r["p_hi"]), float(r["p_odia_like"]), float(r["p_en"]), float(r["ctc_conf"]), float(r["latin_ratio"])]
         for r in rows],
        dtype=np.float64,
    )

    pred_rule = np.empty(len(rows), dtype=object)
    pred_lr = np.empty(len(rows), dtype=object)
    per_source_rows = []

    for src in unique_sources:
        test_mask = (sources_arr == src)
        train_mask = ~test_mask

        for i in np.where(test_mask)[0]:
            r = rows[i]
            pred_rule[i] = lid3.pick(
                {"hi": float(r["p_hi"]), "or": float(r["p_odia_like"]), "en": float(r["p_en"])},
                float(r["ctc_conf"]),
                float(r["latin_ratio"]),
            )

        clf = make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=1000, random_state=42),
        )
        clf.fit(X[train_mask], y_true[train_mask])
        pred_lr[test_mask] = clf.predict(X[test_mask])

        per_source_rows.append({
            "source": src,
            "true_lang": rows[int(np.where(test_mask)[0][0])]["true_lang"],
            "n": int(test_mask.sum()),
            "rule_acc": float((pred_rule[test_mask] == y_true[test_mask]).mean()),
            "lr_acc": float((pred_lr[test_mask] == y_true[test_mask]).mean()),
        })

    def _metrics(y_pred):
        macro_f1 = float(f1_score(y_true, y_pred, labels=LABELS, average="macro"))
        rec = recall_score(y_true, y_pred, labels=LABELS, average=None)
        return {
            "macro_f1": macro_f1,
            "recall": {lbl: float(r) for lbl, r in zip(LABELS, rec)},
            "accuracy": float((y_pred == y_true).mean()),
            "report": classification_report(y_true, y_pred, labels=LABELS, digits=4),
        }

    return _metrics(pred_rule), _metrics(pred_lr), per_source_rows


def write_results_md(rows: List[dict], rule_m: dict, lr_m: dict, src_rows: List[dict]) -> None:
    counts = Counter(r["true_lang"] for r in rows)
    lines = [
        "# 3-Way Language ID Calibration Results (`or` / `hi` / `en`)",
        "",
        f"Evaluated on **{len(rows)}** windows (3-6 s) using leave-one-source-out (LOSO) cross-validation.",
        "",
        f"> **Important sample-size caveat:** Hindi (`hi`) has only **{counts['hi']} windows** from **2 podcast clips** (`hi_clip_1.wav` and `hi_clip_2.wav`), compared to {counts['or']} Odia windows and {counts['en']} English windows. Hindi recall and LogisticRegression weights for Hindi are therefore based on a small, 2-clip sample.",
        "",
        "## Dataset Windows by Source",
        "",
        "| Source | True Lang | Windows |",
        "|---|---|---:|",
    ]
    for r in src_rows:
        lines.append(f"| `{r['source']}` | `{r['true_lang']}` | {r['n']} |")

    lines.extend([
        "",
        "## Leave-One-Source-Out Summary",
        "",
        "| Classifier | Macro-F1 | Accuracy | Recall (`or`) | Recall (`hi`) | Recall (`en`) |",
        "|---|---:|---:|---:|---:|---:|",
        f"| `lid3.pick` (rule) | {rule_m['macro_f1']:.4f} | {rule_m['accuracy']:.4f} | {rule_m['recall']['or']:.4f} | {rule_m['recall']['hi']:.4f} | {rule_m['recall']['en']:.4f} |",
        f"| `LogisticRegression` (LOSO) | {lr_m['macro_f1']:.4f} | {lr_m['accuracy']:.4f} | {lr_m['recall']['or']:.4f} | {lr_m['recall']['hi']:.4f} | {lr_m['recall']['en']:.4f} |",
        "",
        "## Per-Source Held-Out Accuracy",
        "",
        "| Source | True Lang | N | `lid3.pick` Acc | `LogisticRegression` Acc |",
        "|---|---|---:|---:|---:|",
    ])
    for r in src_rows:
        lines.append(f"| `{r['source']}` | `{r['true_lang']}` | {r['n']} | {r['rule_acc']:.4f} | {r['lr_acc']:.4f} |")

    lines.extend([
        "",
        "## Detailed Classification Reports (LOSO Pooled)",
        "",
        "### `lid3.pick`",
        "```",
        rule_m["report"].strip(),
        "```",
        "",
        "### `LogisticRegression`",
        "```",
        lr_m["report"].strip(),
        "```",
    ])

    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Extract lid3 features and evaluate lid3.pick vs LogisticRegression.")
    ap.add_argument("--extract-only", action="store_true", help="Only extract features to CSV")
    ap.add_argument("--eval-only", action="store_true", help="Only evaluate from existing CSV")
    args = ap.parse_args(argv)

    if args.eval_only:
        rows = load_csv(CSV_PATH)
        rule_m, lr_m, src_rows = evaluate_loso(rows)
        print("\n=== Leave-One-Source-Out Evaluation ===")
        print(f"lid3.pick          -> macro-F1={rule_m['macro_f1']:.4f} | recall={rule_m['recall']} | acc={rule_m['accuracy']:.4f}")
        print(f"LogisticRegression -> macro-F1={lr_m['macro_f1']:.4f} | recall={lr_m['recall']} | acc={lr_m['accuracy']:.4f}")
        print("\nPer-source held-out accuracy:")
        for r in src_rows:
            print(f"  {r['source']:14s} ({r['true_lang']}, n={r['n']:2d}): rule={r['rule_acc']:.4f} | lr={r['lr_acc']:.4f}")
        write_results_md(rows, rule_m, lr_m, src_rows)
        print(f"Wrote {MD_PATH}")
        return 0

    windows = build_dataset()
    counts = dict(Counter(w["true_lang"] for w in windows))
    print(f"Built {len(windows)} windows (3-6 s): {counts}", flush=True)
    records = extract_features(windows)
    save_csv(records, CSV_PATH)
    print(f"Saved features to {CSV_PATH}", flush=True)
    if args.extract_only:
        return 0

    # Run evaluation in a fresh subprocess so scikit-learn never shares a process with CTranslate2 OpenMP DLLs.
    return subprocess.run([sys.executable, __file__, "--eval-only"], check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
