from ui.main_window import trim_cues


def test_trim_cues_clamps_and_shifts():
    cues = [[0, 2, "a", "", "a"], [4, 8, "b", "", "b"], [12, 14, "c", "", "c"]]
    out = trim_cues(cues, 5, 13)
    assert [c[2] for c in out] == ["b", "c"]
    assert out[0][:2] == [0, 3] and out[1][:2] == [7, 8]
