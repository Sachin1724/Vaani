"""
odia_mix.py — English words in English letters inside Odia dictation
=====================================================================
The Odia model writes everything in Odia script, so "business friendly" comes out as
"ବିଜନେସ ଫ୍ରେଣ୍ଡଲି". odia_english.tsv.gz (build_odia_english.py) maps the Odia spellings of
25k common English words, generated from their CMUdict pronunciations, back to English.

A word is switched only when its spelling matches and English is the likelier reading:
native-only letters, common Odia words and short words that are not English function words
stay in Odia script. ponytail: word-by-word lookup, no context; homophones take the more
frequent word ("no" for "know") and misheard English stays in Odia script.
"""

import gzip
import json
import os
import re
from difflib import SequenceMatcher
from pathlib import Path

VIRAMA = "୍"
CONS = set(chr(c) for c in range(0x0B15, 0x0B3A)) | {"ୟ", "ୱ"}
_MAP = str.maketrans({"ୀ": "ି", "ୂ": "ୁ", "ଈ": "ଇ", "ଊ": "ଉ", "ଶ": "ସ", "ଷ": "ସ", "ଣ": "ନ", "ଂ": "ନ", "ଙ": "ନ",
                      "ଵ": "ୱ", "ୈ": "େ", "ୌ": "ୋ", VIRAMA: None, "‌": None, "‍": None, "଼": None, "ଁ": None, "ଃ": None})
NATIVE = set("ଖଘଛଝଞଠଢଧଯଋୠଐଔ")  # letters Odia spellings of English words never use (nor କ୍ଷ)
SHORT = set("i a is it in on of to the so and but you we my me he she do go no ok or at as be by if up us am an "
            "all are was has had have not now how who why what when this that then than there they our your yes".split())
# Common Odia words that sound like English ones (ଫୁଲ flower, not "full"; ମୋର my, not "more")
ODIA = set("ଟି ଟା ଏ ମୋର କଣ ବନ ଆର ଦାନ କାର ଶୋ କଷ୍ଟ ଦି ଫୁଲ ବାଟ ମାନ ଦାମ ଦାମ୍ ପ୍ର ସାନ ବାଣ କେଶ ସନ ସନ୍ ପର ସେଲ୍ "
           "କର କରି ଦୋଷ ମାନି ସାପ ଷ୍ଟାର ଏସ୍ ଏସ ଏନ୍ ଏନ ଏମ୍ ଏମ ଓ ତ ଦଶ ଆଠ ବନାନ ମାପ ହାନ ମାଈ ଆଶ ଆଶ୍ ବି ଆମ".split())
SUFFIXES = ("ର", "ରେ", "ରୁ", "କୁ", "ଟା", "ଟି")  # କାମ+ର "of work", not "camera"
OVERRIDE = {"ଅଫ": "of", "ଓକେ": "OK", "ହଭ": "have", "ଏମବିଏ": "MBA",
            # Brand and app names: not in the pronouncing dictionary the table is built from, but
            # among the English words people say most inside Odia sentences.
            "ୟୁଟ୍ୟୁବ": "YouTube", "ୟୁଟୁବ": "YouTube", "ୟୁଟ୍ୟୁବ୍": "YouTube",
            "ହ୍ୱାଟସଆପ": "WhatsApp", "ୱାଟସଆପ": "WhatsApp", "ହ୍ୱାଟସ୍ଆପ୍": "WhatsApp", "ୱାଟ୍ସଆପ୍": "WhatsApp",
            "ଫେସବୁକ": "Facebook", "ଇନଷ୍ଟାଗ୍ରାମ": "Instagram", "ଇନ୍ସଟାଗ୍ରାମ": "Instagram",
            "ଗୁଗଲ": "Google", "ଜିମେଲ": "Gmail", "ଜିମେଲ୍": "Gmail", "ଚାଟଜିପିଟି": "ChatGPT",
            # Common English words frequently emitted in Odia script by IndicConformer
            "ଦେୟର": "there", "ଇସ୍ୟୁଜ୍": "issues", "ଇସୁ": "issue", "ୱନଥିଙ୍ଗ": "one thing",
            "ମଡେଲ": "model", "ଟ୍ରେଣ୍ଡ": "trained", "କଷ୍ଟମଲି": "customly", "ଅଟୋ": "auto",
            "ମିକ୍ସଡ": "mixed", "ବିଜେ": "DJI", "ଡିଜେ": "DJI", "ଡିଜିଆଇ": "DJI", "ଡିଜେର": "DJI ର", "ଡିଜିଆଇର": "DJI ର", "କରେନ୍ଡର": "calendar", "କଲେଣ୍ଡର": "calendar", "କେଲେଣ୍ଡର": "calendar", "ଫ୍ରିଜ୍": "fridge", "ରେଜ୍ୟୁମ୍": "resume", "ୱେଦର": "weather", "ଚାର୍ଜର": "charger", "ରାଣ୍ଡମାଇଜିଂ": "randomizing", "ଇଜି": "easy", "ସବ୍": "sub",
            "ସବଟାଇଟଲ": "subtitle", "ଆର": "are", "ପ୍ରୋଭାଇଡିଙ୍ଗ": "providing",
            "ଲିଟରାଲ୍ଯ୍": "literally", "ତବଲ": "table", "ଟବଲ": "table", "ଲିକ": "like",
            "ବ୍ୟାରି": "very", "ବେରି": "very", "ଭେରି": "very", "ଭ୍ୟାରି": "very", "ବକ୍": "back",
            # Numbers & multi-syllable English words frequently left in Odia script by IndicConformer
            "ଟ୍ବେଣ୍ଟି": "twenty", "ଟ୍ବେନ୍ଟି": "twenty", "ଥାର୍ଟି": "thirty", "ଫର୍ଟି": "forty",
            "ଫିଫ୍ଟି": "fifty", "ଥୋଉସଣ୍ଡ": "thousand", "ଥାଉଜାଣ୍ଡ": "thousand", "ହଣ୍ଡ୍ରେଡ": "hundred",
            "ବ୍ୟୁଟିଫୁଲି": "beautifully", "ରିପ୍ରେଜେଣ୍ଟସ": "represents", "ଟ୍ରିଡେ": "today",
            "ମାନିଫେଷ୍ଟ": "manifest", "ଗୋଇଙ୍ଗ": "going", "ଡାଇରେକ୍ଟିଂ": "directing", "କ୍ରିଏଟିଭିଟି": "creativity"}
