"""Subtitle sync gate: compare SRT cue boundaries against Silero VAD speech onsets/offsets.

Usage:
    python vaani/sync_gate.py <media> [--srt file.srt] [--profile standard|short]
"""
import argparse
import os
import re
import statistics
import subprocess
import sys
from typing import List, Tuple

import numpy as np
from faster_whisper.vad import VadOptions, get_speech_timestamps

from vaani.config import load_config
from vaani.engine import hardware
from vaani.engine.meeting import MeetingSession, srt_text
from vaani.engine.subtitles import DEFAULT_PROFILE, PROFILES, Profile, validate
from vaani.engine.transcriber import Transcriber

SR = 16000
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")


def extract_audio_16k(media_path: str) -> np.ndarray:
    """Decode any audio/video file to 16 kHz mono float32 via ffmpeg."""
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", media_path, "-ar", str(SR), "-ac", "1", "-f", "f32le", "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True, creationflags=CREATE_NO_WINDOW)
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def speech_regions(audio: np.ndarray) -> List[Tuple[float, float]]:
    """Run bundled Silero VAD to return [(start_s, end_s)] speech regions."""
    opts = VadOptions(
        threshold=0.45,
        min_speech_duration_ms=100,
        min_silence_duration_ms=200,
        speech_pad_ms=0,
    )
    spans = get_speech_timestamps(audio, opts, sampling_rate=SR)
    return [(s["start"] / SR, s["end"] / SR) for s in spans]


def _hms_to_sec(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_srt(srt_content: str) -> list:
    """Parse SRT text into cue lists [start_s, end_s, text, '', '', []]."""
    cues = []
    blocks = re.split(r"\r?\n\s*\r?\n", srt_content.lstrip("\ufeff").strip())
    for block in blocks:
        lines = [ln.rstrip("\r") for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if _TS_RE.search(ln)), None)
        if ts_idx is None:
            continue
        m = _TS_RE.search(lines[ts_idx])
        start = _hms_to_sec(*m.groups()[:4])
        end = _hms_to_sec(*m.groups()[4:])
        text = "\n".join(lines[ts_idx + 1:])
        cues.append([start, end, text, "", "", []])
    return cues


def evaluate_cues(cues: list, regions: List[Tuple[float, float]], profile: Profile) -> dict:
    """Compute onset/offset alignment errors, overlap count, and validate() issues."""
    if not cues:
        return {
            "n_cues": 0,
            "pct_within_150ms": 0.0,
            "median_abs_start_ms": float("nan"),
            "median_signed_start_ms": float("nan"),
            "median_end_ms": float("nan"),
            "overlaps": 0,
            "validate_issues": 0,
        }
    onsets = [a for a, _ in regions] if regions else [0.0]
    offsets = [b for _, b in regions] if regions else [0.0]

    start_abs_errs = []
    start_signed_errs = []
    end_abs_errs = []
    for c in cues:
        a, b = c[0], c[1]
        nearest_on = min(onsets, key=lambda x: abs(a - x))
        nearest_off = min(offsets, key=lambda x: abs(b - x))
        start_abs_errs.append(abs(a - nearest_on) * 1000.0)
        start_signed_errs.append((a - nearest_on) * 1000.0)
        end_abs_errs.append(abs(b - nearest_off) * 1000.0)

    within_150 = sum(1 for e in start_abs_errs if e <= 150.0)
    overlaps = sum(1 for i in range(len(cues) - 1) if cues[i + 1][0] < cues[i][1] - 1e-6)
    issues = validate(cues, profile)

    return {
        "n_cues": len(cues),
        "pct_within_150ms": 100.0 * within_150 / len(cues),
        "median_abs_start_ms": statistics.median(start_abs_errs),
        "median_signed_start_ms": statistics.median(start_signed_errs),
        "median_end_ms": statistics.median(end_abs_errs),
        "overlaps": overlaps,
        "validate_issues": len(issues),
    }


def transcribe_media(media_path: str, profile: Profile, transcriber: Transcriber = None):
    """Run MeetingSession file mode with language='or-hi-en' and want_words."""
    if transcriber is None:
        cfg = load_config()
        rt = hardware.resolve(cfg)
        transcriber = Transcriber(
            model_size=rt["model_size"],
            device=rt["device"],
            compute_type=rt["compute_type"],
            language="or-hi-en",
        )
    transcriber.want_words = True
    lines = MeetingSession(
        transcriber, "or-hi-en", lambda *_: None, mic=False, profile=profile
    ).transcribe_file(media_path)
    return lines


def format_report(label: str, stats: dict) -> str:
    return (
        f"[{label}] cues={stats['n_cues']} | "
        f"starts<=150ms={stats['pct_within_150ms']:.1f}% | "
        f"med_abs_start={stats['median_abs_start_ms']:.1f}ms | "
        f"med_signed_start={stats['median_signed_start_ms']:+.1f}ms | "
        f"med_end_err={stats['median_end_ms']:.1f}ms | "
        f"overlaps={stats['overlaps']} | "
        f"validate_issues={stats['validate_issues']}"
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check SRT cue alignment against Silero VAD.")
    ap.add_argument("media", help="Path to audio or video file")
    ap.add_argument("--srt", help="Existing SRT file to evaluate (optional)")
    ap.add_argument("--profile", choices=list(PROFILES.keys()), default=DEFAULT_PROFILE,
                    help="Subtitle profile (standard or short)")
    args = ap.parse_args(argv)

    profile = PROFILES[args.profile]
    audio = extract_audio_16k(args.media)
    regions = speech_regions(audio)
    print(f"File: {args.media} | VAD regions: {len(regions)} | profile: {profile.id}")

    if args.srt:
        with open(args.srt, "r", encoding="utf-8-sig") as f:
            cues = parse_srt(f.read())
        stats = evaluate_cues(cues, regions, profile)
        print(format_report("srt", stats))
        return 1 if stats["pct_within_150ms"] < 90.0 else 0

    lines = transcribe_media(args.media, profile)
    old_srt = srt_text(lines, profile=None)
    new_srt = srt_text(lines, profile=profile)

    old_stats = evaluate_cues(parse_srt(old_srt), regions, profile)
    new_stats = evaluate_cues(parse_srt(new_srt), regions, profile)
    print(format_report("old (profile=None)", old_stats))
    print(format_report(f"new (profile={profile.id})", new_stats))
    return 1 if new_stats["pct_within_150ms"] < 90.0 else 0


if __name__ == "__main__":
    sys.exit(main())
