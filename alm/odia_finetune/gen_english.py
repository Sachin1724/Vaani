"""gen_english.py -- self-distil English (and Odia+English mixed) training clips from the STOCK Chatterbox so the
Odia-finetuned T3 stops reading Latin words with Odia phonetics (training data had 3/17,809 Latin lines).
Writes data/en/*.wav and data/manifest_mix.json (English clips + odia+english concatenations)."""
import json, random, sys, time
from pathlib import Path
import numpy as np, torch, librosa, scipy.io.wavfile as W
D = Path(__file__).resolve().parent; R = D.parents[2]; sys.path.insert(0, str(R))
random.seed(7)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 420
things = ["order", "payment", "account", "loan", "appointment", "delivery", "booking", "ticket", "KYC form", "recharge", "refund", "application", "parcel", "invoice", "complaint"]
status = ["confirmed", "approved", "pending", "cancelled", "delivered", "updated", "received", "verified", "completed", "rejected"]
nouns = ["WhatsApp", "UPI", "OTP", "Aadhaar card", "mobile number", "bank account", "online form", "app", "YouTube video", "cricket match", "email", "password", "internet", "tea", "doctor", "hospital", "bus", "train", "office", "meeting"]
frames = [
 "Your {t} has been {s}.", "Please check your {t} on the app.", "The {t} is {s} now.", "Hello, this is Meera, how can I help you today?",
 "Do you want to track your {t}?", "Send the {n} details on WhatsApp.", "Please share the last four digits of your {n}.", "Your {n} is not working, let me help you.",
 "Thank you, your {t} is {s}.", "Can you tell me your {n}?", "I will call you back after the {n}.", "Don't worry, we will fix the {n} soon.",
 "Yesterday the {n} was very good, wasn't it?", "Okay, I have noted your {t}.", "Please wait a moment while I check the {t}.", "Is the {t} {s} or still pending?",
 "Good morning, welcome to our service.", "Do not share your {n} with anyone.", "Your {t} will be {s} by tomorrow.", "Great, the {t} is done. Anything else?",
 "Let me read that again, your {n} is correct.", "I am sorry, the {t} could not be {s}.", "Please download the app and open the {n}.", "We have received your {t}, thank you for waiting."]
def sents(n):
    out = set()
    while len(out) < n:
        out.add(random.choice(frames).format(t=random.choice(things), s=random.choice(status), n=random.choice(nouns)))
        if len(out) >= len(frames) * 3 and len(out) < n and random.random() < 0.0: pass
    return sorted(out)
S = sents(N)
import os
BUILD = int(os.environ.get("BUILD_ONLY", 0))  # use only the first K already-generated clips
if BUILD: S = S[:BUILD]
(D / "data/en").mkdir(exist_ok=True)
from chatterbox.tts import ChatterboxTTS
m = None if BUILD else ChatterboxTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu")
ref = str(R / "vaani/models/female_voice_reference.wav")
en = []; t0 = time.time()
for i, s in enumerate(S):
    p = D / f"data/en/en_{i:04d}.wav"
    if not p.exists() and not BUILD:
        with torch.inference_mode(): w = m.generate(s, audio_prompt_path=ref)
        w = w.squeeze().cpu().numpy().astype(np.float32); W.write(p, m.sr, w)
    en.append({"audio": str(p), "text": s, "voice": "en"})
    if i % 20 == 0: print(f"{i}/{len(S)} {time.time()-t0:.0f}s", flush=True)
# mixed: odia clip + english clip (either order), short odia clips only
odia = [x for x in json.load(open(D / "data/manifest.json", encoding="utf8"))]
mixed = []
for e in random.sample(en, min(len(en), 400)):
    for _ in range(50):
        o = random.choice(odia)
        # manifest paths predate the openflow->vaani rename; resolve by filename
        try: wo, sr = librosa.load(str(D / "data/wavs" / Path(o["audio"]).name), sr=24000)
        except Exception: continue
        if len(wo) / 24000 < 6: break
    we, _ = librosa.load(e["audio"], sr=24000); gap = np.zeros(int(.25 * 24000), np.float32)
    first_odia = random.random() < 0.5
    w = np.concatenate([wo, gap, we] if first_odia else [we, gap, wo]).astype(np.float32)
    txt = f'{o["text"]} {e["text"]}' if first_odia else f'{e["text"]} {o["text"]}'
    p = D / f"data/en/mix_{len(mixed):04d}.wav"; W.write(p, 24000, w)
    mixed.append({"audio": str(p), "text": txt, "voice": "mix"})
json.dump(en + mixed, open(D / "data/manifest_mix.json", "w", encoding="utf8"), ensure_ascii=False)
print("DONE", len(en), len(mixed), flush=True)
