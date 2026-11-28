"""
voice_studio_dashboard.py — Live Odia & Multilingual Voice Cloning Studio Dashboard
====================================================================================
Serves an interactive real-time voice cloning workbench at http://127.0.0.1:8788.
Run with the OmniVoice environment:
  vaani/alm/odia_finetune/.venv_omni/Scripts/python.exe -m vaani.voice_studio_dashboard
"""
import base64
import hashlib
import hmac
import http.cookies
import http.server
import secrets
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import warnings
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="transformers")

import numpy as np
import soundfile as sf
import torch

ROOT = Path(__file__).resolve().parent
ENROLLED_DIR = ROOT / "data" / "enrolled_speakers"
OUT_DIR = ROOT / "data" / "studio_takes"
PORT = int(os.environ.get("VAANI_STUDIO_PORT", "8788"))

FREE_MONTHLY_LIMIT = 5
TOPUP_PACK_CREDITS = 5
TOPUP_PACK_PRICE_INR = 20
# Named packs offered on the billing page: id -> (paragraphs, price in ₹)
TOPUP_PACKS = {"starter": (5, 20), "popular": (50, 180), "studio": (200, 650)}
MAX_PARAGRAPH_CHARS = 1500
REFILL_SECONDS = 30 * 86400

_MODEL = None
_MODEL_LOCK = threading.Lock()
_GEN_LOCK = threading.Lock()
_ENROLL_LOCK = threading.Lock()  # one enrollment at a time, so a voice's audio, profile and text stay together
_CREDITS_LOCK = threading.Lock()
MAX_BODY = 60 * 1024 * 1024  # ~90 s of WAV, base64-encoded, with room to spare  # one take at a time: the GPU is shared and the seed is process-wide
_TAKES = []


