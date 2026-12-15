import os
import shutil
import subprocess

import pytest

from caption_burn import active_word, burn, to_ass, word_times

CUES = [[0.0, 2.0, "hello brave new world", "", ""], [2.5, 4.0, "second line", "", ""]]


def test_word_times_cover_the_line_in_order():
    w = word_times(1.0, 3.0, "a bb ccc")
    assert w[0][1] == 1.0 and abs(w[-1][2] - 3.0) < 1e-9
    assert all(w[i][2] == w[i + 1][1] for i in range(2))
    assert active_word(1.0, 3.0, "a bb ccc", 1.0) == 0 and active_word(1.0, 3.0, "a bb ccc", 5.0) == -1


def test_ass_has_one_event_per_word_and_lights_it():
    ass = to_ass(CUES, "bold", 1080, 1920, 74)
    events = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    assert len(events) == 6
    assert "HELLO" in events[0] and r"\fscx112" in events[0]
    assert "PlayResY: 1920" in ass


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_burn_renders_a_video(tmp_path):
    src = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:s=320x240:d=4",
                    "-f", "lavfi", "-i", "sine=d=4", "-shortest", str(src)], check=True)
    ass = tmp_path / "c.ass"
    ass.write_text(to_ass(CUES, "neon", 320, 240), encoding="utf-8")
    out = tmp_path / "out.mp4"
    assert burn(str(src), str(ass), str(out), trim=(0.5, 3.5)) == ""
    assert os.path.getsize(out) > 0


def test_indic_vowel_signs_add_no_time():
    from caption_burn import _syllable_len
    assert _syllable_len("ବୁଝୁ") == 2 and _syllable_len("ever") == 4


def test_meeting_averages_language_probs():
    from engine.meeting import MeetingSession
    got = []
    t = type("T", (), {"last_lang_probs": {"or": 0.8, "en": 0.2}, "transcribe": lambda *a, **k: ("hi", 0, 0, "or")})()
    s = MeetingSession(t, "auto", lambda *_: None, mic=False, on_lang=got.append)
    import numpy as np
    s._caption("call", np.zeros(1600, dtype="float32"), 0.0, type("S", (), {"label": lambda *_: "A"})())
    assert s._lang_n == 1 and s._lang_sum["or"] == 0.8


def test_english_merge_swaps_sound_alikes_only():
    from engine.odia_mix import fuse
    w = [("ଗୋଟେ", 9.0, 9.4), ("ଦିଫେରେଣ୍ଟ", 9.4, 10.2), ("କଲେଡର", 10.2, 10.8), ("ଥାଇକି", 10.8, 11.2)]
    en = [("different", 9.3, 10.1, .9), ("calendar", 10.1, 10.8, .05), ("think", 10.8, 11.2, .4),
          ("authority.", 11.0, 11.0, .9)]  # a real Odia word, and English made up over Odia, stay as they are
    assert fuse(w, en) == "ଗୋଟେ different calendar ଥାଇକି"


def test_ctc_alignment_finds_each_token_frame():
    import numpy as np
    from engine.indic_asr import ctc_align
    blank, V, T = 3, 3, 12
    lp = np.full((T, V + 1), -20.0)
    truth = {1: 0, 2: 0, 3: 1, 4: 1, 7: 2, 8: 2, 9: 0}  # frame -> token; the rest are blanks
    for t in range(T):
        lp[t, truth.get(t, blank)] = -0.01
    assert ctc_align(lp, [0, 1, 2, 0], blank) == [(1, 2), (3, 4), (7, 8), (9, 9)]
    assert ctc_align(lp, [0] * 20, blank) is None


def test_new_styles_layer_their_effects_apart():
    from caption_burn import TEMPLATES
    for tid, extra in (("glow", 1), ("shine", 1), ("layered", 3), ("outline", 0), ("minimal", 0), ("stopmotion", 0)):
        assert tid in TEMPLATES
        ass = to_ass(CUES, tid, 1080, 1920, 74)
        events = [l for l in ass.splitlines() if l.startswith("Dialogue")]
        assert len(events) == 6 * (1 + extra)
        layers = {int(l.split(",")[0].split(": ")[1]) for l in events}
        assert layers == set(range(extra + 1)), (tid, layers)  # overlapping events on one layer get pushed apart by libass


def test_a_pause_between_words_never_blanks_the_line():
    words = [("one", 0.0, 0.4), ("two", 1.0, 1.4), ("three", 2.0, 2.4)]
    ass = to_ass([[0.0, 3.0, "one two three", "", "", words]], "bold", 1080, 1920, 74)

    def sec(x):
        h, m, s = x.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    spans = sorted((sec(l.split(",")[1]), sec(l.split(",")[2])) for l in ass.splitlines() if l.startswith("Dialogue"))
    assert spans[0][0] == 0.0 and spans[-1][1] == 3.0
    assert all(abs(spans[i + 1][0] - spans[i][1]) < 1e-6 for i in range(len(spans) - 1)), spans
