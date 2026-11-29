"""
order_session.py — call-level ordering flow on top of OrderStateMachine
=======================================================================
ordering -> readback -> name -> (name_pick) -> name_confirm -> address -> address_confirm -> otp -> placed  (or cancelled)

The cart parsing stays in OrderStateMachine; this only adds the spoken steps around it:
ask the delivery address, read it back, send an OTP, verify the caller says it, place the order.
"""

import random
import re
from typing import Any, Callable, Dict, Optional

from gateway.order_state_machine import OrderStateMachine, pick

_ODIA_DIGITS = {c: str(i) for i, c in enumerate("୦୧୨୩୪୫୬୭୮୯")}
_DIGIT_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ଶୂନ୍ୟ": "0", "ଏକ": "1", "ଦୁଇ": "2", "ତିନି": "3", "ଚାରି": "4",
    "ପାଞ୍ଚ": "5", "ଛଅ": "6", "ସାତ": "7", "ଆଠ": "8", "ନଅ": "9",
}
_YES = {"yes", "yeah", "yep", "ok", "okay", "correct", "right", "ହଁ", "ହୁଁ", "ହୁ", "ହଉ", "ହଁଆଜ୍ଞା", "ଠିକ୍", "ଠିକ", "ଆଜ୍ଞା"}
_NO = {"no", "nope", "wrong", "ନା", "ନାହିଁ", "ନହିଁ", "ନାଇଁ", "ଭୁଲ"}
_CONFIRM = ("confirm", "place order", "place the order", "that's all", "thats all", "that is all",
            "କନଫର୍ମ", "ଏତିକି", "ଏତିକୁ", "ଏତିକ", "ସେତିକି", "ସେତିକୁ", "ସେତିକ", "ଅର୍ଡର ଦିଅ", "ଅର୍ଡ଼ର ଦିଅ", "ଅର୍ଡର କର", "ଅର୍ଡ଼ର କର")
# "add one more", "remove", "change": the caller is editing the order, not answering the question asked
_EDIT = ("add", "also", "remove", "cancel", "change", "undo", "instead", "scratch", "forget", "never mind", "ଛାଡ଼", "ଭୁଲ", "ଆଉ", "ଆଡ଼", "ଆଡ୍", "ଯୋଡ଼", "ବଦଳ", "କାଟ", "ହଟା", "ବାଦ୍")
MAX_OTP_TRIES = 3
ETA_MINUTES = 30  # demo constant: a real build takes this from the kitchen / rider system


def _words(text: str):
    return re.findall(r"[\w଀-୿']+", text.lower())


def _is_yes(text: str) -> bool:
    w = _words(text)
    return bool(w) and w[0] in _YES or "ଠିକ୍ ଅଛି" in text


def _is_no(text: str) -> bool:
    w = _words(text)
    return bool(w) and w[0] in _NO


# Words that wrap a name in a sentence: "ମୋର ନାମ ସଚିନ ଅଟେ", "my name is Sachin", "I am Sachin".
_NAME_FILLER = {
    "ମୋର", "ମୋ", "ମୋତେ", "ନାମ", "ନାମଟି", "ନାଁ", "ନା", "ମୁଁ", "ହେଉଛି", "ଅଟେ", "ଅଛି", "ବୋଲି", "ଡାକନ୍ତି", "କହନ୍ତି", "ଆଜ୍ଞା", "ହଁ",
    "my", "name", "is", "i", "am", "im", "i'm", "this", "its", "it's", "the", "hello", "hi", "yes", "yeah", "call", "me",
}


def extract_name(text: str) -> str:
    """The name inside a spoken sentence; the whole text when no filler words are found (just a name)."""
    tokens = [t.strip("।,.!?\"'") for t in text.split()]
    kept = [t for t in tokens if t and t.lower() not in _NAME_FILLER]
    return " ".join(kept) if kept else text.strip()


