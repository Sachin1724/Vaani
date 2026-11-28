"""
auto_learn.py — Closed-loop correction collector for MIRA fine-tuning
=====================================================================
Captures user word/homophone, dialect, and subtitle corrections into
ready-to-train ChatML JSONL pairs (`vaani/data/mira_auto_learned.jsonl`)
and tracks when enough new corrections have accumulated to trigger a
MIRA fine-tuning pass (`python -m vaani.train_mira_multilingual --auto`).
"""
import json
import threading
import time
from pathlib import Path

from vaani.engine.local_llm import MIRA_SYSTEM, POLISH_SYSTEM, polish_prompt

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JSONL = ROOT / "data" / "mira_auto_learned.jsonl"
DEFAULT_STATE = Path.home() / ".vaani" / "auto_retrain_state.json"
DEFAULT_THRESHOLD = 25
_LOCK = threading.Lock()


def _load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"pending_count": 0, "total_recorded": 0, "last_trained_at": 0.0}


def _save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)


def record_correction(
    heard: str,
    corrected: str,
    context: str = "",
    category: str = "word_fix",
    threshold: int = DEFAULT_THRESHOLD,
    jsonl_path: Path | None = None,
    state_path: Path | None = None,
) -> dict:
    """Persist a unique (heard -> corrected) pair as MIRA fine-tuning data and update retrain counter."""
    heard = (heard or "").strip()
    corrected = (corrected or "").strip()
    jp = Path(jsonl_path) if jsonl_path else DEFAULT_JSONL
    sp = Path(state_path) if state_path else DEFAULT_STATE

    if not heard or not corrected or heard == corrected:
        with _LOCK:
            st = _load_state(sp)
        return {"recorded": False, "pending_count": st["pending_count"], "should_retrain": st["pending_count"] >= threshold, "threshold": threshold}

    with _LOCK:
        jp.parent.mkdir(parents=True, exist_ok=True)
        seen = set()
        if jp.exists():
            for line in jp.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    seen.add((obj.get("heard", ""), obj.get("corrected", "")))
                except Exception:
                    pass
        if (heard, corrected) in seen:
            st = _load_state(sp)
            return {"recorded": False, "pending_count": st["pending_count"], "should_retrain": st["pending_count"] >= threshold, "threshold": threshold}

        rows = [
            {
                "heard": heard,
                "corrected": corrected,
                "category": category,
                "messages": [
                    {"role": "system", "content": POLISH_SYSTEM},
                    {"role": "user", "content": polish_prompt(heard, before=context)},
                    {"role": "assistant", "content": corrected},
                ],
            },
            {
                "heard": heard,
                "corrected": corrected,
                "category": category,
                "messages": [
                    {"role": "system", "content": MIRA_SYSTEM.format(style="smart_clean")},
                    {"role": "user", "content": f"Raw speech: {heard}"},
                    {"role": "assistant", "content": corrected},
                ],
            },
        ]
        with jp.open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

        st = _load_state(sp)
        st["pending_count"] = int(st.get("pending_count", 0)) + 1
        st["total_recorded"] = int(st.get("total_recorded", 0)) + 1
        _save_state(sp, st)
        return {
            "recorded": True,
            "pending_count": st["pending_count"],
            "should_retrain": st["pending_count"] >= threshold,
            "threshold": threshold,
        }


def should_auto_retrain(threshold: int = DEFAULT_THRESHOLD, state_path: Path | None = None) -> bool:
    sp = Path(state_path) if state_path else DEFAULT_STATE
    with _LOCK:
        return int(_load_state(sp).get("pending_count", 0)) >= threshold


def mark_retrained(state_path: Path | None = None) -> None:
    sp = Path(state_path) if state_path else DEFAULT_STATE
    with _LOCK:
        st = _load_state(sp)
        st["pending_count"] = 0
        st["last_trained_at"] = time.time()
        _save_state(sp, st)