def _credits_path(path: Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    env = os.environ.get("VAANI_CREDITS_PATH")
    if env:
        return Path(env)
    return Path.home() / ".vaani" / "studio_credits.json"


def _load_credits_unlocked(path: Path, now: float) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    free_used = int(data.get("free_used", 0))
    paid_credits = max(0, int(data.get("paid_credits", 0)))
    total_generated = max(0, int(data.get("total_generated", 0)))
    reset_at = float(data.get("free_reset_at") or (now + REFILL_SECONDS))
    changed = not path.exists()
    if now >= reset_at:
        # Advance in 30-day increments so the reset schedule stays anchored like Claude's monthly quota
        cycles = int((now - reset_at) // REFILL_SECONDS) + 1
        reset_at += cycles * REFILL_SECONDS
        free_used = 0
        changed = True
    state = {
        "free_used": max(0, min(FREE_MONTHLY_LIMIT, free_used)),
        "free_reset_at": reset_at,
        "paid_credits": paid_credits,
        "total_generated": total_generated,
    }
    if changed:
        _save_credits_unlocked(path, state)
    return state


def _save_credits_unlocked(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)


def _format_credit_status(state: dict, now: float) -> dict:
    free_rem = max(0, FREE_MONTHLY_LIMIT - state["free_used"])
    paid = state["paid_credits"]
    secs_left = max(0.0, state["free_reset_at"] - now)
    return {
        "free_remaining": free_rem,
        "free_limit": FREE_MONTHLY_LIMIT,
        "free_used": state["free_used"],
        "paid_credits": paid,
        "total_available": free_rem + paid,
        "max_chars": MAX_PARAGRAPH_CHARS,
        "topup_price_inr": TOPUP_PACK_PRICE_INR,
        "topup_credits": TOPUP_PACK_CREDITS,
        "days_until_reset": max(1, int((secs_left + 86399) // 86400)),
        "reset_date_iso": datetime.fromtimestamp(state["free_reset_at"], tz=timezone.utc).strftime("%Y-%m-%d"),
        "total_generated": state["total_generated"],
    }


def get_credit_status(now: float | None = None, path: Path | None = None) -> dict:
    """Return current free/paid paragraph quota, auto-refilling if the 30-day cycle elapsed."""
    ts = time.time() if now is None else float(now)
    p = _credits_path(path)
    with _CREDITS_LOCK:
        return _format_credit_status(_load_credits_unlocked(p, ts), ts)


def validate_generation_request(text: str, now: float | None = None, path: Path | None = None) -> tuple[bool, int, str, dict]:
    """Validate paragraph character/token cap and available credits before synthesis."""
    ts = time.time() if now is None else float(now)
    p = _credits_path(path)
    if len(text) > MAX_PARAGRAPH_CHARS:
        status = get_credit_status(now=ts, path=p)
        return (
            False,
            400,
            f"Paragraph exceeds the {MAX_PARAGRAPH_CHARS}-character limit ({len(text)} chars). Split it into smaller paragraphs.",
            status,
        )
    with _CREDITS_LOCK:
        state = _load_credits_unlocked(p, ts)
        status = _format_credit_status(state, ts)
    if status["total_available"] <= 0:
        return (
            False,
            402,
            f"All {FREE_MONTHLY_LIMIT} free monthly paragraphs used (refills in {status['days_until_reset']}d). Top up ₹{TOPUP_PACK_PRICE_INR} for {TOPUP_PACK_CREDITS} more paragraphs.",
            status,
        )
    return True, 200, "", status


def consume_credit(now: float | None = None, path: Path | None = None) -> dict:
    """Consume 1 free monthly credit first, falling back to paid credits after synthesis succeeds."""
    ts = time.time() if now is None else float(now)
    p = _credits_path(path)
    with _CREDITS_LOCK:
        state = _load_credits_unlocked(p, ts)
        if state["free_used"] < FREE_MONTHLY_LIMIT:
            state["free_used"] += 1
        elif state["paid_credits"] > 0:
            state["paid_credits"] -= 1
        else:
            raise ValueError("No credits remaining")
        state["total_generated"] += 1
        _save_credits_unlocked(p, state)
        return _format_credit_status(state, ts)


def add_topup_credits(packs: int = 1, now: float | None = None, path: Path | None = None, paragraphs: int | None = None) -> dict:
    """Add paid paragraphs (packs of 5 for ₹20, or an exact count from TOPUP_PACKS) that never expire on monthly reset."""
    if packs < 1:
        raise ValueError("packs must be >= 1")
    add = paragraphs if paragraphs is not None else packs * TOPUP_PACK_CREDITS
    ts = time.time() if now is None else float(now)
    p = _credits_path(path)
    with _CREDITS_LOCK:
        state = _load_credits_unlocked(p, ts)
        state["paid_credits"] += add
        _save_credits_unlocked(p, state)
        return _format_credit_status(state, ts)


# ---- Local accounts: who may open the Studio on this machine ----
_USERS_LOCK = threading.Lock()
def _sessions_path() -> Path:
    return _users_path().with_name("studio_sessions.json")


def _tok_key(tok: str) -> str:
    return hashlib.sha256(tok.encode("utf-8")).hexdigest()  # only hashes on disk, never the cookie itself


def _load_sessions() -> dict:
    try:
        return json.loads(_sessions_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _save_sessions() -> None:
    p = _sessions_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(_SESSIONS), encoding="utf-8")
    tmp.replace(p)


_SESSIONS: dict[str, str] = {}  # token hash -> email, loaded in main() so restarts keep people signed in
SESSION_COOKIE = "vaani_session"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _users_path(path: Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    env = os.environ.get("VAANI_USERS_PATH")
    return Path(env) if env else Path.home() / ".vaani" / "studio_users.json"


def _load_users(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _save_users(p: Path, users: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000).hex()


def _public_user(email: str, u: dict) -> dict:
    return {"email": email, "name": u["name"], "created": u["created"]}


def create_user(name: str, email: str, password: str, path: Path | None = None) -> dict:
    name, email = name.strip(), email.strip().lower()
    if not name:
        raise ValueError("Enter your name.")
    if not _EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address, like you@studio.in.")
    if len(password) < 8:
        raise ValueError("Use a password of at least 8 characters.")
    p = _users_path(path)
    with _USERS_LOCK:
        users = _load_users(p)
        if email in users:
            raise ValueError("An account with this email already exists. Sign in instead.")
        salt = os.urandom(16)
        users[email] = {"name": name, "salt": salt.hex(), "hash": _hash_password(password, salt),
                        "created": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
        _save_users(p, users)
        return _public_user(email, users[email])


def verify_user(email: str, password: str, path: Path | None = None) -> dict | None:
    email = email.strip().lower()
    u = _load_users(_users_path(path)).get(email)
    if not u:
        _hash_password(password, b"timing-pad")  # same cost whether or not the email exists
        return None
    if not hmac.compare_digest(u["hash"], _hash_password(password, bytes.fromhex(u["salt"]))):
        return None
    return _public_user(email, u)


def change_password(email: str, current: str, new: str, path: Path | None = None) -> None:
    if not verify_user(email, current, path):
        raise ValueError("Your current password is not right.")
    if len(new) < 8:
        raise ValueError("Use a new password of at least 8 characters.")
    p = _users_path(path)
    with _USERS_LOCK:
        users = _load_users(p)
        salt = os.urandom(16)
        users[email].update(salt=salt.hex(), hash=_hash_password(new, salt))
        _save_users(p, users)


def get_user(email: str, path: Path | None = None) -> dict | None:
    u = _load_users(_users_path(path)).get(email)
    return _public_user(email, u) if u else None

BRAND_SAFE_MAP = [
    ("ବାଣୀ", "Vaani"),
    ("ମୀରା", "MIRA"),
    ("ସଚିନ", "Sachin"),
    ("ସଚିନ୍", "Sachin"),
    ("ଭଏସ୍ କ୍ଲୋନ୍", "voice clone"),
    ("ଭଏସ୍ କ୍ଲୋନ", "voice clone"),
]


def _get_model():
    global _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            from omnivoice import OmniVoice
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
            dtype = torch.float16 if device.startswith("cuda") else torch.float32
            print(f"[VoiceStudio] Loading OmniVoice on {device} ({dtype})...", flush=True)
            _MODEL = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map=device, dtype=dtype)
            print("[VoiceStudio] OmniVoice ready.", flush=True)
        return _MODEL


def list_speakers():
    ENROLLED_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for wav in sorted(ENROLLED_DIR.glob("*_ref.wav")):
        stem = wav.stem[:-4] if wav.stem.endswith("_ref") else wav.stem
        meta_p = ENROLLED_DIR / f"{stem}.json"
        ref_text, name, meta = "", stem.replace("_", " ").title(), {}
        if meta_p.exists():
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                ref_text = meta.get("text") or meta.get("transcript") or ""
                name = meta.get("name") or name  # an Odia name keeps its script; the id is only for files
            except Exception:
                pass
        items.append({"id": stem, "name": name, "wav": str(wav), "ref_text": ref_text,
                      "gender": meta.get("gender"), "duration_s": meta.get("duration_s"), "snr_db": meta.get("snr_db")})
    return items


# Local services (Vaani Kisan's phone line) speak with a saved voice through /api/service/*. The caller
# is software on this machine, not a Studio user, so no credits are charged; it must come from
# loopback and send the token kept in ~/.vaani/service_token (created on first start).
SERVICE_TOKEN_PATH = Path.home() / ".vaani" / "service_token"
SERVICE_MAX_CHARS = 600  # one spoken line, not a paragraph


def service_token() -> str:
    if SERVICE_TOKEN_PATH.exists():
        return SERVICE_TOKEN_PATH.read_text(encoding="utf-8").strip()
    SERVICE_TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_urlsafe(32)
    SERVICE_TOKEN_PATH.write_text(tok, encoding="utf-8")
    return tok


def speak_line(text: str, speaker_id: str, language: str, speed: float = 1.0, mood: str = "neutral") -> tuple[bytes, float]:
    """One line in a saved voice: WAV bytes and seconds. Raises KeyError for an unknown voice."""
    spk = next((s for s in list_speakers() if s["id"] == speaker_id), None)
    if not spk:
        raise KeyError(speaker_id)
    from omnivoice.models.omnivoice import OmniVoiceGenerationConfig
    model = _get_model()
    sp_mul, ct_d, pt_d, gain = MOOD_PROFILES.get(mood, MOOD_PROFILES["neutral"])
    eff_speed = max(0.75, min(1.30, float(speed) * sp_mul))
    cfg = OmniVoiceGenerationConfig(
        num_step=32 if mood != "neutral" else 28,
        guidance_scale=2.4 if mood != "neutral" else 2.2,
        position_temperature=max(0.0, min(8.0, 5.0 + pt_d)),
        class_temperature=max(0.0, min(1.0, 0.20 + ct_d)),
    )
    with _GEN_LOCK:
        torch.manual_seed(0)  # same line, same voice, same audio: callers can cache it
        w = model.generate(text=text, language=language, ref_audio=spk["wav"], ref_text=spk["ref_text"] or None,
                           speed=eff_speed, generation_config=cfg)[0]
    w = w.detach().cpu().numpy() if hasattr(w, "detach") else np.asarray(w)
    w = trim_leading_breath(np.clip(w.squeeze().astype(np.float32), -0.98, 0.98), model.sampling_rate)
    w = np.clip(w * gain, -0.98, 0.98)
    bio = io.BytesIO()
    sf.write(bio, w, model.sampling_rate, format="WAV", subtype="PCM_16")
    return bio.getvalue(), len(w) / model.sampling_rate


# Enrollment (quality checks + speaker fingerprint) needs onnxruntime, which lives in the app's Python, not this one.
ENROLL_SCRIPT = """
import json, sys
from vaani.engine.enrollment import get_enrollment_manager
p = get_enrollment_manager().enroll_speaker(sys.argv[1], sys.argv[2], speaker_id=sys.argv[3])
print(json.dumps({k: p[k] for k in ("speaker_id", "name", "duration_s", "snr_db", "gender")}))
"""


def enroll_voice(name: str, wav_bytes: bytes, text: str = "") -> dict:
    """Save a recording as an enrolled speaker (a new one, or re-enroll an existing id)."""
    name = name.strip()
    if not name:
        raise ValueError("Name the voice first.")
    # file id: English letters as typed, else a stable hash, so the same Odia name re-enrolls the same voice
    sid = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "voice_" + hashlib.md5(name.encode("utf-8")).hexdigest()[:8]
    with _ENROLL_LOCK:
        return _enroll(name, sid, wav_bytes, text)


def _enroll(name: str, sid: str, wav_bytes: bytes, text: str) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = OUT_DIR / f"enroll_{uuid.uuid4().hex[:8]}.wav"
    tmp.write_bytes(wav_bytes)
    py = os.environ.get("VAANI_APP_PYTHON") or shutil.which("python") or "python"
    # this venv's launcher variables would make the other Python load this one's standard library
    env = {k: v for k, v in os.environ.items() if k not in ("__PYVENV_LAUNCHER__", "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV")}
    env["PYTHONIOENCODING"] = "utf-8"
    try:  # an argument list, no shell: the name reaches the script as one argv string
        r = subprocess.run([py, "-c", ENROLL_SCRIPT, name, str(tmp), sid], cwd=str(ROOT.parent), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=180, env=env)
    finally:
        tmp.unlink(missing_ok=True)
    if r.returncode != 0:
        last = (r.stderr.strip().splitlines() or ["Enrollment failed"])[-1]
        raise ValueError(last.split("quality check failed:", 1)[-1].split("Error: ", 1)[-1].strip())
    profile = json.loads(r.stdout.strip().splitlines()[-1])
    meta_p = ENROLLED_DIR / f"{sid}.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    meta["text"] = text.strip()  # what was read aloud: OmniVoice clones better with the reference transcript
    meta_p.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return profile


def normalize_brand_names(text: str, enabled: bool = True) -> str:
    if not enabled:
        return text
    # longest spelling first, or "ସଚିନ" would match inside "ସଚିନ୍" and strand its virama
    for bad, good in sorted(BRAND_SAFE_MAP, key=lambda p: -len(p[0])):
        text = text.replace(bad, good)
    return text


HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Vaani Voice Studio — Live Odia Cloning &amp; Paragraph Workbench</title>
<link rel="preconnect" href="https://api.fontshare.com">
<link rel="stylesheet" href="https://api.fontshare.com/v2/css?f[]=general-sans@400,500,600&display=swap">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&display=swap">
<script src="https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/animejs@3.2.2/lib/anime.min.js"></script>
<style>
  :root {
    --bg: #F5EFE6; --surface: #EFE8DA; --surface-2: #E8DFCA; --ink: #1E2A36;
    --body: #2F3D4B; --soft: #4A5868; --accent: #7895B2; --deep: #2E4560;
    --ok: #15803D; --edge: rgba(30,42,54,.12); --r: 20px;
    --font: 'General Sans', 'Segoe UI', system-ui, sans-serif;
  }
  [data-theme="dark"] {
    --bg: #121820; --surface: #1A232E; --surface-2: #222E3C; --ink: #F5EFE6;
    --body: #D6DFEA; --soft: #8FA0B3; --accent: #7895B2; --deep: #9BB7D4;
    --ok: #4ADE80; --edge: rgba(245,239,230,.12);
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--body); font: 15px/1.5 var(--font); padding: 16px 24px; }
  .wrap { width: 100%; max-width: none; margin: 0; display: grid; gap: 16px; min-height: calc(100vh - 32px); align-content: start; }
  header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
  .brand { display: flex; align-items: center; gap: 12px; }
  .mark { width: 48px; height: 22px; border-radius: 999px; background: var(--accent); display: flex; align-items: center; justify-content: center; gap: 2.5px; }
  .mark i { width: 2.5px; border-radius: 2px; background: #1E2A36; height: calc(var(--h) * .15px); display: block; }
  h1 { margin: 0; font-size: 22px; font-weight: 600; color: var(--ink); letter-spacing: -0.025em; }
  .sub { font-size: 13px; color: var(--soft); }
  .head-r { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .grid { display: grid; grid-template-columns: minmax(320px, 400px) minmax(0, 1fr); gap: 18px; align-items: start; }
  .card { background: var(--surface); border: 1px solid var(--edge); border-radius: var(--r); padding: 18px; display: grid; gap: 14px; min-width: 0; }
  .card h2 { margin: 0; font-size: 15px; font-weight: 600; color: var(--ink); letter-spacing: -0.01em; }
  .sliders-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 14px; align-items: end; }
  label.fld { display: grid; gap: 6px; font-size: 13px; font-weight: 500; color: var(--ink); }
  select, input[type="number"], textarea {
    width: 100%; border-radius: 12px; border: 1px solid var(--edge);
    background: var(--bg); color: var(--ink); font: inherit; padding: 10px 12px;
  }
  textarea { min-height: 210px; resize: vertical; font-size: 16px; line-height: 1.55; }
  .sl-row { display: grid; gap: 4px; }
  .sl-top { display: flex; justify-content: space-between; font-size: 13px; color: var(--soft); }
  .sl-top b { color: var(--ink); font-variant-numeric: tabular-nums; }
  input[type="range"] { width: 100%; accent-color: var(--deep); cursor: pointer; }
  .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .btn { min-height: 42px; padding: 0 18px; border-radius: 999px; border: 0; font: inherit; font-weight: 500; cursor: pointer; background: var(--ink); color: var(--bg); transition: transform .15s, opacity .15s; }
  .btn:hover { opacity: .92; }
  .btn:active { transform: scale(.98); }
  .btn:disabled { opacity: .45; cursor: wait; }
  .btn.quiet { background: var(--surface-2); color: var(--ink); border: 1px solid var(--edge); }
  .btn.rec { background: #B42318; color: #fff; }
  .presets { display: flex; gap: 8px; flex-wrap: wrap; }
  .pbtn { border: 1px solid var(--edge); background: var(--bg); color: var(--ink); border-radius: 999px; padding: 6px 12px; font-size: 12.5px; cursor: pointer; }
  .pbtn:hover { background: var(--surface-2); }
  .player-box { background: var(--bg); border: 1px solid var(--edge); border-radius: 16px; padding: 16px; display: grid; gap: 12px; }
  audio { width: 100%; }
  .stats { display: flex; gap: 12px; flex-wrap: wrap; font-size: 12.5px; color: var(--soft); font-variant-numeric: tabular-nums; }
  .stats b { color: var(--ink); }
  .take { background: var(--bg); border: 1px solid var(--edge); border-radius: 14px; padding: 12px 14px; display: grid; gap: 8px; }
  .take-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; font-size: 12.5px; color: var(--soft); }
  .chk { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--ink); cursor: pointer; }
  .rec-box { display: grid; gap: 10px; padding: 14px; border-radius: 16px; background: var(--bg); border: 1px solid var(--edge); transition: border-color .2s, box-shadow .2s; }
  .rec-box.live { border-color: #B42318; box-shadow: 0 0 0 3px rgba(180,35,24,.14); }
  .rec-box textarea { min-height: 88px; font-size: 15px; background: var(--surface); }
  .rec-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
  .rec-time { font-size: 13px; color: var(--soft); font-variant-numeric: tabular-nums; display: flex; align-items: center; gap: 6px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--soft); opacity: .5; }
  .rec-box.live .dot { background: #B42318; opacity: 1; animation: blink 1s ease-in-out infinite; }
  @keyframes blink { 50% { opacity: .25; } }
  .meter { height: 8px; border-radius: 99px; background: var(--surface-2); overflow: hidden; }
  .meter span { display: block; height: 100%; background: var(--ok); transform-origin: left; transform: scaleX(0); transition: transform .08s linear; }
  .meter.hot span { background: #B42318; }
  .enroll-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
  .enroll-row input { width: 100%; border-radius: 12px; border: 1px solid var(--edge); background: var(--surface); color: var(--ink); font: inherit; padding: 10px 12px; }
  .pill-credit { padding: 7px 14px; border-radius: 999px; background: var(--surface); border: 1px solid var(--edge); font-size: 13px; font-weight: 500; color: var(--ink); font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; box-shadow: inset 0 1px 0 rgba(255,255,255,.35); }
  .pill-credit.low { border-color: #B42318; color: #B42318; }
  .meter-txt { font-size: 12.5px; color: var(--soft); font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; margin-left: auto; }
  .meter-txt.over { color: #B42318; font-weight: 600; }
  .card { box-shadow: inset 0 1px 0 rgba(255,255,255,.28), 0 18px 40px -22px rgba(30,42,54,.14); }
  [data-theme="dark"] .card { box-shadow: inset 0 1px 0 rgba(255,255,255,.08), 0 18px 40px -22px rgba(0,0,0,.45); }
  .orb-stage {
    display: grid; grid-template-columns: 156px minmax(0, 1fr); gap: 18px; align-items: center;
    padding: 16px 20px; border-radius: var(--r); background: var(--surface); border: 1px solid var(--edge);
    box-shadow: inset 0 1px 0 rgba(255,255,255,.32), 0 20px 44px -24px rgba(30,42,54,.16);
    transform-style: preserve-3d; transition: border-color .25s ease;
  }
  .orb-stage.synthesizing { border-color: var(--accent); }
  .orb-wrap { position: relative; width: 156px; height: 156px; border-radius: 999px; overflow: hidden; background: radial-gradient(circle at 35% 30%, rgba(120,149,178,.18), transparent 70%); cursor: grab; }
  .orb-wrap:active { cursor: grabbing; }
  .orb-wrap canvas { width: 100%; height: 100%; display: block; }
  .orb-meta { display: grid; gap: 10px; min-width: 0; }
  .orb-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .live-chip { display: inline-flex; align-items: center; gap: 7px; font-size: 12px; font-family: 'JetBrains Mono', monospace; padding: 4px 10px; border-radius: 999px; background: var(--bg); border: 1px solid var(--edge); color: var(--ink); }
  .live-chip i { width: 7px; height: 7px; border-radius: 50%; background: var(--ok); display: block; }
  .orb-stage.synthesizing .live-chip i { background: var(--deep); }
  .loader-track { display: none; gap: 8px; align-items: center; }
  .loader-track.active { display: grid; }
  .shimmer-bar { height: 6px; border-radius: 999px; background: var(--surface-2); overflow: hidden; position: relative; }
  .shimmer-bar span { display: block; width: 42%; height: 100%; border-radius: 999px; background: linear-gradient(90deg, transparent, var(--accent), var(--deep), transparent); }
  .eq-bars { display: flex; align-items: center; gap: 4px; height: 18px; }
  .eq-bars i { width: 3px; height: 6px; border-radius: 2px; background: var(--deep); display: block; }
  .btn { position: relative; overflow: hidden; }
  .ripple { position: absolute; border-radius: 50%; background: rgba(255,255,255,.32); pointer-events: none; transform: scale(0); }
  @media (prefers-reduced-motion: reduce) { .rec-box.live .dot { animation: none; } .meter span { transition: none; } }
  @media (max-width: 900px) { .grid { grid-template-columns: 1fr; } .orb-stage { grid-template-columns: 1fr; justify-items: start; } }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <span class="mark" aria-hidden="true"><i style="--h:40"></i><i style="--h:85"></i><i style="--h:100"></i><i style="--h:60"></i><i style="--h:80"></i></span>
      <div>
        <h1>Vaani Voice Studio</h1>
        <div class="sub">Real-time Odia &amp; Multilingual Voice Cloning Workbench</div>
      </div>
    </div>
    <div class="head-r">
      <span class="pill-credit" id="creditBadge">Loading credits…</span>
      <button class="btn quiet" type="button" id="topupBtn">+ ₹20 (5 Paras)</button>
      <button class="btn quiet" type="button" id="themeBtn">Theme</button>
    </div>
  </header>

  <div class="grid">
    <aside class="card stagger-in">
      <h2>1. Voice &amp; Acoustic Controls</h2>
      <label class="fld">
        Enrolled Speaker
        <select id="speakerSel"></select>
      </label>

      <div class="rec-box" id="recBox">
        <label class="fld" for="recScript">Read this aloud while recording</label>
        <textarea id="recScript" spellcheck="false">ନମସ୍କାର, ମୁଁ ମୋ ନିଜ ସ୍ୱରରେ କଥା ହେଉଛି। ଆଜି ପାଗ ବହୁତ ଭଲ ଅଛି, and I am recording my voice for Vaani.</textarea>
        <div class="meter" id="meter" aria-hidden="true"><span id="meterFill"></span></div>
        <div class="rec-row">
          <button class="btn quiet" type="button" id="recBtn">Record</button>
          <span class="rec-time"><span class="dot"></span><span id="recTimer">Up to 10 s</span></span>
          <label class="btn quiet" style="display:inline-flex;align-items:center;justify-content:center;cursor:pointer;margin-left:auto">
            Upload Audio
            <input type="file" id="wavUpload" accept=".wav,.flac,.ogg,.mp3,audio/wav,audio/flac,audio/ogg,audio/mpeg" hidden>
          </label>
        </div>
        <audio id="recPreview" controls hidden></audio>
        <div class="enroll-row" id="enrollRow" hidden>
          <input id="enrollName" placeholder="Voice name, e.g. sachin…" autocomplete="off" spellcheck="false" aria-label="Voice name">
          <button class="btn" type="button" id="enrollBtn">Save as Voice</button>
        </div>
        <div class="sub" id="recStatus" aria-live="polite">Using the enrolled voice above.</div>
      </div>

      <label class="fld">
        Language
        <select id="langSel">
          <option value="ory">Odia (ଓଡ଼ିଆ)</option>
          <option value="en">English (Indian / Global)</option>
          <option value="hi">Hindi (हिंदी)</option>
        </select>
      </label>

      <div class="sliders-grid">
        <div class="sl-row">
          <div class="sl-top"><span>Voice Temp</span><b id="ctVal">0.20</b></div>
          <input type="range" id="ctSlider" min="0" max="1" step="0.05" value="0.20">
        </div>
        <div class="sl-row">
          <div class="sl-top"><span>Prosody Temp</span><b id="ptVal">5.0</b></div>
          <input type="range" id="ptSlider" min="0" max="8" step="0.5" value="5.0">
        </div>
        <div class="sl-row">
          <div class="sl-top"><span>Speed</span><b id="spVal">1.00×</b></div>
          <input type="range" id="spSlider" min="0.80" max="1.25" step="0.05" value="1.00">
        </div>
        <div class="sl-row">
          <div class="sl-top"><span>Guidance</span><b id="gsVal">2.2</b></div>
          <input type="range" id="gsSlider" min="1.0" max="4.0" step="0.2" value="2.2">
        </div>
        <div class="sl-row">
          <div class="sl-top"><span>Quality Steps</span><b id="stVal">28</b></div>
          <input type="range" id="stSlider" min="16" max="40" step="4" value="28">
        </div>
        <label class="fld">
          Seed (-1 random)
          <input type="number" id="seedInp" value="0" min="-1" max="9999">
        </label>
      </div>
      <label class="chk">
        <input type="checkbox" id="brandNorm" checked>
        <span>Brand-safe pronunciation (Vaani, MIRA, Sachin stay crisp)</span>
      </label>
    </aside>

    <main style="display:grid;gap:18px;min-width:0">
      <section class="orb-stage stagger-in" id="orbStage">
        <div class="orb-wrap" id="orbWrap" title="Drag or move pointer to interact with 3D acoustic shader">
          <canvas id="orbCanvas"></canvas>
        </div>
        <div class="orb-meta">
          <div class="orb-head">
            <span class="live-chip"><i id="orbDot"></i><span id="orbState">ACOUSTIC SHADER READY</span></span>
            <span class="sub">Interactive 3D GLSL Voice Field · Move pointer or play a take</span>
          </div>
          <div class="sub" id="orbSub">OmniVoice zero-shot Odia &amp; multilingual cloning engine standing by on GPU/CPU.</div>
          <div class="loader-track" id="synthLoader" aria-live="polite">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px">
              <div class="eq-bars" id="eqBars"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
              <span class="sub" style="font-family:'JetBrains Mono',monospace;font-size:12px" id="loaderPhase">Encoding voice timbre &amp; Odia prosody…</span>
            </div>
            <div class="shimmer-bar"><span id="shimmerBeam"></span></div>
          </div>
        </div>
      </section>

      <section class="card stagger-in">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
          <h2>2. Paragraph Retest Workbench</h2>
          <div class="presets">
            <button type="button" class="pbtn" data-p="intro">Vaani Intro (Odia)</button>
            <button type="button" class="pbtn" data-p="weather">Odisha Weather</button>
            <button type="button" class="pbtn" data-p="farmer">Farmer Helpline</button>
            <button type="button" class="pbtn" data-p="mix">Odia + English Tech</button>
          </div>
        </div>

        <textarea id="paraTxt">ନମସ୍କାର, ମୁଁ Sachin। ଆଜି ଆମେ ଓଡ଼ିଆରେ କଥା ହେଉଛୁ। Vaani ଏବେ ଆପଣଙ୍କ ନିଜ ସ୍ୱରରେ ଓଡ଼ିଆ ପାରାଗ୍ରାଫ୍ ପଢ଼ିପାରିବ ଏବଂ ଆପଣଙ୍କ voice clone କରିପାରିବ। ଧନ୍ୟବାଦ।</textarea>

        <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
          <button class="btn" type="button" id="genBtn">Generate Cloned Speech</button>
          <span class="sub" id="genStatus">Ready on local GPU/CPU</span>
          <span class="meter-txt" id="charMeter">0 / 1,500 chars</span>
        </div>

        <div class="player-box" id="playerBox" style="display:none">
          <audio id="audioEl" controls autoplay></audio>
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
            <div class="stats" id="outStats"></div>
            <a class="btn quiet" id="dlLink" download="vaani_cloned.wav">Download .WAV</a>
          </div>
          <div class="sub" id="normText"></div>
        </div>
      </section>

      <section class="card stagger-in">
        <h2>3. Real-Time Retest Takes (Compare Parameters)</h2>
        <div id="takesList" style="display:grid;gap:10px">
          <div class="sub">No takes generated yet — tweak Temperature or Speed above and click Generate.</div>
        </div>
      </section>
    </main>
  </div>
</div>

<script>
const PRESETS = {
  intro: 'ନମସ୍କାର, ମୁଁ Sachin। ଆଜି ଆମେ ଓଡ଼ିଆରେ କଥା ହେଉଛୁ। Vaani ଏବେ ଆପଣଙ୍କ ନିଜ ସ୍ୱରରେ ଓଡ଼ିଆ ପାରାଗ୍ରାଫ୍ ପଢ଼ିପାରିବ ଏବଂ ଆପଣଙ୍କ voice clone କରିପାରିବ। ଧନ୍ୟବାଦ।',
  weather: 'ଆଜି ଭୁବନେଶ୍ୱରରେ ପାଗ ଖୁବ୍ ସୁନ୍ଦର ଅଛି। ସକାଳୁ ହାଲୁକା ପବନ ବହୁଛି ଆଉ ସନ୍ଧ୍ୟା ବେଳକୁ ବର୍ଷା ହେବାର ସମ୍ଭାବନା ରହିଛି।',
  farmer: 'ନମସ୍କାର ଚାଷୀ ଭାଇ, ଧାନ ଫସଲରେ ପୋକ ଲାଗିଥିଲେ ସକାଳ କିମ୍ବା ସନ୍ଧ୍ୟାରେ ନିମ୍ବ ତେଲ ସ୍ପ୍ରେ କରନ୍ତୁ।',
  mix: 'ଆଜି ଆମେ ଓଡ଼ିଆ ପଡକାଷ୍ଟ ପାଇଁ MIRA ଏବଂ Vaani Studio ରେ ନୂଆ voice clone test କରୁଛୁ, ଯାହା very fast କାମ କରୁଛି।'
};
const $ = id => document.getElementById(id);
let customRefB64 = null, customRefText = '';
let maxCharsLimit = 1500;

function renderCredits(c) {
  if (!c) return;
  maxCharsLimit = c.max_chars || 1500;
  const el = $('creditBadge');
  el.textContent = `${c.free_remaining}/${c.free_limit} Free · ${c.paid_credits} Paid · Refills ${c.days_until_reset}d`;
  el.classList.toggle('low', c.total_available <= 0);
  updateCharMeter();
}

function updateCharMeter() {
  const n = ($('paraTxt').value || '').trim().length;
  const tok = n ? Math.max(1, Math.ceil(n / 4)) : 0;
  const el = $('charMeter');
  el.textContent = `${n} / ${maxCharsLimit.toLocaleString()} chars (~${tok} tokens)`;
  el.classList.toggle('over', n > maxCharsLimit);
}

async function loadCredits() {
  try { renderCredits(await (await fetch('/api/credits')).json()); } catch (_) {}
}
loadCredits();
$('paraTxt').addEventListener('input', updateCharMeter);

$('topupBtn').onclick = async () => {
  if (!confirm('Add 5 paragraph credits for ₹20? (Local UPI / Razorpay test mode)')) return;
  $('topupBtn').disabled = true;
  try {
    const r = await fetch('/api/topup', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ packs: 1 }) });
    const d = await r.json();
    if (d.error) throw new Error(d.error);
    renderCredits(d.credits);
    $('genStatus').textContent = `Added +${d.added} paid paragraph credits (₹${d.amount_inr}).`;
  } catch (e) {
    $('genStatus').textContent = 'Top-up error: ' + e.message;
  } finally {
    $('topupBtn').disabled = false;
  }
};

$('themeBtn').onclick = () => {
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  document.documentElement.setAttribute('data-theme', dark ? 'light' : 'dark');
};
for (const [sl, lbl, fmt] of [
  ['ctSlider','ctVal', v => Number(v).toFixed(2)],
  ['ptSlider','ptVal', v => Number(v).toFixed(1)],
  ['spSlider','spVal', v => Number(v).toFixed(2) + '×'],
  ['gsSlider','gsVal', v => Number(v).toFixed(1)],
  ['stSlider','stVal', v => v],
]) $(sl).oninput = () => $(lbl).textContent = fmt($(sl).value);

document.querySelectorAll('.pbtn').forEach(b => b.onclick = () => { $('paraTxt').value = PRESETS[b.dataset.p]; updateCharMeter(); });

async function loadSpeakers(pick) {
  const list = await (await fetch('/api/speakers')).json();
  $('speakerSel').replaceChildren(...list.map(s => new Option(s.name, s.id)));
  const want = pick || 'sachin';
  if (list.some(s => s.id === want)) $('speakerSel').value = want;
}
loadSpeakers();
$('speakerSel').onchange = () => {  // picking a saved voice drops an unsaved recording
  customRefB64 = null; customRefText = '';
  $('recStatus').textContent = 'Using the enrolled voice above.';
};

const b64 = u8 => { let bin = ''; for (let i = 0; i < u8.length; i += 8192) bin += String.fromCharCode(...u8.subarray(i, i + 8192)); return btoa(bin); };
function useRef(bytes, type, label, text) {
  customRefB64 = b64(bytes); customRefText = text;
  $('recPreview').src = URL.createObjectURL(new Blob([bytes], { type }));
  $('recPreview').hidden = false;
  $('enrollRow').hidden = false;
  $('enrollName').value = $('enrollName').value || $('speakerSel').value || '';
  $('recStatus').textContent = label + ' · the next take uses it. Save it to keep it as a voice.';
}

$('wavUpload').onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  useRef(new Uint8Array(await f.arrayBuffer()), f.type || 'audio/wav', 'Upload ready: ' + f.name, '');
  e.target.value = '';
};

const REC_MAX = 10, REC_MIN = 3;
let rec = null;
$('recBtn').onclick = () => rec ? stopRec() : startRec();

async function startRec() {
  customRefB64 = null; customRefText = '';
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true } }); }
  catch (err) { $('recStatus').textContent = 'Microphone blocked (' + err.message + '). Allow it from the address bar, then press Record.'; return; }
  const ctx = new AudioContext();
  const src = ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser(); an.fftSize = 1024;
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks = [];
  proc.onaudioprocess = e => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  src.connect(an); src.connect(proc); proc.connect(ctx.destination);
  rec = { ctx, stream, src, proc, chunks, t0: performance.now() };
  $('recBtn').textContent = 'Stop'; $('recBtn').classList.add('rec'); $('recBox').classList.add('live');
  $('recPreview').hidden = true; $('enrollRow').hidden = true;
  $('recStatus').textContent = 'Recording. Read the line above in your normal voice.';
  const buf = new Float32Array(an.fftSize);
  const tick = () => {
    if (!rec) return;
    an.getFloatTimeDomainData(buf);
    let peak = 0; for (const x of buf) peak = Math.max(peak, Math.abs(x));
    $('meterFill').style.transform = `scaleX(${Math.min(1, peak * 1.6)})`;
    $('meter').classList.toggle('hot', peak > 0.95);
    const sec = (performance.now() - rec.t0) / 1000;
    $('recTimer').textContent = `${sec.toFixed(1)} / ${REC_MAX} s`;
    if (sec >= REC_MAX) return stopRec();
    requestAnimationFrame(tick);
  };
  tick();
}

function stopRec() {
  const { ctx, stream, src, proc, chunks } = rec; rec = null;
  proc.disconnect(); src.disconnect(); stream.getTracks().forEach(t => t.stop());
  const rate = ctx.sampleRate; ctx.close();
  $('recBtn').textContent = 'Record Again'; $('recBtn').classList.remove('rec'); $('recBox').classList.remove('live');
  $('meterFill').style.transform = 'scaleX(0)'; $('meter').classList.remove('hot');
  const len = chunks.reduce((a, c) => a + c.length, 0);
  $('recTimer').textContent = `${(len / rate).toFixed(1)} s recorded`;
  if (len / rate < REC_MIN) { $('recStatus').textContent = `Too short. Record at least ${REC_MIN} seconds.`; return; }
  const pcm = new Int16Array(len);
  let off = 0;
  for (const c of chunks) for (let i = 0; i < c.length; i++) pcm[off++] = Math.max(-1, Math.min(1, c[i])) * 32767;
  const wav = new ArrayBuffer(44 + pcm.byteLength), v = new DataView(wav);
  const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  ws(0,'RIFF'); v.setUint32(4,36+pcm.byteLength,true); ws(8,'WAVEfmt '); v.setUint32(16,16,true);
  v.setUint16(20,1,true); v.setUint16(22,1,true); v.setUint32(24,rate,true); v.setUint32(28,rate*2,true);
  v.setUint16(32,2,true); v.setUint16(34,16,true); ws(36,'data'); v.setUint32(40,pcm.byteLength,true);
  new Int16Array(wav, 44).set(pcm);
  useRef(new Uint8Array(wav), 'audio/wav', `New recording (${(len / rate).toFixed(1)} s)`, $('recScript').value);
}

$('enrollBtn').onclick = async () => {
  const name = $('enrollName').value.trim();
  if (!name) { $('enrollName').focus(); $('recStatus').textContent = 'Name the voice first.'; return; }
  const id = name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  if ([...$('speakerSel').options].some(o => (id && o.value === id) || o.textContent === name) && !confirm(`Replace the saved voice "${name}" with this recording?`)) return;
  $('enrollBtn').disabled = true; $('enrollBtn').textContent = 'Saving…';
  try {
    const r = await fetch('/api/enroll', { method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ name, wav_b64: customRefB64, text: customRefText }) });
    const d = await r.json();
    if (d.error) throw new Error(d.error);
    await loadSpeakers(d.speaker_id);
    customRefB64 = null; customRefText = '';
    $('enrollRow').hidden = true;
    $('recStatus').textContent = `Saved as ${d.name}: ${d.duration_s} s, ${d.snr_db} dB clean. It's selected above.`;
  } catch (err) {
    $('recStatus').textContent = 'Not saved: ' + err.message;
  } finally {
    $('enrollBtn').disabled = false; $('enrollBtn').textContent = 'Save as Voice';
  }
};

