"""Form filling by conversation, in the user's language.

A form is a JSON schema (see forms/*.json): an ordered list of fields, each with the question to ask in
every language and a type that says how to read the answer. FormSession.turn() takes what the user said
and returns what to say next. The flow: ask each field, read everything back, then "yes" to submit or
name a field to change it. Speech in and out lives in server.py; this file is plain text in, text out.
"""
import json
import re
from pathlib import Path

FORMS_DIR = Path(__file__).parent / "forms"

# digits of the scripts a user may answer in, mapped to 0-9
_DIGITS = {ord(c): str(i) for block in ("୦୧୨୩୪୫୬୭୮୯", "०१२३४५६७८९", "০১২৩৪৫৬৭৮৯", "௦௧௨௩௪௫௬௭௮௯", "౦౧౨౩౪౫౬౭౮౯")
           for i, c in enumerate(block)}
_SPOKEN_DIGITS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
                  "seven": "7", "eight": "8", "nine": "9", "double": "", "triple": ""}
YES = {"yes", "yeah", "yep", "correct", "right", "ok", "okay", "haan", "han", "ha", "hoon", "ho", "ji", "sahi",
       "ହଁ", "ହଁ।", "ଠିକ", "ଠିକ୍", "ହଉ", "हाँ", "हां", "जी", "सही", "ठीक"}
NO = {"no", "nope", "wrong", "nahi", "nahin", "na", "galat", "ନା", "ନାହିଁ", "ଭୁଲ", "नहीं", "नही", "ना", "गलत"}

UI = {  # fixed phrases the flow itself speaks
    "confirm": {"en": "Let me read it back. {summary}. Is this correct?",
                "or": "ମୁଁ ପଢ଼ି ଶୁଣାଉଛି। {summary}। ଏହା ଠିକ୍ କି?",
                "hi": "मैं पढ़कर सुनाती हूँ। {summary}। क्या यह सही है?"},
    "which": {"en": "Which one should I change? Say its name, for example {example}.",
              "or": "କେଉଁଟି ବଦଳାଇବି? ତା'ର ନାମ କୁହନ୍ତୁ, ଯେପରି {example}।",
              "hi": "कौन सा बदलूँ? उसका नाम बोलिए, जैसे {example}।"},
    "again": {"en": "Sorry, I didn't catch that. {ask}", "or": "କ୍ଷମା କରିବେ, ବୁଝିପାରିଲି ନାହିଁ। {ask}",
              "hi": "माफ़ कीजिए, समझ नहीं पाई। {ask}"},
}


def _t(table: dict, lang: str) -> str:
    """The phrase in the user's language, else English."""
    return table.get(lang) or table.get("en") or next(iter(table.values()), "")


def normalise_digits(text: str) -> str:
    """Odia / Devanagari / Bengali / Tamil / Telugu digits and spoken English digits to 0-9."""
    text = text.translate(_DIGITS)
    out, mult = [], 1
    for w in re.findall(r"\w+|\W+", text.lower()):
        if w in ("double", "triple"):
            mult = 2 if w == "double" else 3
            continue
        d = _SPOKEN_DIGITS.get(w)
        if d:
            out.append(d * mult)
            mult = 1
        else:
            out.append(w)
    return "".join(out)


def _words(text: str) -> set:
    return set(re.findall(r"\w+", text.lower()))


class Form:
    def __init__(self, schema: dict):
        self.id = schema["id"]
        self.title = schema.get("title", {"en": self.id})
        self.fields = schema["fields"]
        self.greeting = schema.get("greeting", {})
        self.done = schema.get("done", {"en": "Thank you. It is submitted."})

    @classmethod
    def load(cls, form_id: str) -> "Form":
        return cls(json.loads((FORMS_DIR / f"{form_id}.json").read_text(encoding="utf-8")))

    @staticmethod
    def available() -> list:
        return sorted(p.stem for p in FORMS_DIR.glob("*.json"))


