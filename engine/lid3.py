"""Which language was spoken in one chunk: "or", "hi" or "en". Rule over the evidence the two recognizers already produce.

ponytail: hand-set thresholds (calibrate on data/codemix_out + the hi/en/odia clips; swap in logistic-regression
weights only if that beats this by 3+ macro-F1). Odia-like Whisper labels count for Odia because Whisper has no Odia.
"""
ODIA_LIKE = ("bn", "as", "or", "ne", "si", "mr")  # languages Whisper reports for Odia speech
HI_MIN = 0.5      # Whisper's Hindi probability needed to call Hindi
CONF_ODIA = 0.95  # Odia CTC this sure beats a Hindi label. Measured on 4 clips: Hindi 0.78-0.84, Odia 0.77-0.93, so it only vetoes near-certain Odia
EN_LATIN = 0.4    # share of Latin words in the Odia+English merge that means English was spoken
HI_LOGPROB = -0.58  # Whisper's own average log-probability for a "hi" pass: real Hindi -0.27..-0.55, Odia it mislabels -0.53..-0.76 (about 12 windows, thin; cut between -0.55 and -0.61)
HI_CONF = 0.78  # the Hindi head's own mean top probability: whole Hindi chunks 0.82-0.95, the Odia chunks Whisper called Hindi 0.64-0.71 (Odia clip 0.83 never routed to hi); thin


def hi_accept(head_conf: float, p_hi: float) -> bool:
    """Keep the Hindi head's text? Its own confidence, or a slightly lower one when Whisper is nearly certain it is Hindi
    (a 56-word Hindi chunk scored 0.775 with Whisper at 0.99; the Odia chunks it wrongly called Hindi had 0.64-0.71)."""
    return head_conf >= HI_CONF or (p_hi >= 0.95 and head_conf >= 0.72)


def pick_rule(probs: dict, conf: float, latin_ratio: float) -> str:
    """The hand-set rule (kept as the baseline and the fallback). Arguments as in pick()."""
    p_hi = probs.get("hi", 0.0)
    p_odia = sum(probs.get(k, 0.0) for k in ODIA_LIKE)
    if latin_ratio >= EN_LATIN:
        return "en"
    if p_hi >= HI_MIN and p_hi > p_odia and conf < CONF_ODIA:
        return "hi"
    return "or"


# Logistic regression fitted on 205 windows (105 Odia, 80 English, 20 Hindi from only 2 clips) by vaani/calibrate_lid.py;
# leave-one-source-out macro-F1 0.975 vs 0.887 for the rule, Hindi recall 0.95. ponytail: refit when more Hindi audio exists.
_MEAN = (0.169, 0.2923, 0.3668, 0.8406, 0.3619)   # p_hi, p_odia_like, p_en, ctc_conf, latin_ratio
_SCALE = (0.271, 0.3337, 0.4005, 0.1478, 0.3481)
_W = {"en": ((-0.401, 0.2325, 1.9418, -0.0221, 0.8474), 0.9996),
      "hi": ((1.6745, -0.6296, -0.4518, -0.2784, -0.1637), -2.8199),
      "or": ((-1.2735, 0.3971, -1.4901, 0.3005, -0.6838), 1.8203)}


def pick(probs: dict, conf: float, latin_ratio: float) -> str:
    """probs: Whisper language probabilities; conf: Odia CTC mean top probability; latin_ratio: Latin share of the merged text."""
    x = [probs.get("hi", 0.0), sum(probs.get(k, 0.0) for k in ODIA_LIKE), probs.get("en", 0.0), conf, latin_ratio]
    z = [(v - m) / s for v, m, s in zip(x, _MEAN, _SCALE)]
    return max(_W, key=lambda c: sum(w * v for w, v in zip(_W[c][0], z)) + _W[c][1])


if __name__ == "__main__":
    assert pick_rule({"hi": 0.9}, 0.5, 0.0) == "hi"
    assert pick_rule({"hi": 0.9, "bn": 0.05}, 0.97, 0.0) == "or"     # Odia head is near-certain: Whisper mislabelled Odia as Hindi
    assert pick_rule({"hi": 0.93}, 0.78, 0.0) == "hi"                # measured: hi_clip_1
    assert pick_rule({"en": 0.9}, 0.4, 0.6) == "en"
    # measured clips (p_hi, odia-like, en, conf): the regression agrees
    assert pick({"hi": 0.93, "ur": 0.06}, 0.78, 0.2) == "hi"
    assert pick({"bn": 0.80, "ne": 0.07, "hi": 0.03}, 0.77, 0.0) == "or"
    assert pick({"en": 0.998}, 0.55, 0.9) == "en"
    print("ok")
