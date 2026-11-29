import pytest

from vaani import voice_studio_dashboard as vsd


def test_service_token_is_created_once_and_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(vsd, "SERVICE_TOKEN_PATH", tmp_path / "service_token")
    first = vsd.service_token()
    assert len(first) >= 32
    assert vsd.service_token() == first


def test_unknown_voice_is_refused_before_loading_the_model(monkeypatch):
    monkeypatch.setattr(vsd, "_get_model", lambda: pytest.fail("model loaded for an unknown voice"))
    with pytest.raises(KeyError):
        vsd.speak_line("ନମସ୍କାର", "no-such-voice", "ory")


class _FakeHandler:
    """Just enough of StudioHandler for _service_ok."""

    def __init__(self, addr, auth):
        self.client_address = (addr, 0)
        self.headers = {"Authorization": auth} if auth else {}
        self.sent = None

    def _json(self, obj, code=200):
        self.sent = code


@pytest.mark.parametrize("addr,auth,ok", [
    ("127.0.0.1", "Bearer {tok}", True),
    ("::1", "Bearer {tok}", True),
    ("192.168.1.5", "Bearer {tok}", False),  # not this machine
    ("127.0.0.1", "Bearer wrong", False),
    ("127.0.0.1", None, False),
])
def test_service_calls_need_loopback_and_the_token(tmp_path, monkeypatch, addr, auth, ok):
    monkeypatch.setattr(vsd, "SERVICE_TOKEN_PATH", tmp_path / "service_token")
    tok = vsd.service_token()
    h = _FakeHandler(addr, auth.format(tok=tok) if auth else None)
    assert vsd.StudioHandler._service_ok(h) is ok
    assert h.sent == (None if ok else 403)
