"""The real icon and a readable name for the app a dictation went into (History cards).

History stores the process name ("chrome.exe"). Its full path is remembered when Vaani types into it
(~/.vaani/app_paths.json); older entries are found through Windows' App Paths registry or a running process.
Windows' own icon for that file is used, so every app shows the icon it has in the taskbar.
"""
import json
import os
from pathlib import Path

_PATHS_FILE = Path.home() / ".vaani" / "app_paths.json"
_NAMES = {
    "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave", "opera": "Opera",
    "code": "VS Code", "cursor": "Cursor", "devenv": "Visual Studio", "pycharm64": "PyCharm", "idea64": "IntelliJ IDEA",
    "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "outlook": "Outlook", "olk": "Outlook", "onenote": "OneNote",
    "ms-teams": "Teams", "teams": "Teams", "zoom": "Zoom", "slack": "Slack", "discord": "Discord", "telegram": "Telegram",
    "whatsapp": "WhatsApp", "notion": "Notion", "obsidian": "Obsidian", "notepad": "Notepad", "notepad++": "Notepad++",
    "windowsterminal": "Terminal", "cmd": "Command Prompt", "powershell": "PowerShell", "explorer": "Desktop",
    "shellexperiencehost": "Start menu", "searchhost": "Windows Search", "applicationframehost": "Windows app",
    "python": "Python", "pythonw": "Python", "systemsettings": "Settings",
}
_paths = None
_icons = {}


def app_name(exe: str) -> str:
    stem = Path(exe or "").stem.lower()
    if not stem or stem == "unknown":
        return "Desktop"
    return _NAMES.get(stem, Path(exe).stem[:1].upper() + Path(exe).stem[1:])


def _load():
    global _paths
    if _paths is None:
        try:
            _paths = json.loads(_PATHS_FILE.read_text(encoding="utf-8"))
        except Exception:
            _paths = {}
    return _paths


def remember(path: str):
    """Called when Vaani types into an app: keeps its full path so History can show its icon later."""
    if not path or not os.path.isfile(path):
        return
    paths = _load()
    key = os.path.basename(path).lower()
    if paths.get(key) != path:
        paths[key] = path
        try:
            _PATHS_FILE.parent.mkdir(parents=True, exist_ok=True)
            _PATHS_FILE.write_text(json.dumps(paths, indent=1), encoding="utf-8")
        except OSError:
            pass


def _find(exe: str) -> str:
    key = exe.lower()
    p = _load().get(key)
    if p and os.path.isfile(p):
        return p
    try:  # installed apps register themselves here (chrome.exe, winword.exe ...)
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                    p = winreg.QueryValue(k, None).strip('"')
                    if os.path.isfile(p):
                        return p
            except OSError:
                pass
    except ImportError:
        pass
    try:  # the app is running now
        import psutil
        for proc in psutil.process_iter(["name", "exe"]):
            if (proc.info["name"] or "").lower() == key and proc.info["exe"]:
                return proc.info["exe"]
    except Exception:
        pass
    return ""


def app_icon(exe: str):
    """QIcon of the app's program file, or None when it cannot be found (the card then shows an initial)."""
    key = (exe or "").lower()
    if key in _icons:
        return _icons[key]
    icon = None
    path = _find(exe) if key and key != "unknown.exe" else ""
    if path:
        from PyQt6.QtCore import QFileInfo
        from PyQt6.QtWidgets import QFileIconProvider
        got = QFileIconProvider().icon(QFileInfo(path))
        icon = None if got.isNull() else got
    _icons[key] = icon
    return icon
