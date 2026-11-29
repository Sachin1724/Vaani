"""Windows power integration: Efficiency mode while idle, a short boost while dictating, battery status.

Efficiency mode is the green leaf in Task Manager (Windows 11): the process runs on efficient cores at low
priority. Vaani turns it on for itself and its speech process after a few idle seconds and off the moment the
hotkey is pressed, when it also raises their priority and Windows' timer precision until the dictation ends.
Every call is a no-op off Windows and never raises.
"""
import sys

_ON_WINDOWS = sys.platform == "win32"

PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION = 0x4
ProcessPowerThrottling = 4
IDLE_PRIORITY_CLASS, NORMAL_PRIORITY_CLASS, ABOVE_NORMAL_PRIORITY_CLASS = 0x40, 0x20, 0x8000

_state = {"mode": None, "timer": False}


def _k32():
    """kernel32 with handle-sized types declared (ctypes' default int would cut a 64-bit HANDLE)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.SetProcessInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.GetPriorityClass.argtypes = (wintypes.HANDLE,)
    k.GetPriorityClass.restype = wintypes.DWORD
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


def _apply(pid: int, efficient: bool, boosted: bool) -> bool:
    import ctypes
    from ctypes import wintypes

    class THROTTLE(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    k32 = _k32()
    h = k32.OpenProcess(PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        mask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED | PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION
        t = THROTTLE(PROCESS_POWER_THROTTLING_CURRENT_VERSION, mask, mask if efficient else 0)
        k32.SetProcessInformation(h, ProcessPowerThrottling, ctypes.byref(t), ctypes.sizeof(t))
        prio = IDLE_PRIORITY_CLASS if efficient else (ABOVE_NORMAL_PRIORITY_CLASS if boosted else NORMAL_PRIORITY_CLASS)
        return bool(k32.SetPriorityClass(h, prio))
    finally:
        k32.CloseHandle(h)


def set_mode(mode: str, pids=()) -> None:
    """mode: "idle" (Efficiency mode), "active" (full speed, raised priority, 1 ms timer) or "normal".
    Applies to this process and each pid in `pids` (the speech process)."""
    if not _ON_WINDOWS or mode == _state["mode"]:
        return
    import os
    try:
        for pid in {os.getpid(), *[p for p in pids if p]}:
            _apply(pid, efficient=(mode == "idle"), boosted=(mode == "active"))
        import ctypes
        winmm = ctypes.windll.winmm
        if mode == "active" and not _state["timer"]:
            winmm.timeBeginPeriod(1)   # audio callbacks and the paste land on time while another app is busy
            _state["timer"] = True
        elif mode != "active" and _state["timer"]:
            winmm.timeEndPeriod(1)
            _state["timer"] = False
        _state["mode"] = mode
    except Exception as e:
        print(f"[Vaani] power mode {mode}: {e}")


def power_status() -> dict:
    """{"on_battery": bool, "battery_saver": bool, "percent": int|None}; plugged in when unknown."""
    if not _ON_WINDOWS:
        return {"on_battery": False, "battery_saver": False, "percent": None}
    try:
        import ctypes
        from ctypes import wintypes

        class SPS(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                        ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]

        s = SPS()
        if not _k32().GetSystemPowerStatus(ctypes.byref(s)):
            raise OSError("GetSystemPowerStatus failed")
        return {"on_battery": s.ACLineStatus == 0, "battery_saver": s.SystemStatusFlag == 1,
                "percent": None if s.BatteryLifePercent == 255 else int(s.BatteryLifePercent)}
    except Exception:
        return {"on_battery": False, "battery_saver": False, "percent": None}


def save_power(cfg: dict) -> bool:
    """True when Settings > Battery saving is on and the PC is on battery or in Battery Saver."""
    if not cfg.get("battery_aware", True):
        return False
    s = power_status()
    return s["on_battery"] or s["battery_saver"]


if __name__ == "__main__":
    print(power_status())
    set_mode("active")
    set_mode("idle")
    set_mode("normal")
    assert _state["mode"] == "normal" and not _state["timer"]
    print("ok")
