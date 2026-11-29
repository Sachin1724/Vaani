"""
local_ai_server.py — Vaani's own speech recognition, for local apps
==================================================================
Vaani Kisan's phone line sends caller audio here instead of to a cloud recogniser:

  POST /transcribe?language=or   body: WAV (16 kHz mono preferred) -> {"text", "provider", "confidence"}
      Odia (and Sambalpuri): AI4Bharat IndicConformer (sachinmallick/openflow-odia-asr-int8).
      Other languages: the Indian-accent Whisper-small build in models/whisper_small_in_ct2.
  GET  /health

Loopback only, and every call needs the token in ~/.vaani/service_token (shared with Vaani Studio).
Models load on first use. Nothing is written to disk: audio is decoded in memory.

Run:  python -m vaani.local_ai_server        (port 8793, or VAANI_LOCAL_AI_PORT)
"""

import hmac
import http.server
import io
import json
import os
import secrets
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("VAANI_LOCAL_AI_PORT", "8793"))
TOKEN_PATH = Path.home() / ".vaani" / "service_token"
MAX_AUDIO = 2 * 1024 * 1024  # about a minute of 16 kHz PCM
WHISPER_DIR = ROOT / "models" / "whisper_small_in_ct2"


def service_token() -> str:
    if TOKEN_PATH.exists():
        return TOKEN_PATH.read_text(encoding="utf-8").strip()
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_urlsafe(32)
    TOKEN_PATH.write_text(tok, encoding="utf-8")
    return tok


_LOCK = threading.Lock()  # one recognition at a time; the models are not thread-safe
_odia = None
_whisper = None


def _odia_asr():
    global _odia
    if _odia is None:
        from huggingface_hub import snapshot_download
        from vaani.engine.indic_asr import IndicCTC
        _odia = IndicCTC(os.path.join(snapshot_download("sachinmallick/openflow-odia-asr-int8"), "or"), threads=4)
    return _odia


def _whisper_asr():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        # CPU: the GPU belongs to the Studio's voice model
        _whisper = WhisperModel(str(WHISPER_DIR), device="cpu", compute_type="int8")
    return _whisper


def decode_wav(data: bytes) -> np.ndarray:
    """WAV bytes -> float32 16 kHz mono."""
    audio, sr = sf.read(io.BytesIO(data), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000 and len(audio):
        n = int(round(len(audio) * 16000 / sr))
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def transcribe(audio: np.ndarray, language: str) -> dict:
    with _LOCK:
        if language.startswith("or"):
            return {"text": _odia_asr().text(audio).strip(), "provider": "vaani-indicconformer", "confidence": None}
        segments, _ = _whisper_asr().transcribe(audio, language=language, beam_size=1, vad_filter=True)
        text = " ".join(s.text.strip() for s in segments).strip()
        return {"text": text, "provider": "vaani-whisper-small-in", "confidence": None}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # requests carry caller speech: keep them out of the console
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self) -> bool:
        sent = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        ok = self.client_address[0] in ("127.0.0.1", "::1") and bool(sent) and hmac.compare_digest(sent, service_token())
        if not ok:
            self._json({"error": "Local service token required."}, 403)
        return ok

    def do_GET(self):
        if not self._allowed():
            return
        if self.path == "/health":
            self._json({"odia": True, "other_languages": WHISPER_DIR.exists()})
        else:
            self._json({"error": "Not found."}, 404)

    def do_POST(self):
        if not self._allowed():
            return
        path, _, query = self.path.partition("?")
        if path != "/transcribe":
            self._json({"error": "Not found."}, 404)
            return
        ln = int(self.headers.get("Content-Length", "0"))
        if ln <= 0 or ln > MAX_AUDIO:
            self._json({"error": "Send WAV audio of up to about a minute."}, 413 if ln > MAX_AUDIO else 400)
            return
        language = dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("language", "or")
        try:
            audio = decode_wav(self.rfile.read(ln))
            if len(audio) < 1600:  # under 0.1 s: nothing said
                self._json({"text": "", "provider": "vaani", "confidence": None})
                return
            self._json(transcribe(audio, language))
        except Exception as e:
            self._json({"error": f"Recognition failed: {type(e).__name__}"}, 500)


def main():
    service_token()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Vaani local speech recognition on http://127.0.0.1:{PORT}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
