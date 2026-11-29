"""Home and Insights pieces: day-grouped dictations, the streak heatmap, app usage bars.

The data visuals draw themselves in: heatmap cells fill week by week and bars grow from the left, once, when
their page opens (skipped when Windows' Animation effects is off). Pages themselves switch at once.
"""
from datetime import date, datetime, timedelta

from PyQt6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

try:
    from . import motion, app_icons
    from .styles import COLORS
except ImportError:
    from ui import motion, app_icons
    from ui.styles import COLORS


def _qc(key, alpha=None) -> QColor:
    c = motion.qcolor(COLORS[key])
    if alpha is not None:
        c.setAlphaF(alpha)
    return c


def streak(days) -> tuple:
    """(current streak, longest streak) in days from [{"date", "words"}] oldest first; today may be empty yet."""
    on = [d["words"] > 0 for d in days]
    longest = run = 0
    for v in on:
        run = run + 1 if v else 0
        longest = max(longest, run)
    cur, i = 0, len(on) - 1
    if i >= 0 and not on[i]:
        i -= 1  # nothing dictated today yet: the streak still counts up to yesterday
    while i >= 0 and on[i]:
        cur, i = cur + 1, i - 1
    return cur, longest


def day_label(iso_day: str) -> str:
    d = date.fromisoformat(iso_day)
    today = date.today()
    if d == today:
        return "TODAY"
    if d == today - timedelta(days=1):
        return "YESTERDAY"
    return d.strftime("%A %d %B").upper().replace(" 0", " ")


class _Grow(QWidget):
    """A widget whose drawing grows in once (self.k 0 to 1) when grow() is called."""

    def __init__(self, ms=700, parent=None):
        super().__init__(parent)
        self.k = 1.0
        self._a = QVariantAnimation(self)
        self._a.setDuration(ms)
        self._a.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._a.valueChanged.connect(lambda v: (setattr(self, "k", float(v)), self.update()))

    def grow(self):
        if not motion.animations_enabled():
            self.k = 1.0
            self.update()
            return
        self._a.stop()
        self._a.setStartValue(0.0)
        self._a.setEndValue(1.0)
        self._a.start()


