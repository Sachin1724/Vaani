"""
Runs the recorded live set (tests/fixtures/live) through the same path the live mic uses:
Odia ASR (English clips: Whisper) -> order logic, and prints one row per clip.

  python vaani/tests/fixtures/eval_live_set.py
"""
import glob
import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from gateway.order_session import OrderSession, extract_digits, extract_name, _is_no, _is_yes  # noqa: E402
from gateway.order_state_machine import OrderStateMachine  # noqa: E402
from gateway.live_voice_crm_server import looks_complete  # noqa: E402

LIVE = Path(__file__).resolve().parent / "live"


def cer(ref: str, hyp: str) -> float:
    a, b = re.sub(r"[\s।,.?!]", "", ref), re.sub(r"[\s।,.?!]", "", hyp)
    if not a:
        return 0.0
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
    return d[len(b)] / len(a)


def cart(text, preload=()):
    m = OrderStateMachine()
    for p in preload:
        m.process_turn(p)
    r = m.process_turn(text)
    return {(d.get("target"), d.get("qty") or d.get("qty_delta") or d.get("new_value")) for d in r["diffs"] if d["action"] != "rollback"}


def main():
    from huggingface_hub import snapshot_download
    from engine.indic_asr import IndicCTC
    asr = IndicCTC(str(Path(snapshot_download("sachinmallick/openflow-odia-asr-int8")) / "or"), threads=4)
    whisper = None
    manifest = json.loads((LIVE / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for name, meta in sorted(manifest.items()):
        n = int(name[:2])
        audio, sr = sf.read(str(LIVE / name))
        audio = audio.astype("float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        peak = float(abs(audio).max())
        if peak > 0:
            audio = audio * (0.7 / peak)  # same as the live server
        english = n in (15, 16)
        if english:
            if whisper is None:
                from faster_whisper import WhisperModel
                whisper = WhisperModel(glob.glob(str(Path.home() / ".cache/huggingface/hub/models--Systran--faster-whisper-small/snapshots/*"))[0],
                                       device="cpu", compute_type="int8")
            segs, _ = whisper.transcribe(audio, language="en")
            heard = " ".join(s.text.strip() for s in segs)
        else:
            heard = asr.text(audio, beam=True).strip()
        exp = meta["text"]
        ok, why = False, ""
        if n == 1:
            got = cart(heard); ok = any(t == "pepperoni_pizza" for t, _ in got); why = str(got)
        elif n == 2:
            got = cart(heard); ok = {("chicken_biryani", 2), ("diet_coke", 1)} <= got; why = str(got)
        elif n == 3:
            got = cart(heard); ok = {("masala_dosa", 1), ("french_fries", 2)} <= got; why = str(got)
        elif n == 4:
            got = cart(heard, ["one pepperoni pizza"]); ok = any(t == "pepperoni_pizza" for t, _ in got); why = str(got)
        elif n == 5:
            got = cart(heard, ["one chicken biryani"]); ok = any(t == "chicken_biryani" for t, _ in got); why = str(got)
        elif n == 6:
            got = cart(heard); ok = ("diet_coke", 5) in got; why = str(got)
        elif n == 7:
            s = OrderSession(); s.process_turn("one diet coke"); ok = s.process_turn(heard)["stage"] == "readback"; why = "confirm -> readback"
        elif n in (8, 17):
            ok = _is_yes(heard); why = "yes?"
        elif n == 9:
            ok = _is_no(heard); why = "no?"
        elif n in (10, 18):
            got = extract_name(heard); ok = cer("ସ୍ମିତା", got) <= 0.34; why = f"name={got!r}"
        elif n == 11:
            ok = cer(exp, heard) <= 0.35; why = f"CER {cer(exp, heard):.0%}"
        elif n in (12, 13):
            want = {12: "7244", 13: "1234"}[n]; got = extract_digits(heard); ok = got == want; why = f"digits={got!r}"
        elif n == 14:
            ok = not looks_complete(heard); why = "unfinished -> keep waiting"
        elif n in (15, 16):
            got = cart(heard); ok = bool(got); why = f"{got}"
        elif n == 19:
            got = cart(heard); ok = {t for t, _ in got} >= {"pepperoni_pizza", "chicken_burger"}; why = str(got)
        else:
            why = "overlap clip: no pass/fail (Phase 2)"; ok = None
        rows.append((n, exp, heard, ok, why))
    print(f"{'#':>2}  {'result':6}  heard   <-   expected")
    for n, exp, heard, ok, why in rows:
        tag = "n/a" if ok is None else ("PASS" if ok else "FAIL")
        print(f"{n:>2}  {tag:6}  {heard}   <-   {exp}   [{why}]")
    scored = [r for r in rows if r[3] is not None]
    print(f"\n{sum(1 for r in scored if r[3])}/{len(scored)} understood")


if __name__ == "__main__":
    main()
