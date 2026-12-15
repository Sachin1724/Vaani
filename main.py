import sys
import os
import datetime
import faulthandler
import re
import subprocess
import threading
import time
import traceback
import webbrowser
from typing import Optional
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QFileDialog
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot, Qt, QTimer, QRectF
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QPainterPath, QPen, QBrush

try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OpenFlow.VoiceToText.App.1.0")
except Exception:
    pass

try:
    from vaani.config import load_config, save_config, get_asset_path
    from vaani.database import Database
    from vaani.engine.audio_recorder import (
        AudioRecorder, list_microphones, hardware_input_count,
        get_live_hardware_microphones, clean_device_name
    )
    from vaani.engine.transcriber import Transcriber, engine_model_name, StreamingSession
    from vaani.engine.remote_transcriber import RemoteTranscriber
    from vaani.engine.formatter import TextFormatter, expand_snippets, find_corrections
    from vaani.engine.dialect_detector import identify_dialect
    from vaani.engine.injector import WindowInjector
    from vaani.engine.hotkey_manager import GlobalHotkeyManager
    from vaani.engine.sound_effects import play_start_sound, play_stop_sound, play_paste_sound
    from vaani.engine.device_monitor import DeviceMonitor, bluetooth_battery
    from vaani.engine import win_power
    from vaani.ui import app_icons
    from vaani.engine.context_detector import get_active_app_context, build_initial_prompt, get_text_before_cursor, AppContext
    from vaani.engine.updater import AppUpdater
    from vaani.engine.meeting import MeetingSession, active_meeting_app, format_meeting_notes, transcript_text, srt_text, watch_mic
    from vaani.ui.floating_pill import FloatingPill, MeetingBar, ui_font_family
    from vaani.ui.island import IslandPill, CapsuleRouter
    from vaani.ui.main_window import MainWindow
    from vaani.ui.setup_dialog import SetupDialog
    from vaani.autostart import set_autostart
    from vaani.engine import hardware, model_manager, translator, local_llm
    from vaani import __version__
except Exception:
    try:
        from .config import load_config, save_config, get_asset_path
        from .database import Database
        from .engine.audio_recorder import (
            AudioRecorder, list_microphones, hardware_input_count,
            get_live_hardware_microphones, clean_device_name
        )
        from .engine.transcriber import Transcriber, engine_model_name, StreamingSession
        from .engine.remote_transcriber import RemoteTranscriber
        from .engine.formatter import TextFormatter, expand_snippets, find_corrections
        from .engine.dialect_detector import identify_dialect
        from .engine.injector import WindowInjector
        from .engine.hotkey_manager import GlobalHotkeyManager
        from .engine.sound_effects import play_start_sound, play_stop_sound, play_paste_sound
        from .engine.device_monitor import DeviceMonitor, bluetooth_battery
        from .engine import win_power
        from .ui import app_icons
        from .engine.context_detector import get_active_app_context, build_initial_prompt, get_text_before_cursor, AppContext
        from .engine.updater import AppUpdater
        from .engine.meeting import MeetingSession, active_meeting_app, format_meeting_notes, transcript_text, srt_text, watch_mic
        from .ui.floating_pill import FloatingPill, MeetingBar, ui_font_family
        from .ui.island import IslandPill, CapsuleRouter
        from .ui.main_window import MainWindow
        from .ui.setup_dialog import SetupDialog
        from .autostart import set_autostart
        from .engine import hardware, model_manager, translator, local_llm
        from . import __version__
    except Exception:
        from config import load_config, save_config, get_asset_path
        from database import Database
        from engine.audio_recorder import (
            AudioRecorder, list_microphones, hardware_input_count,
            get_live_hardware_microphones, clean_device_name
        )
        from engine.transcriber import Transcriber, engine_model_name, StreamingSession
        from engine.remote_transcriber import RemoteTranscriber
        from engine.formatter import TextFormatter, expand_snippets, find_corrections
        from engine.dialect_detector import identify_dialect
        from engine.injector import WindowInjector
        from engine.hotkey_manager import GlobalHotkeyManager
        from engine.sound_effects import play_start_sound, play_stop_sound, play_paste_sound
        from engine.device_monitor import DeviceMonitor, bluetooth_battery
        from engine import win_power
        from ui import app_icons
        from engine.context_detector import get_active_app_context, build_initial_prompt, get_text_before_cursor, AppContext
        from engine.updater import AppUpdater
        from engine.meeting import MeetingSession, active_meeting_app, format_meeting_notes, transcript_text, srt_text, watch_mic
        from ui.floating_pill import FloatingPill, MeetingBar, ui_font_family
        from ui.island import IslandPill, CapsuleRouter
        from ui.main_window import MainWindow
        from ui.setup_dialog import SetupDialog
        from autostart import set_autostart
        from engine import hardware, model_manager, translator, local_llm
        try:
            from __init__ import __version__
        except Exception:
            __version__ = "1.8.8"

_BOOT_T0 = time.perf_counter()


def _boot(msg: str):
    """Boot timeline in the log, so a slow start can be pinned on one phase."""
    print(f"[Vaani] boot +{time.perf_counter() - _BOOT_T0:5.1f}s  {msg}")


def create_tray_icon_pixmap() -> QPixmap:
    size = 32
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    icon_path = get_asset_path("app_icon_square.png")
    if not os.path.exists(icon_path):
        icon_path = get_asset_path("app_icon.png")
    if os.path.exists(icon_path):
        src = QPixmap(icon_path).scaled(
            size, size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = (size - src.width()) // 2
        y = (size - src.height()) // 2
        painter.drawPixmap(x, y, src)
        painter.end()
        return pixmap

    # Fallback vector icon
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(255, 255, 255))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(2, 2, 28, 28)
    painter.setBrush(QColor(0, 0, 0))
    painter.drawRoundedRect(12, 8, 8, 12, 4, 4)
    painter.drawRect(15, 20, 2, 4)
    painter.drawRect(12, 23, 8, 2)
    painter.end()
    return pixmap


def hotkey_label(cfg: dict) -> str:
    """'ctrl+shift' -> 'Ctrl+Shift' for user-facing text."""
    return "+".join(k.upper() if k[:1] == "f" and k[1:].isdigit() else k.capitalize()
                    for k in cfg.get("hotkey", "ctrl+shift").split("+"))


class AppBridge(QObject):
    """Qt signal bridge between background threads and UI."""
    sig_start_recording = pyqtSignal()
    sig_stop_recording = pyqtSignal()
    sig_amplitude = pyqtSignal(float)
    sig_realtime_text = pyqtSignal(str)
    sig_detected_lang = pyqtSignal(str)
    sig_transcription_complete = pyqtSignal(str, int, int) # (formatted_text, word_count, latency_ms)
    sig_error = pyqtSignal(str)   # short message shown in the capsule
    sig_status = pyqtSignal(str)  # model download/load messages
    sig_download = pyqtSignal(int, str)  # (percent, model name)
    sig_update_available = pyqtSignal(str, str, str, str)  # (version, release_url, download_url, notes)
    sig_update_ready = pyqtSignal(str)                     # (installer_path)
    sig_meeting_line = pyqtSignal(str, str)                # (speaker, text) live caption
    sig_meeting_saved = pyqtSignal(str)                    # note title, "" when nothing was said
    sig_file_segment = pyqtSignal(float, float, str, str, object)  # (start_s, end_s, speaker, text, words)
    sig_file_done = pyqtSignal(str)                        # default srt path
    sig_file_lang = pyqtSignal(object)                     # {lang: probability} for the file just transcribed
    sig_mic_changed = pyqtSignal()                         # some app started/stopped using a mic
    sig_device_alert = pyqtSignal(dict)                    # power / peripheral alert (device_monitor.py)


