"""
Records the 20-utterance live test set (plan 2026-11-19, Phase 0).

  python vaani/tests/fixtures/record_live_set.py [--device N]

For each line: read it, press ENTER to start, speak naturally, press ENTER to stop.
Writes vaani/tests/fixtures/live/NN.wav (16 kHz mono) and live/manifest.json with the expected text.
Re-run to redo; existing clips are kept unless you answer 'r' to redo.
"""
import argparse
import html
import json
import sys
import threading
import webbrowser
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

SR = 16000
OUT = Path(__file__).resolve().parent / "live"

# (expected text, note). Odia items are what you say; the note tells you how to say it.
LINES = [
    ("ଗୋଟେ ପେପରୋନି ପିଜା", "order, one item"),
    ("ଦୁଇଟା ଚିକେନ ବିରିୟାନୀ ଆଉ ଗୋଟେ ଡାଏଟ୍ କୋକ୍", "order, several items"),
    ("ଏକ ମସାଲା ଦୋସା ଆଉ ଦୁଇଟା ଫ୍ରେଞ୍ଚ ଫ୍ରାଇ", "order, several items"),
    ("ପେପରୋନି ପିଜା ବଡ଼ କରିଦିଅ", "edit: change size"),
    ("ବିରିୟାନୀ କାଟିଦିଅ", "edit: remove"),
    ("ଆଉ ପାଞ୍ଚଟା ଡାଏଟ୍ କୋକ୍ ଯୋଡ଼ିଦିଅ", "edit: add"),
    ("ଏତିକି", "confirm the order"),
    ("ହଁ", "yes"),
    ("ନା", "no"),
    ("ସ୍ମିତା", "a name"),
    ("ବି ପି ୟୁ ଟି ମହାନଦୀ ହଲ ଅଫ ରେସିଡେନ୍ସ", "an address"),
    ("ସାତ ଦୁଇ ଚାରି ଚାରି", "OTP digits, spoken as Odia words"),
    ("ଏକ ଦୁଇ ତିନି ଚାରି", "OTP digits, spoken as Odia words"),
    ("ଗୋଟେ ଭେଜ୍ ବିରିୟାନୀ ଏବଂ", "unfinished on purpose: stop on 'ଏବଂ' (and), then press ENTER"),
    ("Please speak in English. I want one chicken burger", "English"),
    ("Two diet coke please", "English"),
    ("ହଁ ଆଜ୍ଞା ଠିକ୍ ଅଛି", "yes, longer"),
    ("ମୋର ନାମ ସ୍ମିତା", "a name inside a sentence"),
    ("ଗୋଟେ ପିଜା ଏବଂ ଗୋଟେ ବର୍ଗର", "two items with 'and'"),
    ("(two people at once) ଗୋଟେ ପିଜା / one burger", "OVERLAP: you and another person talk at the same time"),
]


def romanize(text: str) -> str:
    """Latin-letter hint for the terminal, which cannot draw Odia letter combinations."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from engine.phonetic_translit import odia_to_roman
        return odia_to_roman(text)
    except Exception:
        return ""


def write_prompt_page():
    """A web page shows the Odia lines with proper shaping; the terminal only shows the line number."""
    rows = "".join(
        f"<li id='l{i}'><b>{i}</b><span class='t'>{html.escape(t)}</span><small>{html.escape(n)}</small></li>"
        for i, (t, n) in enumerate(LINES, 1))
    page = ("<!doctype html><meta charset='utf-8'><title>Say these lines</title>"
            "<style>body{font:20px 'Noto Sans Oriya','Nirmala UI',sans-serif;max-width:900px;margin:24px auto;padding:0 16px}"
            "li{list-style:none;margin:10px 0;padding:12px 16px;border:1px solid #ccc;border-radius:10px;display:flex;gap:16px;align-items:baseline}"
            "b{min-width:2em;color:#888}.t{font-size:30px;flex:1}small{color:#777;font-size:14px}"
            "li:target{background:#fff3b0;border-color:#e0b400}</style>"
            "<h2>Say these lines, one at a time (the terminal tells you which number)</h2><ol>" + rows + "</ol>")
    path = OUT / "prompts.html"
    path.write_text(page, encoding="utf-8")
    return path


def record_one(device):
    frames = []
    stop = threading.Event()

    def cb(indata, n, t, status):
        frames.append(indata.copy())

    with sd.InputStream(samplerate=SR, channels=1, dtype="float32", device=device, callback=cb):
        input("   recording... press ENTER when done ")
        stop.set()
    return np.concatenate(frames).flatten() if frames else np.zeros(0, dtype="float32")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", type=int, default=None)
    ap.add_argument("--only", default="", help="re-record just these line numbers, e.g. --only 10,18")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    page = write_prompt_page()
    webbrowser.open(page.as_uri())
    print(f"The lines to say are on the web page that just opened ({page}). Here you only get the line number.")
    only = {int(x) for x in args.only.split(",") if x.strip()}
    for i, (text, note) in enumerate(LINES, 1):
        name = f"{i:02d}.wav"
        if only and i not in only:
            continue
        if not only and (OUT / name).exists() and input(f"[{i}/{len(LINES)}] {name} exists. Redo? (r = redo, ENTER = keep) ").strip().lower() != "r":
            continue
        webbrowser.open(page.as_uri() + f"#l{i}")  # highlights this line on the page
        hint = romanize(text) if not text.isascii() else text
        print(f"\n[{i}/{len(LINES)}] say line {i} on the page   ({note})\n   sounds like: {hint}")
        input("   press ENTER to start ")
        audio = record_one(args.device)
        sf.write(str(OUT / name), audio, SR)
        manifest[name] = {"text": text, "note": note, "seconds": round(len(audio) / SR, 2)}
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDone: {len(manifest)} clips in {OUT}")


if __name__ == "__main__":
    main()
