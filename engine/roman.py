"""Roman-letter subtitles: Odia and Hindi written the way people type them in chat ("aji kana kahila", "aj kya kaha").
English words already in Latin letters stay as they are. No transliteration package: own tables (the common one,
aksharamukha, is AGPL and would block a closed-source product)."""
import os
import re

_ODIA = re.compile(r"[଀-୿]")
_DEVA = re.compile(r"[ऀ-ॣ०-ॿ]")  # not the danda: Odia text uses it too
_RUN = re.compile(r"[଀-୿ऀ-ॿ][଀-୿ऀ-ॿ\s।]*")  # a stretch of Indic script, spaces inside
_LONG = re.compile(r"(aa|ii|uu|ee|oo)")
_FIX = {"ś": "sh", "ṣ": "sh", "ṃ": "n", "ṁ": "n", "ṅ": "n", "ñ": "n", "ṇ": "n", "ṭ": "t", "ḍ": "d", "ṛ": "ri", "ḷ": "l",
        "ā": "a", "ī": "i", "ū": "u", "ḥ": "h", "ṝ": "ri", "~": "", "ŏ": "o", "ĕ": "e"}
_SPELL = {"kaise": "kese", "jaise": "jese", "vaise": "wese", "waise": "wese", "aise": "ese"}  # how people type them

_DEVA_CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
                      "k kh g gh ṅ ch chh j jh ñ ṭ ṭh ḍ ḍh ṇ t th d dh n p ph b bh m y r l v ś ṣ s h".split()))
_DEVA_VOWEL = dict(zip("अआइईउऊऋएऐओऔ", "a ā i ī u ū ri e ai o au".split()))
_DEVA_MATRA = dict(zip("ािीुूृेैोौ", "ā i ī u ū ri e ai o au".split()))
_NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "ḍ", "ढ": "ḍh", "फ": "f"}
_C = r"(?:kh|gh|ch|jh|ṭh|ḍh|th|dh|ph|bh|sh|[bcdfghjklmnpqrstvwxyzśṣṭḍṇṅñ])"
_MID = re.compile(r"([aāiīuūeo]" + _C + r")a(" + _C + r"[aāiīuūeoṃ])")
_WORDS = None


def _word_table() -> dict:
    """Most common chat spelling per frequent word (roman_words.tsv, from published Hinglish / Roman-Odia usage)."""
    global _WORDS
    if _WORDS is None:
        _WORDS = {}
        path = os.path.join(os.path.dirname(__file__), "roman_words.tsv")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    w, _, r = line.rstrip("\n").partition("\t")
                    if w and r:
                        _WORDS.setdefault(w, r)
    return _WORDS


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


def _devanagari(run: str) -> str:
    """Devanagari -> IAST-like Latin from the table above."""
    out, i = [], 0
    while i < len(run):
        c = run[i]
        nxt = run[i + 1] if i + 1 < len(run) else ""
        if c in _DEVA_CONS:
            if nxt == "़":  # nukta: क़ ज़ फ़
                out.append(_NUKTA.get(c, _DEVA_CONS[c]))
                i += 1
                nxt = run[i + 1] if i + 1 < len(run) else ""
            else:
                out.append(_DEVA_CONS[c])
            if nxt in _DEVA_MATRA:
                out.append(_DEVA_MATRA[nxt])
                i += 2
            elif nxt == "्":  # virama: no vowel
                i += 2
            else:
                out.append("a")
                i += 1
        elif c in _DEVA_VOWEL:
            out.append(_DEVA_VOWEL[c])
            i += 1
        elif c in "ंँ":  # anusvara, chandrabindu
            out.append("n")
            i += 1
        elif c == "ः":
            out.append("h")
            i += 1
        elif c == "।":
            out.append(".")
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _odia(word: str) -> str:
    from .phonetic_translit import odia_to_roman
    return _LONG.sub(lambda m: m.group(1)[0], odia_to_roman(word)).replace("।", ".")


def _hindi(word: str) -> str:
    out = _devanagari(word).lower()
    # Hindi drops the inherent 'a' at the end of a word ("aja" is said "aj"); long ā is a different letter and stays
    out = re.sub(r"(?<=[bcdfghjklmnpqrstvwxyzśṣṭḍṇṅñ])a(?!\w)", "", out)
    out = "".join(_FIX.get(c, c) for c in _schwa(out))
    return re.sub(r"(?<![a-z])(?:kaise|jaise|vaise|waise|aise)(?![a-z])", lambda m: _SPELL[m.group(0)], out)


def romanize(text: str) -> str:
    """Odia and Devanagari stretches of the text in Latin letters; everything else untouched."""
    table = _word_table()

    def one(m):
        run = m.group(0)
        stripped = run.rstrip()
        trail = run[len(stripped):]
        conv = _odia if _ODIA.search(stripped) and not _DEVA.search(stripped) else _hindi
        parts = re.split(r"(\s+)", stripped)
        return "".join(p if p.isspace() else _SPELL.get(table.get(p, ""), table.get(p)) or conv(p) for p in parts) + trail

    return _RUN.sub(one, text)


if __name__ == "__main__":
    assert romanize("ଆଜି କଣ କହିଲା") == "aji kan kahila", romanize("ଆଜି କଣ କହିଲା")
    assert "office" in romanize("ମୋର office ରେ meeting ଅଛି।") and "ଅ" not in romanize("ମୋର office ରେ meeting ଅଛି।")
    assert romanize("आज क्या कहा, कैसे हो") == "aaj kya kaha, kese ho", romanize("आज क्या कहा, कैसे हो")
    assert romanize("plain English") == "plain English"
    print("ok")
