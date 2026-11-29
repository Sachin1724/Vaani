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


def count_up(label, end: float, fmt=lambda v: f"{round(v):,}", ms: int = 700):
    """The label counts from 0 to `end` once, easing out; it always ends on the exact formatted value."""
    if not animations_enabled() or not end:
        label.setText(fmt(end))
        return
    a = QVariantAnimation(label)
    a.setDuration(ms)
    a.setEasingCurve(EASE)
    a.setStartValue(0.0)
    a.setEndValue(float(end))
    a.valueChanged.connect(lambda v: label.setText(fmt(v)))
    a.finished.connect(lambda: label.setText(fmt(end)))
    label.setText(fmt(0))
    a.start()
    label._count = a


def stagger_rows(rows, step: int = 30, limit: int = 12):
    """List rows fade in `step` ms apart; rows past `limit` appear at once."""
    if not animations_enabled():
        return
    for i, r in enumerate(rows[:limit]):
        fade_in(r, 220, i * step)


class Toast(QWidget):
    """A small ink pill at the bottom centre of `host`: rises 12 px and fades in, holds, then fades out."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        from PyQt6.QtWidgets import QHBoxLayout, QLabel
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setObjectName("Toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 9, 18, 9)
        self.label = QLabel(self)
        self.label.setObjectName("ToastText")
        lay.addWidget(self.label)
        self._eff = QGraphicsOpacityEffect(self)
        self._eff.setOpacity(0.0)
        self.setGraphicsEffect(self._eff)
        self._hold = QTimer(self, singleShot=True, timeout=self._out)
        self._fade = _anim(self._eff, b"opacity", 0.0, 1.0, 180, self)
        self._rise = _anim(self, b"pos", QPoint(), QPoint(), 220, self)
        self.hide()

    def _spot(self, dy: int = 0) -> QPoint:
        h = self.parentWidget()
        return QPoint((h.width() - self.width()) // 2, h.height() - self.height() - 28 + dy)

    def show_text(self, text: str, ms: int = 1600):
        self.label.setText(text)
        self.adjustSize()
        self.raise_()
        self.show()
        self._hold.stop()
        self._fade.stop()
        self._rise.stop()
        if animations_enabled():
            self._fade.setStartValue(self._eff.opacity())
            self._fade.setEndValue(1.0)
            self._rise.setStartValue(self._spot(12))
            self._rise.setEndValue(self._spot())
            self._fade.start()
            self._rise.start()
        else:
            self._eff.setOpacity(1.0)
            self.move(self._spot())
        self._hold.start(ms)

    def _out(self):
        if not animations_enabled():
            self.hide()
            return
        self._fade.stop()
        self._fade.setStartValue(self._eff.opacity())
        self._fade.setEndValue(0.0)
        try:
            self._fade.finished.disconnect()
        except TypeError:
            pass
        self._fade.finished.connect(lambda: self.hide() if self._eff.opacity() == 0.0 else None)
        self._fade.start()


class CardHover(QObject):
    """A clickable card lifts on hover: its shadow grows (blur 0 to 18, 4 px down) and settles back on leave.

    A widget holds one graphics effect, and a fade-in replaces (and Qt deletes) whatever was there, so the shadow
    is made on demand and never touched once Qt has deleted it."""

    def __init__(self, card: QWidget):
        super().__init__(card)
        self.card, self.t, self.fx = card, 0.0, None
        self.a = QVariantAnimation(self)
        self.a.setDuration(180)
        self.a.setEasingCurve(EASE)
        self.a.valueChanged.connect(self._set)
        card.installEventFilter(self)

    def _shadow(self):
        from PyQt6 import sip
        from PyQt6.QtWidgets import QGraphicsDropShadowEffect
        if self.fx is not None and not sip.isdeleted(self.fx) and self.card.graphicsEffect() is self.fx:
            return self.fx
        if self.card.graphicsEffect() is not None:
            return None  # a fade-in owns the card right now; hover again once it is done
        self.fx = QGraphicsDropShadowEffect(self.card)
        self.fx.setColor(QColor(30, 42, 54, 46))
        self.fx.setOffset(0, 0)
        self.fx.setBlurRadius(0)
        self.card.setGraphicsEffect(self.fx)
        return self.fx

    def _set(self, v):
        from PyQt6 import sip
        self.t = float(v)
        fx = self.fx
        if fx is None or sip.isdeleted(fx) or self.card.graphicsEffect() is not fx:
            self.a.stop()
            return
        fx.setBlurRadius(18 * self.t)
        fx.setOffset(0, 4 * self.t)

    def eventFilter(self, obj, e):
        et = e.type()
        if et in (QEvent.Type.Enter, QEvent.Type.Leave):
            enter = et == QEvent.Type.Enter
            if (self._shadow() if enter else self.fx) is None:
                return False
            if animations_enabled():
                self.a.stop()
                self.a.setStartValue(self.t)
                self.a.setEndValue(1.0 if enter else 0.0)
                self.a.start()
            else:
                self._set(1.0 if enter else 0.0)
        return False


class Segmented(QFrame):
    """Two or more options in one pill; the selected thumb slides to the clicked option (220 ms)."""

    def __init__(self, options, current, on_change, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QHBoxLayout
        self.setObjectName("Segmented")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(0)
        self.thumb = QFrame(self)
        self.thumb.setObjectName("SegThumb")
        self.thumb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._a = _anim(self.thumb, b"geometry", QRect(), QRect(), 220, self)
        self.buttons, self.value, self._cb = {}, current, on_change
        for label, key in options:
            b = QPushButton(label, self)
            b.setObjectName("SegButton")
            b.setCheckable(True)
            b.setProperty("nav", "true")  # no press dim: the thumb is the feedback
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.select(k))
            lay.addWidget(b)
            self.buttons[key] = b
        self.buttons[current].setChecked(True)

    def select(self, key, notify: bool = True):
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        changed = key != self.value
        self.value = key
        self._place(animate=True)
        if changed and notify:
            self._cb(key)

    def _place(self, animate: bool):
        r = self.buttons[self.value].geometry()
        self.thumb.lower()
        if animate and animations_enabled() and not self.thumb.geometry().isEmpty():
            self._a.stop()
            self._a.setStartValue(self.thumb.geometry())
            self._a.setEndValue(r)
            self._a.start()
        else:
            self.thumb.setGeometry(r)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, lambda: self._place(animate=False))
