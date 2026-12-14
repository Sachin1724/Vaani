import numpy as np
import pytest

from vaani.engine.indic_asr import IndicCTC, ctc_align, odia_only


def _onehot_logp(seq: list[int], n_classes: int, hi: float = 0.0, lo: float = -20.0) -> np.ndarray:
    logp = np.full((len(seq), n_classes), lo, dtype=np.float32)
    for t, idx in enumerate(seq):
        logp[t, idx] = hi
    return logp


def test_ctc_align_exact_spans():
    blank = 4
    # frames: [b, b, 0, 0, b, 1, 1, 1, 2, 2]
    seq = [4, 4, 0, 0, 4, 1, 1, 1, 2, 2]
    logp = _onehot_logp(seq, n_classes=5)
    spans = ctc_align(logp, [0, 1, 2], blank=blank)
    assert spans == [(2, 3), (5, 7), (8, 9)]


def test_ctc_align_repeated_token_requires_blank():
    blank = 3
    # Two identical tokens [0, 0] separated by a blank at frame 2
    seq = [0, 0, 3, 0, 0, 3]
    logp = _onehot_logp(seq, n_classes=4)
    spans = ctc_align(logp, [0, 0], blank=blank)
    assert spans == [(0, 1), (3, 4)]


def test_ctc_align_edge_cases():
    logp = np.zeros((3, 4), dtype=np.float32)
    assert ctc_align(logp, [], blank=3) is None
    assert ctc_align(logp, [0, 1, 2, 0], blank=3) is None


def test_words_timed_40ms_subwords_and_last_conf():
    ctc = object.__new__(IndicCTC)
    ctc.vocab = ["▁କ", "ା", "ମ", "▁ଘ", "ର"]
    ctc.lm = None
    ctc.mask = odia_only(ctc.vocab)

    blank = len(ctc.vocab)  # 5
    # 10 frames -> 10 * 640 samples @ 16 kHz = 0.40 s -> 40 ms per frame
    # Word 1 ("କାମ"): frames 1..4 -> 0.04 s .. 0.20 s
    # Word 2 ("ଘର"): frames 6..9 -> 0.24 s .. 0.40 s
    seq = [blank, 0, 0, 1, 2, blank, 3, 3, 4, 4]
    fake_logits = _onehot_logp(seq, n_classes=blank + 1, hi=10.0, lo=-10.0)
    ctc._logits = lambda audio: fake_logits

    audio = np.zeros(10 * 640, dtype=np.float32)
    timed = ctc.words_timed(audio)

    assert len(timed) == 2
    assert timed[0][0] == "କାମ"
    assert timed[0][1] == pytest.approx(0.04, abs=1e-6)
    assert timed[0][2] == pytest.approx(0.20, abs=1e-6)
    assert timed[1][0] == "ଘର"
    assert timed[1][1] == pytest.approx(0.24, abs=1e-6)
    assert timed[1][2] == pytest.approx(0.40, abs=1e-6)

    mean_top, blank_share = ctc.last_conf
    assert mean_top > 0.999
    assert blank_share == pytest.approx(0.2, abs=1e-6)


def test_words_timed_short_audio_returns_empty():
    ctc = object.__new__(IndicCTC)
    ctc.vocab = ["▁କ"]
    ctc.lm = None
    ctc.mask = odia_only(ctc.vocab)
    ctc._logits = lambda audio: (_ for _ in ()).throw(AssertionError("should not run"))
    assert ctc.words_timed(np.zeros(1599, dtype=np.float32)) == []


def test_indic_conf_confident_vs_flat():
    blank = 4
    confident = _onehot_logp([0, 1, 4, 2, 3], n_classes=5, hi=12.0, lo=-12.0)
    conf_p, conf_blank = IndicCTC._conf(confident, blank=blank)
    assert conf_p > 0.999
    assert conf_blank == pytest.approx(0.2, abs=1e-6)

    flat = np.zeros((5, 5), dtype=np.float32)
    flat_p, flat_blank = IndicCTC._conf(flat, blank=blank)
    assert flat_p == pytest.approx(1.0 / 5.0, abs=1e-6)
    assert flat_blank == pytest.approx(0.0, abs=1e-6)

    all_blank = _onehot_logp([blank] * 4, n_classes=5, hi=10.0, lo=-10.0)
    b_p, b_blank = IndicCTC._conf(all_blank, blank=blank)
    assert b_p == 0.0
    assert b_blank == pytest.approx(1.0, abs=1e-6)