class FormSession:
    """One person filling one form. State: the field being asked, or confirming, or done."""

    def __init__(self, form: Form, lang: str = "en"):
        self.form, self.lang = form, lang
        self.values: dict = {}
        self.step = 0                # index of the field being asked
        self.mode = "ask"            # ask | confirm | pick | done

    # ---------- reading one answer ----------

    def _read(self, field: dict, text: str, text_en: str = ""):
        """The value for this field from what was said, or None if it can't be read."""
        kind = field.get("type", "text")
        both = f"{text} {text_en}"
        if kind in ("phone", "number", "pincode"):
            digits = re.sub(r"\D", "", normalise_digits(text))
            if kind == "phone":
                digits = digits[-10:] if len(digits) >= 10 else ""
                return digits if len(digits) == 10 and digits[0] in "6789" else None
            if kind == "pincode":
                return digits if len(digits) == 6 else None
            return digits or None
        if kind == "choice":
            words = _words(both)
            low = both.lower()
            for value, keys in field["choices"].items():
                if any((k.lower() in words) if k.isascii() else (k in low) for k in keys + [value]):
                    return value
            return None
        if kind == "yesno":
            w = _words(both)
            return "yes" if w & YES else "no" if w & NO else None
        value = text.strip().strip("।.,!?")
        return value if len(value) >= field.get("min_chars", 2) else None

    # ---------- the conversation ----------

    def _ask(self, i: int) -> str:
        return _t(self.form.fields[i]["ask"], self.lang)

    def _summary(self) -> str:
        parts = []
        for f in self.form.fields:
            if f["key"] in self.values:
                label = _t(f.get("label", {"en": f["key"]}), self.lang)
                value = self.values[f["key"]]
                shown = f.get("choice_labels", {}).get(value)  # "water" is read back as ପାଣି in Odia
                parts.append(f"{label}: {_t(shown, self.lang) if shown else value}")
        return ", ".join(parts)

    def start(self) -> dict:
        say = " ".join(x for x in (_t(self.form.greeting, self.lang) if self.form.greeting else "", self._ask(0)) if x)
        return self._reply(say)

    def _reply(self, say: str) -> dict:
        field = self.form.fields[self.step]["key"] if self.mode == "ask" else None
        return {"say": say, "mode": self.mode, "field": field, "values": dict(self.values), "lang": self.lang}

    def _next_after_fill(self) -> dict:
        # skip fields already answered (after a correction only the changed one is asked again)
        while self.step < len(self.form.fields) and self.form.fields[self.step]["key"] in self.values:
            self.step += 1
        if self.step < len(self.form.fields):
            return self._reply(self._ask(self.step))
        self.mode = "confirm"
        return self._reply(_t(UI["confirm"], self.lang).format(summary=self._summary()))

    def turn(self, text: str, text_en: str = "") -> dict:
        """What the user said (and its English, if translated) -> what to say next."""
        if self.mode == "done":
            return self._reply(_t(self.form.done, self.lang))
        if self.mode == "ask":
            field = self.form.fields[self.step]
            value = self._read(field, text, text_en)
            if value is None:
                hint = _t(field.get("hint", field["ask"]), self.lang)
                return self._reply(_t(UI["again"], self.lang).format(ask=hint))
            self.values[field["key"]] = value
            return self._next_after_fill()
        w = _words(f"{text} {text_en}")
        if self.mode == "confirm":
            if w & YES and not w & NO:
                self.mode = "done"
                return self._reply(_t(self.form.done, self.lang))
            if w & NO or not w & YES:
                picked = self._pick_field(text, text_en)
                if picked is None:
                    self.mode = "pick"
                    example = _t(self.form.fields[0].get("label", {"en": self.form.fields[0]["key"]}), self.lang)
                    return self._reply(_t(UI["which"], self.lang).format(example=example))
                return self._reask(picked)
        if self.mode == "pick":
            picked = self._pick_field(text, text_en)
            if picked is None:
                example = _t(self.form.fields[0].get("label", {"en": self.form.fields[0]["key"]}), self.lang)
                return self._reply(_t(UI["which"], self.lang).format(example=example))
            return self._reask(picked)
        return self._reply(self._ask(self.step))

    def _pick_field(self, text: str, text_en: str):
        """The field the user named ("change the phone number"), by any of its labels or keywords."""
        low = f"{text} {text_en}".lower()
        words = _words(low)
        for i, f in enumerate(self.form.fields):
            names = list(f.get("label", {}).values()) + f.get("aliases", []) + [f["key"].replace("_", " ")]
            if any((n.lower() in words or n.lower() in low) if n.isascii() else n in low for n in names if n):
                return i
        return None

    def _reask(self, i: int) -> dict:
        self.values.pop(self.form.fields[i]["key"], None)
        self.step, self.mode = i, "ask"
        return self._reply(self._ask(i))
