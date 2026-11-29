"""Dashboard motion: page transitions, the sliding nav highlight, row hover and button press feedback.

Every animation eases out (OutCubic, no overshoot), starts from the widget's current value so it can be
interrupted, and is skipped when Windows has "Animation effects" turned off.
"""
import os
import re
import sys

from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QTimer, QVariantAnimation, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QFrame, QGraphicsOpacityEffect, QPushButton, QWidget

EASE = QEasingCurve.Type.OutCubic


def animations_enabled() -> bool:
    """False when Windows' Settings > Accessibility > Visual effects > Animation effects is off."""
    if os.environ.get("VAANI_REDUCED_MOTION"):
        return False
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        on = ctypes.c_bool(True)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
        return bool(on.value)
    except Exception:
        return True


def _anim(target, prop: bytes, start, end, ms: int, parent=None) -> QPropertyAnimation:
    a = QPropertyAnimation(target, prop, parent or target)
    a.setDuration(ms)
    a.setStartValue(start)
    a.setEndValue(end)
    a.setEasingCurve(EASE)
    return a


def fade_in(w: QWidget, ms: int = 260, delay: int = 0):
    """Opacity 0 to 1; the effect is removed afterwards so it costs nothing at rest."""
    eff = QGraphicsOpacityEffect(w)
    eff.setOpacity(0.0)
    w.setGraphicsEffect(eff)
    a = _anim(eff, b"opacity", 0.0, 1.0, ms, w)
    a.finished.connect(lambda: w.setGraphicsEffect(None))
    QTimer.singleShot(delay, a.start)
    w._fade = a  # kept alive with the widget


def page_enter(page: QWidget):
    """The page rises 16 px into place while its groups fade in one after another (45 ms apart)."""
    if not animations_enabled() or not page.isVisible():
        return
    end = page.pos()
    a = _anim(page, b"pos", end + QPoint(0, 16), end, 320)
    a.start()
    page._enter = a
    groups = [g for g in page.findChildren(QFrame, "Group") if g.isVisible()][:8]
    for i, g in enumerate(groups):
        fade_in(g, 260, 40 + i * 45)


def window_enter(win: QWidget):
    if not animations_enabled():
        return
    win.setWindowOpacity(0.0)
    a = _anim(win, b"windowOpacity", 0.0, 1.0, 200)
    a.start()
    win._enter = a


class NavIndicator(QFrame):
    """The selected nav item's highlight; it glides to the next item instead of jumping."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("NavIndicator")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.lower()
        self._a = _anim(self, b"geometry", QRect(), QRect(), 260, self)
        self._target = None

    def move_to(self, btn: QWidget, animate: bool = True):
        self._target = btn
        r = btn.geometry()
        self.lower()
        if not animate or not self.isVisible() or not animations_enabled() or self.geometry().isEmpty():
            self._a.stop()
            self.setGeometry(r)
            return
        self._a.stop()
        self._a.setStartValue(self.geometry())  # from where it is now, so a fast second click redirects it
        self._a.setEndValue(r)
        self._a.start()

    def resync(self):
        if self._target is not None and self._a.state() != QPropertyAnimation.State.Running:
            self.setGeometry(self._target.geometry())


def qcolor(c) -> QColor:
    """QColor from a theme value: "#RRGGBB" or CSS "rgba(r, g, b, a)" (QColor alone cannot read the rgba form)."""
    if isinstance(c, QColor):
        return QColor(c)
    m = re.fullmatch(r"\s*rgba?\(([^)]*)\)\s*", str(c))
    if m:
        parts = [float(x) for x in m.group(1).split(",")]
        col = QColor(int(parts[0]), int(parts[1]), int(parts[2]))
        col.setAlphaF(parts[3] if len(parts) > 3 else 1.0)
        return col
    return QColor(c)


class RowHover(QObject):
    """A soft highlight that eases in under the pointer and out when it leaves (140 ms)."""

    def __init__(self, row: QWidget, color):
        super().__init__(row)
        self.row, self.color, self.t = row, color, 0.0  # a colour, or a callable read at paint time (follows theme changes)
        self.a = QVariantAnimation(self)
        self.a.setDuration(140)
        self.a.setEasingCurve(EASE)
        self.a.valueChanged.connect(self._set)
        row.installEventFilter(self)

    def _set(self, v):
        self.t = float(v)
        self.row.update()

    def eventFilter(self, obj, e):
        et = e.type()
        if et in (QEvent.Type.Enter, QEvent.Type.Leave):
            self.a.stop()
            self.a.setStartValue(self.t)
            self.a.setEndValue(1.0 if et == QEvent.Type.Enter else 0.0)
            self.a.start() if animations_enabled() else self._set(self.a.endValue())
        elif et == QEvent.Type.Paint and self.t > 0:
            p = QPainter(obj)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = qcolor(self.color() if callable(self.color) else self.color)
            c.setAlphaF(c.alphaF() * self.t)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(obj.rect().adjusted(4, 2, -4, -2), 8, 8)
            p.end()
        return False


class PressFeedback(QObject):
    """Installed on the application: a button dims to 82% the moment it is pressed and eases back on release."""

    def eventFilter(self, obj, e):
        et = e.type()
        if et in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) and isinstance(obj, QPushButton) \
                and obj.isEnabled() and not obj.property("nav") and animations_enabled():
            press = et == QEvent.Type.MouseButtonPress
            eff = obj.graphicsEffect()
            if not isinstance(eff, QGraphicsOpacityEffect):
                if obj.graphicsEffect() is not None:
                    return False  # leave other effects alone
                eff = QGraphicsOpacityEffect(obj)
                obj.setGraphicsEffect(eff)
            a = _anim(eff, b"opacity", eff.opacity(), 0.82 if press else 1.0, 70 if press else 180, obj)
            if not press:
                a.finished.connect(lambda o=obj: o.setGraphicsEffect(None) if o.graphicsEffect() is eff else None)
            a.start()
            obj._press = a
        return False
