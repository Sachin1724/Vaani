from engine.subtitles import PROFILES, build_cues, fix_timing, glyphs, split_lines, validate

STD, SHORT = PROFILES["standard"], PROFILES["short"]


def words(text, t0=0.0, per=0.35, gap_after=None):
    out, t = [], t0
    for i, w in enumerate(text.split()):
        out.append((w, t, t + per))
        t += per + ((gap_after or {}).get(i, 0.05))
    return out


def test_sentence_end_and_pause_split_cues():
    w = words("Hello there my friend. This is a second sentence that keeps going")
    cues = build_cues(w, STD)
    assert cues[0][2] == "Hello there my friend." and cues[1][2].startswith("This is")
    w = words("one two three four five six seven eight", gap_after={3: 0.9})
    assert [c[2] for c in build_cues(w, STD)] == ["one two three four", "five six seven eight"]


def test_cues_follow_the_rules_and_validate_clean():
    text = "so we are going to talk about how subtitles should be timed and why every line needs to be easy to read " * 3
    for p in (STD, SHORT):
        cues = build_cues(words(text, per=0.3), p, fps=24)
        assert cues and validate(cues, p) == [], (p.id, validate(cues, p)[:3])
        assert all(cues[i][1] <= cues[i + 1][0] - p.gap + 1e-3 for i in range(len(cues) - 1))
        assert all(split_lines(c[2], p.max_line) for c in cues)


def test_short_form_keeps_cues_small():
    cues = build_cues(words("one two three four five six seven eight nine ten", per=0.2), SHORT)
    assert all(len(c[2].split()) <= 6 for c in cues)


def test_odia_vowel_signs_do_not_count_toward_line_length():
    assert glyphs("ବୁଝୁ") == 2
    assert split_lines("ଗୋଟେ ଦିନରେ ସରିଯିବ ଏ december ଗୋଟେ ମାସ ଅଛି", 24)


def test_fix_timing_removes_overlap_and_enforces_gap_without_touching_text():
    cues = [[0.0, 2.0, "first line here", "", "", []], [1.5, 3.0, "second", "", "", []]]
    fixed = fix_timing(cues, STD)
    assert [c[2] for c in fixed] == ["first line here", "second"]
    assert fixed[0][1] <= fixed[1][0] - STD.gap + 1e-6
    assert validate(fixed, STD) == []


def test_snap_onsets_moves_a_late_start_back_to_the_voice():
    import numpy as np
    from engine.meeting import SR, snap_onsets
    a = np.zeros(SR * 2, np.float32)
    a[int(0.50 * SR):int(1.2 * SR)] = 0.1          # the voice begins at 0.50 s
    out = snap_onsets(a, [("late", 0.80, 1.1), ("next", 1.15, 1.5)])
    assert abs(out[0][1] - 0.50) < 0.03             # moved back to the onset
    assert out[1][1] == 1.15                        # no pause before it: left alone


def test_fix_timing_never_leaves_an_overlap_even_when_cues_start_together():
    cues = [[14.97, 15.17, "से बज़ा रहा है", "", "", []], [15.0, 16.86, "तो बड़ाने निराशावादी हैं", "", "", []],
            [15.0, 15.1, "a", "", "", []]]
    for p in (STD, SHORT):
        fixed = fix_timing(cues, p, fps=24)
        assert all(fixed[i][1] <= fixed[i + 1][0] - p.gap + 1e-6 for i in range(2)), fixed
        assert all(c[1] > c[0] for c in fixed)


def test_squeezed_word_times_are_rejected_and_spread():
    from engine.subtitles import plausible, spread_words
    squeezed = [("one", 14.97, 15.0), ("two", 15.0, 15.02), ("three", 15.02, 15.05), ("four", 15.05, 15.17)]
    assert not plausible(squeezed, 2.0)
    ok = spread_words("one two three four", 14.0, 16.0)
    assert plausible(ok, 2.0) and abs(ok[-1][2] - 16.0) < 1e-9
