from vaani.engine.odia_mix import _spoken_numbers_to_digits as n


def test_spoken_numbers():
    assert n("so its around twenty two thousand seven hundred rupees") == "so its around 22700 rupees"
    assert n("twenty twenty seven") == "2027"
    assert n("two thousand twenty seven") == "2027"
    assert n("twenty seven") == "27"
    assert n("five hundred") == "500"
    assert n("one") == "one" and n("give me ten") == "give me ten"
    assert n("around twenty to thousand seven hundred rupees") == "around 22700 rupees"
    assert n("three sixty over") == "360 over"


def test_romanize():
    from vaani.engine.roman import romanize
    assert romanize("ଆଜି କଣ କହିଲା") == "aji kana kahila"
    assert romanize("आज क्या कहा, कैसे हो") == "aj kya kaha, kaise ho"
    assert "office" in romanize("ମୋର office ରେ meeting ଅଛି।") and "ଅ" not in romanize("ମୋର office ରେ meeting ଅଛି।")
