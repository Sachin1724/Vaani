from vaani.engine import lid3


def test_pick_hindi():
    assert lid3.pick_rule({"hi": 0.9}, conf=0.5, latin_ratio=0.0) == "hi"
    assert lid3.pick_rule({"hi": lid3.HI_MIN, "en": 0.2}, conf=0.80, latin_ratio=0.1) == "hi"
    # Below HI_MIN falls back to "or"
    assert lid3.pick_rule({"hi": 0.49}, conf=0.5, latin_ratio=0.0) == "or"


def test_pick_odia_veto_on_high_ctc_conf():
    # Whisper mislabels Odia as Hindi, but Odia CTC confidence >= 0.95 vetoes it
    assert lid3.pick_rule({"hi": 0.92, "bn": 0.05}, conf=0.95, latin_ratio=0.0) == "or"
    assert lid3.pick_rule({"hi": 0.98}, conf=0.97, latin_ratio=0.0) == "or"
    # Just below CONF_ODIA still chooses Hindi
    assert lid3.pick_rule({"hi": 0.92}, conf=0.949, latin_ratio=0.0) == "hi"


def test_pick_english_by_latin_ratio():
    assert lid3.pick_rule({"en": 0.9}, conf=0.4, latin_ratio=0.4) == "en"
    assert lid3.pick_rule({"hi": 0.95}, conf=0.5, latin_ratio=0.6) == "en"
    # Just below EN_LATIN does not force English
    assert lid3.pick_rule({"hi": 0.9}, conf=0.5, latin_ratio=0.39) == "hi"


def test_pick_bn_ne_and_odia_like_labels_return_or():
    for lang in ("bn", "ne", "as", "or", "si", "mr"):
        assert lid3.pick_rule({lang: 0.7, "hi": 0.2}, conf=0.5, latin_ratio=0.0) == "or"
    # Even when hi >= 0.5, if Odia-like sum >= p_hi, pick "or"
    assert lid3.pick_rule({"hi": 0.5, "bn": 0.3, "ne": 0.2}, conf=0.5, latin_ratio=0.0) == "or"


def test_pick_regression_on_measured_clips():
    assert lid3.pick({"hi": 0.93, "ur": 0.06}, conf=0.78, latin_ratio=0.2) == "hi"
    assert lid3.pick({"bn": 0.80, "ne": 0.07, "hi": 0.03}, conf=0.77, latin_ratio=0.0) == "or"
    assert lid3.pick({"en": 0.998}, conf=0.55, latin_ratio=0.9) == "en"


def test_hi_accept():
    from vaani.engine.lid3 import hi_accept
    assert hi_accept(0.9, 0.6)           # whole Hindi chunk
    assert hi_accept(0.775, 0.99)        # long Hindi chunk, Whisper certain
    assert not hi_accept(0.71, 0.89)     # Odia chunk Whisper called Hindi
    assert not hi_accept(0.64, 0.62)
