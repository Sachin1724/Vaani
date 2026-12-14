"""Single-utterance subtitle sync evaluation against Silero VAD speech bounds.

Usage:
    PYTHONPATH=. PYTHONIOENCODING=utf8 python vaani/sync_single.py
"""
import glob
import os
import statistics
import sys
from typing import Dict, List, Optional, Tuple

from vaani.config import load_config
from vaani.engine import hardware
from vaani.engine.meeting import srt_text
from vaani.engine.subtitles import PROFILES
from vaani.engine.transcriber import Transcriber
from vaani.sync_gate import (
    SR,
    extract_audio_16k,
    parse_srt,
    speech_regions,
    transcribe_media,
)

CODEMIX_DIR = os.path.join("vaani", "data", "codemix_out")
SVARAH_DIR = os.path.join("vaani", "data", "indian_asr", "wavs")
MAX_SVARAH_CLIPS = 30
MAX_SVARAH_DUR_S = 12.0
MERGE_GAP_S = 0.400
START_TOL_MS = 150.0
END_TOL_MS = 250.0
OUTSIDE_TOL_S = 0.300


def merge_speech_regions(
    regions: List[Tuple[float, float]], max_gap_s: float = MERGE_GAP_S
) -> List[Tuple[float, float]]:
    """Merge adjacent VAD regions separated by less than max_gap_s."""
    if not regions:
        return []
    ordered = sorted(regions)
    merged = [ordered[0]]
    for start_s, end_s in ordered[1:]:
        if start_s - merged[-1][1] < max_gap_s:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end_s))
        else:
            merged.append((start_s, end_s))
    return merged


def collect_clips() -> Dict[str, List[Tuple[str, object]]]:
    """Load wav paths and 16 kHz mono audio for codemix and svarah (<= 12 s)."""
    codemix_paths = sorted(glob.glob(os.path.join(CODEMIX_DIR, "*.wav")))
    codemix = [(p, extract_audio_16k(p)) for p in codemix_paths]

    svarah: List[Tuple[str, object]] = []
    for p in sorted(glob.glob(os.path.join(SVARAH_DIR, "*.wav"))):
        audio = extract_audio_16k(p)
        if len(audio) / SR > MAX_SVARAH_DUR_S:
            continue
        svarah.append((p, audio))
        if len(svarah) >= MAX_SVARAH_CLIPS:
            break
    return {"codemix": codemix, "svarah": svarah}


def eval_clip_cues(
    cues: list, speech_onset: float, speech_offset: float
) -> dict:
    """Evaluate one clip's cues against single-utterance [speech_onset, speech_offset]."""
    if not cues:
        return {
            "empty": True,
            "n_cues": 0,
            "start_err_ms": float("nan"),
            "end_err_ms": float("nan"),
            "overlaps": 0,
            "non_monotone": 0,
            "outside_300ms": False,
        }

    first_start = cues[0][0]
    last_end = cues[-1][1]
    start_err_ms = (first_start - speech_onset) * 1000.0
    end_err_ms = (last_end - speech_offset) * 1000.0
    overlaps = sum(
        1 for i in range(len(cues) - 1) if cues[i + 1][0] < cues[i][1] - 1e-6
    )
    non_monotone = sum(
        1 for i in range(len(cues) - 1) if cues[i + 1][0] < cues[i][0] - 1e-6
    )
    outside = any(
        (c[0] < speech_onset - OUTSIDE_TOL_S - 1e-6)
        or (c[1] > speech_offset + OUTSIDE_TOL_S + 1e-6)
        for c in cues
    )
    return {
        "empty": False,
        "n_cues": len(cues),
        "first_start": first_start,
        "last_end": last_end,
        "start_err_ms": start_err_ms,
        "end_err_ms": end_err_ms,
        "overlaps": overlaps,
        "non_monotone": non_monotone,
        "outside_300ms": outside,
    }


def summarize(records: List[dict], method: str) -> dict:
    """Aggregate metrics across all clips in a set for one method ('new' or 'old')."""
    valid = [r for r in records if not r[method]["empty"]]
    n_total = len(records)
    n_valid = len(valid)
    start_errs = [r[method]["start_err_ms"] for r in valid]
    end_errs = [r[method]["end_err_ms"] for r in valid]
    pct_start_150 = (
        100.0 * sum(1 for e in start_errs if abs(e) <= START_TOL_MS) / n_total
        if n_total
        else 0.0
    )
    pct_end_250 = (
        100.0 * sum(1 for e in end_errs if abs(e) <= END_TOL_MS) / n_total
        if n_total
        else 0.0
    )
    q_start = statistics.quantiles(start_errs, n=4) if len(start_errs) >= 4 else [float("nan")] * 3
    q_end = statistics.quantiles(end_errs, n=4) if len(end_errs) >= 4 else [float("nan")] * 3
    return {
        "n_total": n_total,
        "n_valid": n_valid,
        "pct_start_150": pct_start_150,
        "pct_end_250": pct_end_250,
        "med_start_ms": statistics.median(start_errs) if start_errs else float("nan"),
        "med_end_ms": statistics.median(end_errs) if end_errs else float("nan"),
        "p25_start_ms": q_start[0],
        "p75_start_ms": q_start[2],
        "p25_end_ms": q_end[0],
        "p75_end_ms": q_end[2],
        "overlaps": sum(r[method]["overlaps"] for r in valid),
        "non_monotone": sum(r[method]["non_monotone"] for r in valid),
        "outside_300ms_clips": sum(1 for r in valid if r[method]["outside_300ms"]),
    }


