"""Subtitle cues from timed words, and the rules that make an .srt read well.

A cue is the Studio's list [start_s, end_s, text, speaker, original, words]; `words` is [(word, start, end)]
or [] when the text was edited by hand.
"""
import math
import unicodedata
from dataclasses import dataclass

SENTENCE_END = ".?!।॥…"
CLAUSE_END = ",;:–—"


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    max_line: int     # characters in one line (vowel signs don't count: Odia and Hindi)
    max_lines: int
    cps: float        # characters a second a viewer can read
    min_dur: float
    max_dur: float
    max_words: int    # 0 = no limit
    pause: float      # a silence this long ends a cue
    hold: float = 0.12  # the cue stays up this long after the last word
    gap: float = 2 / 24  # two frames between cues


PROFILES = {p.id: p for p in (
    Profile("standard", "Standard (2 lines of 42)", 42, 2, 20.0, 1.0, 7.0, 0, 0.45),  # 20 characters a second: the adult subtitle limit
    Profile("short", "Short-form (Reels, Shorts)", 24, 2, 20.0, 0.7, 3.0, 6, 0.30),
)}
DEFAULT_PROFILE = "standard"


def glyphs(text: str) -> int:
    """Letters a viewer reads: combining marks (vowel signs, viramas) add nothing."""
    return sum(1 for ch in text if not unicodedata.category(ch).startswith("M") and not ch.isspace())


def width(text: str) -> int:
    return sum(1 for ch in text if not unicodedata.category(ch).startswith("M"))


def split_lines(text: str, max_line: int):
    """Text in at most two balanced lines no longer than max_line, or None when it can't fit."""
    words = text.split()
    if width(text) <= max_line:
        return [text]
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if width(a) <= max_line and width(b) <= max_line and (best is None or abs(width(a) - width(b)) < best[0]):
            best = (abs(width(a) - width(b)), [a, b])
    return best[1] if best else None


def _fits(words, p: Profile) -> bool:
    text = " ".join(w for w, _, _ in words)
    if p.max_words and len(words) > p.max_words:
        return False
    if words[-1][2] - words[0][1] > p.max_dur:
        return False
    lines = split_lines(text, p.max_line)
    return lines is not None and len(lines) <= p.max_lines


def _groups(words, p: Profile):
    """Words into cue-sized runs: break at sentence ends, then at pauses, then where the line is full."""
    out, cur = [], []
    for k, w in enumerate(words):  # (merged below: runs too brief to read join a neighbour)
        if cur and not _fits(cur + [w], p):
            out.append(cur)
            cur = []
        cur.append(w)
        nxt = words[k + 1] if k + 1 < len(words) else None
        text = w[0].rstrip("\"')]}»”’")
        room = (width(" ".join(x[0] for x in cur)) / (p.max_line * p.max_lines))
        if nxt is None:
            break
        long_enough = glyphs(" ".join(x[0] for x in cur)) >= 12 or (cur[-1][2] - cur[0][1]) >= 0.6 * p.min_dur
        if (text[-1:] in SENTENCE_END and long_enough) or (nxt[1] - w[2] >= p.pause and long_enough) \
                or (text[-1:] in CLAUSE_END and room >= 0.6):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return _merge_brief(out, p)


def _merge_brief(groups, p: Profile):
    """A run on screen for less than the minimum joins the neighbour it sits closest to, when the two still fit."""
    i = 0
    while i < len(groups):
        g = groups[i]
        if g[-1][2] - g[0][1] < p.min_dur and len(groups) > 1:
            options = []
            if i > 0 and _fits(groups[i - 1] + g, p):
                options.append((g[0][1] - groups[i - 1][-1][2], i - 1))
            if i + 1 < len(groups) and _fits(g + groups[i + 1], p):
                options.append((groups[i + 1][0][1] - g[-1][2], i))
            if options:
                _, j = min(options)
                groups[j:j + 2] = [groups[j] + groups[j + 1]]
                i = max(0, j - 1)
                continue
        i += 1
    return groups


def build_cues(words, p: Profile, speaker: str = "", fps: float = 0.0):
    """Timed words [(word, start, end)] -> cues that follow the profile's reading rules."""
    words = [(w, a, max(b, a + 0.04)) for w, a, b in words if w.strip()]
    cues = [[g[0][1], g[-1][2], " ".join(w for w, _, _ in g), speaker, " ".join(w for w, _, _ in g), g] for g in _groups(words, p)]
    return fix_timing(cues, p, fps)


