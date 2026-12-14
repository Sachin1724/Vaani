"""Roman-letter subtitles: Odia and Hindi written the way people type them in chat ("aji kana kahila", "aj kya kaha").
English words already in Latin letters stay as they are."""
import re

_ODIA = re.compile(r"[\u0B00-\u0B7F]")
_DEVA = re.compile(r"[\u0900-\u0963\u0966-\u097F]")  # not the danda: Odia text uses it too
_RUN = re.compile(r"[\u0B00-\u0B7F\u0900-\u097F][\u0B00-\u0B7F\u0900-\u097F\s\u0964]*")  # a stretch of Indic script, spaces inside
_LONG = re.compile(r"(aa|ii|uu|ee|oo)")
_FIX = {"ś": "sh", "ṣ": "sh", "ṃ": "n", "ṁ": "n", "ṅ": "n", "ñ": "n", "ṇ": "n", "ṭ": "t", "ḍ": "d", "ṛ": "ri", "ḷ": "l",
        "ā": "a", "ī": "i", "ū": "u", "ḥ": "h", "ṝ": "ri", "~": "", "ŏ": "o", "ĕ": "e", "̐": "n"}


def _odia(run: str) -> str:
    from .phonetic_translit import odia_to_roman
    return _LONG.sub(lambda m: m.group(1)[0], odia_to_roman(run)).replace("\u0964", ".")


_C = r"(?:kh|gh|ch|jh|ṭh|ḍh|th|dh|ph|bh|sh|[bcdfghjklmnpqrstvwxyzśṣṭḍṇṅñ])"
_MID = re.compile(r"([aāiīuūeo]" + _C + r")a(" + _C + r"[aāiīuūeoṃ])")


def _schwa(text: str) -> str:
    """Hindi also drops a medial 'a' ("sakata" is said "sakta"), found right to left: VC-a-CV loses the a."""
    def word(w):
        while True:
            ms = list(_MID.finditer(w))
            if not ms:
                return w
            m = ms[-1]
            w = w[:m.start()] + m.group(1) + m.group(2) + w[m.end():]
    return re.sub(r"\w+", lambda m: word(m.group(0)), text)


_SPELL = {"kaise": "kese", "jaise": "jese", "vaise": "wese", "waise": "wese", "aise": "ese"}  # how people type them


def _hindi(run: str) -> str:
    from aksharamukha import transliterate
    out = transliterate.process("Devanagari", "IAST", run.replace("\u0964", "."))
    # Hindi drops the inherent 'a' at the end of a word ("aja" is said "aj"); long ā is a different letter and stays
    out = out.lower()
    out = re.sub(r"(?<=[bcdfghjklmnpqrstvwxyzśṣṭḍṇṅñ])a(?!\w)", "", out)
    out = "".join(_FIX.get(c, c) for c in _schwa(out))
    return re.sub(r"(?<![a-z])(?:kaise|jaise|vaise|waise|aise)(?![a-z])", lambda m: _SPELL[m.group(0)], out)


def romanize(text: str) -> str:
    """Odia and Devanagari stretches of the text in Latin letters; everything else untouched."""
    def one(m):
        run = m.group(0)
        trail = run[len(run.rstrip()):]
        run = run.rstrip()
        return (_odia(run) if _ODIA.search(run) and not _DEVA.search(run) else _hindi(run) if _DEVA.search(run) else run) + trail
    return _RUN.sub(one, text)


if __name__ == "__main__":
    assert romanize("ଆଜି କଣ କହିଲା") == "aji kana kahila", romanize("ଆଜି କଣ କହିଲା")
    assert romanize("ମୋର office ରେ meeting ଅଛି") .count("office") == 1 and "meeting" in romanize("ମୋର office ରେ meeting ଅଛି")
    assert romanize("आज क्या कहा, कैसे हो") == "aj kya kaha, kese ho", romanize("आज क्या कहा, कैसे हो")
    assert romanize("plain English") == "plain English"
    print("ok")
