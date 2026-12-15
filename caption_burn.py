"""Caption templates, word timing, .ass karaoke files and the FFmpeg burn-in for the Studio.

Cues are the Studio's lists: [start_s, end_s, text, speaker, original].
"""
import json
import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass

try:
    from .engine.subtitles import cue_words, spread_words
except ImportError:
    from engine.subtitles import cue_words, spread_words

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    font: str
    base: str        # #RRGGBB
    active: str
    upper: bool
    box: str         # "" outline only; "solid" or "glass" backs the line with a box
    pop: bool        # active word scales up
    size: float      # font height as a share of the video height
    italic: bool = False
    glow: str = ""   # #RRGGBB halo drawn under the line
    edge: str = ""   # #RRGGBB outline round the letters (otherwise a dark one)
    shadows: tuple = ()  # (dx, dy, #RRGGBB, alpha 0-255) copies stacked under the line, nearest first


# Windows ships all these fonts. Odia/Hindi glyphs fall back to Nirmala UI through the renderer.
TEMPLATES = {t.id: t for t in (
    Template("bold", "Bold Pop", "Segoe UI Black", "#FFFFFF", "#FACC15", True, "", True, 0.04),
    Template("neon", "Neon Karaoke", "Bahnschrift", "#C9D6E2", "#5EEAD4", False, "glass", True, 0.04),
    Template("box", "Word Box", "Segoe UI Semibold", "#FFFFFF", "#7895B2", True, "solid", True, 0.04),
    Template("glass", "Minimal Glass", "Segoe UI", "#F5EFE6", "#A7F3D0", False, "glass", False, 0.036),
    Template("cinema", "Classic Cinema", "Impact", "#FFFFFF", "#F2C94C", True, "", False, 0.05),
    Template("serif", "Editorial Serif", "Georgia", "#F5EFE6", "#FDA4AF", False, "", True, 0.042),
    # looks in the spirit of common caption-pack families, drawn here with ASS (no third-party assets)
    Template("minimal", "Minimal", "Segoe UI Semibold", "#FFFFFF", "#FACC15", False, "", False, 0.038),
    Template("glow", "Glow", "Segoe UI Semibold", "#FFFFFF", "#A7F3D0", False, "", False, 0.04, glow="#FFFFFF"),
    Template("shine", "Shine", "Segoe UI Black", "#F5A623", "#FFE08A", False, "", True, 0.042, glow="#FF8A00"),
    Template("outline", "Red Outline", "Segoe UI Black", "#E11D2E", "#FFD166", False, "", True, 0.042, edge="#FFFFFF"),
    Template("layered", "Layered Shadow", "Segoe UI Semibold", "#FFFFFF", "#FACC15", False, "", False, 0.04,
             shadows=((4, 4, "#000000", 0x70), (8, 8, "#000000", 0xA0), (12, 12, "#000000", 0xC8))),
    Template("stopmotion", "Stop Motion Serif", "Georgia", "#FFFFFF", "#FDA4AF", False, "", False, 0.044, italic=True),
)}
DEFAULT_TEMPLATE = "bold"


def _syllable_len(word: str) -> int:
    """Letters a speaker says: vowel signs, viramas and other combining marks add no time (Odia, Hindi)."""
    return max(1, sum(1 for ch in word if not unicodedata.category(ch).startswith("M")))


def word_times(start: float, end: float, text: str):
    """[(word, start, end)] with the line's time shared out by word length.

    ponytail: the engines give no per-word timestamps, so this is an even-by-length guess;
    swap it for real word timings when the transcriber exposes them.
    """
    return spread_words(text, start, end)


def active_word(start: float, end: float, text: str, at: float) -> int:
    """Index of the word being spoken at `at` seconds, -1 outside the line."""
    for i, (_, a, b) in enumerate(word_times(start, end, text)):
        if a <= at < b:
            return i
    return -1


def preview_html(text: str, idx: int, t: Template) -> str:
    """The line as rich text for the Studio's caption preview, word `idx` lit."""
    words = (text.upper() if t.upper else text).split()
    parts = []
    for i, w in enumerate(words):
        esc = w.replace("&", "&amp;").replace("<", "&lt;")
        colour = t.active if i == idx else t.base
        parts.append(f'<span style="color:{colour}">{esc}</span>')
    return " ".join(parts)


def _ass_colour(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}"