MARGIN = 0.4  # keep English terms in English even when IndicConformer emits Odia phonetics
TABLE_PATH = os.path.join(os.path.dirname(__file__), "odia_english.tsv.gz")


def key(word: str) -> str:
    """Spelling with the variation Odia writers use for English sounds folded away."""
    return word.translate(_MAP)


_OVERRIDE = {key(k): v for k, v in OVERRIDE.items()}
_LEARNED_PATH = Path.home() / ".vaani" / "learned_odia_mix.json"
_learned = None
_table = None
_MATRA_STRIP = re.compile("[\u0B3E-\u0B4C\u0B4D\u0B01-\u0B03]")


def _load_learned() -> dict:
    global _learned
    if _learned is None:
        _learned = {}
        try:
            if _LEARNED_PATH.exists():
                data = json.loads(_LEARNED_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    _learned.update({key(k): str(v) for k, v in data.items() if k and v})
        except Exception:
            pass
    return _learned


def learn(odia_word: str, english_word: str) -> bool:
    """Persistently learn a user-corrected Odia-script -> English word mapping."""
    ow, ew = (odia_word or "").strip(), (english_word or "").strip()
    if not ow or not ew or not re.search("[\u0B00-\u0B7F]", ow) or not re.fullmatch(r"[A-Za-z0-9'.-]+", ew):
        return False
    learned = _load_learned()
    k = key(ow)
    sk = _MATRA_STRIP.sub("", k)
    changed = learned.get(k) != ew
    learned[k] = ew
    if len(sk) >= 2 and sk not in learned:
        learned[sk] = ew
    if changed:
        try:
            _LEARNED_PATH.parent.mkdir(parents=True, exist_ok=True)
            _LEARNED_PATH.write_text(json.dumps(learned, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return True


def _load() -> dict:
    global _table
    if _table is None:
        with gzip.open(TABLE_PATH, "rt", encoding="utf-8") as f:
            _table = {k: (w, float(lp)) for k, w, lp in (line.rstrip("\n").split("\t") for line in f)}
    return _table


def english(word: str, lm=None):
    """The English word an Odia-script word spells, or None to keep it in Odia script."""
    k = key(word)
    learned = _load_learned()
    if k in learned:
        return learned[k]
    sk = _MATRA_STRIP.sub("", k)
    if len(sk) >= 2 and sk in learned and not word in ODIA:
        return learned[sk]
    if k in _OVERRIDE:
        return _OVERRIDE[k]
    hit = _load().get(k)
    if not hit or word in ODIA or NATIVE & set(word) or "କ୍ଷ" in word:
        for sfx in sorted(SUFFIXES, key=len, reverse=True):  # "ଅଫିସରେ" -> "office ରେ": English stem + Odia ending
            if word.endswith(sfx) and len(word) - len(sfx) >= 3 and word[:-len(sfx)] not in ODIA:
                stem = english(word[:-len(sfx)], lm)
                if stem and len(stem) >= 5:
                    return f"{stem} {sfx}"
        return None
    en, en_lp = hit
    if en not in SHORT and (len(en) < 3 or sum(c in CONS for c in word) < 2 or not set(en) & set("aeiouy")):
        return None
    if lm is not None:
        if any(word.endswith(s) and lm.words.get(word[:-len(s)], 1 << 30) < 5000 for s in SUFFIXES):
            return None
        or_lp = lm.score("", word) - lm.BACKOFF if word in lm.words else lm.unk
        if en_lp <= or_lp + MARGIN:
            return None
    return "I" if en == "i" else en


_PHONETIC_FIXES = (
    ("action camp", "action cam"),
    ("barry barry", "very very"),
    ("berry berry", "very very"),
    ("barry beautiful", "very beautiful"),
    ("berry beautiful", "very beautiful"),
    ("is buck", "is back"),
    ("come buck", "come back"),
    ("go buck", "go back"),
)

_UNITS = {
    "zero": 0, "oh": 0, "one": 1, "two": 2, "to": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


_BIG = {"hundred": 100, "thousand": 1000, "lakh": 100000, "crore": 10000000}


def _spoken_numbers_to_digits(text: str) -> str:
    """'twenty two thousand seven hundred' -> '22700', 'twenty twenty seven' -> '2027', 'five hundred' -> '500'.
    A run of number words becomes digits when it has a tens word, a hundred/thousand/lakh/crore, or two words;
    a lone 'one' or 'ten' stays a word. ponytail: 'to' and 'oh' only count inside a run's tail."""
    words, out, i = text.split(), [], 0
    num = lambda w: w in _UNITS and w not in ("to", "oh") or w in _TENS or w in _BIG
    while i < len(words):
        if not num(words[i].lower()):
            out.append(words[i]); i += 1; continue
        j = i
        while j < len(words) and (num(words[j].lower()) or (words[j].lower() == "to" and words[j - 1].lower() in _TENS)):
            j += 1  # "twenty to thousand" is the Odia model's "twenty two thousand"
        run = ["two" if w == "to" else w for w in (x.lower() for x in words[i:j])]
        if run[0] == "twenty" and len(run) >= 2 and run[1] in _TENS:  # spoken year
            out.append(str(2000 + _TENS[run[1]] + (_UNITS[run[2]] if len(run) > 2 and run[2] in _UNITS else 0)))
            i += 3 if len(run) > 2 and run[2] in _UNITS else 2
            continue
        total = cur = 0
        for w in run:
            if w in _BIG and w != "hundred":
                total += max(cur, 1) * _BIG[w]; cur = 0
            elif w == "hundred":
                cur = max(cur, 1) * 100
            elif w in _TENS and cur and cur < 10:  # "three sixty" is 360
                cur = cur * 100 + _TENS[w]
            else:
                cur += _UNITS.get(w) or _TENS[w]
        if len(run) == 1 and run[0] in _UNITS:
            out.append(words[i])
        else:
            out.append(str(total + cur))
        i = j
    return " ".join(out)


def _finish(out: str) -> str:
    low = out.lower()
    for bad, good in _PHONETIC_FIXES:
        if bad in low:
            idx = low.find(bad)
            while idx != -1:
                out = out[:idx] + good + out[idx + len(bad):]
                low = out.lower()
                idx = low.find(bad, idx + len(good))
    return _spoken_numbers_to_digits(out)


def to_mixed(text: str, lm=None) -> str:
    return _finish(" ".join(english(w, lm) or w for w in text.split()))


# -- second opinion from the English model ---------------------------------------------------------------
# The Odia model only writes Odia letters, so an English word comes out as a sound-alike ("calendar" ->
# "କଲେଡର") that the table above often misses. The English model hears the real word; it is trusted only
# where it also sounds like the Odia word it would replace, so English it invents over Odia stays out.

_FOLD = str.maketrans("ତଥଦଧ", "ଟଠଡଢ")  # Odia writers swap dental and retroflex stops in English words
_rev = None


def _skeleton(word: str) -> str:
    """Consonants only: the vowels are where Odia spellings of one English word disagree."""
    return "".join(c for c in key(word) if c in CONS).translate(_FOLD)


def _spellings(en: str) -> list:
    global _rev
    if _rev is None:
        _rev = {}
        for k, (w, _) in _load().items():
            _rev.setdefault(w, set()).add(_skeleton(k))
    return list(_rev.get(en, ()))


def _sounds_like(odia: str, en: str) -> float:
    sk = _skeleton(odia)
    best = 0.0
    for s in _spellings(en):
        r = SequenceMatcher(None, sk, s).ratio()
        if min(len(sk), len(s)) < 3 and r < 1.0:  # two consonants say too little: only an exact match counts ("year", not "think")
            r = 0.0
        best = max(best, r)
    return best if len(sk) >= 2 else 0.0


# MIN_PROB is low on purpose: the English model is unsure over Odia speech even when right; the sound-alike test is the gate
MIN_SOUND, MIN_PROB, MIN_DUR, SLACK = 0.7, 0.05, 0.15, 0.15
WANT_SOUND = 0.6  # a listed word needs less sound match than a guess: the user said it is in the video
_US = {"colour": "color", "favourite": "favorite", "centre": "center", "programme": "program", "grey": "gray"}
MIN_LEN = 4  # Whisper hallucinates short function words ("being on", "be", "am") over Odia speech; the lookup table still handles those  # SLACK: Odia word times are only estimated


def _wanted(word: str, prefer) -> str:
    """The listed word this Odia word most sounds like (>= WANT_SOUND), else "". British spellings share the US sound."""
    if not prefer or word in ODIA or re.search("[A-Za-z]", word) or len(_skeleton(word)) < 3:
        return ""
    score, best = max((_sounds_like(word, _US.get(h, h)), h) for h in prefer)
    return best if score >= WANT_SOUND else ""


def mixed_words(words, en_words, lm=None, prefer=()):
    """words: [(odia word, start, end)]; en_words: [(english word, start, end, probability)]; prefer: English words the speaker is known to use.

    -> (mixed text, [(word, start, end)]): English where the second opinion and the sound agree, the rest through
    the lookup table; a word's time is its own, and a swapped run keeps the whole run's span.
    """
    out = [[w, a, b] for w, a, b in words]
    taken = set()
    for ew, a, b, p in en_words:
        e = re.sub(r"[^a-z]", "", ew.lower())
        if len(e) < MIN_LEN or e in SHORT or p < MIN_PROB or b - a < MIN_DUR or e not in _rev_words():
            continue
        near = [i for i, (w, s, t) in enumerate(words)
                if i not in taken and w not in ODIA and not re.search("[A-Za-z]", w) and a - SLACK <= (s + t) / 2 <= b + SLACK]
        best = max(((_sounds_like("".join(words[i][0] for i in near[i0:i1]), e), -(i1 - i0), i0, i1)
                    for i0 in range(len(near)) for i1 in range(i0 + 1, min(len(near), i0 + 3) + 1)
                    if near[i1 - 1] - near[i0] == i1 - i0 - 1), default=None)  # contiguous runs of up to 3 words
        if best and best[0] >= MIN_SOUND:
            run = near[best[2]:best[3]]
            out[run[0]][0] = e
            out[run[0]][2] = words[run[-1]][2]
            for i in run:
                taken.add(i)
                if i != run[0]:
                    out[i][0] = ""
    toks = [(w if i in taken else (_wanted(w, prefer) or english(w, lm) or w), a, b) for i, (w, a, b) in enumerate(out) if w]
    text = _finish(" ".join(w for w, _, _ in toks))
    return text, _retime(text, toks)


def _retime(text: str, toks):
    """Timed words for the finished text. Digits and phonetic fixes can merge words ("twenty seven" -> "27"):
    each finished word then takes the span of the words it came from (ponytail: even split by position)."""
    final = text.split()
    if not toks or not final:
        return []
    if len(final) == len(toks):
        return [(w, a, b) for w, (_, a, b) in zip(final, toks)]
    n, m = len(toks), len(final)
    out = []
    for k, w in enumerate(final):
        i0, i1 = k * n // m, max(k * n // m, (k + 1) * n // m - 1)
        out.append((w, toks[i0][1], toks[i1][2]))
    return out


def fuse(words, en_words, lm=None) -> str:
    return mixed_words(words, en_words, lm)[0]


def _rev_words():
    _spellings("")
    return _rev


if __name__ == "__main__":
    out = to_mixed("ବିଜନେସ ଫ୍ରେଣ୍ଡଲି ନଥିଲା ଆଉ ମୋର ଫୁଲ ଅଫ ଦ ୱର୍ଲ୍ଡ")
    assert out == "business friendly ନଥିଲା ଆଉ ମୋର ଫୁଲ of the world", out
    print("ok")
