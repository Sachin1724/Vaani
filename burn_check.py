"""Burn-in verification: verify vaani.caption_burn renders text at cue midpoints and leaves gaps clean.

Usage:
    python vaani/burn_check.py <video> <srt>
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List

import numpy as np
from PIL import Image

from vaani import caption_burn

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")


def _hms_to_sec(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_srt(srt_path: str) -> list:
    with open(srt_path, "r", encoding="utf-8-sig") as fh:
        raw = fh.read()
    cues = []
    for block in re.split(r"\r?\n\s*\r?\n", raw.lstrip("\ufeff").strip()):
        lines = [ln.rstrip("\r") for ln in block.splitlines() if ln.strip()]
        ts_idx = next((i for i, ln in enumerate(lines) if _TS_RE.search(ln)), None)
        if ts_idx is None:
            continue
        m = _TS_RE.search(lines[ts_idx])
        start = _hms_to_sec(*m.groups()[:4])
        end = _hms_to_sec(*m.groups()[4:])
        text = " ".join(lines[ts_idx + 1:])
        cues.append([start, end, text, "", text])
    return cues


def grab_png(video_path: str, ts: float, out_png: str) -> None:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{ts:.3f}", "-i", video_path, "-frames:v", "1", out_png,
    ]
    subprocess.run(cmd, check=True, creationflags=CREATE_NO_WINDOW)


def bottom35_diff(orig_png: str, burned_png: str) -> float:
    a = np.asarray(Image.open(orig_png).convert("RGB"), dtype=np.float32)
    b = np.asarray(Image.open(burned_png).convert("RGB"), dtype=np.float32)
    h = a.shape[0]
    y0 = int(round(h * 0.65))
    return float(np.abs(b[y0:] - a[y0:]).mean())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Verify SRT caption burn-in at cue midpoints vs gaps.")
    ap.add_argument("video", help="Input video file")
    ap.add_argument("srt", help="Input SRT file")
    ap.add_argument("--threshold", type=float, default=1.0, help="Mean abs pixel diff threshold (0-255)")
    ap.add_argument("--save-samples", help="Optional directory to save 2 sample burned PNGs (cue + gap)")
    args = ap.parse_args(argv)

    info = caption_burn.probe(args.video)
    if not info:
        print(f"ERROR: Could not probe video: {args.video}")
        return 1
    width, height, duration = info

    cues = parse_srt(args.srt)
    if not cues:
        print(f"ERROR: No cues parsed from {args.srt}")
        return 1

    cue_mids: List[float] = [((c[0] + c[1]) / 2.0) for c in cues][:6]
    gap_mids: List[float] = []
    for i in range(len(cues) - 1):
        if cues[i + 1][0] - cues[i][1] > 0.04:
            gap_mids.append((cues[i][1] + cues[i + 1][0]) / 2.0)
    gap_mids = gap_mids[:6]

    with tempfile.TemporaryDirectory() as tmp:
        ass_path = os.path.join(tmp, "check.ass")
        out_mp4 = os.path.join(tmp, "burned.mp4")
        with open(ass_path, "w", encoding="utf-8") as fh:
            fh.write(caption_burn.to_ass(cues, width=width, height=height))
        err = caption_burn.burn(args.video, ass_path, out_mp4)
        if err:
            print(f"ERROR: caption_burn.burn failed: {err}")
            return 1

        cue_diffs = []
        sample_cue_png = None
        for idx, t in enumerate(cue_mids):
            p_orig = os.path.join(tmp, f"orig_cue_{idx}.png")
            p_burn = os.path.join(tmp, f"burn_cue_{idx}.png")
            grab_png(args.video, t, p_orig)
            grab_png(out_mp4, t, p_burn)
            d = bottom35_diff(p_orig, p_burn)
            cue_diffs.append((t, d))
            if sample_cue_png is None:
                sample_cue_png = p_burn

        gap_diffs = []
        sample_gap_png = None
        for idx, t in enumerate(gap_mids):
            p_orig = os.path.join(tmp, f"orig_gap_{idx}.png")
            p_burn = os.path.join(tmp, f"burn_gap_{idx}.png")
            grab_png(args.video, t, p_orig)
            grab_png(out_mp4, t, p_burn)
            d = bottom35_diff(p_orig, p_burn)
            gap_diffs.append((t, d))
            if sample_gap_png is None:
                sample_gap_png = p_burn

        if args.save_samples:
            sdir = Path(args.save_samples)
            sdir.mkdir(parents=True, exist_ok=True)
            if sample_cue_png:
                shutil.copyfile(sample_cue_png, sdir / "sample_cue_midpoint.png")
            if sample_gap_png:
                shutil.copyfile(sample_gap_png, sdir / "sample_gap_midpoint.png")

    print(f"Video: {args.video} ({width}x{height}, {duration:.2f}s) | threshold={args.threshold:.2f}")
    for i, (t, d) in enumerate(cue_diffs):
        print(f"  cue[{i}] t={t:.3f}s -> bottom35 mean_abs_diff={d:.3f} ({'OK > thr' if d > args.threshold else 'FAIL <= thr'})")
    for i, (t, d) in enumerate(gap_diffs):
        print(f"  gap[{i}] t={t:.3f}s -> bottom35 mean_abs_diff={d:.3f} ({'OK <= thr' if d <= args.threshold else 'FAIL > thr'})")

    ok = bool(cue_diffs) and all(d > args.threshold for _, d in cue_diffs) and all(d <= args.threshold for _, d in gap_diffs)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