def _ass_time(s: float) -> str:
    cs = round(max(0.0, s) * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def to_ass(cues, template_id: str = DEFAULT_TEMPLATE, width: int = 1080, height: int = 1920, pos_pct: float = 74) -> str:
    """One event per spoken word, the active word coloured (and popped) over the whole line."""
    t = TEMPLATES.get(template_id, TEMPLATES[DEFAULT_TEMPLATE])
    size = round(height * t.size)
    margin_v = round(height * (1 - pos_pct / 100))  # bottom-aligned; pos_pct is where the line sits from the top
    border = {"": (1, 5, 2), "solid": (3, 14, 0), "glass": (3, 12, 0)}[t.box]  # style, outline width, shadow
    if t.edge or t.shadows or t.glow:  # those draw their own edge / shadow
        border = (1, 6 if t.edge else 3, 0)  # glow and layered lines keep a thin dark edge so they read on bright video
    back = _ass_colour("#10151B", 0x30 if t.box == "glass" else 0x00) if t.box else _ass_colour("#000000", 0x80)
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Cap,{t.font},{size},{_ass_colour(t.base)},{_ass_colour(t.active)},"
        f"{back if t.box else _ass_colour(t.edge or '#000000')},{back},-1,{-1 if t.italic else 0},0,0,100,100,0,0,"
        f"{border[0]},{border[1]},{border[2]},2,{round(width * 0.06)},{round(width * 0.06)},{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    base, act = _ass_colour(t.base), _ass_colour(t.active)
    events = []
    for c in cues:
        text = " ".join(c[2].split())
        if not text or c[1] <= c[0]:
            continue
        timed = cue_words(c) or word_times(c[0], c[1], text)  # real word times when the cue has them
        words = [w.upper() if t.upper else w for w, _, _ in timed]
        pop = r"\fscx112\fscy112" if t.pop else ""
        starts = [c[0]] + [x[1] for x in timed[1:]]  # a word's event runs to the next word's start (the last to the cue's end):
        ends = starts[1:] + [c[1]]                   # a pause between words used to blank the whole line for a frame or two
        for i in range(len(timed)):  # libass wraps the line inside the side margins
            a, b = starts[i], max(ends[i], starts[i] + 0.04)
            seg = [f"{{\\c{act}{pop}}}{w}{{\\c{base}\\fscx100\\fscy100}}" if n == i else w for n, w in enumerate(words)]
            under = []
            if t.glow:  # a blurred, wider copy of the line in the glow colour
                g = _ass_colour(t.glow)
                under.append(rf"{{\1c{g}\3c{g}\bord9\blur14\1a&H50&\3a&H50&}}" + " ".join(words))
            for dx, dy, hx, al in t.shadows:  # a transparent line whose only visible part is its offset shadow
                under.append(rf"{{\1a&HFF&\3a&HFF&\4c{_ass_colour(hx)}\4a&H{255 - al:02X}&\xshad{dx}\yshad{dy}\blur3}}" + " ".join(words))
            for layer, u in enumerate(reversed(under)):  # one layer each: libass shifts overlapping events of the same layer apart
                events.append(f"Dialogue: {layer},{_ass_time(a)},{_ass_time(b)},Cap,{c[3]},0,0,0,,{u}")
            events.append(f"Dialogue: {len(under)},{_ass_time(a)},{_ass_time(b)},Cap,{c[3]},0,0,0,,{{\\c{base}}}" + " ".join(seg))
    return head + "\n".join(events) + "\n"


def probe(path: str):
    """(width, height, seconds) of a video, or None for audio-only files."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height:format=duration", "-of", "json", path],
                           capture_output=True, text=True, timeout=30, creationflags=CREATE_NO_WINDOW)
        d = json.loads(r.stdout or "{}")
        s = (d.get("streams") or [None])[0]
        return (int(s["width"]), int(s["height"]), float(d["format"]["duration"])) if s else None
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


def _filter_path(p: str) -> str:
    """A path inside an ffmpeg filter: forward slashes, drive colon and quotes escaped."""
    return p.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def burn(media: str, ass_path: str, out: str, trim=None, on_progress=None, cancel=lambda: False) -> str:
    """Render captions into the video. Returns "" on success or the reason it failed.

    Tries NVIDIA h264_nvenc first and falls back to libx264, so any PC can export.
    """
    info = probe(media)
    if not info:
        return "That file has no video to put captions on."
    total = (trim[1] - trim[0]) if trim else info[2]
    cut = ["-ss", f"{trim[0]:.3f}", "-to", f"{trim[1]:.3f}"] if trim else []
    vf = f"ass='{_filter_path(ass_path)}'"
    last = "ffmpeg did not start"
    for enc in (["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19"], ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]):
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats", *cut, "-i", media,
               "-vf", vf, *enc, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out]
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=CREATE_NO_WINDOW)
        except OSError as e:
            return f"ffmpeg is not installed ({e.strerror or e})."
        for line in p.stdout:
            m = re.match(r"out_time_us=(\d+)", line)
            if m and on_progress and total > 0:
                on_progress(min(1.0, int(m.group(1)) / 1e6 / total))
            if cancel():
                p.kill()
                return "Cancelled."
        err = p.stderr.read().strip()
        if p.wait() == 0:
            return ""
        last = err.splitlines()[-1] if err else "ffmpeg failed"
    return last