$('genBtn').onclick = async () => {
  $('genBtn').disabled = true;
  $('genStatus').textContent = 'Synthesizing in your cloned voice...';
  if (window.__vaaniSetSynth) window.__vaaniSetSynth(true);
  try {
    const body = {
      speaker: $('speakerSel').value,
      custom_wav_b64: customRefB64,
      custom_ref_text: customRefText,
      text: $('paraTxt').value,
      language: $('langSel').value,
      class_temperature: parseFloat($('ctSlider').value),
      position_temperature: parseFloat($('ptSlider').value),
      speed: parseFloat($('spSlider').value),
      guidance_scale: parseFloat($('gsSlider').value),
      num_step: parseInt($('stSlider').value, 10),
      seed: parseInt($('seedInp').value, 10),
      brand_safe: $('brandNorm').checked,
    };
    const r = await fetch('/api/generate', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
    const d = await r.json();
    if (d.credits) renderCredits(d.credits);
    if (d.error) throw new Error(d.error);
    $('playerBox').style.display = 'grid';
    $('audioEl').src = d.audio_url;
    $('dlLink').href = d.audio_url;
    $('outStats').innerHTML = `<span>Audio: <b>${d.sec}s</b></span><span>Latency: <b>${d.took}s</b></span><span>RTF: <b>${d.rtf}</b></span><span>Temp: <b>${body.class_temperature}</b></span>`;
    $('normText').textContent = 'Spoken text: ' + d.spoken_text;
    $('genStatus').textContent = 'Ready';
    const card = document.createElement('div');
    card.className = 'take';
    const top = document.createElement('div'), who = document.createElement('span'), took = document.createElement('span');
    const name = document.createElement('b'), said = document.createElement('div'), audio = document.createElement('audio');
    top.className = 'take-top';
    name.textContent = $('speakerSel').selectedOptions[0]?.text || body.speaker;
    who.append(name, ` · T=${body.class_temperature} · Speed=${body.speed}× · ${d.sec}s`);
    took.textContent = `${d.took}s`;
    top.append(who, took);
    said.textContent = d.spoken_text;
    audio.controls = true; audio.src = d.audio_url;
    card.append(top, said, audio);
    if ($('takesList').querySelector('.sub')) $('takesList').innerHTML = '';
    $('takesList').prepend(card);
    if (window.anime) {
      anime({ targets: card, opacity: [0, 1], translateY: [14, 0], scale: [0.98, 1], duration: 520, easing: 'spring(1, 90, 15, 0)' });
    }
  } catch (e) {
    $('genStatus').textContent = 'Error: ' + e.message;
  } finally {
    if (window.__vaaniSetSynth) window.__vaaniSetSynth(false);
    $('genBtn').disabled = false;
  }
};

// --- 3D Interactive GLSL Acoustic Shader Orb + Anime.js Micro-Interactions ---
(function initStudioMotion() {
  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let targetEnergy = 0.14, currentEnergy = 0.14, isSynth = false;
  let pointerX = 0, pointerY = 0;

  if (window.anime && !reduced) {
    anime({
      targets: '.stagger-in',
      opacity: [0, 1],
      translateY: [16, 0],
      delay: anime.stagger(65),
      duration: 620,
      easing: 'spring(1, 95, 16, 0)'
    });
    anime({
      targets: '#orbDot',
      scale: [1, 1.45, 1],
      opacity: [0.7, 1, 0.7],
      duration: 2200,
      loop: true,
      easing: 'easeInOutSine'
    });
  }

  // Click ripple + spring micro-press on all buttons
  document.addEventListener('pointerdown', e => {
    const btn = e.target.closest('.btn, .pbtn');
    if (!btn || reduced) return;
    if (btn.classList.contains('btn')) {
      const r = document.createElement('span');
      const rect = btn.getBoundingClientRect();
      const sz = Math.max(rect.width, rect.height);
      r.className = 'ripple';
      r.style.cssText = `width:${sz}px;height:${sz}px;left:${e.clientX - rect.left - sz/2}px;top:${e.clientY - rect.top - sz/2}px`;
      btn.appendChild(r);
      if (window.anime) anime({ targets: r, scale: [0, 2.2], opacity: [0.55, 0], duration: 480, easing: 'easeOutQuad', complete: () => r.remove() });
      else setTimeout(() => r.remove(), 480);
    }
    if (window.anime) anime({ targets: btn, scale: [1, 0.96, 1], duration: 280, easing: 'spring(1, 110, 14, 0)' });
  });

  // Shimmer & EQ animation during synthesis
  let eqAnim = null, beamAnim = null;
  window.__vaaniSetSynth = active => {
    isSynth = active;
    targetEnergy = active ? 1.0 : 0.14;
    $('orbStage').classList.toggle('synthesizing', active);
    $('synthLoader').classList.toggle('active', active);
    $('orbState').textContent = active ? 'SYNTHESIZING ODIA VOICE' : 'ACOUSTIC SHADER READY';
    $('orbSub').textContent = active ? 'Generating cloned neural speech tokens and waveform harmonics...' : 'OmniVoice zero-shot Odia & multilingual cloning engine standing by on GPU/CPU.';
    if (window.anime && !reduced) {
      if (active) {
        beamAnim = anime({ targets: '#shimmerBeam', translateX: ['-110%', '260%'], duration: 1250, loop: true, easing: 'easeInOutSine' });
        eqAnim = anime({ targets: '#eqBars i', height: [4, 18], direction: 'alternate', loop: true, delay: anime.stagger(85), duration: 360, easing: 'easeInOutQuad' });
      } else {
        if (beamAnim) beamAnim.pause();
        if (eqAnim) eqAnim.pause();
      }
    }
  };

  // Three.js GLSL Vertex + Fragment Shader Orb
  const canvas = $('orbCanvas'), wrap = $('orbWrap');
  if (!window.THREE || !canvas) return;
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(156, 156, false);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
  camera.position.z = 3.1;

  const uniforms = {
    uTime: { value: 0 },
    uEnergy: { value: 0.14 },
    uMouse: { value: new THREE.Vector2(0, 0) },
    uColorA: { value: new THREE.Color('#2E4560') },
    uColorB: { value: new THREE.Color('#7895B2') },
    uColorC: { value: new THREE.Color('#F5EFE6') },
  };

  const mat = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: `
      uniform float uTime;
      uniform float uEnergy;
      uniform vec2 uMouse;
      varying vec3 vNormal;
      varying vec3 vPos;
      varying float vDisp;
      void main() {
        vec3 p = position;
        float wave = sin(p.x * 3.4 + uTime * (1.2 + uEnergy * 2.6)) * cos(p.y * 3.2 - uTime * 1.4)
                   + 0.45 * sin(p.z * 5.0 + uTime * 2.2);
        float pull = dot(normalize(p.xy + 0.001), uMouse) * 0.14;
        float disp = (wave * (0.045 + uEnergy * 0.13)) + pull * (0.35 + uEnergy * 0.5);
        p += normal * disp;
        vNormal = normalize(normalMatrix * normal);
        vPos = (modelViewMatrix * vec4(p, 1.0)).xyz;
        vDisp = disp;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uColorA;
      uniform vec3 uColorB;
      uniform vec3 uColorC;
      uniform float uEnergy;
      uniform float uTime;
      varying vec3 vNormal;
      varying vec3 vPos;
      varying float vDisp;
      void main() {
        vec3 viewDir = normalize(-vPos);
        float fresnel = pow(1.0 - max(dot(viewDir, normalize(vNormal)), 0.0), 2.4);
        float band = 0.5 + 0.5 * sin(vDisp * 18.0 + uTime * 1.5);
        vec3 base = mix(uColorA, uColorB, band);
        vec3 col = mix(base, uColorC, fresnel * (0.55 + uEnergy * 0.35));
        gl_FragColor = vec4(col, 0.96);
      }
    `,
    transparent: true
  });

  const mesh = new THREE.Mesh(new THREE.IcosahedronGeometry(1.0, 5), mat);
  scene.add(mesh);

  wrap.addEventListener('pointermove', e => {
    const r = wrap.getBoundingClientRect();
    pointerX = ((e.clientX - r.left) / r.width) * 2 - 1;
    pointerY = -(((e.clientY - r.top) / r.height) * 2 - 1);
  });
  wrap.addEventListener('pointerleave', () => { pointerX = 0; pointerY = 0; });
  wrap.addEventListener('click', () => {
    currentEnergy = 0.95;
    if (window.anime && !reduced) anime({ targets: mesh.scale, x: [1.14, 1], y: [1.14, 1], z: [1.14, 1], duration: 500, easing: 'spring(1, 90, 12, 0)' });
  });

  // React to audio playback
  $('audioEl').addEventListener('play', () => { if (!isSynth) targetEnergy = 0.65; });
  $('audioEl').addEventListener('pause', () => { if (!isSynth) targetEnergy = 0.14; });
  $('audioEl').addEventListener('ended', () => { if (!isSynth) targetEnergy = 0.14; });

  const clock = new THREE.Clock();
  function tick() {
    requestAnimationFrame(tick);
    const dt = clock.getDelta();
    uniforms.uTime.value += dt;
    currentEnergy += (targetEnergy - currentEnergy) * 0.08;
    uniforms.uEnergy.value = currentEnergy;
    uniforms.uMouse.value.x += (pointerX - uniforms.uMouse.value.x) * 0.1;
    uniforms.uMouse.value.y += (pointerY - uniforms.uMouse.value.y) * 0.1;
    if (!reduced) {
      mesh.rotation.y += dt * (0.35 + currentEnergy * 1.4) + pointerX * 0.02;
      mesh.rotation.x += dt * 0.18 + pointerY * 0.02;
    }
    renderer.render(scene, camera);
  }
  tick();
})();
</script>
</body>
</html>
"""


EXPRESSIONS_DIR = ROOT / "data" / "expressions"
_EXPR_RE = re.compile(
    r"(\[(?:laughs(?:\s+warmly)?|chuckles?|short\s+pause|pause|sighs?|excited|sad|surprised?|happy|happiness|funny|warm|serious)\])",
    re.IGNORECASE,
)

# Reactive prosody offsets per sentence mood (speed multiplier, class_temp delta, pos_temp delta, rms gain)
MOOD_PROFILES = {
    "neutral":   (1.00,  0.00,  0.0, 1.00),
    "excited":   (1.09,  0.12,  0.8, 1.06),
    "sad":       (0.88, -0.06, -0.8, 0.84),
    "surprised": (1.06,  0.14,  1.2, 1.04),
    "happy":     (1.04,  0.08,  0.6, 1.02),
    "funny":     (1.03,  0.15,  1.0, 1.02),
    "warm":      (0.98,  0.06,  0.4, 0.98),
    "serious":   (0.94, -0.05, -0.5, 1.00),
}


def detect_sentence_mood(text: str, explicit_mood: str = "neutral") -> str:
    """Infer delivery mood from explicit tag or sentence punctuation/cues."""
    if explicit_mood != "neutral":
        return explicit_mood
    t = text.strip()
    if "!?" in t or "?!" in t or "କଅଣ!" in t or "ସତରେ!" in t:
        return "surprised"
    if t.endswith("!") and len(t) < 90:
        return "excited"
    if "..." in t or "…" in t or any(w in t for w in ("ଦୁଃଖ", "କାନ୍ଦ", "ମନ ଖରାପ")):
        return "sad"
    return "neutral"


def parse_expression_segments(text: str) -> list[tuple[str, str]]:
    """Split script into ('speech', text), ('tag', expr_key), and ('mood', mood_key) items."""
    out = []
    for part in _EXPR_RE.split(text):
        part = part.strip()
        if not part:
            continue
        low = part.lower()
        if low.startswith("[") and low.endswith("]"):
            inner = low[1:-1].strip()
            if "chuckle" in inner:
                out.append(("tag", "chuckle"))
            elif "laugh" in inner:
                out.append(("tag", "laugh"))
            elif "short" in inner:
                out.append(("tag", "short_pause"))
            elif "pause" in inner:
                out.append(("tag", "pause"))
            elif "sigh" in inner:
                out.append(("tag", "sigh"))
            elif inner in ("excited",):
                out.append(("mood", "excited"))
            elif inner in ("sad",):
                out.append(("mood", "sad"))
            elif inner in ("surprise", "surprised"):
                out.append(("mood", "surprised"))
            elif inner in ("happy", "happiness"):
                out.append(("mood", "happy"))
            elif inner in ("funny",):
                out.append(("mood", "funny"))
            elif inner in ("warm", "serious"):
                out.append(("mood", inner))
        else:
            out.append(("speech", part))
    return out


def _render_expression_clip(
    tag: str,
    sr: int,
    target_rms: float,
    seed: int,
    model=None,
    ref_path: str | None = None,
    ref_text: str | None = None,
    speaker_id: str | None = None,
) -> np.ndarray:
    """Render natural conversational pauses for expression tags without forced syllable artifacts."""
    if tag == "short_pause":
        return np.zeros(int(sr * 0.35), dtype=np.float32)
    if tag == "pause":
        return np.zeros(int(sr * 0.60), dtype=np.float32)
    # Laugh/chuckle/sigh cues translate to a brief natural breath pause so OmniVoice never speaks fake 'ha ha' syllables
    return np.zeros(int(sr * 0.18), dtype=np.float32)


def trim_leading_breath(w: np.ndarray, sr: int) -> np.ndarray:
    """Strip pre-speech inhale/breath noise (typically 0.02-0.05 RMS) before real speech onset."""
    if len(w) < int(sr * 0.25):
        return w
    hop = max(1, int(sr * 0.01))
    win = max(hop, int(sr * 0.02))
    frames = np.array([
        float(np.sqrt(np.mean(w[i:i + win] ** 2)))
        for i in range(0, len(w) - win + 1, hop)
    ], dtype=np.float32)
    if len(frames) < 4:
        return w
    speech_rms = float(np.percentile(frames, 90))
    if speech_rms < 0.05:
        return w
    thresh = max(0.055, 0.32 * speech_rms)
    onset_idx = None
    for i in range(len(frames) - 1):
        if frames[i] >= thresh and frames[i + 1] >= thresh:
            onset_idx = i
            break
    if onset_idx is None:
        return w
    start = max(0, onset_idx * hop - int(sr * 0.025))
    out = w[start:].copy()
    fade = min(int(sr * 0.015), len(out) // 4)
    if fade > 0:
        out[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
    return out


def _stitch_audio(chunks: list[np.ndarray], sr: int) -> np.ndarray:
    if not chunks:
        return np.zeros(int(sr * 0.1), dtype=np.float32)
    if len(chunks) == 1:
        return chunks[0]
    fade = int(sr * 0.02)
    out = chunks[0].copy()
    for nxt in chunks[1:]:
        if fade > 0 and len(out) > fade and len(nxt) > fade:
            out[-fade:] = out[-fade:] * np.linspace(1.0, 0.0, fade, dtype=np.float32) + nxt[:fade] * np.linspace(0.0, 1.0, fade, dtype=np.float32)
            out = np.concatenate([out, nxt[fade:]])
        else:
            out = np.concatenate([out, nxt])
    return out


STUDIO_UI_DIR = ROOT / "studio_ui"
_UI_ROUTES = {
    "/": "studio.html",
    "/studio": "studio.html",
    "/overview": "overview.html",
    "/voices": "voices.html",
    "/projects": "projects.html",
    "/library": "library.html",
    "/billing": "billing.html",
    "/developers": "developers.html",
    "/settings": "settings.html",
}
NOT_FOUND_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#F5EFE6"><title>Page not found · Vaani Studio</title>
<link rel="stylesheet" href="/ui/vaani.css"></head>
<body><header class="v-doc-top"><a class="v-brand" href="/" aria-label="Vaani Studio home">Vaani</a></header>
<main class="v-doc" id="main"><h1 class="v-h1">This page doesn’t exist</h1>
<p class="v-sub">The link may be out of date. Everything in the Studio is reachable from the sidebar.</p>
<p><a class="v-btn primary" href="/">Go to the Studio</a></p></main></body></html>"""
_UI_STATIC = {
    "/ui/studio_bridge.js": "application/javascript; charset=utf-8",
    "/ui/vaani.css": "text/css; charset=utf-8",
    "/ui/material-symbols.woff2": "font/woff2",
}


