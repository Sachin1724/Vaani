"""English words inside Odia text, spelled in Odia script so a TTS voice that only reads Odia says them the English way
("calendar" -> କ୍ୟାଲନ୍ଡର, not the Odia reading of the Latin letters). Pronunciations: CMUdict (BSD), via nltk or a cmudict.dict file."""
import re

VIRAMA = "୍"
_CONS = {"B": "ବ", "CH": "ଚ", "D": "ଡ", "DH": "ଦ", "F": "ଫ", "G": "ଗ", "HH": "ହ", "JH": "ଜ", "K": "କ", "L": "ଲ", "M": "ମ",
         "N": "ନ", "NG": "ଙ୍ଗ", "P": "ପ", "R": "ର", "S": "ସ", "SH": "ଶ", "T": "ଟ", "TH": "ଥ", "V": "ଭ", "W": "ୱ", "Y": "ୟ",
         "Z": "ଜ", "ZH": "ଜ"}
_MATRA = {"AA": "ା", "AE": "୍ୟା", "AH": "", "AO": "", "AW": "ାଉ", "AY": "ାଇ", "EH": "େ", "ER": "ର", "EY": "େ", "IH": "ି",
          "IY": "ୀ", "OW": "ୋ", "OY": "ୋଇ", "UH": "ୁ", "UW": "ୁ"}
_INDEP = {"AA": "ଆ", "AE": "ଆ", "AH": "ଅ", "AO": "ଅ", "AW": "ଆଉ", "AY": "ଆଇ", "EH": "ଏ", "ER": "ଅର", "EY": "ଏ", "IH": "ଇ",
          "IY": "ଈ", "OW": "ଓ", "OY": "ଓଇ", "UH": "ଉ", "UW": "ଊ"}
_dict = None


def _cmu() -> dict:
    global _dict
    if _dict is None:
        from nltk.corpus import cmudict  # nltk.download("cmudict") once, about 1 MB
        _dict = cmudict.dict()
    return _dict


def odia_spelling(phones) -> str:
    """CMUdict phones -> Odia script: consonant + vowel = syllable, a consonant with no vowel after it takes a virama."""
    ph = [re.sub(r"\d", "", p) for p in phones]
    out, i = [], 0
    while i < len(ph):
        p = ph[i]
        if p in _CONS:
            out.append(_CONS[p])
            if i + 1 < len(ph) and ph[i + 1] in _MATRA:
                out.append(_MATRA[ph[i + 1]])
                if ph[i + 1] == "ER" and i + 2 < len(ph) and ph[i + 2] in _MATRA:  # "-ery": the r takes the next vowel
                    i += 1
                    if ph[i + 1] != "AH":
                        out.append(_MATRA[ph[i + 1]])
                    i += 1
                else:
                    i += 1
            elif p != "NG":
                out.append(VIRAMA)
        elif not (p == "AH" and i and ph[i - 1] in _MATRA):  # a weak vowel after a vowel adds nothing ("camera")
            out.append(_INDEP.get(p, ""))
        i += 1
    return "".join(out)


def respell(text: str, keep=()) -> str:
    """Latin words that CMUdict knows become Odia-script spellings of their English sound; the rest stays."""
    d = _cmu()

    def one(m):
        w = m.group(0).lower()
        return odia_spelling(d[w][0]) if w in d and w not in keep and len(w) > 1 else m.group(0)
    return re.sub(r"[A-Za-z]+", one, text)


if __name__ == "__main__":
    for w in ("calendar", "office", "meeting", "account", "camera", "battery", "video", "mobile"):
        print(w, respell(w))
