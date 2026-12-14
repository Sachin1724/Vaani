import sqlite3
import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

DB_DIR = Path.home() / ".vaani"
DB_PATH = DB_DIR / "openflow.db"
LIVE_APP = "What's playing"  # app_name main.py gives notes made from live captions


class Database:
    def __init__(self, db_path: Optional[Any] = None):
        self.db_path = Path(db_path) if db_path else DB_PATH
        self._mem_conn = None
        if str(self.db_path) == ":memory:":
            self._mem_conn = sqlite3.connect(":memory:")
            self._mem_conn.row_factory = sqlite3.Row
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self._mem_conn is not None:
            return self._mem_conn
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # History table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    formatted_text TEXT NOT NULL,
                    target_app TEXT,
                    target_window TEXT,
                    duration_seconds REAL,
                    word_count INTEGER,
                    tone_preset TEXT,
                    model_used TEXT,
                    device_used TEXT,
                    latency_ms INTEGER
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS meeting_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    title TEXT NOT NULL,
                    app_name TEXT,
                    raw_transcript TEXT NOT NULL,
                    formatted_notes TEXT NOT NULL,
                    duration_seconds REAL
                )
            """)
            # Custom vocabulary/dictionary replacement table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS dictionary (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phrase_match TEXT UNIQUE NOT NULL,
                    replace_with TEXT NOT NULL,
                    case_sensitive INTEGER DEFAULT 0,
                    category TEXT DEFAULT 'general'
                )
            """)
            # Preload default dictionary examples if empty
            cursor.execute("SELECT COUNT(*) FROM dictionary")
            if cursor.fetchone()[0] == 0:
                default_terms = [
                    ("open flow", "Vaani", 0, "branding"),
                    ("whisper flow", "Wispr Flow", 0, "branding"),
                    ("git hub", "GitHub", 0, "tech"),
                    ("vs code", "VS Code", 0, "tech"),
                    ("pi torch", "PyTorch", 0, "tech"),
                    ("react js", "React.js", 0, "tech"),
                    ("node js", "Node.js", 0, "tech"),
                    ("cuda", "CUDA", 0, "tech"),
                    ("sqlite", "SQLite", 0, "tech"),
                ]
                cursor.executemany("""
                    INSERT OR IGNORE INTO dictionary (phrase_match, replace_with, case_sensitive, category)
                    VALUES (?, ?, ?, ?)
                """, default_terms)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS learned_corrections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    heard TEXT NOT NULL,
                    corrected TEXT NOT NULL,
                    context TEXT DEFAULT '',
                    lang TEXT DEFAULT 'en',
                    model_used TEXT DEFAULT ''
                )
            """)

            cols = [r[1] for r in cursor.execute("PRAGMA table_info(meeting_notes)")]
            if "srt_path" not in cols:  # live captions keep the .srt they wrote, so the Transcript page can open it in Studio
                cursor.execute("ALTER TABLE meeting_notes ADD COLUMN srt_path TEXT DEFAULT ''")

            conn.commit()

    def add_history_entry(
        self,
        raw_text: str,
        formatted_text: str,
        target_app: str = "",
        target_window: str = "",
        duration_seconds: float = 0.0,
        word_count: int = 0,
        tone_preset: str = "smart_clean",
        model_used: str = "base.en",
        device_used: str = "cuda",
        latency_ms: int = 0
    ) -> int:
        now = datetime.datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO history (
                    timestamp, raw_text, formatted_text, target_app, target_window,
                    duration_seconds, word_count, tone_preset, model_used, device_used, latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                now, raw_text, formatted_text, target_app, target_window,
                duration_seconds, word_count, tone_preset, model_used, device_used, latency_ms
            ))
            conn.commit()
            return cursor.lastrowid if cursor.lastrowid is not None else 0

    def get_history(self, limit: int = 100, query: str = "") -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if query:
                q = f"%{query}%"
                cursor.execute("""
                    SELECT * FROM history 
                    WHERE formatted_text LIKE ? OR raw_text LIKE ? OR target_app LIKE ?
                    ORDER BY id DESC LIMIT ?
                """, (q, q, q, limit))
            else:
                cursor.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def delete_history_entry(self, entry_id: int):
        with self._get_connection() as conn:
            conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))
            conn.commit()

    def add_meeting_note(self, title: str, app_name: str, raw_transcript: str,
                         formatted_notes: str, duration_seconds: float, srt_path: str = "") -> int:
        with self._get_connection() as conn:
            cur = conn.execute(
                "INSERT INTO meeting_notes (timestamp, title, app_name, raw_transcript, formatted_notes, duration_seconds, srt_path)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (datetime.datetime.now().isoformat(), title, app_name, raw_transcript, formatted_notes, duration_seconds, srt_path))
            conn.commit()
            return cur.lastrowid or 0

    def get_meeting_notes(self) -> List[Dict[str, Any]]:
        """Notes from calls and files. Live captions of what's playing live on the Transcript page instead."""
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM meeting_notes WHERE app_name != ? ORDER BY id DESC", (LIVE_APP,)).fetchall()
            return [dict(r) for r in rows]

    def get_live_transcripts(self, limit: int = 150) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM meeting_notes WHERE app_name = ? ORDER BY id DESC LIMIT ?",
                                (LIVE_APP, limit)).fetchall()
            return [dict(r) for r in rows]

    def delete_meeting_note(self, note_id: int):
        with self._get_connection() as conn:
            conn.execute("DELETE FROM meeting_notes WHERE id = ?", (note_id,))
            conn.commit()

    def update_meeting_note(self, note_id: int, raw_transcript: str, formatted_notes: str, title: Optional[str] = None):
        with self._get_connection() as conn:
            if title:
                conn.execute(
                    "UPDATE meeting_notes SET raw_transcript = ?, formatted_notes = ?, title = ? WHERE id = ?",
                    (raw_transcript, formatted_notes, title, note_id)
                )
            else:
                conn.execute(
                    "UPDATE meeting_notes SET raw_transcript = ?, formatted_notes = ? WHERE id = ?",
                    (raw_transcript, formatted_notes, note_id)
                )
            conn.commit()

    def clear_history(self):
        with self._get_connection() as conn:
            conn.execute("DELETE FROM history")
            conn.commit()

    def get_stats(self) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*), COALESCE(SUM(word_count), 0), COALESCE(SUM(duration_seconds), 0) FROM history")
            total_dictations, total_words, total_duration = cursor.fetchone()
            
            # Estimate time saved (assuming average typing speed of 40 WPM vs speaking 150 WPM)
            typing_minutes = total_words / 40.0 if total_words > 0 else 0
            speaking_minutes = total_duration / 60.0
            time_saved_minutes = max(0.0, typing_minutes - speaking_minutes)

            return {
                "total_dictations": total_dictations,
                "total_words": total_words,
                "total_duration_seconds": round(total_duration, 1),
                "time_saved_minutes": round(time_saved_minutes, 1),
                "time_saved_hours": round(time_saved_minutes / 60.0, 2),
            }

    def get_daily_words(self, days: int = 14) -> List[Dict[str, Any]]:
        """Words dictated on each of the last `days` days (local dates), oldest first, missing days as 0."""
        from datetime import date, timedelta
        start = date.today() - timedelta(days=days - 1)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT substr(timestamp, 1, 10) AS d, COALESCE(SUM(word_count), 0) AS w FROM history "
                           "WHERE substr(timestamp, 1, 10) >= ? GROUP BY d", (start.isoformat(),))
            got = {row[0]: row[1] for row in cursor.fetchall()}
        return [{"date": (start + timedelta(days=i)).isoformat(), "words": int(got.get((start + timedelta(days=i)).isoformat(), 0))}
                for i in range(days)]

    def get_app_usage(self, limit: int = 6) -> List[Dict[str, Any]]:
        """Apps by words dictated into them, most first: [{"app": "chrome.exe", "words": 812, "count": 40}]."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COALESCE(NULLIF(target_app, ''), 'unknown.exe') AS app, COALESCE(SUM(word_count), 0) AS w, "
                           "COUNT(*) AS n FROM history GROUP BY app ORDER BY w DESC LIMIT ?", (limit,))
            return [{"app": r[0], "words": int(r[1]), "count": int(r[2])} for r in cursor.fetchall()]

    def get_dictionary(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM dictionary ORDER BY id ASC")
            return [dict(row) for row in cursor.fetchall()]

    def add_dictionary_entry(self, phrase_match: str, replace_with: str, case_sensitive: bool = False, category: str = "general") -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO dictionary (phrase_match, replace_with, case_sensitive, category)
                    VALUES (?, ?, ?, ?)
                """, (phrase_match.strip(), replace_with.strip(), 1 if case_sensitive else 0, category))
                conn.commit()
                return True
        except Exception:
            return False

    def delete_dictionary_entry(self, entry_id: int):
        with self._get_connection() as conn:
            conn.execute("DELETE FROM dictionary WHERE id = ?", (entry_id,))
            conn.commit()

    def add_learned_correction(self, heard: str, corrected: str, context: str = "",
                               lang: str = "en", model_used: str = "") -> int:
        """Record a user's real-time word correction for future model fine-tuning."""
        now = datetime.datetime.now().isoformat()
        with self._get_connection() as conn:
            cur = conn.execute(
                "INSERT INTO learned_corrections (timestamp, heard, corrected, context, lang, model_used) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (now, heard.strip(), corrected.strip(), context[-300:], lang, model_used),
            )
            conn.commit()
            return cur.lastrowid or 0

    def get_learned_corrections(self, limit: int = 500) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM learned_corrections ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def export_learned_jsonl(self, out_path: str) -> int:
        """Export recorded user corrections as JSONL for model fine-tuning."""
        import json
        rows = self.get_learned_corrections(limit=5000)
        with open(out_path, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({
                    "heard": r["heard"],
                    "corrected": r["corrected"],
                    "context": r["context"],
                    "lang": r["lang"],
                    "model_used": r["model_used"],
                    "timestamp": r["timestamp"],
                }, ensure_ascii=False) + "\n")
        return len(rows)
