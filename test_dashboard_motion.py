"""Dashboard motion and the changelog button: count-up lands exactly, the toast leaves, reduced motion rests."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QElapsedTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

from vaani.ui import motion  # noqa: E402
from vaani.database import Database  # noqa: E402


def pump(ms):
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        app.processEvents()


def test_count_up_ends_on_exact_value():
    lbl = QLabel()
    motion.count_up(lbl, 1234, ms=120)
    pump(400)
    assert lbl.text() == "1,234"


def test_toast_hides_itself():
    host = QWidget()
    host.resize(400, 300)
    host.show()
    t = motion.Toast(host)
    t.show_text("Copied", ms=100)
    assert t.isVisible()
    pump(700)
    assert not t.isVisible()


def test_reduced_motion_sets_value_at_once():
    os.environ["VAANI_REDUCED_MOTION"] = "1"
    try:
        lbl = QLabel()
        motion.count_up(lbl, 42)
        assert lbl.text() == "42" and not hasattr(lbl, "_count")
    finally:
        del os.environ["VAANI_REDUCED_MOTION"]


def test_daily_words_fills_missing_days():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
    days = db.get_daily_words(14)
    assert len(days) == 14 and all(d["words"] == 0 for d in days)


def test_changelog_button_leaves_after_viewing():
    from vaani.ui.floating_pill import FloatingPill
    pill = FloatingPill()
    pill.show_just_updated("1.8.2")
    assert not pill.btn_changelog.isHidden()
    pill.btn_changelog.click()  # opening the changelog from the capsule
    assert pill.btn_changelog.isHidden()
    pill.show_just_updated("1.8.2")
    pill.clear_just_updated()  # or from the dashboard
    assert pill.btn_changelog.isHidden()


def test_opacity_fades_capsule_only():
    from vaani.ui.floating_pill import FloatingPill
    pill = FloatingPill()
    pill.set_opacity(0.5)
    pill._t = 0.0
    assert abs(pill._rest_opacity() - 0.5) < 1e-6
    pill._t = 1.0  # the open panel
    assert pill._rest_opacity() == 1.0



def test_card_hover_survives_a_fade_replacing_its_shadow():
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QEnterEvent
    from PyQt6.QtWidgets import QFrame
    card = QFrame()
    card.resize(200, 60)
    card.show()
    hover = motion.CardHover(card)
    enter = lambda: app.sendEvent(card, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    leave = lambda: app.sendEvent(card, QEvent(QEvent.Type.Leave))
    enter(); pump(60)
    motion.fade_in(card, 80)   # replaces the shadow: Qt deletes it
    leave(); enter(); pump(300)  # was: RuntimeError, wrapped C/C++ object has been deleted
    leave(); enter(); pump(250)
    assert hover.fx is not None and card.graphicsEffect() is hover.fx



def test_greeting_uses_only_the_name_given():
    import tempfile as _t
    from vaani.ui import main_window as mw
    w = mw.MainWindow(Database(os.path.join(_t.mkdtemp(), "g.db")), {"theme": "light", "user_name": ""})
    assert "," not in w._greeting()          # no name typed: no name shown
    w.config["user_name"] = "Asha"
    assert w._greeting().endswith(", Asha")



def test_new_transcription_returns_to_the_start():
    import tempfile as _t
    from vaani.ui import main_window as mw
    w = mw.MainWindow(Database(os.path.join(_t.mkdtemp(), "n.db")), {"theme": "light"})
    w._show_lines([[0.0, 1.0, "Hello", "Person 1", "Hello"]])   # a file's lines are open
    assert w._tx_stack.currentIndex() == 1 and not w.tx_new_btn.isHidden()
    w._dirty = False
    w.tx_new_btn.click()
    assert w._tx_stack.currentIndex() == 0 and w.tx_new_btn.isHidden() and w._cues == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