def roman(text: str) -> str:
    """Latin-letter spelling for the kitchen ticket (title-cased)."""
    try:
        from engine.phonetic_translit import odia_to_roman
        r = odia_to_roman(text).replace("aa", "a").replace("ii", "i").replace("uu", "u")
        last = text.strip()[-1:]
        if r.endswith("a") and "କ" <= last <= "ହ":  # Odia drops the final schwa: ସଚିନ is "Sachin", not "Sachina"
            r = r[:-1]
        return r.title()
    except Exception:
        return ""


def _edit_distance_ratio(a: str, b: str) -> float:
    a, b = a.replace(" ", ""), b.replace(" ", "")
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
    return d[len(b)] / max(1, len(a), len(b))


_FIRST = {"ପ୍ରଥମ", "ପ୍ରଥମଟି", "ପହିଲା", "ପ୍ରଥମଟା", "ଏକ", "ଗୋଟିଏ", "1", "୧", "first", "one", "a"}
_SECOND = {"ଦ୍ୱିତୀୟ", "ଦ୍ଵିତୀୟ", "ଦ୍ୱିତୀୟଟି", "ଦ୍ୱିତୀୟଟା", "ଦୁଇ", "ଦୁଇଟି", "ଦୁଇଟା", "ଦୁଟା", "2", "୨", "second", "two", "b"}


def name_variants(name: str):
    """The recognizer often drops a name's final vowel sign (ସ୍ମିତା -> ସ୍ମିତ). Offer the heard form and the 'ା' form."""
    last = name.strip()[-1:]
    if last and "\u0B15" <= last <= "\u0B39":  # ends on a bare consonant
        return [name, name + "ା"]
    return [name]


def extract_digits(text: str) -> str:
    """'7 2 4 4', '୭୨୪୪', 'seven two four four' or 'ସାତ ଦୁଇ ଚାରି ଚାରି' -> '7244'."""
    out = []
    for tok in re.findall(r"[\w଀-୿]+", text.lower()):
        if tok in _DIGIT_WORDS:
            out.append(_DIGIT_WORDS[tok])
        else:
            out.append("".join(_ODIA_DIGITS.get(ch, ch) for ch in tok if ch.isdigit() or ch in _ODIA_DIGITS))
    return "".join(out)


