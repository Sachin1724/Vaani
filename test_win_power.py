"""Battery-aware device choice and the power modes."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vaani.engine import hardware, win_power  # noqa: E402

GPU_PC = {"device": "cuda", "compute_type": "float16", "model_size": "small", "cuda_ok": True}


def _resolve(cfg, on_battery):
    real_detect, real_status, real_npu = hardware.detect, win_power.power_status, hardware.npu_name
    hardware.detect = lambda *a, **k: dict(GPU_PC)
    hardware.npu_name = lambda: None
    win_power.power_status = lambda: {"on_battery": on_battery, "battery_saver": False, "percent": 50}
    try:
        return hardware.resolve(cfg)
    finally:
        hardware.detect, win_power.power_status, hardware.npu_name = real_detect, real_status, real_npu


def test_automatic_spares_the_gpu_on_battery():
    assert _resolve({"device": "auto", "model_size": "small"}, on_battery=True)["device"] == "cpu"
    assert _resolve({"device": "auto", "model_size": "small"}, on_battery=False)["device"] == "cuda"


def test_explicit_gpu_and_switch_off_are_respected():
    assert _resolve({"device": "cuda", "model_size": "small"}, on_battery=True)["device"] == "cuda"
    assert _resolve({"device": "auto", "model_size": "small", "battery_aware": False}, on_battery=True)["device"] == "cuda"


def test_modes_switch_and_release_the_timer():
    for m in ("active", "idle", "normal"):
        win_power.set_mode(m)
    assert win_power._state["timer"] is False


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