def spread_words(text: str, start: float, end: float):
    """[(word, start, end)] with the time shared out by how many letters each word has.

    ponytail: a guess, for when the engine's word times can't be trusted; true word times replace it.
    """
    words = text.split()
    if not words:
        return []
    weights = [max(1, glyphs(w)) + 1 for w in words]
    total, t, out = float(sum(weights)), start, []
    for w, k in zip(words, weights):
        nxt = t + (end - start) * k / total
        out.append((w, t, nxt))
        t = nxt
    return out


def plausible(words, voiced: float) -> bool:
    """Word times worth keeping: they cover most of the voiced stretch and no run of words is squeezed into nothing."""
    if not words:
        return False
    span = words[-1][2] - words[0][1]
    squeezed = sum(1 for _, a, b in words if b - a < 0.05)
    return span >= 0.6 * voiced and squeezed <= 0.25 * len(words)


def fix_timing(cues, p: Profile, fps: float = 0.0):
    """Hold, reading time, minimum length and the gap between cues, all inside the free space; text is never touched.

    Guarantees cues never overlap and always keep the gap: when two are too close, the later one starts a little later.
    """
    cues = sorted((list(c) for c in cues), key=lambda c: c[0])
    for i, c in enumerate(cues):
        start = max(0.0, c[0])
        nxt = cues[i + 1][0] if i + 1 < len(cues) else float("inf")
        limit = nxt - p.gap  # the latest this cue may end
        has_words = len(c) > 5 and c[5]
        end = max(c[1] + (p.hold if has_words else 0.0), start + 0.2)
        end = max(end, start + min(p.min_dur, glyphs(c[2]) / p.cps if p.cps else 0.0))  # reading time
        end = max(end, start + p.min_dur)
        end = min(end, start + p.max_dur)
        if end > limit:  # no room: stop at the gap, but never shorter than a blink
            end = max(limit, start + 0.2)
        if fps:
            start, end = round(start * fps) / fps, math.floor(end * fps + 1e-9) / fps
        c[0], c[1] = start, end
        if i + 1 < len(cues) and cues[i + 1][0] < end + p.gap - 1e-9:  # still too close: the next cue waits
            cues[i + 1][0] = end + p.gap
            cues[i + 1][1] = max(cues[i + 1][1], cues[i + 1][0] + 0.2)
    return cues


def validate(cues, p: Profile):
    """[(cue index, kind, message)] for what breaks the profile's rules."""
    issues = []
    for i, c in enumerate(cues):
        a, b, text = c[0], c[1], c[2].replace("\n", " ")
        if not text.strip():
            issues.append((i, "empty", "No text."))
            continue
        d = b - a
        if d < p.min_dur - 1e-6:
            issues.append((i, "short", f"On screen {d:.2f} s; at least {p.min_dur:g} s."))
        if d > p.max_dur + 1e-6:
            issues.append((i, "long", f"On screen {d:.1f} s; at most {p.max_dur:g} s."))
        if d > 0 and glyphs(text) / d > p.cps + 0.5:
            issues.append((i, "cps", f"{glyphs(text) / d:.0f} characters a second; {p.cps:g} is easy to read."))
        lines = split_lines(text, p.max_line)
        if lines is None or len(lines) > p.max_lines:
            issues.append((i, "lines", f"Doesn't fit {p.max_lines} lines of {p.max_line}."))
        if i + 1 < len(cues):
            gap = cues[i + 1][0] - b
            if gap < -1e-6:
                issues.append((i, "overlap", "Overlaps the next line."))
            elif gap < p.gap - 1e-3:
                issues.append((i, "gap", "Less than two frames before the next line."))
    return issues


def cue_words(c):
    """The cue's timed words while they still match its text (an edit makes them stale), else None."""
    w = c[5] if len(c) > 5 else None
    if w and " ".join(x[0] for x in w).split() == c[2].split() and w[0][1] >= c[0] - 1.0 and w[-1][2] <= c[1] + 1.0:
        return w
    return None


def shift_words(c, dt: float):
    """The cue as a new list with its words moved by dt seconds (c[0], c[1] are the caller's)."""
    return [(w, a + dt, b + dt) for w, a, b in c[5]] if len(c) > 5 and c[5] else (c[5] if len(c) > 5 else [])
