"""SQLite storage for tasks, events, mail, notes, memories and chat."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .paths import DATABASE_FILE

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    due_at TEXT,
    priority INTEGER NOT NULL DEFAULT 1,
    done INTEGER NOT NULL DEFAULT 0,
    reminded INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT,
    location TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    notified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    folder TEXT NOT NULL,
    uid TEXT NOT NULL,
    sender TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    received_at TEXT,
    snippet TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    seen INTEGER NOT NULL DEFAULT 0,
    UNIQUE(folder, uid)
);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    risk TEXT NOT NULL DEFAULT 'safe',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(done, due_at);
CREATE INDEX IF NOT EXISTS idx_events_start ON events(starts_at);
CREATE INDEX IF NOT EXISTS idx_mail_received ON mail(received_at);
"""


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def today_key() -> str:
    return datetime.now().strftime("%Y-%m-%d")


class Store:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DATABASE_FILE
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=False, timeout=15
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --------------------------------------------------------------- helpers

    def _all(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            return [dict(row) for row in cur.fetchall()]

    def _one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None

    def _write(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return int(cur.lastrowid or 0)

    # ----------------------------------------------------------------- tasks

    def add_task(
        self,
        title: str,
        notes: str = "",
        due_at: str | None = None,
        priority: int = 1,
    ) -> int:
        return self._write(
            "INSERT INTO tasks (title, notes, due_at, priority, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (title.strip(), notes.strip(), due_at, int(priority), now_iso()),
        )

    def list_tasks(self, view: str = "all", limit: int = 200) -> list[dict[str, Any]]:
        today = today_key()
        where = "done = 0"
        params: list[Any] = []
        if view == "today":
            where += " AND due_at IS NOT NULL AND substr(due_at, 1, 10) = ?"
            params.append(today)
        elif view == "upcoming":
            where += " AND due_at IS NOT NULL AND substr(due_at, 1, 10) > ?"
            params.append(today)
        elif view == "done":
            where = "done = 1"
        elif view == "overdue":
            where += " AND due_at IS NOT NULL AND due_at < ?"
            params.append(now_iso())
        order = (
            "CASE WHEN due_at IS NULL THEN 1 ELSE 0 END, due_at ASC, "
            "priority DESC, id DESC"
            if view != "done"
            else "completed_at DESC, id DESC"
        )
        params.append(limit)
        return self._all(
            f"SELECT * FROM tasks WHERE {where} ORDER BY {order} LIMIT ?", params
        )

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM tasks WHERE id = ?", (task_id,))

    def find_tasks(self, query: str, include_done: bool = False) -> list[dict[str, Any]]:
        q = f"%{query.strip()}%"
        clause = "" if include_done else " AND done = 0"
        return self._all(
            f"SELECT * FROM tasks WHERE (title LIKE ? OR notes LIKE ?){clause} "
            "ORDER BY done ASC, due_at ASC LIMIT 20",
            (q, q),
        )

    def complete_task(self, task_id: int, done: bool = True) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tasks SET done = ?, completed_at = ? WHERE id = ?",
                (1 if done else 0, now_iso() if done else None, task_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def update_task(self, task_id: int, **fields: Any) -> bool:
        allowed = {"title", "notes", "due_at", "priority", "done", "reminded"}
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return False
        assigns = ", ".join(f"{key} = ?" for key in clean)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE tasks SET {assigns} WHERE id = ?",
                (*clean.values(), task_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_task(self, task_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def due_reminders(self, now: str | None = None) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM tasks WHERE done = 0 AND reminded = 0 "
            "AND due_at IS NOT NULL AND due_at <= ? ORDER BY due_at ASC LIMIT 10",
            (now or now_iso(),),
        )

    def mark_reminded(self, task_id: int) -> None:
        self._write("UPDATE tasks SET reminded = 1 WHERE id = ?", (task_id,))

    # ---------------------------------------------------------------- events

    def add_event(
        self,
        title: str,
        starts_at: str,
        ends_at: str | None = None,
        location: str = "",
        notes: str = "",
    ) -> int:
        return self._write(
            "INSERT INTO events (title, starts_at, ends_at, location, notes, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (title.strip(), starts_at, ends_at, location.strip(), notes.strip(), now_iso()),
        )

    def list_events(self, start: str, end: str) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM events WHERE starts_at >= ? AND starts_at < ? "
            "ORDER BY starts_at ASC",
            (start, end),
        )

    def events_on(self, day: str) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM events WHERE substr(starts_at, 1, 10) = ? "
            "ORDER BY starts_at ASC",
            (day,),
        )

    def upcoming_events(self, limit: int = 5) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM events WHERE starts_at >= ? ORDER BY starts_at ASC LIMIT ?",
            (now_iso(), limit),
        )

    def next_event(self) -> dict[str, Any] | None:
        rows = self.upcoming_events(1)
        return rows[0] if rows else None

    def events_starting_within(self, minutes: int = 12) -> list[dict[str, Any]]:
        start = now_iso()
        end = (datetime.now() + timedelta(minutes=minutes)).replace(microsecond=0).isoformat()
        return self._all(
            "SELECT * FROM events WHERE notified = 0 AND starts_at >= ? AND starts_at <= ?",
            (start, end),
        )

    def mark_event_notified(self, event_id: int) -> None:
        self._write("UPDATE events SET notified = 1 WHERE id = ?", (event_id,))

    def delete_event(self, event_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def find_events(self, query: str) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM events WHERE title LIKE ? AND starts_at >= ? "
            "ORDER BY starts_at ASC LIMIT 10",
            (f"%{query.strip()}%", now_iso()),
        )

    # ----------------------------------------------------------------- notes

    def add_note(self, title: str, body: str) -> int:
        stamp = now_iso()
        return self._write(
            "INSERT INTO notes (title, body, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (title.strip(), body, stamp, stamp),
        )

    def list_notes(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM notes ORDER BY updated_at DESC LIMIT ?", (limit,)
        )

    def get_note(self, note_id: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM notes WHERE id = ?", (note_id,))

    def delete_note(self, note_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # -------------------------------------------------------------- memories

    def remember(self, key: str, value: str) -> None:
        stamp = now_iso()
        self._write(
            "INSERT INTO memories (key, value, created_at, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key.strip().lower(), value.strip(), stamp, stamp),
        )

    def recall(self, query: str | None = None) -> list[dict[str, Any]]:
        if query:
            q = f"%{query.strip()}%"
            return self._all(
                "SELECT * FROM memories WHERE key LIKE ? OR value LIKE ? "
                "ORDER BY updated_at DESC LIMIT 20",
                (q, q),
            )
        return self._all("SELECT * FROM memories ORDER BY updated_at DESC LIMIT 40")

    def forget(self, key: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE key = ?", (key.strip().lower(),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    # --------------------------------------------------------------- messages

    def add_message(self, role: str, content: str) -> int:
        return self._write(
            "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
            (role, content, now_iso()),
        )

    def recent_messages(self, limit: int = 30) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)
        )
        return list(reversed(rows))

    def clear_messages(self) -> None:
        self._write("DELETE FROM messages")

    # ------------------------------------------------------------------- mail

    def upsert_mail(
        self,
        folder: str,
        uid: str,
        sender: str,
        subject: str,
        received_at: str,
        snippet: str,
        body: str = "",
        seen: bool = False,
    ) -> None:
        self._write(
            "INSERT INTO mail (folder, uid, sender, subject, received_at, snippet, body, seen) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(folder, uid) DO UPDATE SET sender = excluded.sender, "
            "subject = excluded.subject, received_at = excluded.received_at, "
            "snippet = excluded.snippet, body = excluded.body",
            (folder, str(uid), sender, subject, received_at, snippet, body, 1 if seen else 0),
        )

    def list_mail(self, limit: int = 40) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM mail ORDER BY received_at DESC LIMIT ?", (limit,)
        )

    def get_mail(self, mail_id: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM mail WHERE id = ?", (mail_id,))

    def mark_mail_seen(self, mail_id: int) -> None:
        self._write("UPDATE mail SET seen = 1 WHERE id = ?", (mail_id,))

    def unread_mail_count(self) -> int:
        row = self._one("SELECT COUNT(*) AS n FROM mail WHERE seen = 0")
        return int(row["n"]) if row else 0

    def clear_mail(self) -> None:
        self._write("DELETE FROM mail")

    # ----------------------------------------------------------------- drafts

    def add_draft(self, recipient: str, subject: str, body: str) -> int:
        return self._write(
            "INSERT INTO drafts (recipient, subject, body, created_at) VALUES (?, ?, ?, ?)",
            (recipient, subject, body, now_iso()),
        )

    def list_drafts(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM drafts ORDER BY created_at DESC LIMIT ?", (limit,)
        )

    # --------------------------------------------------------------- activity

    def log_activity(self, kind: str, detail: str, risk: str = "safe") -> None:
        self._write(
            "INSERT INTO activity (kind, detail, risk, created_at) VALUES (?, ?, ?, ?)",
            (kind, detail, risk, now_iso()),
        )

    def recent_activity(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)
        )

    # ------------------------------------------------------------------ stats

    def stats(self) -> dict[str, Any]:
        today = today_key()
        tasks_today = self._one(
            "SELECT COUNT(*) AS n FROM tasks WHERE done = 0 AND due_at IS NOT NULL "
            "AND substr(due_at, 1, 10) = ?",
            (today,),
        )
        tasks_open = self._one("SELECT COUNT(*) AS n FROM tasks WHERE done = 0")
        events_today = self._one(
            "SELECT COUNT(*) AS n FROM events WHERE substr(starts_at, 1, 10) = ?",
            (today,),
        )
        done_today = self._one(
            "SELECT COUNT(*) AS n FROM tasks WHERE done = 1 AND substr(completed_at, 1, 10) = ?",
            (today,),
        )
        return {
            "tasks_today": int(tasks_today["n"]) if tasks_today else 0,
            "tasks_open": int(tasks_open["n"]) if tasks_open else 0,
            "events_today": int(events_today["n"]) if events_today else 0,
            "done_today": int(done_today["n"]) if done_today else 0,
            "unread_mail": self.unread_mail_count(),
        }