class OrderSession:
    def __init__(self, send_otp: Optional[Callable[[str], None]] = None, rng: Optional[random.Random] = None):
        self.fsm = OrderStateMachine()
        self.send_otp = send_otp or (lambda otp: print(f"[MIRA CRM] SMS OTP (demo): {otp}", flush=True))
        self._rng = rng or random.SystemRandom()
        self.reset()

    def reset(self):
        self.fsm = OrderStateMachine(self.fsm.catalog)
        self.stage = "ordering"
        self.address = ""
        self.name = ""
        self._name_options = []
        self._otp = ""
        self._tries = 0

    def get_cart_summary(self) -> Dict[str, Any]:
        return self.fsm.get_cart_summary()

    def _reply(self, odia: str, en: str, diffs=None) -> Dict[str, Any]:
        return {"reply_odia": odia, "reply_en": en, "diffs": diffs or [], "stage": self.stage,
                "address": self.address, "name": self.name, "name_roman": roman(self.name) if self.name else "", "cart": self.get_cart_summary()}

    def _wants_edit(self, text: str) -> bool:
        """True when the caller names a menu item or says add/remove/change, whatever question is pending."""
        low = text.lower()
        edit_word = any(w in low for w in _EDIT)
        if self.stage in ("name", "name_pick", "address"):  # a name or address may contain a food word ("Pizza Hut Road"): ask for more than a match
            return edit_word and self.fsm.match_sku(text) is not None
        return edit_word or self.fsm.match_sku(text) is not None

    def process_turn(self, utterance: str) -> Dict[str, Any]:
        text = utterance.strip()
        if self.stage in ("readback", "name", "name_pick", "name_confirm", "address", "address_confirm", "otp") and self._wants_edit(text):
            self.stage, self.name, self.address, self._otp = "ordering", "", "", ""  # back to the cart; they confirm again when done
        elif self.stage in ("placed", "cancelled") and self.fsm.match_sku(text):
            self.reset()  # a new item after the order is done starts a fresh order
        return getattr(self, f"_on_{self.stage}")(text)

    def _no_more(self, text: str) -> bool:
        """"no, that's fine" / "nothing else": the answer to Mira's "anything else?" means the order is finished."""
        low = text.lower()
        return bool(self.fsm.items) and self.fsm.match_sku(text) is None and (
            _is_no(text) or any(k in low for k in ("ଆଉ କିଛି ନାହିଁ", "ଆଉ ନାହିଁ", "that's it", "thats it", "nothing", "no more")))

    def _on_ordering(self, text: str):
        if _is_yes(text) and not self.fsm.match_sku(text) and not _is_no(text):  # "yes" to "anything else?"
            return self._reply("ଆଜ୍ଞା, କ'ଣ ଯୋଡ଼ିବି ?", "Sure, what should I add?")
        if any(k in text.lower() for k in _CONFIRM) or self._no_more(text):
            if not self.fsm.items:
                return self._reply("ଆପଣଙ୍କ କାର୍ଟ ଖାଲି ଅଛି । ଆପଣ କ'ଣ ଅର୍ଡର କରିବେ ?", "Your cart is empty. What would you like to order?")
            self.stage = "readback"
            odia, en = self._readback()
            return self._reply(f"ଆପଣଙ୍କ ଅର୍ଡର ହେଲା: {odia} । ଠିକ୍ ଅଛି କି ?", f"Your order is: {en}. Is that right?")
        res = self.fsm.process_turn(text)
        return self._reply(res["response_odia"], res["response_en"], res["diffs"])

    def _readback(self):
        c = self.get_cart_summary()
        odia = ", ".join(f"{i['quantity']} ଟି {i['name_odia']}" for i in c["items"]) + f" । ମୋଟ {int(c['grand_total'])} ଟଙ୍କା"
        en = ", ".join(f"{i['quantity']} {i['name_en']}" for i in c["items"]) + f", total ₹{int(c['grand_total'])}"
        return odia, en

    def _on_readback(self, text: str):
        if _is_no(text):
            self.stage = "ordering"
            return self._reply("ଠିକ୍ ଅଛି, କ'ଣ ବଦଳାଇବେ କୁହନ୍ତୁ ।", "Okay, tell me what to change.")
        if not _is_yes(text):
            return self._reply("ଅର୍ଡର ଠିକ୍ ଅଛି କି? ହଁ କିମ୍ବା ନା କୁହନ୍ତୁ ।", "Is the order right? Please say yes or no.")
        self.stage = "name"
        return self._reply(pick("name", "ଆପଣଙ୍କ ନାମ କଣ ?", "ଆପଣଙ୍କ ନାମଟି କହିବେ ?"), "May I have your name?")

    def _ask_address(self):
        self.stage = "address"
        return self._reply(f"ଧନ୍ୟବାଦ {self.name} । " + pick("addr", "ଦୟାକରି ଆପଣଙ୍କ ଡେଲିଭରି ଠିକଣା କୁହନ୍ତୁ ।", "ଡେଲିଭରି କେଉଁଠି କରିବି ? ଠିକଣା କୁହନ୍ତୁ ।"),
                           f"Thank you {self.name}. Please tell me your delivery address.")

    def _on_name(self, text: str):
        text = self.name = extract_name(text)
        options = name_variants(text)
        if len(options) > 1:  # two plausible spellings: let them pick, as in "the first one"
            self._name_options = options
            self.stage = "name_pick"
            return self._reply(f"ଆପଣଙ୍କ ନାମ {options[0]} ନା {options[1]} ? ପ୍ରଥମଟି ନା ଦ୍ୱିତୀୟଟି କୁହନ୍ତୁ ।",
                               f"Is your name {roman(options[0])} or {roman(options[1])}? Say first or second.")
        self.stage = "name_confirm"
        return self._reply(f"ଆପଣଙ୍କ ନାମ {text}, ଠିକ୍ ଅଛି କି ?", f"Your name is {text}, is that right?")

    def _on_name_pick(self, text: str):
        words = {w.strip("।,.?!").lower() for w in text.split()}
        a, b = self._name_options
        if words & _SECOND and not words & _FIRST:
            self.name = b
        elif words & _FIRST and not words & _SECOND:
            self.name = a
        else:  # they said the name itself: take the closer spelling, or a brand new name
            name = extract_name(text)
            best = min(self._name_options, key=lambda o: _edit_distance_ratio(o, name))
            if _edit_distance_ratio(best, name) > 0.34:
                return self._on_name(text)
            self.name = best
        return self._ask_address()

    def _on_name_confirm(self, text: str):
        if _is_no(text):
            self.stage, self.name = "name", ""
            return self._reply("ଠିକ୍ ଅଛି, ଦୟାକରି ନାମ ପୁଣି କୁହନ୍ତୁ ।", "Okay, please say your name again.")
        if not _is_yes(text):  # neither yes nor no: they are saying the name again, so take it as the corrected name
            return self._on_name(text)
        return self._ask_address()

    def _on_address(self, text: str):
        self.address = text
        self.stage = "address_confirm"
        return self._reply(f"ଆପଣଙ୍କ ଠିକଣା {text} । ଠିକ୍ ଅଛି କି ?", f"Your address is {text}. Is that right?")

    def _on_address_confirm(self, text: str):
        if _is_no(text):
            self.stage, self.address = "address", ""
            return self._reply("ଠିକ୍ ଅଛି, ଦୟାକରି ଠିକଣା ପୁଣି କୁହନ୍ତୁ ।", "Okay, please say the address again.")
        if not _is_yes(text):
            return self._reply("ଠିକଣା ଠିକ୍ ଅଛି କି? ହଁ କିମ୍ବା ନା କୁହନ୍ତୁ ।", "Is the address right? Please say yes or no.")
        self._otp = f"{self._rng.randrange(10000):04d}"
        self._tries = 0
        self.stage = "otp"
        self.send_otp(self._otp)
        return self._reply("ଆପଣଙ୍କ ଫୋନକୁ ଏକ ଚାରି ଅଙ୍କର ଓଟିପି ପଠାଇଲି । ଦୟାକରି ତାହା କୁହନ୍ତୁ ।",
                           "I've sent a 4-digit OTP to your phone. Please read it out.")

    def _on_otp(self, text: str):
        if extract_digits(text) == self._otp:
            self.stage = "placed"
            total = int(self.get_cart_summary()["grand_total"])
            return self._reply(pick("wait", "ଟିକେ ରୁହନ୍ତୁ, ଅର୍ଡର ପ୍ଲେସ୍ କରୁଛି ।", "ଏକ ମିନିଟ୍, ଅର୍ଡର ପ୍ଲେସ୍ କରୁଛି ।") + f" ଧନ୍ୟବାଦ {self.name} । ଆପଣଙ୍କ ଅର୍ଡର ପ୍ଲେସ୍ ହୋଇଗଲା । ମୋଟ {total} ଟଙ୍କା । ପ୍ରାୟ {ETA_MINUTES} ମିନିଟ୍ ଭିତରେ ପହଞ୍ଚିଯିବ ।",
                               f"One moment, placing your order. Thank you {self.name}. Your order is placed. Total ₹{total}. It will reach you in about {ETA_MINUTES} minutes.")
        self._tries += 1
        if self._tries >= MAX_OTP_TRIES:
            self.stage = "cancelled"
            return self._reply("ଓଟିପି ମେଳ ଖାଉନାହିଁ, ତେଣୁ ଅର୍ଡର ବାତିଲ କରିଦେଲି ।", "The OTP did not match, so I've cancelled the order.")
        return self._reply("ଓଟିପି ଠିକ୍ ନୁହେଁ । ଦୟାକରି ପୁଣି କୁହନ୍ତୁ ।", "That OTP is not right. Please say it again.")

    def _on_placed(self, text: str):
        return self._reply("ଆପଣଙ୍କ ଅର୍ଡର ଆଗରୁ ପ୍ଲେସ୍ ହୋଇସାରିଛି ।", "Your order is already placed.")

    _on_cancelled = _on_placed


