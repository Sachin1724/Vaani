import io

import numpy as np
import pytest
import soundfile as sf

from vaani import local_ai_server as las


def test_wav_is_decoded_to_16k_mono():
    t = np.linspace(0, 1, 48000, endpoint=False, dtype=np.float32)
    stereo = np.stack([np.sin(2 * np.pi * 220 * t)] * 2, axis=1) * 0.3
    buf = io.BytesIO()
    sf.write(buf, stereo, 48000, format="WAV", subtype="PCM_16")
    audio = las.decode_wav(buf.getvalue())
    assert audio.ndim == 1 and abs(len(audio) - 16000) <= 1 and audio.dtype == np.float32


class _FakeHandler:
    def __init__(self, addr, auth):
        self.client_address = (addr, 0)
        self.headers = {"Authorization": auth} if auth else {}
        self.sent = None

    def _json(self, obj, code=200):
        self.sent = code


@pytest.mark.parametrize("addr,auth,ok", [
    ("127.0.0.1", "Bearer {tok}", True),
    ("10.0.0.7", "Bearer {tok}", False),  # not this machine
    ("127.0.0.1", "Bearer nope", False),
    ("127.0.0.1", None, False),
])
def test_only_local_callers_with_the_token(tmp_path, monkeypatch, addr, auth, ok):
    monkeypatch.setattr(las, "TOKEN_PATH", tmp_path / "service_token")
    tok = las.service_token()
    h = _FakeHandler(addr, auth.format(tok=tok) if auth else None)
    assert las.Handler._allowed(h) is ok
    assert h.sent == (None if ok else 403)
