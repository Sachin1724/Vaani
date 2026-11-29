"""omni_gen.py -- OmniVoice (k2-fsa) baseline for the clone test. Run with .venv_omni/Scripts/python.exe.
Reads the same 10 s references and paragraph as clone_eval.py, writes eval/clone/omnivoice/<ref>.wav.
Reference transcripts come from eval/clone_refs/ref_text.json (written by clone_score.py --refs) so OmniVoice
does not fall back to its own ASR on Odia."""
import json, sys, time
from pathlib import Path
import soundfile as sf, torch
from omnivoice import OmniVoice

D = Path(__file__).resolve().parent
PARA = ("ନମସ୍କାର, ମୁଁ ମୀରା। ଆଜି ଆମେ ଓଡ଼ିଶାର ପାଗ ବିଷୟରେ କଥା ହେବା। ସକାଳୁ ଆକାଶ ମେଘୁଆ ଥିଲା, କିନ୍ତୁ ଦିନ ବେଳକୁ ଖରା ହେଲା। "
        "ଆପଣ ବାହାରକୁ ଯିବା ଆଗରୁ ଛତା ନେଇଯାଆନ୍ତୁ। ଧନ୍ୟବାଦ।")

refs = D / "eval/clone_refs"
texts = json.load(open(refs / "ref_text.json", encoding="utf8"))
out = D / "eval/clone/omnivoice"; out.mkdir(parents=True, exist_ok=True)
model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0", dtype=torch.float16)
for ref in sorted(refs.glob("*.wav")):
    t0 = time.time()
    w = model.generate(text=PARA, language="ory", ref_audio=str(ref), ref_text=texts.get(ref.stem), seed=0)[0]
    w = w.squeeze().float().cpu().numpy(); sr = model.sampling_rate
    sf.write(out / ref.name, w, sr)
    print(dict(ref=ref.stem, sec=round(len(w) / sr, 1), rtf=round((time.time() - t0) / (len(w) / sr), 2)), flush=True)