def demo():
    sent = []
    s = OrderSession(send_otp=sent.append, rng=random.Random(1))
    assert s.process_turn("two pepperoni pizza")["cart"]["total_items"] == 2
    assert s.process_turn("confirm")["stage"] == "readback"
    assert s.process_turn("no")["stage"] == "ordering"  # wrong read-back: change the order
    assert s.process_turn("confirm")["stage"] == "readback"
    assert s.process_turn("yes")["stage"] == "name"
    assert s.process_turn("Shijia")["stage"] == "name_confirm"
    assert s.process_turn("no")["stage"] == "name"
    assert s.process_turn("ମୋର ନାମ ସଚିନ ଅଟେ")["name"] == "ସଚିନ"  # name pulled out of a sentence
    assert s.stage == "name_pick" and s._name_options == ["ସଚିନ", "ସଚିନା"]  # bare final consonant: offer both spellings
    assert s.process_turn("second")["name"] == "ସଚିନା" and s.stage == "address"  # "the second one"
    s.stage = "name"
    assert s.process_turn("ସ୍ମିତ")["stage"] == "name_pick"
    assert s.process_turn("ପ୍ରଥମଟି")["name"] == "ସ୍ମିତ"
    s.stage = "name"
    s.process_turn("ସ୍ମିତ")
    assert s.process_turn("ସ୍ମିତା")["name"] == "ସ୍ମିତା"  # said the name again instead of first/second
    s.stage = "name"
    assert s.process_turn("my name is Sam")["name"] == "Sam" and s.stage == "name_confirm"  # said again instead of yes/no
    assert extract_name("ସ୍ମିତା ମହାନ୍ତି") == "ସ୍ମିତା ମହାନ୍ତି" and extract_name("ମୋ ନାମ") == "ମୋ ନାମ"
    s.process_turn("Sachin")
    assert s.process_turn("yes")["stage"] == "address"
    assert s.process_turn("BPUT Mahanadi Hall")["stage"] == "address_confirm"
    assert s.process_turn("no")["stage"] == "address"
    s.process_turn("BPUT Mahanadi Hall of Residence")
    assert s.process_turn("yes")["stage"] == "otp" and len(sent[0]) == 4
    assert s.process_turn("0000")["stage"] == "otp"
    spoken = " ".join(dict(zip("0123456789", "ଶୂନ୍ୟ ଏକ ଦୁଇ ତିନି ଚାରି ପାଞ୍ଚ ଛଅ ସାତ ଆଠ ନଅ".split()))[d] for d in sent[0])
    done = s.process_turn(spoken)
    assert done["reply_odia"].startswith(("ଟିକେ ରୁହନ୍ତୁ", "ଏକ ମିନିଟ୍"))  # a "one moment" line is spoken first
    assert done["stage"] == "placed" and "Sachin" in done["reply_en"] and "30 minutes" in done["reply_en"]
    assert s.process_turn("one more chicken burger")["cart"]["total_items"] == 1  # placed -> fresh order
    for u in ("confirm", "yes", "Sam", "yes", "Hall 4", "yes"):
        s.process_turn(u)
    r = s.process_turn("also add two diet coke")  # mid-OTP: back to the cart, items added
    assert r["stage"] == "ordering" and r["cart"]["total_items"] == 3
    assert s.process_turn("confirm")["stage"] == "readback"
    s.reset()
    s.process_turn("one diet coke"); s.process_turn("two chicken burger")
    r = s.process_turn("scratch that")  # takes back the burgers only
    assert [(i["name_en"], i["quantity"]) for i in r["cart"]["items"]] == [("Diet Coke", 1)]
    r = s.process_turn("actually scratch that, one veg burger")  # undo, then the new instruction
    assert {i["name_en"] for i in r["cart"]["items"]} == {"Veg Burger"}
    s.reset()
    assert s.process_turn("confirm")["stage"] == "ordering"  # empty cart can't be confirmed
    assert extract_digits("୭୨୪୪") == "7244" and extract_digits("seven 2 four four") == "7244"
    print("order_session demo ok")


if __name__ == "__main__":
    demo()