class OpenFlowApp(QObject):
    def __init__(self):
        self.app = QApplication.instance() or QApplication(sys.argv)
        super().__init__()
        self.app.setQuitOnLastWindowClosed(False)  # type: ignore[attr-defined]

        # Set application brand icon globally
        app_icon_path = get_asset_path("app_icon_square.png")
        if not os.path.exists(app_icon_path):
            app_icon_path = get_asset_path("app_icon.png")
        if os.path.exists(app_icon_path):
            self.app.setWindowIcon(QIcon(app_icon_path))

        # Sanitize Windows HF model symlinks to eliminate WinError 448 (untrusted mount points)
        try:
            model_manager.sanitize_all_cached_models()
        except Exception:
            pass

        ui_font_family()



        # Config & DB
        self.config = load_config()
        self._engine_key = tuple(self.config.get(k) for k in ("model_size", "device", "compute_type", "language"))
        if not self.config.get("setup_done"):
            dlg = SetupDialog(self.config)
            if not dlg.exec():
                sys.exit(0)
            save_config(self.config)
            set_autostart(self.config["autostart"])
        self.db = Database()
        _boot("database ready")

        # Target window + app context (snapshotted on hotkey press)
        self.target_window_info = {"hwnd": 0, "title": "", "process": ""}
        self._app_context: AppContext = get_active_app_context()  # type: ignore[assignment]
        self._is_processing = False
        self._job = 0  # bumped per dictation; a worker whose job is stale must not paste
        self._dictation_lock = threading.RLock()
        self._stream_lock = threading.Lock()
        self._hands_free = False      # double-tapped: recording until the next press
        self._swallow_release = False
        self._last_tap = 0.0
        self._instruct_next = False   # the next dictation is an instruction for the selected text
        self._last_audio = None       # kept for "Retry last dictation"
        _boot("app context detected")

        # Bridge
        self.bridge = AppBridge()
        self.bridge.sig_start_recording.connect(self._handle_ui_start)
        self.bridge.sig_stop_recording.connect(self._handle_ui_stop)
        self.bridge.sig_amplitude.connect(self._handle_ui_amplitude)
        self.bridge.sig_error.connect(self._handle_ui_error)
        self.bridge.sig_download.connect(self._handle_ui_download)
        self.bridge.sig_realtime_text.connect(self._handle_ui_realtime_text)
        self.bridge.sig_detected_lang.connect(self._handle_ui_detected_lang)
        self.bridge.sig_transcription_complete.connect(self._handle_ui_complete)
        self.bridge.sig_status.connect(self._handle_status)

        # Engine Components
        self.injector = WindowInjector()
        self.formatter = TextFormatter(self.db.get_dictionary())
        rt = hardware.resolve(self.config)
        engine_args = dict(model_size=rt["model_size"], device=rt["device"], compute_type=rt["compute_type"],
                           language=self.config.get("language", "en"))
        if self.config.get("engine_inprocess", False):  # escape hatch: old single-process engine
            self.transcriber = Transcriber(preload=False, **engine_args)  # loaded in the background below
        else:  # model + AI libraries live in a child process: UI stays small and can't hang on a GPU call
            self.transcriber = RemoteTranscriber(**engine_args)
        print(f"[Vaani] {rt['hw']['note']} Model: {rt['model_size']}")
        self.transcriber.on_status = self.bridge.sig_status.emit
        self.transcriber.on_progress = self.bridge.sig_download.emit

        silence_sec = float(self.config.get("silence_duration", 1.1))
        self.audio_recorder = AudioRecorder(
            device_index=self.config.get("input_device_index"),
            on_amplitude=lambda lvl: self.bridge.sig_amplitude.emit(lvl),
            on_auto_silence=self._on_auto_silence,
            on_stream_chunk=self._on_stream_chunk,
            auto_silence_duration=silence_sec,
        )

        # Hotkey Manager
        self.hotkey_mgr = GlobalHotkeyManager(
            hotkey_str=self.config.get("hotkey", "ctrl+shift"),
            mode=self.config.get("trigger_mode", "push_to_talk"),
            on_start=self._on_hotkey_press,
            on_stop=self._on_hotkey_release,
        )

        # UI Components
        _boot("recorder + hotkey objects created")
        initial_mic = self.audio_recorder.get_current_device_name()
        _boot("microphone queried")
        self._known_mics = {d["name"]: d for d in list_microphones()}
        self._hw_mic_count = hardware_input_count()
        self._known_live_mics = set(get_live_hardware_microphones())
        recents = self.config.get("recent_mics", [])
        if initial_mic and initial_mic not in recents:
            recents.insert(0, initial_mic)
            self.config["recent_mics"] = recents[:5]
            save_config(self.config)

        curr_model = self.config.get("model_size", "base")
        style = self.config.get("capsule_style", "compact")
        pill_args = dict(
            current_mic_name=initial_mic,
            current_language=self.config.get("language", "en"),
            current_model=curr_model,
            hide_when_idle=self.config.get("hide_capsule_when_idle", False),
            follow_mouse_screen=self.config.get("follow_mouse_screen", True),
        )
        pill = FloatingPill(capsule_style="compact" if style == "island" else style, **pill_args)
        island = IslandPill(position=self.config.get("island_position", "top"), **pill_args)
        self.floating_pill = CapsuleRouter(pill, island, style, self.config.get("follow_mouse_screen", True))
        self.floating_pill.set_opacity(float(self.config.get("capsule_opacity", 1.0)))
        self.floating_pill.set_theme(self.config.get("theme", "light"))
        self.floating_pill.set_tray_enabled(self.config.get("capsule_drop_tray", True))
        self._apply_capsule_size()
        self.floating_pill.populate_mics(recents)
        self.floating_pill.populate_models(curr_model)
        self.floating_pill.sig_mic_changed.connect(self._on_capsule_mic_changed)
        self.floating_pill.sig_language_changed.connect(self._on_capsule_language_changed)
        self.floating_pill.sig_tone_changed.connect(self._on_capsule_tone_changed)
        self.floating_pill.sig_model_changed.connect(self._on_capsule_model_changed)
        self.floating_pill.sig_hide_idle_changed.connect(self._on_capsule_hide_idle_changed)
        self.floating_pill.sig_open_dashboard.connect(self.show_dashboard)
        self.floating_pill.sig_paste_last.connect(lambda: threading.Thread(target=self._paste_last, daemon=True).start())
        self.floating_pill.sig_retry_last.connect(self._retry_last)
        self.floating_pill.sig_stop_dictation.connect(self._handle_pill_stop)
        self.floating_pill.set_tone(self.config.get("tone_preset", "auto"))

        _boot("capsule built")
        self.main_window = MainWindow(self.db, self.config)
        self.main_window.refresh_devices(initial_mic)
        self.main_window.config_changed.connect(self._on_config_changed)
        self.main_window.sig_capsule_opacity.connect(self.floating_pill.set_opacity)
        self.main_window.sig_theme.connect(self.floating_pill.set_theme)
        self.main_window.sig_capsule_size.connect(self._apply_capsule_size)
        self.main_window.sig_transcribe_file.connect(self._transcribe_file)
        self.main_window.sig_start_file_transcribe.connect(self._run_file_transcription)
        self.main_window.sig_subtitle_corrected.connect(self._on_subtitle_corrected)
        self.bridge.sig_file_segment.connect(self.main_window.add_subtitle_segment)
        self.bridge.sig_file_done.connect(self.main_window.finish_media_transcribe)
        self.bridge.sig_file_lang.connect(self.main_window.show_language_probs)
        self.main_window.sig_toggle_live.connect(self._toggle_playing)
        self.main_window.sig_model_switch_requested.connect(self._on_request_switch_model)
        self.main_window.sig_model_download_requested.connect(self._on_request_download_model)
        self.main_window.sig_model_delete_requested.connect(self._on_request_delete_model)
        # pause the global hotkey while the settings box records a new one
        self.main_window.sig_hotkey_recording.connect(
            lambda on: self.hotkey_mgr.stop() if on else self.hotkey_mgr.start())
        _boot("dashboard built")

        # In-App Auto-Updater
        self.updater = AppUpdater(current_version=__version__, repo="Sachin1724/Vaani", parent=self)
        self.updater.sig_update_available.connect(self._on_update_available)
        self.updater.sig_no_update.connect(self._on_no_update)
        self.updater.sig_progress.connect(self._handle_ui_download)
        self.updater.sig_ready.connect(self._on_update_ready)
        self.updater.sig_error.connect(self._on_update_error)

        self.floating_pill.sig_update_requested.connect(lambda: self.updater.start_download_async())
        self._manual_update_check = False
        self.updater.sig_checking.connect(lambda: self.floating_pill.set_version_status(f"v{__version__} · checking…"))
        self.floating_pill.sig_open_changelog.connect(self.main_window._on_changelog_clicked)
        self.main_window.sig_changelog_viewed.connect(self.floating_pill.clear_just_updated)
        self.main_window.sig_cancel_download.connect(self._cancel_download)
        self.floating_pill.sig_cancel_download.connect(self._cancel_download)
        if check_post_update_changelog(self.config, __version__):
            self.main_window.show_just_updated(__version__)
            self.floating_pill.show_just_updated(__version__)
            QTimer.singleShot(1800, lambda: webbrowser.open("https://sachin1724.github.io/Vaani/changelog.html"))
        self.main_window.sig_request_check_update.connect(self._check_updates_manually)
        self.floating_pill.set_version_status(f"v{__version__}")
        self.main_window.sig_request_install_update.connect(lambda: self.updater.start_download_async())

        # Check for updates in background 8 seconds after startup
        # the result always reaches the dashboard and the HUD; only a manual check pops up a Windows notice
        QTimer.singleShot(8000, lambda: self.updater.check_for_updates_async(notify_if_current=True))
        if self.config.get("language") == "or-en":
            self._preload_translator()

        # System Tray
        self._init_tray()
        _boot("tray ready")

        # Start hotkey listening
        self.hotkey_mgr.start()
        self._start_extra_hotkeys()
        self._reload_transcriber_async()
        try:
            self.audio_recorder.open_stream()  # warm mic so the first word is never clipped
        except Exception as e:
            print(f"[Vaani] Microphone not available yet ({e}); will retry on first dictation")

        # Housekeeping: detect sleep/resume, unload model when idle
        self._last_tick = self._last_activity = time.monotonic()
        self._housekeeping = QTimer(self)
        self._housekeeping.timeout.connect(self._housekeep)
        self._housekeeping.start(5000)
        self._start_ui_watchdog()

        # Dedicated mic hotplug poller (runs every 1500 ms for immediate responsiveness)
        self._mic_poll_timer = QTimer(self)
        self._mic_poll_timer.timeout.connect(self._check_mic_hotplug)
        self._mic_poll_timer.start(1500)

        # Power and peripheral alerts: charger, battery, headphones / Bluetooth audio, USB drives (~2 ms a poll)
        self._translator_lock = threading.Lock()
        self.device_monitor = DeviceMonitor()
        self._pending_alerts = []
        self.bridge.sig_device_alert.connect(self._show_device_alert)
        self._device_timer = QTimer(self)
        self._device_timer.timeout.connect(self._poll_devices)
        self._device_timer.start(1500)

        # Meeting mode: offer to take notes while a call app is using the mic
        self._meeting = None
        self._meeting_app = None
        self._meeting_dismissed = None
        self._meeting_gone = None  # monotonic time the call app let go of the mic
        self.meeting_bar = MeetingBar()
        self.meeting_bar.sig_start.connect(self._start_meeting)
        self.meeting_bar.sig_stop.connect(self._stop_meeting)
        self.meeting_bar.sig_dismiss.connect(lambda: setattr(self, "_meeting_dismissed", self._meeting_app))
        self.bridge.sig_meeting_line.connect(self._on_meeting_line)
        self.bridge.sig_meeting_saved.connect(self._on_meeting_saved)
        # Instant: Windows tells us the moment any app grabs or drops a mic.
        # The timer is the fallback and drives the end-of-call grace period.
        self.bridge.sig_mic_changed.connect(self._check_meeting)
        watch_mic(self.bridge.sig_mic_changed.emit)
        self._meeting_timer = QTimer(self)
        self._meeting_timer.timeout.connect(self._check_meeting)
        self._meeting_timer.start(3000)

    def _apply_capsule_size(self):
        c = self.config
        self.floating_pill.set_capsule_size(c.get("capsule_width_pct", 100) / 100, c.get("capsule_height_pct", 100) / 100,
                                            c.get("capsule_auto_scale", True))

    def _active_msg(self) -> str:
        return f"Vaani · Hold {hotkey_label(self.config)} to Speak"

    def _init_tray(self):
        self.tray = QSystemTrayIcon(self.app)
        self.tray.setIcon(QIcon(create_tray_icon_pixmap()))
        self.tray.setToolTip(f"Vaani — Hold {hotkey_label(self.config)} to Speak")

        menu = QMenu()
        act_hud = menu.addAction("Show Capsule HUD")
        act_hud.triggered.connect(self.show_capsule)

        act_expand = menu.addAction("Capsule Settings (Expand HUD)")
        act_expand.triggered.connect(self.floating_pill.expand_to_hud)

        self.act_hide_idle = menu.addAction("Hide Minimized Capsule on Desktop")
        self.act_hide_idle.setCheckable(True)
        self.act_hide_idle.setChecked(self.config.get("hide_capsule_when_idle", False))
        self.act_hide_idle.triggered.connect(self._on_tray_toggle_hide_idle)

        act_open = menu.addAction("Show Dashboard")
        act_open.triggered.connect(self.show_dashboard)

        act_update = menu.addAction("Check for Updates...")
        act_update.triggered.connect(lambda: self.updater.check_for_updates_async(notify_if_current=True))

        act_toggle = menu.addAction("Dictate Now")
        act_toggle.triggered.connect(self._toggle_dictation_manual)

        self.act_playing = menu.addAction("Transcribe What's Playing")
        self.act_playing.setCheckable(True)
        self.act_playing.triggered.connect(self._toggle_playing)
        # Every start/stop path sets this check mark, so the dashboard's Tools button follows it
        self.act_playing.toggled.connect(self.main_window.set_live_running)

        act_file = menu.addAction("Transcribe Audio File...")
        act_file.triggered.connect(self._transcribe_file)

        menu.addAction("Paste Last Dictation").triggered.connect(self._paste_last)
        menu.addAction("Retry Last Dictation").triggered.connect(self._retry_last)

        menu.addSeparator()
        tone_menu = menu.addMenu("Formatting Tone")
        for key, label in [
            ("auto", "Auto (match app)"),
            ("smart_clean", "Smart Clean"),
            ("developer", "Developer / Code"),
            ("email", "Email & Formal"),
            ("bullets", "Bullet Points"),
            ("verbatim", "Raw Verbatim"),
        ]:
            act = tone_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.config.get("tone_preset") == key)
            act.triggered.connect(lambda checked, k=key: self._set_tone_preset(k))

        menu.addSeparator()
        act_quit = menu.addAction("Quit Vaani")
        act_quit.triggered.connect(self.quit_app)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_capsule()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_dashboard()


    def show_capsule(self):
        if self._is_processing or self.audio_recorder.is_recording:
            return  # the capsule is already up showing the dictation; a notice would hide it
        self.floating_pill.show_message(self._active_msg(), duration_ms=3500)

    def show_dashboard(self):
        self.main_window.show()
        self.main_window.raise_()
        self.main_window.activateWindow()

    def _set_tone_preset(self, preset: str):
        self.config["tone_preset"] = preset
        save_config(self.config)
        self.main_window.refresh_stats()
        self.main_window.sync_settings()
        self.floating_pill.set_tone(preset)

    def _on_capsule_hide_idle_changed(self, hide: bool):
        self.config["hide_capsule_when_idle"] = hide
        save_config(self.config)
        if hasattr(self, "main_window"):
            self.main_window.update_hide_capsule_idle_state(hide)
        if hasattr(self, "act_hide_idle"):
            self.act_hide_idle.blockSignals(True)
            self.act_hide_idle.setChecked(hide)
            self.act_hide_idle.blockSignals(False)

    def _on_tray_toggle_hide_idle(self, checked: bool):
        self.config["hide_capsule_when_idle"] = checked
        save_config(self.config)
        if hasattr(self, "floating_pill"):
            self.floating_pill.set_hide_when_idle(checked)
        if hasattr(self, "main_window"):
            self.main_window.update_hide_capsule_idle_state(checked)

    def _on_capsule_mic_changed(self, device_idx):
        self.config["input_device_index"] = device_idx
        self.audio_recorder.set_device(device_idx)
        friendly = self.audio_recorder.get_current_device_name()
        recents = self.config.get("recent_mics", [])
        if friendly in recents:
            recents.remove(friendly)
        recents.insert(0, friendly)
        self.config["recent_mics"] = recents[:5]
        save_config(self.config)
        self.floating_pill.update_connected_mic(friendly)
        self.floating_pill.populate_mics(recents)
        if hasattr(self, "main_window"):
            self.main_window.refresh_devices()
        print(f"[Vaani] Switched microphone to: {friendly}")

    def _on_capsule_language_changed(self, lang_code):
        self.config["language"] = lang_code
        save_config(self.config)
        self._reload_transcriber_async(language=lang_code)
        print(f"[Vaani] Switched language to: {lang_code}")
        if lang_code == "or-en" and not model_manager.cached_path("odia-en"):
            # picking "Odia → English" is the user asking for the translation model: fetch it once
            threading.Thread(target=self._download_translator, daemon=True).start()
        elif lang_code == "or-en":
            self._preload_translator(announce=True)

    def _download_translator(self):
        try:
            self.bridge.sig_status.emit("Downloading Odia → English model...")
            model_manager.download("odia-en", on_progress=lambda pct: self.bridge.sig_download.emit(pct, "odia-en"))
            self.bridge.sig_status.emit("Odia → English ready")
            self._preload_translator()
        except Exception as e:
            print(f"[Vaani] Translation model download failed: {e}")
            self.bridge.sig_error.emit("Translation download failed")

    def _download_writer(self):
        if getattr(self, "_writer_downloading", False):
            return
        self._writer_downloading = True
        try:
            self.bridge.sig_status.emit("Downloading writing model...")
            model_manager.download("writer", on_progress=lambda pct: self.bridge.sig_download.emit(pct, "writer"))
            self.bridge.sig_status.emit("Voice edits ready")
        except Exception as e:
            print(f"[Vaani] Writing model download failed: {e}")
            self.bridge.sig_error.emit("Writing model download failed")
        finally:
            self._writer_downloading = False

    def _writer(self):
        """Qwen2.5-1.5B on ctranslate2 when downloaded, else None; loaded on first use."""
        if getattr(self, "_writer_llm", None) is None:
            path = model_manager.cached_path("writer") or model_manager.cached_path("mira")
            if path is None:
                return None
            self._writer_llm = local_llm.LocalLLM(path, threads=min(8, os.cpu_count() or 4))
        return self._writer_llm

    def _mira(self):
        """Lightweight Indian-adapted MIRA phonetic refiner when present, else writer."""
        if getattr(self, "_mira_llm", None) is None:
            path = model_manager.cached_path("mira") or model_manager.cached_path("writer")
            if path is None:
                return None
            self._mira_llm = local_llm.LocalLLM(path, threads=min(8, os.cpu_count() or 4))
        return self._mira_llm

    def _ai_polish(self, text: str, tone: str, lang: str) -> str:
        """LLM correction pass after the rule-based formatter, with the app, nearby text and glossary as
        context. Bounded: if the model is missing, slow (ai_polish_budget_ms) or rewrites too much, the
        rule-based text is pasted instead, so the LLM can only make a dictation better, never later or worse."""
        n = len(text.split())
        if (not self.config.get("ai_polish", False) or tone in ("verbatim", "bullets", "email") or "\n" in text
                or lang not in ("en", "en-in", "auto", "hi", "or", "or-mix", "or-auto") or n < 4 or n > 150):  # layout presets: the LLM flattens lines
            return text
        llm = self._mira()  # lightweight MIRA-IN if trained locally, else Qwen2.5-1.5B writer
        if llm is None:
            return text
        ctx = self._app_context if isinstance(self._app_context, dict) else {}
        app = f"{ctx.get('process', '')} ({ctx.get('category', '')})".strip(" ()")
        out: list = []
        start = time.perf_counter()
        t = threading.Thread(target=lambda: out.append(llm.polish(text, app, getattr(self, "_before", {}).get("text", ""),
                                                                   getattr(self, "_glossary", []))), daemon=True)
        t.start()
        t.join(self.config.get("ai_polish_budget_ms", 1200) / 1000.0)
        ms = int((time.perf_counter() - start) * 1000)
        if not out:
            print(f"[Vaani] AI polish skipped: over budget ({ms} ms)")
            return text
        polished = local_llm.accept_polish(text, out[0])
        print(f"[Vaani] AI polish {'applied' if polished != text else 'rejected/unchanged'} ({ms} ms)")
        return polished

    LEARN_AFTER_S = 15.0  # look at the text box this long after pasting, once the user has fixed typos

    def _start_extra_hotkeys(self):
        """Paste-last and instruct hotkeys (pynput chords, e.g. "<alt>+<shift>+v"); empty string = off."""
        from pynput import keyboard
        keys = {}
        if self.config.get("paste_last_hotkey"):
            keys[self.config["paste_last_hotkey"]] = lambda: threading.Thread(target=self._paste_last, daemon=True).start()
        if self.config.get("instruct_hotkey"):
            keys[self.config["instruct_hotkey"]] = self._arm_instruct
        if not keys:
            return
        try:
            self._extra_hotkeys = keyboard.GlobalHotKeys(keys)
            self._extra_hotkeys.start()
        except Exception as e:  # a malformed chord in config must not stop the app
            print(f"[Vaani] Extra hotkeys disabled: {e}")

    def _paste_last(self):
        """Paste the most recent dictation again (it went to the wrong window, or the paste failed)."""
        last = self.db.get_history(limit=1)
        if not last:
            self.bridge.sig_error.emit("Nothing dictated yet")
            return
        text = last[0].get("formatted_text") or last[0].get("raw_text") or ""
        hwnd = self.injector.get_foreground_window().get("hwnd", 0) or 0
        self.injector.inject_text(text, target_hwnd=hwnd, method="clipboard",
                                  restore_clipboard=self.config.get("restore_clipboard", True))

    def _retry_last(self):
        """Transcribe the last recording again with the current model and language, and paste it."""
        if self._last_audio is None or self._is_processing or self.audio_recorder.is_recording:
            self.bridge.sig_error.emit("Nothing to retry" if self._last_audio is None else "Busy")
            return
        audio = self._last_audio
        self.target_window_info = self.injector.get_foreground_window()
        lang = self.config.get("language", "auto")
        session = StreamingSession(self.transcriber, lang, None)
        self._is_processing = True
        self._job += 1
        self.bridge.sig_stop_recording.emit()
        threading.Thread(target=self._process_worker, args=(audio, session, self._job), daemon=True).start()

    def _arm_instruct(self):
        """Instruct hotkey: the next dictation is a command applied to the selected text."""
        if not self.config.get("voice_edits") and self._writer() is None:
            self.bridge.sig_error.emit("Turn on voice edits first")
            return
        self._instruct_next = True
        self.bridge.sig_status.emit("Instruct · select text, then dictate a command")

    def _learn_from_edit(self, pasted: str, hwnd: int):
        """Words the user corrected in what we pasted become dictionary entries, so the next dictation
        spells them right (Wispr Flow does the same by watching the text box after a paste)."""
        if (self.injector.get_foreground_window().get("hwnd", 0) or 0) != hwnd:
            return  # they moved to another window: the focused field isn't ours to read
        field = get_text_before_cursor(0.5, full=True)
        known = {e["phrase_match"].lower() for e in self.db.get_dictionary()}
        for heard, fixed in find_corrections(pasted, field):
            self.db.add_learned_correction(
                heard, fixed, context=field[-200:],
                lang=self.config.get("language", "en"),
                model_used=self.config.get("model_size", ""),
            )
            if heard.lower() not in known:
                print(f"[Vaani] Learned from your edit: {heard!r} -> {fixed!r}")
                self.db.add_dictionary_entry(heard, fixed, category="learned")
            try:
                from .engine.odia_mix import learn as learn_odia_mix
            except ImportError:
                from engine.odia_mix import learn as learn_odia_mix
            learn_odia_mix(heard, fixed)

    def _voice_edit(self, raw_text: str, job: int) -> bool:
        """'Make this formal' spoken over selected text: rewrite the selection in place. False = normal dictation."""
        if self._instruct_next:  # armed by the instruct hotkey: the whole dictation is the instruction
            self._instruct_next = False
            command = raw_text.strip().rstrip(".!? ")
        else:
            command = local_llm.edit_command(raw_text) if self.config.get("voice_edits") else None
        if not command:
            return False
        hwnd = self.target_window_info.get("hwnd", 0) or 0
        selected = self.injector.copy_selection(hwnd)
        if not selected.strip():  # nothing selected: "make it happen by Monday" is just dictation
            return False
        llm = self._writer()
        if llm is None:
            self.bridge.sig_error.emit("Writing model still downloading")
            return True
        start = time.perf_counter()
        print(f"[Vaani] Voice edit: {command!r} on {len(selected.split())} words")
        edited = llm.rewrite(selected, command)
        if not edited:
            self.bridge.sig_error.emit("Couldn't rewrite that")
            return True
        if job != self._job:
            return True
        self.injector.inject_text(edited, target_hwnd=hwnd, method="clipboard",
                                  restore_clipboard=self.config.get("restore_clipboard", True))
        if self.config.get("sound_feedback", True):
            play_paste_sound()
        self.bridge.sig_transcription_complete.emit(edited, len(edited.split()), int((time.perf_counter() - start) * 1000))
        return True

    def _ensure_translator(self):
        """IndicTrans2 Odia -> English, loaded once (~4 s on CPU; each sentence after that takes ~0.3 s)."""
        with self._translator_lock:
            if getattr(self, "_translator", None) is None:
                path = model_manager.cached_path("odia-en")
                if path is None:
                    raise RuntimeError("Odia → English model not downloaded")
                self._translator = translator.OdiaToEnglish(os.path.join(path, model_manager.TRANSLATOR_DIR),
                                                            threads=min(8, os.cpu_count() or 4))
        return self._translator

    def _translate_odia(self, text: str) -> str:
        return self._ensure_translator().translate(text)

    def _preload_translator(self, announce: bool = False):
        """Load the translator in the background as soon as Odia → English is chosen, so the first
        dictation does not wait ~4 s for it (that wait looked like the capsule hanging on "Writing")."""
        if not model_manager.cached_path("odia-en") or getattr(self, "_translator", None) is not None:
            return

        def work():
            t = time.perf_counter()
            try:
                self._ensure_translator()
            except Exception as e:
                print(f"[Vaani] Odia → English model failed to load ({e})")
                return
            print(f"[Vaani] Odia → English model loaded in {time.perf_counter() - t:.1f}s")
            if announce:
                self.bridge.sig_status.emit("Odia → English ready")
        threading.Thread(target=work, daemon=True).start()

    def _on_subtitle_corrected(self, start_s: float, end_s: float, orig_text: str, edited_text: str, media_path: str):
        """Learn from subtitle edits immediately and save (audio_clip, corrected_text) for retraining."""
        known = {e["phrase_match"].lower() for e in self.db.get_dictionary()}
        for heard, fixed in find_corrections(orig_text, edited_text):
            self.db.add_learned_correction(
                heard, fixed, context=edited_text[-200:],
                lang=self.config.get("language", "auto"),
                model_used=self.config.get("model_size", ""),
            )
            if heard.lower() not in known:
                self.db.add_dictionary_entry(heard, fixed, category="learned")
                known.add(heard.lower())
            try:
                from .engine.odia_mix import learn as learn_odia_mix
            except ImportError:
                from engine.odia_mix import learn as learn_odia_mix
            learn_odia_mix(heard, fixed)
        try:
            from engine.auto_learn import record_correction
        except ImportError:
            from vaani.engine.auto_learn import record_correction
        record_correction(orig_text, edited_text, category="subtitle_edit")
        self.formatter.set_dictionary([e for e in self.db.get_dictionary() if e.get("category") != "snippet"])

        def save_clip():
            import json, wave, numpy as np
            from pathlib import Path
            clips_dir = Path.home() / ".vaani" / "training_clips"
            clips_dir.mkdir(parents=True, exist_ok=True)
            wav_path = ""
            if media_path and os.path.exists(media_path):
                try:
                    from faster_whisper.audio import decode_audio
                    audio = decode_audio(media_path, sampling_rate=16000)
                    s0, s1 = max(0, int(start_s * 16000)), min(len(audio), int(end_s * 16000))
                    seg = (np.clip(audio[s0:s1], -1.0, 1.0) * 32767.0).astype(np.int16)
                    if len(seg) > 800:
                        wav_file = clips_dir / f"sub_{int(time.time() * 1000)}.wav"
                        with wave.open(str(wav_file), "wb") as wf:
                            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)
                            wf.writeframes(seg.tobytes())
                        wav_path = str(wav_file)
                except Exception as e:
                    print(f"[Vaani] Could not slice subtitle clip: {e}")
            rec = {"audio": wav_path, "raw": orig_text, "corrected": edited_text, "start_s": start_s, "end_s": end_s, "ts": time.time()}
            with open(clips_dir / "manifest.jsonl", "a", encoding="utf-8") as mf:
                mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            sync_url = (self.config.get("training_sync_url") or "").strip()
            if sync_url:
                try:
                    import urllib.request
                    req = urllib.request.Request(sync_url, data=json.dumps(rec).encode("utf-8"), headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(req, timeout=5)
                except Exception as se:
                    print(f"[Vaani] Training sync skipped ({se})")

        threading.Thread(target=save_clip, daemon=True).start()

    def _reload_transcriber_async(self, language=None):
        """Model swap can download hundreds of MB; never block the UI thread."""
        cfg = self.config
        rt = hardware.resolve(cfg)
        threading.Thread(
            target=lambda: self.transcriber.reload(
                model_size=rt["model_size"],
                device=rt["device"],
                compute_type=rt["compute_type"],
                language=language or cfg.get("language", "en"),
            ),
            daemon=True,
        ).start()

    def _on_capsule_tone_changed(self, tone):
        self.config["tone_preset"] = tone
        save_config(self.config)
        if hasattr(self, "main_window"):
            self.main_window.sync_settings()  # the dashboard shows the capsule's choice
        print(f"[Vaani] Switched tone to: {tone}")

    def _on_capsule_model_changed(self, model_id: str):
        self._on_request_switch_model(model_id)

    def _on_request_switch_model(self, model_id: str):
        self.config["model_size"] = model_id
        save_config(self.config)
        self._reload_transcriber_async()
        if hasattr(self, "main_window"):
            self.main_window.refresh_models()
            self.main_window.sync_settings()
        if hasattr(self, "floating_pill"):
            self.floating_pill.populate_models(model_id)
            self.floating_pill.show_message(f"Model: {model_id.title()} Active", duration_ms=3000)
        print(f"[Vaani] Switched active model to: {model_id}")

    def _on_request_download_model(self, model_id: str):
        if model_id == "writer":  # not a speech model: fetch it, don't make it the active transcriber
            threading.Thread(target=self._download_writer, daemon=True).start()
            return

        def _bg_dl():
            try:
                self.bridge.sig_status.emit(f"Downloading {model_id} model...")
                # fetch the variant this language actually loads (base.en for English)
                model_manager.download(
                    engine_model_name(model_id, self.config.get("language", "en"), self.transcriber.device),
                    on_progress=lambda pct: self.bridge.sig_download.emit(pct, model_id)
                )
                # When download completes, automatically make this model active!
                self.config["model_size"] = model_id
                save_config(self.config)
                self._reload_transcriber_async()
                self.bridge.sig_status.emit(f"Model {model_id} downloaded and active!")
                if hasattr(self, "main_window"):
                    self.main_window.refresh_models()
                if hasattr(self, "floating_pill"):
                    self.floating_pill.populate_models(model_id)
                    self.floating_pill.show_message(f"Model {model_id.title()} Ready & Active", duration_ms=4000)
            except Exception as e:
                print(f"[Vaani] Download {model_id} failed: {e}")
                self.bridge.sig_status.emit(f"Download failed: {e}")
                self.bridge.sig_error.emit(f"Download failed: {e}")

        threading.Thread(target=_bg_dl, daemon=True).start()

    def _on_request_delete_model(self, model_id: str):
        if model_id == "writer":
            self._writer_llm = None  # release the loaded copy so its files can be deleted
        curr =self.config.get("model_size", "base").replace(".en", "").lower()
        if curr == model_id:
            fallback = "base" if model_id != "base" else "tiny"
            self.config["model_size"] = fallback
            save_config(self.config)
            self.transcriber.unload()
            self._reload_transcriber_async()
        ok = model_manager.delete_model(model_id)
        if hasattr(self, "main_window"):
            self.main_window.refresh_models()
        if hasattr(self, "floating_pill"):
            self.floating_pill.populate_models(self.config.get("model_size", "base"))
            self.floating_pill.show_message(f"Model {model_id} Deleted", duration_ms=2500)
        if ok:
            self.bridge.sig_status.emit(f"Model {model_id} deleted.")

    def _on_config_changed(self, new_cfg: dict):
        self.config = new_cfg
        self.hotkey_mgr.update_config(new_cfg.get("hotkey", "ctrl+shift"), new_cfg.get("trigger_mode", "push_to_talk"))
        if hasattr(self, "tray"):
            self.tray.setToolTip(f"Vaani — Hold {hotkey_label(new_cfg)} to Speak")
        self.audio_recorder.set_device(new_cfg.get("input_device_index"))
        set_autostart(new_cfg.get("autostart", False))
        self.audio_recorder.set_auto_silence_duration(float(new_cfg.get("silence_duration", 1.1)))
        # any other switch (voice edits, sounds...) must not restart the engine and reload the speech model.
        # The settings window edits this same dict in place, so compare with a snapshot, not the old dict.
        engine_key = tuple(new_cfg.get(k) for k in ("model_size", "device", "compute_type", "language"))
        if engine_key != getattr(self, "_engine_key", None):
            self._engine_key = engine_key
            self._reload_transcriber_async()
        self.formatter.set_dictionary(self.db.get_dictionary())
        if new_cfg.get("language") == "or-en":
            self._preload_translator()
        if new_cfg.get("voice_edits") and not model_manager.cached_path("writer"):
            # turning Voice edits on is the user asking for the writing model: fetch it once
            threading.Thread(target=self._download_writer, daemon=True).start()
        if hasattr(self, "floating_pill"):
            self.floating_pill.set_hide_when_idle(new_cfg.get("hide_capsule_when_idle", False))
            self.floating_pill.set_tray_enabled(new_cfg.get("capsule_drop_tray", True))
            if "capsule_style" in new_cfg:
                self.floating_pill.set_island_position(new_cfg.get("island_position", "top"))
                self.floating_pill.set_capsule_style(new_cfg.get("capsule_style", "compact"))
            if "follow_mouse_screen" in new_cfg:
                self.floating_pill.set_follow_mouse_screen(new_cfg.get("follow_mouse_screen", True))
        if hasattr(self, "act_hide_idle"):
            self.act_hide_idle.blockSignals(True)
            self.act_hide_idle.setChecked(new_cfg.get("hide_capsule_when_idle", False))
            self.act_hide_idle.blockSignals(False)

    IDLE_UNLOAD_SEC = 600  # unload ends the engine process: all its RAM/VRAM returns; the next press reloads

    POWER_IDLE_SEC = 8  # this long after the last dictation, Vaani drops into Efficiency mode

    def _poll_power(self):
        busy = self._is_processing or self.audio_recorder.is_recording
        if not busy and time.monotonic() - getattr(self, "_last_activity", 0) > self.POWER_IDLE_SEC:
            win_power.set_mode("idle", (self._engine_pid(),))
        # the power source flipped (charger in or out, Battery Saver): "Automatic" may want another device
        saving = win_power.save_power(self.config)
        if saving != getattr(self, "_saving_power", None):
            first = not hasattr(self, "_saving_power")
            self._saving_power = saving
            if not first and self.config.get("device", "auto") == "auto" and not busy:
                print(f"[Vaani] {'Battery' if saving else 'Mains'} power: re-checking the speech device")
                self._reload_transcriber_async()

    def _poll_devices(self):
        self._poll_power()
        power, devices = self.config.get("capsule_power_alerts", True), self.config.get("capsule_device_alerts", True)
        if not (power or devices):
            return
        for a in self.device_monitor.poll(power=power, devices=devices):
            if a["kind"] == "buds" and a["sub"] == "Connected":  # battery lookup is ~1 s of PowerShell: off the UI thread
                def look(a=a):
                    pct = bluetooth_battery(a["title"])
                    if pct is not None:
                        a["sub"], a["level"] = f"Connected · battery {pct}%", pct
                    self.bridge.sig_device_alert.emit(a)
                threading.Thread(target=look, daemon=True).start()
            else:
                self._show_device_alert(a)
        if self._pending_alerts and not (self._is_processing or self.audio_recorder.is_recording):
            alerts, self._pending_alerts = self._pending_alerts, []
            for a in alerts[-2:]:  # after a long dictation only the latest two still matter
                self.floating_pill.show_device_event(a)

    def _show_device_alert(self, alert: dict):
        if self._is_processing or self.audio_recorder.is_recording:  # never cover the live text: show it after
            self._pending_alerts.append(alert)
        elif hasattr(self, "floating_pill"):
            self.floating_pill.show_device_event(alert)

    def _housekeep(self):
        now = time.monotonic()
        if now - self._last_tick > 30:  # a 5s timer that slept >30s means system sleep/resume
            print("[Vaani] Resumed from sleep: restarting hotkey")
            # PortAudio can block forever on a dead device after sleep: never on the UI thread
            threading.Thread(target=self.audio_recorder.close_stream, daemon=True).start()  # reopened on next use
            self.hotkey_mgr.stop()
            self.hotkey_mgr.start()
        self._last_tick = now
        busy = self._is_processing or self.audio_recorder.is_recording
        if not busy:
            self._check_mic_hotplug()
        self._gpu_tick = getattr(self, "_gpu_tick", 0) + 1
        if self._gpu_tick % 6 == 0 and not busy and self.config.get("device", "auto") == "auto":
            threading.Thread(target=self._check_gpu, daemon=True).start()  # every ~30 s
        if not busy and self.transcriber.model is not None and now - self._last_activity > self.IDLE_UNLOAD_SEC:
            if not self.config.get("keep_model_in_memory", True):
                print("[Vaani] Idle: unloading model, releasing microphone")
                # freeing a CUDA model / closing the stream can block on the driver; keep the UI thread free
                threading.Thread(target=self._release_idle, daemon=True).start()

    def _release_idle(self):
        self.transcriber.unload()
        self.audio_recorder.close_stream()

    def _start_ui_watchdog(self):
        """If the UI thread stops pumping events (tray/taskbar/Start do nothing), log every thread's
        stack for diagnosis and relaunch, so the user never has to kill the process by hand."""
        self._ui_beat = time.monotonic()
        beat = QTimer(self)
        beat.timeout.connect(lambda: setattr(self, "_ui_beat", time.monotonic()))
        beat.start(1000)
        self._ui_beat_timer = beat

        def watch():
            while True:
                time.sleep(5)
                if time.monotonic() - self._ui_beat < UI_FROZEN_SEC:
                    continue
                try:
                    with open(os.path.join(os.path.expanduser("~"), ".vaani", "freeze.log"), "a") as fh:
                        fh.write(f"\n--- UI frozen {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
                        faulthandler.dump_traceback(file=fh, all_threads=True)
                except Exception:
                    pass
                args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
                subprocess.Popen([sys.executable, *args], env={**os.environ, "OPENFLOW_RESTART": "1"})
                os._exit(0)

        threading.Thread(target=watch, daemon=True, name="openflow-ui-watchdog").start()

    def _check_meeting(self):
        app = active_meeting_app()
        if self._meeting is not None:
            if not self._meeting.mic:  # "what's playing" has no call app to watch; the user stops it
                return
            # The call app lets go of the mic when the call ends; stop after 12 s without it
            # (time-based: mic events make checks arrive at irregular intervals)
            if app:
                self._meeting_gone = None
            elif self._meeting_gone is None:
                self._meeting_gone = time.monotonic()
            elif time.monotonic() - self._meeting_gone >= 12:
                self._stop_meeting()
            return
        if app == self._meeting_app:
            return
        self._meeting_app = app
        if app and app != self._meeting_dismissed:
            self.meeting_bar.show_prompt(app, self.floating_pill.geometry())
        elif not app:
            self.meeting_bar.hide()
            self._meeting_dismissed = None

    def _meeting_language(self) -> str:
        # Calls mix languages: English settings switch to auto-detect; translate or a fixed language is kept
        lang = self.config.get("language", "auto")
        return "auto" if lang in ("en", "en-in") else lang

    def _start_meeting(self, mic: bool = True):
        session = MeetingSession(self.transcriber, self._meeting_language(), self.bridge.sig_meeting_line.emit,
                                 mic_device=self.audio_recorder.device_index, mic=mic)
        try:
            session.start()
        except Exception as e:
            print(f"[Vaani Meeting] Could not start: {e}")
            self.floating_pill.show_message("Couldn't start meeting notes")
            self.act_playing.setChecked(False)
            return
        self._meeting, self._meeting_gone = session, None
        self.meeting_bar.show_recording(self.floating_pill.geometry())

    def _stop_meeting(self):
        session, self._meeting = self._meeting, None
        if session is None:
            return
        app = self._meeting_app or "Meeting"
        self._meeting_dismissed = app  # don't offer again for the call that just ended
        self.meeting_bar.finish()
        self.act_playing.setChecked(False)
        self.floating_pill.show_message("Writing meeting notes…", duration_ms=4000)
        # captions of what's playing are subtitles too: also write a real .srt beside the notes
        srt = None if session.mic else self._subtitle_path(f"{app} {datetime.datetime.now():%Y-%m-%d %H-%M}")
        threading.Thread(target=lambda: self._save_notes(session.stop(), app, time.time() - session.started, srt),
                         daemon=True).start()

    @staticmethod
    def _subtitle_path(name: str) -> str:
        folder = os.path.join(os.path.expanduser("~"), "Videos", "Vaani Subtitles")
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, re.sub(r'[<>:"/\\|?*\']+', "", name).strip() + ".srt")

    def _save_notes(self, lines, app: str, seconds: float, srt_path: Optional[str] = None, profile=None):
        if not lines:
            self.bridge.sig_meeting_saved.emit("")
            return
        saved_srt = ""
        if srt_path:
            try:
                with open(srt_path, "w", encoding="utf-8-sig") as fh:  # BOM: older players read Odia/Hindi right
                    fh.write(srt_text(lines, profile=profile))
                saved_srt = srt_path
                print(f"[Vaani] Subtitles saved: {srt_path}")
                self.bridge.sig_status.emit(f"Subtitles saved · {os.path.basename(srt_path)}")
            except OSError as e:
                print(f"[Vaani] Could not write subtitles {srt_path}: {e}")
        raw = transcript_text(lines)
        title = f"{app} · {datetime.datetime.now():%d %b %H:%M}"
        self.db.add_meeting_note(title, app, raw, format_meeting_notes(raw, app, llm=self._writer()), seconds, saved_srt)
        self.bridge.sig_meeting_saved.emit(title)

    def _toggle_playing(self):
        """Captions and notes for whatever the speakers play: podcasts, videos, lectures. Mic stays off."""
        if self._meeting is not None:
            self._stop_meeting()
            return
        self._meeting_app = "What's playing"
        self.act_playing.setChecked(True)
        self._start_meeting(mic=False)

    def _transcribe_file(self):
        path, _ = QFileDialog.getOpenFileName(
            None, "Transcribe audio file", "",
            "Audio or video (*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.webm *.mp4 *.mkv *.mov);;All files (*)")
        if not path:
            return
        self.main_window.load_media_file(path)
        self.show_dashboard()

    def _run_file_transcription(self, path: str, lang: str = ""):
        name = os.path.basename(path)
        use_lang = lang or self._meeting_language()
        profile = self.main_window.subtitle_profile()  # read here, on the UI thread
        one_speaker = self.main_window.one_speaker()
        self.floating_pill.show_message(f"Transcribing {name}…", duration_ms=4000)

        def keep_loaded(*_):
            self._last_activity = time.monotonic()

        def work():
            try:
                self.formatter.set_dictionary([e for e in self.db.get_dictionary() if e.get("category") != "snippet"])
                session = MeetingSession(
                    self.transcriber, use_lang, keep_loaded, mic=False,
                    on_segment=lambda st, en, who, txt, words: self.bridge.sig_file_segment.emit(st, en, who, txt, words or []),
                    transform_text=self.formatter._apply_dictionary,
                    on_lang=self.bridge.sig_file_lang.emit,
                    profile=profile,
                    one_speaker=one_speaker,
                )
                lines = session.transcribe_file(path)
            except Exception as e:
                print(f"[Vaani] Could not transcribe {path}: {e}")
                self.bridge.sig_error.emit("Couldn't read that file")
                self.bridge.sig_file_done.emit("")
                return
            srt = os.path.splitext(path)[0] + ".srt"
            if os.path.exists(srt):
                srt = os.path.splitext(path)[0] + ".openflow.srt"
            if not os.access(os.path.dirname(path) or ".", os.W_OK):
                srt = self._subtitle_path(os.path.splitext(name)[0])
            self._save_notes(lines, name, lines[-1][0] if lines else 0.0, srt, profile)
            self.bridge.sig_file_done.emit(srt)

        threading.Thread(target=work, daemon=True).start()

    def _on_subtitle_corrected(self, start_s: float, end_s: float, orig_text: str, edited_text: str, media_path: str):
        """Learn from subtitle edits immediately and save (audio_clip, corrected_text) for retraining."""
        known = {e["phrase_match"].lower() for e in self.db.get_dictionary()}
        for heard, fixed in find_corrections(orig_text, edited_text):
            self.db.add_learned_correction(
                heard, fixed, context=edited_text[-200:],
                lang=self.config.get("language", "auto"),
                model_used=self.config.get("model_size", ""),
            )
            if heard.lower() not in known:
                self.db.add_dictionary_entry(heard, fixed, category="learned")
                known.add(heard.lower())
            try:
                from .engine.odia_mix import learn as learn_odia_mix
            except ImportError:
                from engine.odia_mix import learn as learn_odia_mix
            learn_odia_mix(heard, fixed)
        try:
            from engine.auto_learn import record_correction
        except ImportError:
            from vaani.engine.auto_learn import record_correction
        record_correction(orig_text, edited_text, category="subtitle_edit")
        self.formatter.set_dictionary([e for e in self.db.get_dictionary() if e.get("category") != "snippet"])

        def save_clip():
            import json, wave, numpy as np
            from pathlib import Path
            clips_dir = Path.home() / ".vaani" / "training_clips"
            clips_dir.mkdir(parents=True, exist_ok=True)
            wav_path = ""
            if media_path and os.path.exists(media_path):
                try:
                    from faster_whisper.audio import decode_audio
                    audio = decode_audio(media_path, sampling_rate=16000)
                    s0, s1 = max(0, int(start_s * 16000)), min(len(audio), int(end_s * 16000))
                    seg = (np.clip(audio[s0:s1], -1.0, 1.0) * 32767.0).astype(np.int16)
                    if len(seg) > 800:
                        wav_file = clips_dir / f"sub_{int(time.time() * 1000)}.wav"
                        with wave.open(str(wav_file), "wb") as wf:
                            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)
                            wf.writeframes(seg.tobytes())
                        wav_path = str(wav_file)
                except Exception as e:
                    print(f"[Vaani] Could not slice subtitle clip: {e}")
            rec = {"audio": wav_path, "raw": orig_text, "corrected": edited_text, "start_s": start_s, "end_s": end_s, "ts": time.time()}
            with open(clips_dir / "manifest.jsonl", "a", encoding="utf-8") as mf:
                mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            sync_url = (self.config.get("training_sync_url") or "").strip()
            if sync_url:
                try:
                    import urllib.request
                    req = urllib.request.Request(sync_url, data=json.dumps(rec).encode("utf-8"), headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(req, timeout=5)
                except Exception as se:
                    print(f"[Vaani] Training sync skipped ({se})")

        threading.Thread(target=save_clip, daemon=True).start()

    def _on_meeting_line(self, who: str, text: str):
        self._last_activity = time.monotonic()  # keep the model loaded for the whole call
        self.meeting_bar.add_line(who, text)

    def _on_meeting_saved(self, title: str):
        self.floating_pill.show_message("Meeting notes saved" if title else "No speech recorded in the meeting")
        if title and hasattr(self, "main_window"):
            self.main_window.refresh_meetings()
            self.main_window.refresh_history()  # live captions list on the Transcript page

    def _check_mic_hotplug(self):
        """Detect microphone connect / disconnect events in real time from Windows kernel and alert via pseudo-capsule."""
        try:
            curr_live = set(get_live_hardware_microphones())
            known_live = getattr(self, "_known_live_mics", None)
            if known_live is None:
                self._known_live_mics = curr_live
                return

            if curr_live != known_live:
                added = [n for n in curr_live if n not in known_live]
                removed = [n for n in known_live if n not in curr_live]
                self._known_live_mics = curr_live

                # Refresh PortAudio so internal device cache is synchronized
                if not self.audio_recorder.is_recording:
                    threading.Thread(target=self.audio_recorder.refresh_devices, daemon=True).start()

                if added:
                    for name in added:
                        print(f"[Vaani] New microphone connected: {name}")
                        self.floating_pill.show_mic_event(name, "connected")
                        recents = self.config.get("recent_mics", [])
                        if name not in recents:
                            recents.insert(0, name)
                            self.config["recent_mics"] = recents[:5]
                            save_config(self.config)
                    self.floating_pill.populate_mics(self.config.get("recent_mics", []))
                    if hasattr(self, "main_window"):
                        curr_active = self.audio_recorder.get_current_device_name()
                        self.main_window.refresh_devices(curr_active)

                if removed:
                    for name in removed:
                        print(f"[Vaani] Microphone unplugged: {name}")
                        curr_active = self.audio_recorder.get_current_device_name()
                        if name == curr_active or curr_active not in curr_live:
                            print("[Vaani] Active microphone unplugged; switching to system default.")
                            self.config["input_device_index"] = None
                            save_config(self.config)
                            self.audio_recorder.set_device(None)
                            new_name = self.audio_recorder.get_current_device_name()
                            self.floating_pill.show_mic_event(new_name, "switched")
                            self.floating_pill.update_connected_mic(new_name)
                        else:
                            self.floating_pill.show_mic_event(name, "disconnected")
                    self.floating_pill.populate_mics(self.config.get("recent_mics", []))
                    if hasattr(self, "main_window"):
                        curr_active = self.audio_recorder.get_current_device_name()
                        self.main_window.refresh_devices(curr_active)
        except Exception as e:
            print(f"[Vaani] Hotplug detection error: {e}")

    def _check_gpu(self):
        """Follow the GPU being switched on/off while running (nvidia-smi probe, ~0.1 s)."""
        if hardware.gpu_changed():
            print(f"[Vaani] {hardware.detect()['note']} Reloading the speech model.")
            self._reload_transcriber_async()

    def _toggle_dictation_manual(self):
        with self._dictation_lock:
            if not self.audio_recorder.is_recording:
                self._start_dictating()
            else:
                self._stop_and_process()

    def _on_hotkey_press(self):
        # press, release and auto-silence each arrive on their own thread; one at a time
        with self._dictation_lock:
            if self._is_processing:
                print("[Vaani] Hotkey pressed while previous job processing; resetting")
                self._job += 1
                self._is_processing = False
            mode = self.config.get("trigger_mode", "push_to_talk")
            if mode == "push_to_talk" and self._hands_free:  # third press: end the hands-free dictation
                self._hands_free = False
                self._swallow_release = True
                self._stop_and_process(tail=False)
                return
            if mode == "push_to_talk" and time.monotonic() - self._last_tap < self.DOUBLE_TAP_S:
                self._hands_free = True  # double-tap: keep listening without holding the keys
                self._start_dictating()
                self.bridge.sig_status.emit("Hands-free · press again to write")
                return
            if mode == "push_to_talk":
                self._start_dictating()
                if not self.hotkey_mgr._is_active:  # released while the mic was opening
                    self._cancel_dictation("Hold to speak")
            else:  # "auto_silence" or "toggle"
                if not self.audio_recorder.is_recording:
                    self._start_dictating()
                else:
                    self._stop_and_process()

    def _on_hotkey_release(self):
        with self._dictation_lock:
            mode = self.config.get("trigger_mode", "push_to_talk")
            if self._swallow_release or self._hands_free:  # hands-free: releasing the keys doesn't stop it
                self._swallow_release = False
                return
            if mode == "push_to_talk" and self.audio_recorder.is_recording:
                held_sec = time.monotonic() - getattr(self, "_dictate_start_monotonic", time.monotonic())
                if held_sec < 0.45:  # a tap, not a hold: a mis-press, a Ctrl shortcut, or half a double-tap
                    print(f"[Vaani] Hotkey tapped ({held_sec:.2f}s): discarding")
                    self._last_tap = time.monotonic()
                    self._cancel_dictation("Hold to speak · double-tap for hands-free")
                    return
                self._stop_and_process()

    def _cancel_dictation(self, message: str):
        """Drop the recording without transcribing; the capsule goes back to idle."""
        if not self.audio_recorder.is_recording:
            return
        self.audio_recorder.stop_recording()
        self._stream_session = None
        self.bridge.sig_error.emit(message)

    def _engine_pid(self):
        proc = getattr(self.transcriber, "_proc", None)  # the speech process (remote_transcriber)
        return getattr(proc, "pid", None)

    def _start_dictating(self):
        if self._is_processing or self.audio_recorder.is_recording:
            return
        win_power.set_mode("active", (self._engine_pid(),))  # full speed now; Efficiency mode returns when idle

        self._dictate_start_monotonic = time.monotonic()
        self._last_activity = time.monotonic()
        if hasattr(self.transcriber, "reset_preview_budget"):
            self.transcriber.reset_preview_budget()
        self._last_preview = ""

        if self.transcriber.model is None and not getattr(self.transcriber, "is_loading", False):  # warm up while the user speaks
            self._reload_transcriber_async()
            self.bridge.sig_error.emit("Warming up AI...")  # Qt widgets belong to the main thread; this runs on a hotkey thread

        # 1. Capture the exact active target window immediately
        self.target_window_info = self.injector.get_foreground_window()

        # 1b. Snapshot active app context for prompt biasing
        self._app_context = get_active_app_context()
        print(f"[Vaani] Context: {self._app_context['category']} | {self._app_context['process']} | '{self._app_context['title'][:60]}'")

        # 1c. Build the vocabulary prompt now so phrases can be transcribed while the user talks
        lang = self.config.get("language", "auto")
        entries = self.db.get_dictionary()
        # Snippets ("my address" -> the whole address) are dictionary rows with category "snippet":
        # expanded after formatting and the AI polish, and kept out of the Whisper glossary.
        dict_entries = [e for e in entries if e.get("category") != "snippet"]
        self._snippets = [e for e in entries if e.get("category") == "snippet"]
        self.formatter.set_dictionary(dict_entries)
        # Read the text box off this thread: the hotkey thread must not wait on a slow app. The Whisper
        # prompt uses whatever arrives within 80 ms (pre-roll covers it); the AI polish reads the rest later.
        self._before = {}
        if self.config.get("use_cursor_context", True):
            reader = threading.Thread(target=lambda h=self._before: h.update(text=get_text_before_cursor(0.5)),
                                      daemon=True)
            reader.start()
            reader.join(0.08)
        self._before_text = self._before.get("text", "")
        # Put user-added and learned terms before preloaded defaults so Whisper's Glossary prompt sees custom names first
        prioritized = sorted(dict_entries, key=lambda e: e.get("category") in ("branding", "tech"))
        self._glossary = [e["replace_with"] for e in prioritized]  # preferred spellings
        initial_prompt = build_initial_prompt(
            context=self._app_context,
            custom_vocab=self._glossary,
            language=lang,
            before_text=self._before_text,
        )
        if initial_prompt:
            print(f"[Vaani] Prompt ({len(initial_prompt)} chars): {initial_prompt[:80]}...")
        self._stream_session = StreamingSession(self.transcriber, lang, initial_prompt)

        # 2. Pleasant start sound
        if self.config.get("sound_feedback", True):
            play_start_sound()

        # 3. Start audio stream, then notify capsule UI
        try:
            self.audio_recorder.start_recording()
        except Exception as e:
            print(f"[Vaani] Error starting audio: {e}")
            self.bridge.sig_error.emit("Microphone unavailable")
            return
        self.bridge.sig_start_recording.emit()
        threading.Timer(self.MIC_CHECK_S, self._check_mic_silent, args=(self._dictate_start_monotonic,)).start()

    def _on_stream_chunk(self, audio_chunk):
        """Called periodically during speech to provide real-time live preview words."""
        if not self.audio_recorder.is_recording or not self._stream_lock.acquire(blocking=False):
            return
        try:
            session = getattr(self, "_stream_session", None)
            if session is not None:
                session.feed(audio_chunk)  # commit finished phrases so release only decodes the tail

            if self.config.get("realtime_preview", True):
                # Preview only the audio not yet committed: committed phrases are already text, re-decoding
                # them duplicated words, and shipping the whole recording to the engine process every
                # 0.55 s grew with every second spoken. 10 s caps the copy if no phrase has committed yet.
                start = session.pending_from if session else 0
                partial_text = self.transcriber.transcribe_partial(audio_chunk[max(start, len(audio_chunk) - 16000 * 10):])
                committed = session.committed_text if session else ""
                # Keep only the tail for the live bubble so multi-sentence paragraphs stay lag-free
                full_preview = f"{committed} {partial_text}".strip()[-220:]
                if full_preview and full_preview != getattr(self, "_last_preview", ""):  # unchanged: no repaint
                    self._last_preview = full_preview
                    self.bridge.sig_realtime_text.emit(full_preview)
        finally:
            self._stream_lock.release()

    def _on_auto_silence(self):
        """Automatically triggered when user stops speaking for silence_duration."""
        if self.config.get("auto_write_on_silence", False):
            with self._dictation_lock:
                if self.audio_recorder.is_recording:
                    print("[Vaani] Auto-silence detected: automatically writing text!")
                    self._stop_and_process(tail=False)  # already silent: no tail needed

    TAIL_S = 0.3  # people let go of the hotkey mid-word: keep recording this long after release
    DOUBLE_TAP_S = 0.45  # two taps this close together lock hands-free dictation on
    MIC_CHECK_S = 1.5    # warn this soon if the microphone delivers nothing but silence

    def _check_mic_silent(self, started: float):
        if not self.audio_recorder.is_recording or self._dictate_start_monotonic != started:
            return  # that dictation already ended
        if self.audio_recorder.peak_so_far() < 0.004:
            print("[Vaani] Microphone delivering silence; check the input device or Windows privacy")
            self.bridge.sig_status.emit("Mic is silent · check your input")

    def _stop_and_process(self, tail: bool = True):
        if not self.audio_recorder.is_recording or self._is_processing:
            return
        if tail:
            if getattr(self, "_tail_pending", False):
                return
            self._tail_pending = True

            def finish():
                with self._dictation_lock:
                    self._tail_pending = False
                    self._stop_and_process(tail=False)
            threading.Timer(self.TAIL_S, finish).start()  # never sleep here: this can run on the keyboard hook
            return

        # 1. Stop audio recorder immediately
        audio_data = self.audio_recorder.stop_recording()
        session, self._stream_session = self._stream_session, None

        # 2. Check if the audio is valid before switching UI to writing state
        if len(audio_data) < 7200:  # Less than 0.45s of audio
            print(f"[Vaani] Audio too short ({len(audio_data) / 16000:.2f}s): discarding")
            self.bridge.sig_error.emit("Hold while speaking")
            return

        peak = float(abs(audio_data).max()) if len(audio_data) > 0 else 0.0
        if peak < 0.002:  # near-digital silence
            print(f"[Vaani] Audio silent (peak {peak:.4f}): discarding")
            self.bridge.sig_error.emit("Microphone silent")
            return

        self._is_processing = True
        self._job += 1
        job = self._job

        # 3. Update capsule UI to writing state only for valid speech
        self.bridge.sig_stop_recording.emit()

        # 4. Process in worker thread
        worker = threading.Thread(target=self._process_worker, args=(audio_data, session, job), daemon=True)
        worker.start()

        # Watchdog: a stuck worker must never leave the capsule spinning or the hotkey dead
        def _watchdog():
            if not self._is_processing or self._job != job:
                return
            frame = sys._current_frames().get(worker.ident or 0)
            stack = "".join(traceback.format_stack(frame)) if frame else "(worker gone)"
            print(f"[Vaani Watchdog] Writing took too long; giving up. Worker was at:\n{stack}")
            self._job += 1  # the stuck worker must not paste late into whatever has focus by then
            self._is_processing = False
            self.bridge.sig_error.emit("Took too long · try again")
        timeout_sec = min(90.0, max(15.0, 8.0 + (len(audio_data) / 16000) * 1.5))
        threading.Timer(timeout_sec, _watchdog).start()

    def _process_worker(self, audio_data, session, job):
        try:
            if len(audio_data) < 4000: # Less than 0.25s of audio
                self.bridge.sig_error.emit("Hold while speaking")
                return

            peak = float(abs(audio_data).max())
            print(f"[Vaani] Captured {len(audio_data) / 16000:.1f}s of audio, peak level {peak:.3f}")
            if peak < 0.002:  # near-digital silence: wrong input device or Windows microphone privacy block
                print("[Vaani] Microphone is silent. Check Windows Settings > Privacy > Microphone and the input device.")
                self.bridge.sig_error.emit("Microphone silent")
                return

            # Phrases spoken before the last pause are already transcribed; decode only the tail
            self._last_audio = audio_data
            raw_text, duration_sec, latency_ms, detected_lang = session.finish(audio_data)

            if not raw_text.strip():
                print(f"[Vaani] Empty transcription ({duration_sec:.1f}s, {latency_ms} ms)")
                self.bridge.sig_error.emit("Didn't catch that")
                return

            if job != self._job:  # the watchdog already gave up on this one
                return
            if self._voice_edit(raw_text, job):
                return

            # By what was heard, not the setting: in Auto an English sentence comes back as "en-in".
            if detected_lang in ("or", "odia", "or-en", "or-mix", "or-auto"):
                try:
                    try:
                        from .engine.dialect_normalizer import normalize_dialect
                    except ImportError:
                        try:
                            from vaani.engine.dialect_normalizer import normalize_dialect
                        except ImportError:
                            from engine.dialect_normalizer import normalize_dialect
                    norm_res = normalize_dialect(raw_text, target_style="standard")
                    if norm_res.get("changes_made"):
                        print(f"[Vaani] MIRA normalized {norm_res['dialect']}: {raw_text} -> {norm_res['normalized']}")
                        raw_text = norm_res["normalized"]
                except Exception as norm_err:
                    print(f"[Vaani] Dialect normalization skipped ({norm_err})")

            if self.config.get("language") == "or-en":
                try:
                    start = time.perf_counter()
                    print(f"[Vaani] Odia: {raw_text}")
                    raw_text, detected_lang = self._translate_odia(raw_text), "en"
                    took = int((time.perf_counter() - start) * 1000)
                    latency_ms += took
                    print(f"[Vaani] English ({took} ms): {raw_text}")
                except Exception as e:  # paste the Odia text rather than lose the dictation
                    print(f"[Vaani] Translation failed ({e}); writing the Odia text")
                    self.bridge.sig_status.emit("Translation unavailable · wrote Odia")

            # Format speech (speech-to-writing: self-corrections, fillers, tech casing, context)
            tone = self.config.get("tone_preset", "auto")
            context_cat = self._app_context.get("category", "general") if isinstance(self._app_context, dict) else "general"
            if tone == "auto":
                proc = (self._app_context.get("process", "") if isinstance(self._app_context, dict) else "").lower()
                app_tones = {k.lower(): v for k, v in (self.config.get("app_tones") or {}).items()}
                tone = app_tones.get(proc) or (self._app_context.get("tone_suggestion", "smart_clean")
                                               if isinstance(self._app_context, dict) else "smart_clean")

            formatted = self.formatter.format(
                raw_text,
                tone_preset=tone,
                language=detected_lang,
                context_category=context_cat,
            )
            formatted = self._ai_polish(formatted, tone, detected_lang)
            formatted = expand_snippets(formatted, getattr(self, "_snippets", []))
            word_count = len(formatted.split())

            # Automatically write text into the target window
            target_hwnd = self.target_window_info.get("hwnd", 0) or 0
            target_app = self.target_window_info.get("process", "") or ""
            try:
                app_icons.remember(self.target_window_info.get("path", ""))
            except Exception:
                pass
            target_title = self.target_window_info.get("title", "") or ""
            method = self.config.get("injection_method", "clipboard")
            restore_clip = self.config.get("restore_clipboard", True)

            if job != self._job:
                return
            self.injector.inject_text(
                formatted,
                target_hwnd=target_hwnd,
                method=method,
                restore_clipboard=restore_clip
            )
            if self.config.get("learn_from_edits", True):
                threading.Timer(self.LEARN_AFTER_S, self._learn_from_edit, args=(formatted, target_hwnd)).start()

            # Play success chime
            if self.config.get("sound_feedback", True):
                play_paste_sound()

            # Record in SQLite history (include detected language so History shows what was detected)
            used_model = getattr(self.transcriber, "_current_loaded_name", "") or self.transcriber.model_size
            self.bridge.sig_detected_lang.emit(detected_lang)
            self.db.add_history_entry(
                raw_text=raw_text,
                formatted_text=formatted,
                target_app=target_app,
                target_window=target_title,
                duration_seconds=duration_sec,
                word_count=word_count,
                tone_preset=tone,
                model_used=f"{used_model} ({detected_lang})" if detected_lang else used_model,
                device_used=self.transcriber.device,
                latency_ms=latency_ms
            )

            # Signal UI complete
            self.bridge.sig_transcription_complete.emit(formatted, word_count, latency_ms)

        except Exception as e:
            print(f"[Vaani] Error in processing worker: {e}")
            self.bridge.sig_error.emit("Something went wrong")
        finally:
            if job == self._job:
                self._is_processing = False

    @pyqtSlot()
    def _handle_ui_start(self):
        if self.config.get("show_floating_pill", True):
            tone_name = self.config.get("tone_preset", "smart_clean").replace("_", " ").title()
            # Each utterance re-detects from scratch; otherwise the previous turn's dialect
            # suppresses the badge update for this one.
            self._last_dialect_badge = None
            self.floating_pill.show_listening(tone_name)

    @pyqtSlot()
    def _handle_ui_stop(self):
        if self.config.get("show_floating_pill", True):
            self.floating_pill.show_refining()

    @pyqtSlot()
    def _handle_pill_stop(self):
        """Stop dictation when the user taps the Stop button on the floating capsule."""
        with self._dictation_lock:
            self._hands_free = False
            if self.audio_recorder.is_recording:
                self._stop_and_process(tail=False)

    def _cancel_download(self):
        """Stops the model download: the worker process here, or the engine when it downloads for itself."""
        model_manager.request_cancel()
        if getattr(self.transcriber, "is_loading", False) and hasattr(self.transcriber, "unload"):
            self.transcriber.unload()  # the engine restarts on the next dictation, with a model that is here
        self.main_window.dl_box.hide()
        self.floating_pill.download_failed("")
        self.floating_pill.show_message("Download cancelled", duration_ms=2500)

    @pyqtSlot(str)
    def _handle_status(self, message: str):
        # status can arrive during startup, before the tray icon exists
        if "cancelled" in message:
            return  # _cancel_download already said so
        if message.startswith("Download failed"):  # clears the capsule's download notice and says so
            m = re.search(r"for (\S+) ", message)
            if hasattr(self, "floating_pill"):
                self.floating_pill.download_failed(m.group(1) if m else "")
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.showMessage("Vaani", message, QSystemTrayIcon.MessageIcon.Information, 3000)
        print(f"[Vaani] {message}")

    @pyqtSlot(int, str)
    def _handle_ui_download(self, percent: int, model: str):
        self.main_window.set_download(percent, model)
        self.floating_pill.show_download(percent, model)

    @pyqtSlot(str)
    def _handle_ui_error(self, message: str):
        if self.config.get("show_floating_pill", True):
            # Show clear guidance notice on capsule or floating bubble
            duration = 1800 if message in ("Didn't catch that", "Hold while speaking", "Microphone silent") else 2400
            self.floating_pill.show_message(message, duration_ms=duration)

    @pyqtSlot(float)
    def _handle_ui_amplitude(self, level: float):
        if self.config.get("show_floating_pill", True):
            self.floating_pill.set_amplitude(level)

    # Badge names stay short: the capsule elides by pixels and the badge competes with the
    # transcript for width.
    _DIALECT_BADGE = {
        "Sambalpuri": "SAMBALPURI", "Ganjami": "GANJAMI", "Kalahandia": "KALAHANDIA",
        "Anugulia": "ANUGULIA", "Baleswari": "BALESWARI", "Standard Odia": "ODIA",
    }

    @pyqtSlot(str)
    def _handle_ui_realtime_text(self, text: str):
        if not self.config.get("show_floating_pill", True):
            return
        self.floating_pill.update_realtime_text(text)
        det = getattr(self.transcriber, "last_detected_lang", "")
        if det and self.config.get("language") in ("auto", ""):
            self.floating_pill.set_detected_language(det)
        self._update_live_dialect(text)

    @pyqtSlot(str)
    def _handle_ui_detected_lang(self, lang_code: str):
        if self.config.get("show_floating_pill", True) and lang_code:
            self.floating_pill.set_detected_language(lang_code)

    def _update_live_dialect(self, text: str):
        """Reclassify the partial transcript and update the capsule badge in place.

        Only runs while Odia is the active language: on English the capsule keeps the plain
        monochrome indicator, which is the whole point of the distinction.
        """
        if not text or not self.floating_pill.is_odia_active():
            return
        result = identify_dialect(text)
        # Below this the markers are too thin to justify flipping the badge under the user.
        if result.get("confidence", 0.0) < 0.80:
            return
        badge = self._DIALECT_BADGE.get(result.get("dialect", ""))
        if badge and badge != getattr(self, "_last_dialect_badge", None):
            # Cached so a steady dialect does not re-lay-out the badge on every partial.
            self._last_dialect_badge = badge
            self.floating_pill.set_detected_dialect(badge)

    @pyqtSlot(str, int, int)
    def _handle_ui_complete(self, text: str, words: int, latency: int):
        if self.config.get("show_floating_pill", True):
            self.floating_pill.show_pasted(words, latency)
        self.main_window.refresh_history()
        self.main_window.refresh_stats()

    def _check_updates_manually(self):
        self._manual_update_check = True
        self.updater.check_for_updates_async(notify_if_current=True)

    def _on_update_available(self, version: str, rel_url: str, dl_url: str, notes: str):
        self._manual_update_check = False
        if notes:
            self.config["pending_update_notes"] = notes
            save_config(self.config)
        self.floating_pill.set_version_status(f"v{__version__} · v{version} available")
        self.main_window.show_update_available(version, notes)
        self.floating_pill.show_update_available(version)
        self.tray.showMessage(
            "Vaani Update Available",
            f"Version {version} is available. Click to download and install.",
            QSystemTrayIcon.MessageIcon.Information,
            5000
        )

    def _on_no_update(self, version: str):
        self.main_window.show_up_to_date(version)
        self.floating_pill.set_version_status(f"v{version} · up to date")
        manual, self._manual_update_check = self._manual_update_check, False
        if not manual:  # the startup check is quiet: dashboard and HUD only
            return
        self.tray.showMessage(
            "Vaani",
            f"Vaani is up to date (v{version}).",
            QSystemTrayIcon.MessageIcon.Information,
            2500
        )

    def _on_update_ready(self, installer_path: str):
        self.floating_pill.show_message("Update ready · Restarting...")
        self.tray.showMessage(
            "Vaani",
            "Update downloaded. Launching installer and restarting...",
            QSystemTrayIcon.MessageIcon.Information,
            3000
        )
        # Clean exit and launch installer after short pause to display notice
        QTimer.singleShot(1500, lambda: self.updater.install_and_restart(installer_path, silent=False))

    def _on_update_error(self, message: str):
        self._manual_update_check = False
        self.main_window.show_update_error(message)
        self.floating_pill.set_version_status(f"v{__version__} · update check failed")

    def quit_app(self):
        self.hotkey_mgr.stop()
        self.app.quit()

    def run(self):
        print(f"[Vaani] Started! Hold {hotkey_label(self.config)} anywhere to speak — release to paste.")
        # the capsule is the app; the dashboard opens only from the tray or the capsule menu
        self.floating_pill.show_message(f"Vaani · Hold {hotkey_label(self.config)} to Speak", duration_ms=4500)
        sys.exit(self.app.exec())


SINGLE_INSTANCE_KEY = "openflow-single-instance"
UI_FROZEN_SEC = 20


def _already_running() -> bool:
    """Ask a running instance to show its dashboard; True if one answered."""
    sock = QLocalSocket()
    sock.connectToServer(SINGLE_INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        return True
    return False


class _LogTee:
    """Mirrors stdout/stderr into ~/.vaani/openflow.log (the installed exe has no console)."""

    encoding = "utf-8"

    def __init__(self, stream, fh):
        self._stream, self._fh = stream, fh

    def isatty(self):
        return False

    def write(self, s):
        try:
            self._fh.write(s)
            self._fh.flush()
        except Exception:
            pass
        if self._stream is not None:
            try:
                self._stream.write(s)
            except Exception:
                pass

    def flush(self):
        if self._stream is not None:
            try:
                self._stream.flush()
            except Exception:
                pass


def _setup_logging():
    try:
        d = os.path.join(os.path.expanduser("~"), ".vaani")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "openflow.log")
        if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
            os.replace(path, path + ".old")
        fh = open(path, "a", encoding="utf-8", buffering=1)
        fh.write(f"\n--- Vaani {__version__} started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        sys.stdout = _LogTee(sys.stdout, fh)
        sys.stderr = _LogTee(sys.stderr, fh)
    except Exception:
        pass


def _acquire_instance_lock():
    """Atomic single-instance lock (named Windows mutex). Returns (is_first, handle)."""
    if sys.platform != "win32":
        return True, None
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "Local\\OpenFlowSingleInstance")
    return ctypes.get_last_error() != 183, handle  # 183 = ERROR_ALREADY_EXISTS


def _ask_running_instance_to_show() -> bool:
    """The first copy may still be booting; retry for a while until its socket is up."""
    for _ in range(12):
        if _already_running():
            return True
        time.sleep(0.25)
    return False


def check_post_update_changelog(config, current_version: str) -> bool:
    """Return True once right after an app update completes so we show the new version changelog."""
    last = (config.get("last_seen_version", "") or "").strip()
    if last == current_version:
        return False
    config["last_seen_version"] = current_version
    save_config(config)  # persist, or every launch would look like a fresh update
    return bool(last)


def main():
    _setup_logging()
    qt_app = QApplication.instance() or QApplication(sys.argv)
    if os.environ.pop("OPENFLOW_RESTART", None):
        time.sleep(2)  # let the frozen copy exit and release its mutex/socket
    first, _mutex = _acquire_instance_lock()  # keep _mutex referenced for the process lifetime
    if not first:
        if _ask_running_instance_to_show():
            print("[Vaani] Vaani is already running in another window/process. Activated existing instance.")
            return
        print("[Vaani] Prior instance mutex detected but unresponsive; continuing startup.")


    # listen right away so a second launch during boot can already reach us
    holder = {}
    server = QLocalServer()
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    server.listen(SINGLE_INSTANCE_KEY)

    def on_second_launch():
        server.nextPendingConnection()
        app = holder.get("app")
        if app is not None:  # e.g. the Startup shortcut and the Run key both firing at boot
            app.show_capsule()

    server.newConnection.connect(on_second_launch)

    app = OpenFlowApp()
    holder["app"] = app
    app.run()


if __name__ == "__main__":
    main()