def worst_clips(records: List[dict], method: str = "new", k: int = 5) -> List[dict]:
    """Return top-k worst clips ranked by max(|start_err_ms|, |end_err_ms|)."""
    def score(r: dict) -> float:
        m = r[method]
        if m["empty"]:
            return float("inf")
        return max(abs(m["start_err_ms"]), abs(m["end_err_ms"]))

    return sorted(records, key=score, reverse=True)[:k]


def build_transcriber() -> Transcriber:
    cfg = load_config()
    rt = hardware.resolve(cfg)
    return Transcriber(
        model_size=rt["model_size"],
        device=rt["device"],
        compute_type=rt["compute_type"],
        language="or-hi-en",
    )


def run() -> int:
    profile = PROFILES["standard"]
    clips_by_set = collect_clips()
    transcriber = build_transcriber()

    all_results: Dict[str, List[dict]] = {}
    for set_name, items in clips_by_set.items():
        records: List[dict] = []
        for path, audio in items:
            raw_regions = speech_regions(audio)
            merged = merge_speech_regions(raw_regions, MERGE_GAP_S)
            if not merged:
                print(f"[WARN] No VAD speech in {path}", file=sys.stderr)
                continue
            onset, offset = merged[0][0], merged[-1][1]

            lines = transcribe_media(path, profile, transcriber=transcriber)
            new_cues = parse_srt(srt_text(lines, profile=profile))
            old_cues = parse_srt(srt_text(lines, profile=None))

            records.append({
                "file": os.path.basename(path),
                "path": path,
                "dur_s": len(audio) / SR,
                "n_raw_regions": len(raw_regions),
                "n_merged_regions": len(merged),
                "onset": onset,
                "offset": offset,
                "new": eval_clip_cues(new_cues, onset, offset),
                "old": eval_clip_cues(old_cues, onset, offset),
            })
        all_results[set_name] = records

    print("\n=== Single-Utterance Subtitle Sync Results ===")
    header = (
        f"{'Set':<10} {'Method':<6} {'N':>3} {'|Start|<=150ms':>14} "
        f"{'|End|<=250ms':>13} {'MedStart(ms)':>13} {'MedEnd(ms)':>11} "
        f"{'Overlaps':>9} {'Out>300ms':>10}"
    )
    print(header)
    print("-" * len(header))
    for set_name in ("codemix", "svarah"):
        recs = all_results[set_name]
        for method in ("new", "old"):
            s = summarize(recs, method)
            print(
                f"{set_name:<10} {method:<6} {s['n_total']:>3} "
                f"{s['pct_start_150']:>13.1f}% {s['pct_end_250']:>12.1f}% "
                f"{s['med_start_ms']:>+13.1f} {s['med_end_ms']:>+11.1f} "
                f"{s['overlaps']:>9} {s['outside_300ms_clips']:>10}  "
                f"[start IQR: {s['p25_start_ms']:+.1f}..{s['p75_start_ms']:+.1f}, "
                f"end IQR: {s['p25_end_ms']:+.1f}..{s['p75_end_ms']:+.1f}, "
                f"non_mono={s['non_monotone']}]"
            )

    for set_name in ("codemix", "svarah"):
        print(f"\n--- Top 5 worst clips ({set_name}, ranked by new max boundary error) ---")
        for r in worst_clips(all_results[set_name], method="new", k=5):
            nm, om = r["new"], r["old"]
            print(
                f"  {r['file']} (dur={r['dur_s']:.2f}s, speech=[{r['onset']:.3f}, {r['offset']:.3f}], "
                f"vad_merged={r['n_merged_regions']}): "
                f"NEW start={nm['start_err_ms']:+.1f}ms end={nm['end_err_ms']:+.1f}ms (cues={nm['n_cues']}) | "
                f"OLD start={om['start_err_ms']:+.1f}ms end={om['end_err_ms']:+.1f}ms (cues={om['n_cues']})"
            )

    return 0


if __name__ == "__main__":
    sys.exit(run())