def _list_takes() -> list[dict]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(OUT_DIR.glob("take_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)[:50]
    now = time.time()
    out = []
    for f in files:
        sec = 0.0
        try:
            info = sf.info(str(f))
            sec = round(info.duration, 2)
        except Exception:
            pass
        age_m = max(0, int((now - f.stat().st_mtime) // 60))
        ago = ("just now" if age_m < 1 else f"{age_m}m ago" if age_m < 60
               else f"{age_m // 60}h ago" if age_m < 1440 else f"{age_m // 1440}d ago")
        meta = {}
        try:  # what the take says and who says it, saved beside the WAV (takes made before this have none)
            meta = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            pass
        out.append({"name": f.name, "url": f"/takes/{f.name}", "sec": sec, "ago": ago,
                    "text": meta.get("text", ""), "speaker": meta.get("speaker_name", "")})
    return out


class StudioHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _safe_write(self, data: bytes):
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_bytes(self, data: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if ctype.startswith("font/"):
            self.send_header("Cache-Control", "public, max-age=604800")  # 4 MB icon font: fetch once a week
        elif not ctype.startswith("audio/"):
            self.send_header("Cache-Control", "no-cache")  # pages, CSS, JS and API: always the current version
        self.end_headers()
        self._safe_write(data)

    def _json(self, obj, code=200):
        self._send_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", code)

    def _session_email(self) -> str | None:
        jar = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
        tok = jar[SESSION_COOKIE].value if SESSION_COOKIE in jar else ""
        email = _SESSIONS.get(_tok_key(tok)) if tok else None
        return email if email and get_user(email) else None

    def _redirect(self, to: str, cookie: str | None = None):
        self.send_response(302)
        self.send_header("Location", to)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _start_session(self, user: dict):
        tok = secrets.token_urlsafe(32)
        with _USERS_LOCK:
            _SESSIONS[_tok_key(tok)] = user["email"]
            _save_sessions()
        body = json.dumps({"user": user}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Set-Cookie", f"{SESSION_COOKIE}={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self._safe_write(body)

    def _service_ok(self) -> bool:
        """A local service call: loopback address and the right token. Answers 403 otherwise."""
        sent = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        ok = self.client_address[0] in ("127.0.0.1", "::1") and bool(sent) and hmac.compare_digest(sent, service_token())
        if not ok:
            self._json({"error": "Local service token required."}, 403)
        return ok

    def do_GET(self):
        try:
            clean_path = self.path.split("?", 1)[0]
            if clean_path == "/api/service/voices":
                if self._service_ok():
                    self._json([{k: s[k] for k in ("id", "name", "gender")} for s in list_speakers()])
                return
            email = self._session_email()
            if clean_path == "/login":
                if email:
                    self._redirect("/")
                else:
                    self._send_bytes((STUDIO_UI_DIR / "login.html").read_bytes(), "text/html; charset=utf-8")
                return
            if clean_path == "/privacy":  # readable before signing up
                self._send_bytes((STUDIO_UI_DIR / "privacy.html").read_bytes(), "text/html; charset=utf-8")
                return
            if clean_path == "/favicon.ico":  # no icon yet: answer quietly instead of logging a 404
                self.send_response(204)
                self.end_headers()
                return
            if not email and not clean_path.startswith("/ui/"):
                if clean_path.startswith("/api/") or clean_path.startswith(("/takes/", "/enrolled/")):
                    self._json({"error": "Sign in to use Vaani Studio."}, 401)
                else:
                    self._redirect("/login")
                return
            if clean_path == "/api/me":
                self._json({"user": get_user(email)})
                return
            if clean_path in _UI_ROUTES:
                page_file = STUDIO_UI_DIR / _UI_ROUTES[clean_path]
                raw = page_file.read_bytes() if page_file.exists() else HTML.encode("utf-8")
                raw = raw.replace(b"<!--SHELL-->", (STUDIO_UI_DIR / "_shell.html").read_bytes(), 1)
                self._send_bytes(raw, "text/html; charset=utf-8")
            elif clean_path in _UI_STATIC:
                f = STUDIO_UI_DIR / clean_path[len("/ui/"):]
                if not f.exists():
                    self.send_error(404)
                    return
                self._send_bytes(f.read_bytes(), _UI_STATIC[clean_path])
            elif clean_path == "/api/speakers":
                self._json([{k: v for k, v in s.items() if k != "wav"} for s in list_speakers()])
            elif clean_path == "/api/credits":
                self._json(get_credit_status())
            elif clean_path == "/api/takes":
                self._json(_list_takes())
            elif clean_path.startswith("/enrolled/") and clean_path.endswith(".wav"):
                sid = os.path.basename(clean_path)[:-4]
                fpath = ENROLLED_DIR / f"{sid}_ref.wav"
                if not fpath.exists():
                    self.send_error(404)
                    return
                self._send_bytes(fpath.read_bytes(), "audio/wav")
            elif clean_path.startswith("/takes/"):
                fname = os.path.basename(clean_path)
                fpath = OUT_DIR / fname
                if not fpath.exists():
                    self.send_error(404)
                    return
                self._send_bytes(fpath.read_bytes(), "audio/wav")
            else:
                self._send_bytes(NOT_FOUND_HTML.encode("utf-8"), "text/html; charset=utf-8", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_json(self):
        """The request body as JSON, or None after answering: a caller that isn't this page, or too big."""
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}") or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            self._json({"error": "Requests must come from the Voice Studio page."}, 403)
            return None
        ln = int(self.headers.get("Content-Length", "0"))
        if ln > MAX_BODY:
            self._json({"error": "That recording is too large. Use 90 seconds or less."}, 413)
            return None
        return json.loads(self.rfile.read(ln).decode("utf-8"))

    def do_POST(self):
        if self.path == "/api/service/speak":
            if not self._service_ok():
                return
            try:
                ln = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(min(ln, 8192)).decode("utf-8")) if 0 < ln <= 8192 else {}
                text = (req.get("text") or "").strip()
                if not text or len(text) > SERVICE_MAX_CHARS:
                    self._json({"error": f"Send one line of 1 to {SERVICE_MAX_CHARS} characters."}, 400)
                    return
                wav, sec = speak_line(
                    text,
                    str(req.get("speaker") or ""),
                    str(req.get("language") or "ory"),
                    speed=float(req.get("speed") or 1.0),
                    mood=str(req.get("mood") or "neutral"),
                )
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav)))
                self.send_header("X-Audio-Seconds", f"{sec:.2f}")
                self.end_headers()
                self._safe_write(wav)
            except KeyError:
                self._json({"error": "No saved voice with that id."}, 404)
            except Exception as e:
                self._json({"error": f"Speech failed: {e}"}, 500)
            return
        if self.path in ("/api/login", "/api/signup"):
            try:
                req = self._read_json()
                if req is None:
                    return
                if self.path == "/api/signup":
                    user = create_user(req.get("name") or "", req.get("email") or "", req.get("password") or "")
                else:
                    user = verify_user(req.get("email") or "", req.get("password") or "")
                    if not user:
                        self._json({"error": "That email and password don't match. Check them and try again."}, 401)
                        return
                self._start_session(user)
            except ValueError as e:
                self._json({"error": str(e)}, 400)
            return
        email = self._session_email()
        if not email:
            self._json({"error": "Sign in to use Vaani Studio."}, 401)
            return
        if self.path == "/api/logout":
            jar = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
            if SESSION_COOKIE in jar:
                with _USERS_LOCK:
                    _SESSIONS.pop(_tok_key(jar[SESSION_COOKIE].value), None)
                    _save_sessions()
            self.send_response(204)
            self.send_header("Set-Cookie", f"{SESSION_COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
            self.end_headers()
            return
        if self.path == "/api/password":
            try:
                req = self._read_json()
                if req is None:
                    return
                change_password(email, req.get("current") or "", req.get("new") or "")
                self._json({"ok": True})
            except ValueError as e:
                self._json({"error": str(e)}, 400)
            return
        if self.path == "/api/enroll":
            try:
                req = self._read_json()
                if req is None:
                    return
                self._json(enroll_voice(req.get("name") or "", base64.b64decode(req.get("wav_b64") or ""), req.get("text") or ""))
            except ValueError as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:
                self._json({"error": f"Enrollment failed: {e}"}, 500)
            return
        if self.path == "/api/topup":
            try:
                req = self._read_json()
                if req is None:
                    return
                if "pack" in req:
                    if req["pack"] not in TOPUP_PACKS:
                        raise ValueError("Choose one of the paragraph packs.")
                    added, amount = TOPUP_PACKS[req["pack"]]
                else:
                    packs = int(req.get("packs", 1))
                    added, amount = packs * TOPUP_PACK_CREDITS, packs * TOPUP_PACK_PRICE_INR
                credits = add_topup_credits(paragraphs=added)
                self._json({"credits": credits, "added": added, "amount_inr": amount, "mode": "local_upi_stub"})
            except ValueError as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:
                self._json({"error": f"Top-up failed: {e}"}, 500)
            return
        if self.path != "/api/generate":
            self.send_error(404)
            return
        tmp_ref = None
        try:
            req = self._read_json()
            if req is None:
                return
            text = normalize_brand_names((req.get("text") or "").strip(), req.get("brand_safe", True))
            if not text:
                self._json({"error": "Enter a paragraph first."}, 400)
                return
            ok, code, err_msg, credit_state = validate_generation_request(text)
            if not ok:
                self._json({"error": err_msg, "credits": credit_state}, code)
                return

            OUT_DIR.mkdir(parents=True, exist_ok=True)
            ref_path = None
            ref_text = None
            if req.get("custom_wav_b64"):  # an unsaved recording: used for this take, then deleted
                tmp_ref = OUT_DIR / f"ref_{uuid.uuid4().hex[:8]}.wav"
                tmp_ref.write_bytes(base64.b64decode(req["custom_wav_b64"]))
                ref_path = str(tmp_ref)
                ref_text = (req.get("custom_ref_text") or "").strip() or None
            else:
                spk = next((s for s in list_speakers() if s["id"] == req.get("speaker")), None)
                if not spk:
                    self._json({"error": "Speaker reference not found."}, 404)
                    return
                ref_path, ref_text = spk["wav"], spk["ref_text"] or None

            from omnivoice.models.omnivoice import OmniVoiceGenerationConfig
            model = _get_model()
            cfg = OmniVoiceGenerationConfig(
                num_step=int(req.get("num_step", 28)),
                guidance_scale=float(req.get("guidance_scale", 2.2)),
                position_temperature=float(req.get("position_temperature", 5.0)),
                class_temperature=float(req.get("class_temperature", 0.20)),
            )
            seed = int(req.get("seed", 0))
            if seed < 0:
                seed = int(time.time() * 1000) % 100000
            t0 = time.perf_counter()
            segments = parse_expression_segments(text)
            if not segments:
                segments = [("speech", text)]
            sr = model.sampling_rate
            speech_audio = {}
            base_speed = float(req.get("speed", 1.0))
            base_ct = float(req.get("class_temperature", 0.20))
            base_pt = float(req.get("position_temperature", 5.0))
            cur_mood = "neutral"
            with _GEN_LOCK:
                for idx, (kind, val) in enumerate(segments):
                    if kind == "mood":
                        cur_mood = val
                    elif kind == "speech":
                        mood = detect_sentence_mood(val, cur_mood)
                        sp_mul, ct_d, pt_d, gain = MOOD_PROFILES.get(mood, MOOD_PROFILES["neutral"])
                        seg_cfg = OmniVoiceGenerationConfig(
                            num_step=cfg.num_step,
                            guidance_scale=cfg.guidance_scale,
                            position_temperature=max(0.0, min(8.0, base_pt + pt_d)),
                            class_temperature=max(0.0, min(1.0, base_ct + ct_d)),
                        )
                        seg_speed = max(0.75, min(1.30, base_speed * sp_mul))
                        torch.manual_seed(seed + idx)
                        seg_w = model.generate(
                            text=val,
                            language=req.get("language", "ory"),
                            ref_audio=ref_path,
                            ref_text=ref_text,
                            speed=seg_speed,
                            generation_config=seg_cfg,
                        )[0]
                        seg_w = seg_w.detach().cpu().numpy() if hasattr(seg_w, "detach") else np.asarray(seg_w)
                        seg_w = trim_leading_breath(seg_w.squeeze().astype(np.float32), sr)
                        speech_audio[idx] = np.clip(seg_w * gain, -0.98, 0.98)
                        cur_mood = "neutral"
            ref_rms = float(np.sqrt(np.mean(next(iter(speech_audio.values())) ** 2))) if speech_audio else 0.06
            spk_id = None if req.get("custom_wav_b64") else req.get("speaker")
            with _GEN_LOCK:
                chunks = [
                    speech_audio[idx] if kind == "speech" else _render_expression_clip(
                        val, sr, ref_rms, seed + idx, model=model, ref_path=ref_path, ref_text=ref_text, speaker_id=spk_id
                    )
                    for idx, (kind, val) in enumerate(segments) if kind != "mood"
                ]
            w = _stitch_audio(chunks, sr)
            out_name = f"take_{uuid.uuid4().hex[:10]}.wav"
            sf.write(str(OUT_DIR / out_name), w, sr)
            spk_name = "" if req.get("custom_wav_b64") else next((s["name"] for s in list_speakers() if s["id"] == req.get("speaker")), "")
            (OUT_DIR / out_name).with_suffix(".json").write_text(
                json.dumps({"text": text, "speaker_name": spk_name, "language": req.get("language", "ory")}, ensure_ascii=False),
                encoding="utf-8")
            took = round(time.perf_counter() - t0, 2)
            sec = round(len(w) / sr, 2)
            updated_credits = consume_credit()
            self._json({
                "audio_url": f"/takes/{out_name}",
                "sec": sec,
                "took": took,
                "rtf": round(took / max(0.01, sec), 2),
                "spoken_text": text,
                "seed": seed,
                "credits": updated_credits,
            })
        except Exception as e:
            self._json({"error": str(e)}, 500)
        finally:
            if tmp_ref is not None:
                tmp_ref.unlink(missing_ok=True)


class StudioServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    _SESSIONS.update(_load_sessions())
    service_token()  # create it now, so local services can read it before their first call
    srv = StudioServer(("127.0.0.1", PORT), StudioHandler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Vaani Voice Studio listening on {url}", flush=True)
    if os.environ.get("VAANI_STUDIO_NO_OPEN") != "1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