class StreakHeatmap(_Grow):
    """Weeks across, Sunday to Saturday down; deeper steel for more words. Cells fill in week by week."""

    CELL, GAP = 13, 4

    def __init__(self, parent=None):
        super().__init__(900, parent)
        self.days = []
        self.setMinimumHeight(7 * (self.CELL + self.GAP) + 22)
        self.setMouseTracking(True)
        self.hover = None

    def set_days(self, days):
        self.days = days
        self.update()

    def _cells(self):
        if not self.days:
            return []
        weeks = max(1, (self.width() - 30) // (self.CELL + self.GAP))
        first = date.fromisoformat(self.days[-1]["date"]) - timedelta(days=weeks * 7 - 1)
        first -= timedelta(days=(first.weekday() + 1) % 7)  # start on a Sunday
        words = {d["date"]: d["words"] for d in self.days}
        out, d = [], first
        while d <= date.today():
            col = (d - first).days // 7
            row = (d.weekday() + 1) % 7
            out.append((col, row, d, words.get(d.isoformat(), 0)))
            d += timedelta(days=1)
        return out

    def mouseMoveEvent(self, e):
        p, hit = e.position(), None
        for col, row, d, w in self._cells():
            r = self._rect(col, row)
            if r.contains(p):
                hit = (d, w)
                break
        if hit != self.hover:
            self.hover = hit
            self.setToolTip(f"{hit[0].strftime('%d %b')}: {hit[1]:,} words" if hit else "")

    def _rect(self, col, row):
        return QRectF(30 + col * (self.CELL + self.GAP), row * (self.CELL + self.GAP), self.CELL, self.CELL)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cells = self._cells()
        if not cells:
            return
        peak = max([w for *_, w in cells] + [1])
        ncols = cells[-1][0] + 1
        shown = self.k * ncols  # columns drawn so far
        f = p.font()
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(_qc("text_muted"))
        for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
            p.drawText(QRectF(0, row * (self.CELL + self.GAP) - 1, 26, self.CELL + 2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)
        p.setPen(Qt.PenStyle.NoPen)
        for col, row, d, w in cells:
            if col > shown:
                continue
            if w:
                c = _qc("accent_primary", 0.25 + 0.75 * min(1.0, w / peak))
            else:
                c = _qc("tint_strong")
            p.setBrush(c)
            p.drawRoundedRect(self._rect(col, row), 3, 3)
        p.end()


class AppBars(QWidget):
    """One row per app: its own icon and name, a bar of its share of your words, and the word count."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(10)
        self.bars = []

    def set_apps(self, apps):
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.bars = []
        total = sum(a["words"] for a in apps) or 1
        for a in apps:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(10)
            icon = app_icons.app_icon(a["app"])
            ic = QLabel()
            ic.setFixedSize(20, 20)
            if icon is not None:
                ic.setPixmap(icon.pixmap(QSize(20, 20)))
            h.addWidget(ic)
            name = QLabel(app_icons.app_name(a["app"]))
            name.setObjectName("CardText")
            name.setFixedWidth(130)
            h.addWidget(name)
            bar = _Bar(a["words"] / total)
            h.addWidget(bar, 1)
            n = QLabel(f"{a['words']:,} words")
            n.setObjectName("CardMeta")
            n.setFixedWidth(90)
            n.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            h.addWidget(n)
            self.v.addWidget(row)
            self.bars.append(bar)

    def grow(self):
        for i, b in enumerate(self.bars):
            b.grow(delay=i * 60)


class _Bar(_Grow):
    def __init__(self, share: float, parent=None):
        super().__init__(650, parent)
        self.share = share
        self.setFixedHeight(22)

    def grow(self, delay: int = 0):
        from PyQt6.QtCore import QTimer
        if motion.animations_enabled():
            self.k = 0.0
            self.update()
        QTimer.singleShot(delay, super().grow)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_qc("tint"))
        p.drawRoundedRect(r, 6, 6)
        w = max(r.height(), r.width() * self.share * self.k) if self.share else 0
        p.setBrush(_qc("accent_primary"))
        p.drawRoundedRect(QRectF(0, 0, w, r.height()), 6, 6)
        f = p.font()
        f.setPixelSize(11)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        if self.share and w > 38:
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(0, 0, w - 8, r.height()), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{round(self.share * 100)}%")
        p.end()


def dictation_groups(rows, copy, limit_days: int = 0) -> QWidget:
    """Dictations under day headings (TODAY, YESTERDAY, a date), each a row: time, app icon, the words.
    `copy(text)` runs when a row is clicked."""
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(18)
    by_day = {}
    for r in rows:
        by_day.setdefault(r["timestamp"][:10], []).append(r)
    for n, (day, items) in enumerate(by_day.items()):
        if limit_days and n >= limit_days:
            break
        sec = QVBoxLayout()
        sec.setSpacing(8)
        head = QLabel(day_label(day) + "'S DICTATIONS" if day_label(day) in ("TODAY", "YESTERDAY") else day_label(day))
        head.setObjectName("SectionHeader")
        sec.addWidget(head)
        panel = QFrame()
        panel.setObjectName("Card")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        for i, r in enumerate(items):
            if i:
                sep = QFrame()
                sep.setObjectName("Sep")
                pv.addWidget(sep)
            pv.addWidget(_dictation_row(r, copy))
        sec.addWidget(panel)
        v.addLayout(sec)
    return box


def _dictation_row(r, copy) -> QWidget:
    row = QWidget()
    row.setCursor(Qt.CursorShape.PointingHandCursor)
    row.setToolTip("Click to copy")
    h = QHBoxLayout(row)
    h.setContentsMargins(18, 14, 18, 14)
    h.setSpacing(16)
    t = datetime.fromisoformat(r["timestamp"][:19])
    tl = QLabel(t.strftime("%I:%M %p").lstrip("0").lower())
    tl.setObjectName("CardMeta")
    tl.setFixedWidth(64)
    h.addWidget(tl, 0, Qt.AlignmentFlag.AlignTop)
    exe = r["target_app"] or ""
    icon = app_icons.app_icon(exe)
    ic = QLabel()
    ic.setFixedSize(20, 20)
    if icon is not None:
        ic.setPixmap(icon.pixmap(QSize(20, 20)))
    ic.setToolTip(app_icons.app_name(exe))
    h.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
    text = r["formatted_text"]
    body = QLabel(text)
    body.setObjectName("CardText")
    body.setWordWrap(True)
    body.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    h.addWidget(body, 1)
    row.mousePressEvent = lambda e, s=text: copy(s)
    motion.RowHover(row, lambda: COLORS["tint"])
    return row


if __name__ == "__main__":
    d = [{"date": "2026-11-0%d" % i, "words": w} for i, w in enumerate([0, 5, 9, 0, 3, 4], 1)]
    assert streak(d) == (2, 2)
    assert streak([{"date": "x", "words": 1}, {"date": "y", "words": 0}]) == (1, 1)
    print("ok")
