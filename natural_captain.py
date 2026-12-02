"""Captain (male, Sambalpuri) Voice Studio pack: the natural_ab lines spoken by OmniVoice in his enrolled voice,
with mood-conditioned Captain reference audio and real pitch-matched non-speech laugh/chuckle/sigh clips
-> vaani/data/natural_ab/captain/*.wav"""
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
import torch

from vaani import voice_studio_dashboard as vs
from vaani.alm.naturalness import EXPR_DIR, _TAG_RE, make_pause_fn
from vaani.natural_ab import LINES, OUT

SR = 24000
MOOD = {"lively": "excited", "warm": "warm", "calm": "sad", "serious": "serious"}

# Real human non-speech clips from data/expressions/, pitch- & formant-matched to Captain's 122.8 Hz F0.
EXPR_SRC = {
    "laugh":   ("laugh/laugh_08.wav", 1.000, 1.8, 0.78),  # 122.4 Hz native
    "chuckle": ("laugh/laugh_09.wav", 0.855, 0.85, 0.58), # 143.7 Hz -> 122.8 Hz
    "sigh":    ("sigh/sigh_01.wav",   0.752, 1.15, 0.52), # 163.3 Hz -> 122.8 Hz
}

# Derive mood-conditioned reference audio directly from captain_ref.wav (no other speaker's voice).
MOOD_REF_AF = {
    "lively":  "rubberband=pitch=1.09:tempo=1.08:formant=preserved,equalizer=f=3200:t=q:w=1.0:g=3.0",
    "warm":    "rubberband=pitch=1.02:tempo=0.98:formant=preserved,equalizer=f=220:t=q:w=1.0:g=2.0",
    "calm":    "rubberband=pitch=0.95:tempo=0.90:formant=preserved,lowpass=f=5500",
    "serious": "rubberband=pitch=0.94:tempo=0.95:formant=preserved,equalizer=f=1800:t=q:w=1.2:g=1.5",
}


def _ffmpeg_af(src: Path, dst: Path, af: str) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", af, "-ar", str(SR), "-ac", "1", str(dst)],
        check=True,
    )
    return dst


def _mood_ref(spk: dict, mood: str, cache_dir: Path) -> str:
    af = MOOD_REF_AF.get(mood)
    if not af:
        return spk["wav"]
    dst = cache_dir / f"captain_ref_{mood}.wav"
    if not dst.exists():
        _ffmpeg_af(Path(spk["wav"]), dst, af)
    return str(dst)


def captain_expr_clip(tag: str, rms: float, cache_dir: Path) -> np.ndarray:
    spec = EXPR_SRC.get(tag)
    if not spec:
        return np.zeros(int(0.30 * SR), np.float32)
    rel, pitch_ratio, max_s, gain = spec
    src = EXPR_DIR / rel
    if abs(pitch_ratio - 1.0) > 0.01:
        cached = cache_dir / f"captain_{tag}.wav"
        if not cached.exists():
            _ffmpeg_af(src, cached, f"rubberband=pitch={pitch_ratio:.3f}:formant=preserved")
        src = cached
    w, sr = sf.read(src, dtype="float32")
    w = w if w.ndim == 1 else w.mean(1)
    idx = np.flatnonzero(np.abs(w) > 0.012)
    w = w[idx[0]: idx[-1] + 1].copy() if len(idx) else w.copy()
    w = w[: int(max_s * SR)]
    w *= rms * gain / (float(np.sqrt(np.mean(w ** 2))) or 1e-6)
    f = min(len(w) // 2, int(0.03 * SR))
    if f:
        ramp = 0.5 * (1.0 - np.cos(np.linspace(0, np.pi, f, dtype=np.float32)))
        w[:f] *= ramp
        w[-f:] *= ramp[::-1]
    pad = np.zeros(int(0.10 * SR), np.float32)
    return np.concatenate([pad, np.clip(w, -0.95, 0.95), pad])


def render(text: str, mood: str, seed: int, spk: dict, model, cache_dir: Path) -> np.ndarray:
    from omnivoice.models.omnivoice import OmniVoiceGenerationConfig

    pause, parts = make_pause_fn(seed), []
    studio_mood = MOOD.get(mood, "neutral")
    sp_mul, ct_d, pt_d, gain = vs.MOOD_PROFILES.get(studio_mood, vs.MOOD_PROFILES["neutral"])
    ref_wav = _mood_ref(spk, mood, cache_dir)
    cfg = OmniVoiceGenerationConfig(
        num_step=32,
        guidance_scale=2.4,
        position_temperature=max(0.0, min(8.0, 5.0 + pt_d)),
        class_temperature=max(0.0, min(1.0, 0.22 + ct_d)),
    )
    eff_speed = max(0.75, min(1.30, sp_mul))

    for i, seg in enumerate(_TAG_RE.split(text)):
        if i % 2 == 0:
            if seg.strip():
                with vs._GEN_LOCK:
                    torch.manual_seed(seed * 10 + i)
                    w = model.generate(
                        text=seg.strip(),
                        language="ory",
                        ref_audio=ref_wav,
                        ref_text=spk["ref_text"] or None,
                        speed=eff_speed,
                        generation_config=cfg,
                    )[0]
                w = w.detach().cpu().numpy() if hasattr(w, "detach") else np.asarray(w)
                w = vs.trim_leading_breath(np.clip(w.squeeze().astype(np.float32), -0.98, 0.98), model.sampling_rate)
                w = np.clip(w * gain, -0.95, 0.95)
                parts += [w, np.zeros(int(pause(0.18) * SR), np.float32)]
        else:
            rms = float(np.sqrt(np.mean(parts[-2] ** 2))) if len(parts) >= 2 else 0.08
            parts.append(captain_expr_clip(seg.lower(), rms, cache_dir))
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


if __name__ == "__main__":
    d = OUT / "captain"
    cache_dir = d / "_refs"
    d.mkdir(parents=True, exist_ok=True)
    spk = next(s for s in vs.list_speakers() if s["id"] == "captain")
    model = vs._get_model()
    for i, (mood, text) in enumerate(LINES, 1):
        a = render(text, mood, i, spk, model, cache_dir)
        peak = float(np.max(np.abs(a)))
        sf.write(d / f"{i:02d}_{mood}.wav", a / peak * 0.89 if peak > 0.89 else a, SR)
        print(i, mood, round(len(a) / SR, 1), "s", flush=True)
