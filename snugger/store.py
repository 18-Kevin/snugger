"""SQLite storage for tasks, events, mail, notes, memories and chat."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .logging_setup import get_logger
from .paths import DATABASE_FILE

log = get_logger("snugger.store")

SCHEMA_VERSION = 7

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
    completed_at TEXT,
    recurrence TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    parent_id INTEGER NOT NULL DEFAULT 0,
    snoozed_until TEXT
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

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT 'New conversation',
    folder TEXT NOT NULL DEFAULT '',
    favourite INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT '',
    project_context TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL DEFAULT 0,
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
    attachments TEXT NOT NULL DEFAULT '[]',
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

CREATE TABLE IF NOT EXISTS daily_briefing (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    clock TEXT NOT NULL,
    repeat TEXT NOT NULL,
    next_at TEXT,
    last_at TEXT
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    suffix TEXT NOT NULL DEFAULT '',
    pages INTEGER NOT NULL DEFAULT 1,
    size INTEGER NOT NULL DEFAULT 0,
    modified_at TEXT NOT NULL DEFAULT '',
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    page INTEGER NOT NULL DEFAULT 1,
    heading TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    format TEXT NOT NULL,
    content TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_artifacts_conversation
    ON artifacts(conversation_id, updated_at);
CREATE TRIGGER IF NOT EXISTS remove_conversation_artifacts
    AFTER DELETE ON conversations
BEGIN
    DELETE FROM artifacts WHERE conversation_id = OLD.id;
END;

CREATE TABLE IF NOT EXISTS reviewed_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL UNIQUE,
    goal TEXT NOT NULL,
    steps TEXT NOT NULL DEFAULT '[]'
);
CREATE TRIGGER IF NOT EXISTS remove_conversation_reviewed_draft
    AFTER DELETE ON conversations
BEGIN
    DELETE FROM reviewed_drafts WHERE conversation_id = OLD.id;
END;

CREATE TABLE IF NOT EXISTS website_builds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL UNIQUE,
    goal TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT '{}',
    revision INTEGER NOT NULL DEFAULT 0
);
CREATE TRIGGER IF NOT EXISTS remove_conversation_website
    AFTER DELETE ON conversations
BEGIN
    DELETE FROM website_builds WHERE conversation_id = OLD.id;
END;

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    goal TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    state TEXT NOT NULL DEFAULT '{}',
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_conversation
    ON jobs(conversation_id, kind, created_at);
CREATE TRIGGER IF NOT EXISTS remove_conversation_jobs
    AFTER DELETE ON conversations
BEGIN
    DELETE FROM jobs WHERE conversation_id = OLD.id;
END;

CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(done, due_at);
CREATE INDEX IF NOT EXISTS idx_events_start ON events(starts_at);
CREATE INDEX IF NOT EXISTS idx_mail_received ON mail(received_at);
CREATE INDEX IF NOT EXISTS idx_conversations_updated
    ON conversations(archived, favourite, updated_at);
CREATE INDEX IF NOT EXISTS idx_document_chunks_doc
    ON document_chunks(document_id, page);
"""


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def today_key() -> str:
    return datetime.now().strftime("%Y-%m-%d")


RECURRENCE_LABELS = {
    "": "Does not repeat",
    "daily": "Every day",
    "weekdays": "Every weekday",
    "weekly": "Every week",
    "biweekly": "Every 2 weeks",
    "monthly": "Every month",
    "yearly": "Every year",
}


def _add_month(value: datetime) -> datetime:
    year = value.year + (1 if value.month == 12 else 0)
    month = 1 if value.month == 12 else value.month + 1
    day = value.day
    while day > 1:
        try:
            return value.replace(year=year, month=month, day=day)
        except ValueError:
            day -= 1
    return value.replace(year=year, month=month, day=1)


def next_recurrence(value: datetime, recurrence: str, now: datetime | None = None) -> datetime | None:
    """Advance one occurrence, skipping past dates for overdue tasks."""
    key = (recurrence or "").strip().lower()
    if not key:
        return None
    now = now or datetime.now()
    current = value.replace(microsecond=0)
    for _attempt in range(500):
        if key == "daily":
            current += timedelta(days=1)
        elif key == "weekdays":
            current += timedelta(days=1)
            while current.weekday() >= 5:
                current += timedelta(days=1)
        elif key == "weekly":
            current += timedelta(days=7)
        elif key == "biweekly":
            current += timedelta(days=14)
        elif key == "monthly":
            current = _add_month(current)
        elif key == "yearly":
            try:
                current = current.replace(year=current.year + 1)
            except ValueError:
                current = current.replace(year=current.year + 1, day=28)
        else:
            return None
        if current > now:
            return current
    return current


class Store:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DATABASE_FILE
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        existed = self.db_path.exists() and self.db_path.stat().st_size > 0
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=False, timeout=15
        )
        self._conn.row_factory = sqlite3.Row
        self._active_id = 0
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            version = int(self._conn.execute("PRAGMA user_version").fetchone()[0] or 0)
            if existed and version < SCHEMA_VERSION:
                self._backup_before_migration()
            self._conn.executescript(SCHEMA)
            self._migrate(version)
            self._conn.commit()
            self._ensure_active_conversation()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------- migrations

    def _migrate(self, version: int) -> None:
        """Bring an older database forward without losing stored data.

        The version is recorded with ``PRAGMA user_version``. A copy of the
        database is kept before the first migration so a failed upgrade can be
        inspected or restored. Every step is idempotent.
        """
        if version >= SCHEMA_VERSION:
            return
        with self._conn:
            message_columns = self._table_columns("messages")
            if "conversation_id" not in message_columns:
                self._conn.execute(
                    "ALTER TABLE messages ADD COLUMN conversation_id INTEGER "
                    "NOT NULL DEFAULT 0"
                )
            orphan = self._conn.execute(
                "SELECT MIN(created_at), MAX(created_at), COUNT(*) FROM messages "
                "WHERE conversation_id = 0"
            ).fetchone()
            if orphan and int(orphan[2] or 0) > 0:
                stamp = now_iso()
                cur = self._conn.execute(
                    "INSERT INTO conversations (title, folder, favourite, archived, "
                    "summary, project, project_context, created_at, updated_at) "
                    "VALUES (?, '', 0, 0, '', '', '', ?, ?)",
                    (
                        "Earlier conversation",
                        str(orphan[0] or stamp),
                        str(orphan[1] or stamp),
                    ),
                )
                conversation_id = int(cur.lastrowid or 0)
                self._conn.execute(
                    "UPDATE messages SET conversation_id = ? WHERE conversation_id = 0",
                    (conversation_id,),
                )
            task_columns = self._table_columns("tasks")
            for name, definition in (
                ("recurrence", "TEXT NOT NULL DEFAULT ''"),
                ("tags", "TEXT NOT NULL DEFAULT ''"),
                ("parent_id", "INTEGER NOT NULL DEFAULT 0"),
                ("snoozed_until", "TEXT"),
            ):
                if name not in task_columns:
                    self._conn.execute(
                        f"ALTER TABLE tasks ADD COLUMN {name} {definition}"
                    )
            mail_columns = self._table_columns("mail")
            if "attachments" not in mail_columns:
                self._conn.execute(
                    "ALTER TABLE mail ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]'"
                )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_conversation "
                "ON messages(conversation_id, id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_id, done)"
            )
            self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        log.info("Migrated database to schema version %s", SCHEMA_VERSION)

    def _table_columns(self, table: str) -> set[str]:
        return {
            str(row[1])
            for row in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        }

    def _backup_before_migration(self) -> None:
        backup = self.db_path.with_name(f"{self.db_path.name}.pre-v{SCHEMA_VERSION}.bak")
        if backup.exists():
            return
        try:
            destination = sqlite3.connect(str(backup))
            try:
                self._conn.backup(destination)
            finally:
                destination.close()
            log.info("Saved database backup at %s", backup)
        except sqlite3.Error as exc:
            log.warning("Could not back up the database before migration: %s", exc)

    # --------------------------------------------------------------- helpers

    def _all(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            return [dict(row) for row in cur.fetchall()]

    def _one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None

    def _write(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(sql, tuple(params))
            return int(cur.lastrowid or 0)

    # ----------------------------------------------------------------- tasks

    def add_task(
        self,
        title: str,
        notes: str = "",
        due_at: str | None = None,
        priority: int = 1,
        recurrence: str = "",
        tags: str = "",
        parent_id: int = 0,
    ) -> int:
        return self._write(
            "INSERT INTO tasks (title, notes, due_at, priority, recurrence, tags, "
            "parent_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                title.strip(),
                notes.strip(),
                due_at,
                int(priority),
                self.clean_recurrence(recurrence),
                self.clean_tags(tags),
                max(0, int(parent_id or 0)),
                now_iso(),
            ),
        )

    @staticmethod
    def clean_tags(tags: str | list[str] | tuple[str, ...] | None) -> str:
        if isinstance(tags, str):
            parts = re.split(r"[,;]", tags)
        else:
            parts = list(tags or [])
        cleaned: list[str] = []
        seen: set[str] = set()
        for part in parts:
            value = re.sub(r"\s+", " ", str(part or "")).strip().lstrip("#")
            if not value or value.lower() in seen:
                continue
            seen.add(value.lower())
            cleaned.append(value[:32])
        return ", ".join(cleaned[:12])

    @staticmethod
    def clean_recurrence(recurrence: str | None) -> str:
        key = str(recurrence or "").strip().lower()
        return key if key in RECURRENCE_LABELS else ""

    def list_tasks(
        self,
        view: str = "all",
        limit: int = 200,
        tag: str = "",
        include_subtasks: bool = False,
    ) -> list[dict[str, Any]]:
        today = today_key()
        where = "done = 0"
        params: list[Any] = []
        if not include_subtasks:
            where += " AND parent_id = 0"
        if view == "today":
            where += " AND due_at IS NOT NULL AND substr(due_at, 1, 10) = ?"
            params.append(today)
        elif view == "upcoming":
            where += " AND due_at IS NOT NULL AND substr(due_at, 1, 10) > ?"
            params.append(today)
        elif view == "done":
            where = "done = 1"
            if not include_subtasks:
                where += " AND parent_id = 0"
        elif view == "overdue":
            where += " AND due_at IS NOT NULL AND due_at < ?"
            params.append(now_iso())
        if tag:
            needle = tag.strip().lower()
            if needle:
                where += " AND (',' || lower(tags) || ',') LIKE ?"
                params.append(f"%,{needle},%")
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

    def subtasks(self, parent_id: int, include_done: bool = True) -> list[dict[str, Any]]:
        clause = "" if include_done else " AND done = 0"
        return self._all(
            "SELECT * FROM tasks WHERE parent_id = ?" + clause + " "
            "ORDER BY done ASC, id ASC",
            (int(parent_id),),
        )

    def task_tags(self) -> list[str]:
        rows = self._all(
            "SELECT tags FROM tasks WHERE tags <> '' ORDER BY id DESC LIMIT 500"
        )
        counts: dict[str, tuple[int, str]] = {}
        for row in rows:
            for tag in str(row.get("tags") or "").split(","):
                value = tag.strip()
                if not value:
                    continue
                key = value.lower()
                count, label = counts.get(key, (0, value))
                counts[key] = (count + 1, label)
        return [
            label
            for _key, (_count, label) in sorted(
                counts.items(), key=lambda pair: (-pair[1][0], pair[0])
            )
        ]

    def find_tasks(self, query: str, include_done: bool = False) -> list[dict[str, Any]]:
        q = f"%{query.strip()}%"
        clause = "" if include_done else " AND done = 0"
        return self._all(
            f"SELECT * FROM tasks WHERE (title LIKE ? OR notes LIKE ? OR tags LIKE ?)"
            f"{clause} ORDER BY done ASC, due_at ASC LIMIT 20",
            (q, q, q),
        )

    def complete_task(self, task_id: int, done: bool = True) -> bool:
        completed, _next_task = self.complete_task_and_schedule(task_id, done)
        return completed

    def complete_task_and_schedule(
        self, task_id: int, done: bool = True
    ) -> tuple[bool, dict[str, Any] | None]:
        """Complete a task and create its next occurrence when recurring."""
        task = self.get_task(task_id)
        if task is None:
            return False, None
        if done and task.get("done"):
            # Completing an already completed task must not spawn another
            # occurrence. This makes repeated tool calls safe.
            return True, None
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tasks SET done = ?, completed_at = ? WHERE id = ?",
                (1 if done else 0, now_iso() if done else None, task_id),
            )
            self._conn.commit()
            if cur.rowcount <= 0:
                return False, None
        next_task = None
        if done and task.get("recurrence"):
            next_task = self._spawn_next_occurrence(task)
        return True, next_task

    def _spawn_next_occurrence(self, task: dict[str, Any]) -> dict[str, Any] | None:
        try:
            due = datetime.fromisoformat(str(task.get("due_at") or ""))
        except ValueError:
            due = datetime.now().replace(second=0, microsecond=0) + timedelta(days=1)
        following = next_recurrence(due, str(task.get("recurrence") or ""))
        if following is None:
            return None
        new_id = self.add_task(
            str(task.get("title") or "Task"),
            notes=str(task.get("notes") or ""),
            due_at=following.replace(second=0, microsecond=0).isoformat(),
            priority=int(task.get("priority", 1) or 1),
            recurrence=str(task.get("recurrence") or ""),
            tags=str(task.get("tags") or ""),
            parent_id=int(task.get("parent_id", 0) or 0),
        )
        return self.get_task(new_id)

    def update_task(self, task_id: int, **fields: Any) -> bool:
        allowed = {
            "title",
            "notes",
            "due_at",
            "priority",
            "done",
            "reminded",
            "recurrence",
            "tags",
            "parent_id",
            "snoozed_until",
        }
        clean = {k: v for k, v in fields.items() if k in allowed}
        if "tags" in clean:
            clean["tags"] = self.clean_tags(clean["tags"])
        if "recurrence" in clean:
            clean["recurrence"] = self.clean_recurrence(clean["recurrence"])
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

    def snooze_task(self, task_id: int, until: str) -> bool:
        """Silence one reminder until a later time; the task stays overdue."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tasks SET snoozed_until = ?, reminded = 0 WHERE id = ?",
                (until, int(task_id)),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_task(self, task_id: int) -> bool:
        with self._lock:
            self._conn.execute(
                "DELETE FROM tasks WHERE parent_id = ?", (int(task_id),)
            )
            cur = self._conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def due_reminders(self, now: str | None = None) -> list[dict[str, Any]]:
        stamp = now or now_iso()
        return self._all(
            "SELECT * FROM tasks WHERE done = 0 AND reminded = 0 "
            "AND due_at IS NOT NULL AND due_at <= ? "
            "AND (snoozed_until IS NULL OR snoozed_until <= ?) "
            "ORDER BY due_at ASC LIMIT 10",
            (stamp, stamp),
        )

    def missed_reminders(self, now: str | None = None) -> list[dict[str, Any]]:
        """Overdue reminders that were never shown, for a single recovery note."""
        stamp = now or now_iso()
        return self._all(
            "SELECT * FROM tasks WHERE done = 0 AND reminded = 0 "
            "AND due_at IS NOT NULL AND due_at < ? "
            "AND (snoozed_until IS NULL OR snoozed_until <= ?) "
            "ORDER BY due_at ASC LIMIT 25",
            (stamp, stamp),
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

    def update_event(self, event_id: int, **fields: Any) -> bool:
        allowed = {"title", "starts_at", "ends_at", "location", "notes", "notified"}
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return False
        assigns = ", ".join(f"{key} = ?" for key in clean)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE events SET {assigns} WHERE id = ?",
                (*clean.values(), int(event_id)),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def overlapping_events(
        self, starts_at: str, ends_at: str, exclude_id: int = 0
    ) -> list[dict[str, Any]]:
        """Events that share any time with the given window."""
        return self._all(
            "SELECT * FROM events WHERE id <> ? AND starts_at < ? "
            "AND COALESCE(ends_at, starts_at) > ? ORDER BY starts_at ASC",
            (int(exclude_id), ends_at, starts_at),
        )

    def missed_events(self, hours: int = 24, now: str | None = None) -> list[dict[str, Any]]:
        stamp = datetime.fromisoformat(now) if now else datetime.now()
        start = (stamp - timedelta(hours=max(1, int(hours)))).replace(microsecond=0)
        return self._all(
            "SELECT * FROM events WHERE notified = 0 AND starts_at < ? "
            "AND starts_at >= ? ORDER BY starts_at ASC LIMIT 20",
            (stamp.isoformat(), start.isoformat()),
        )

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

    def list_memories(self, limit: int = 500) -> list[dict[str, Any]]:
        """Every saved fact, for review; separate from prompt-size recall."""
        return self._all(
            "SELECT * FROM memories ORDER BY updated_at DESC, key ASC LIMIT ?",
            (max(1, int(limit)),),
        )

    def forget(self, key: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE key = ?", (key.strip().lower(),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def update_memory(self, old_key: str, key: str, value: str) -> None:
        """Change a fact's label and value in one transaction."""
        old = old_key.strip().lower()
        new = key.strip().lower()
        if not new or not value.strip():
            raise ValueError("A fact needs both a label and a value.")
        stamp = now_iso()
        with self._lock:
            if old and old != new:
                self._conn.execute("DELETE FROM memories WHERE key = ?", (old,))
            self._conn.execute(
                "INSERT INTO memories (key, value, created_at, updated_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                "value = excluded.value, updated_at = excluded.updated_at",
                (new, value.strip(), stamp, stamp),
            )
            self._conn.commit()

    def relevant_memories(
        self, query: str, limit: int = 8
    ) -> list[dict[str, Any]]:
        """Return only facts whose words overlap the current request.

        This keeps unrelated personal details out of a provider request. A
        request with no usable words retrieves nothing; the explicit ``recall``
        tool remains the way to ask for everything.
        """
        text = (query or "").strip().lower()
        tokens = {
            token
            for token in re.split(r"\W+", text)
            if len(token) >= 3
        }
        if not tokens:
            return []
        rows = self._all(
            "SELECT * FROM memories ORDER BY updated_at DESC, key ASC LIMIT 250"
        )
        scored: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            haystack = f"{row.get('key', '')} {row.get('value', '')}".lower()
            overlap = sum(1 for token in tokens if token in haystack)
            if overlap:
                scored.append((overlap, row))
        # Newest first inside the same relevance score, without a fake date.
        scored.sort(key=lambda pair: str(pair[1].get("updated_at", "")), reverse=True)
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [row for _score, row in scored[: max(1, limit)]]

    # ------------------------------------------------------------ conversations

    @staticmethod
    def _clean_title(text: str, fallback: str = "New conversation") -> str:
        title = re.sub(r"\s+", " ", str(text or "")).strip()
        # Titles are rendered as labels; strip the two rich-text delimiters so
        # a pasted message can never turn a heading into markup.
        title = title.replace("<", "‹").replace(">", "›")
        if not title:
            return fallback
        if len(title) > 64:
            title = title[:61].rstrip() + "…"
        return title

    def _ensure_active_conversation(self) -> int:
        if self._active_id:
            row = self._one(
                "SELECT id FROM conversations WHERE id = ?", (self._active_id,)
            )
            if row:
                return int(row["id"])
        row = self._one(
            "SELECT id FROM conversations WHERE archived = 0 "
            "ORDER BY updated_at DESC, id DESC LIMIT 1"
        )
        if row:
            self._active_id = int(row["id"])
            return self._active_id
        return self.create_conversation()

    def active_conversation_id(self) -> int:
        return self._ensure_active_conversation()

    def active_conversation(self) -> dict[str, Any]:
        conversation_id = self._ensure_active_conversation()
        return self.get_conversation(conversation_id) or {}

    def create_conversation(
        self,
        title: str = "New conversation",
        folder: str = "",
        project: str = "",
        project_context: str = "",
    ) -> int:
        stamp = now_iso()
        conversation_id = self._write(
            "INSERT INTO conversations (title, folder, favourite, archived, summary, "
            "project, project_context, created_at, updated_at) "
            "VALUES (?, ?, 0, 0, '', ?, ?, ?, ?)",
            (
                self._clean_title(title),
                folder.strip(),
                project.strip(),
                project_context.strip(),
                stamp,
                stamp,
            ),
        )
        self._active_id = conversation_id
        return conversation_id

    def set_active_conversation(self, conversation_id: int) -> bool:
        row = self._one(
            "SELECT id FROM conversations WHERE id = ?", (int(conversation_id),)
        )
        if row is None:
            return False
        self._active_id = int(row["id"])
        return True

    def get_conversation(self, conversation_id: int) -> dict[str, Any] | None:
        return self._one(
            "SELECT * FROM conversations WHERE id = ?", (int(conversation_id),)
        )

    def update_conversation(self, conversation_id: int, **fields: Any) -> bool:
        allowed = {
            "title",
            "folder",
            "favourite",
            "archived",
            "summary",
            "project",
            "project_context",
        }
        clean = {key: value for key, value in fields.items() if key in allowed}
        if not clean:
            return False
        if "title" in clean:
            clean["title"] = self._clean_title(str(clean["title"]))
        assigns = ", ".join(f"{key} = ?" for key in clean)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE conversations SET {assigns}, updated_at = ? WHERE id = ?",
                (*clean.values(), now_iso(), int(conversation_id)),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def list_conversations(
        self,
        include_archived: bool = False,
        folder: str | None = None,
        favourite: bool | None = None,
        limit: int = 100,
        *,
        projects_only: bool = False,
    ) -> list[dict[str, Any]]:
        where = ["1 = 1"]
        params: list[Any] = []
        if not include_archived:
            where.append("c.archived = 0")
        if projects_only:
            where.append("c.project <> ''")
        if folder is not None:
            where.append("c.folder = ?")
            params.append(folder)
        if favourite is not None:
            where.append("c.favourite = ?")
            params.append(1 if favourite else 0)
        params.append(max(1, int(limit)))
        return self._all(
            "SELECT c.*, "
            "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) "
            "AS message_count, "
            "EXISTS (SELECT 1 FROM artifacts a WHERE a.conversation_id = c.id) AS has_artifacts, "
            "(SELECT m.content FROM messages m WHERE m.conversation_id = c.id "
            "ORDER BY m.id DESC LIMIT 1) AS preview "
            "FROM conversations c WHERE "
            + " AND ".join(where)
            + " ORDER BY c.favourite DESC, c.updated_at DESC, c.id DESC LIMIT ?",
            params,
        )

    def conversation_folders(self) -> list[str]:
        rows = self._all(
            "SELECT DISTINCT folder FROM conversations WHERE folder != '' "
            "ORDER BY folder COLLATE NOCASE ASC"
        )
        return [str(row["folder"]) for row in rows]

    def search_conversations(
        self, query: str, limit: int = 30, *, projects_only: bool = False,
    ) -> list[dict[str, Any]]:
        text = (query or "").strip()
        if not text:
            return self.list_conversations(
                include_archived=True, limit=limit, projects_only=projects_only,
            )
        like = f"%{text}%"
        project_filter = "AND c.project <> '' " if projects_only else ""
        return self._all(
            "SELECT c.*, "
            "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) "
            "AS message_count, "
            "(SELECT m.content FROM messages m WHERE m.conversation_id = c.id "
            "AND m.content LIKE ? ORDER BY m.id DESC LIMIT 1) AS preview "
            "FROM conversations c WHERE (c.title LIKE ? OR c.project LIKE ? OR EXISTS ("
            "SELECT 1 FROM messages m WHERE m.conversation_id = c.id "
            "AND m.content LIKE ?)) "
            + project_filter
            + "ORDER BY c.updated_at DESC, c.id DESC LIMIT ?",
            (like, like, like, like, max(1, int(limit))),
        )

    def delete_conversation(self, conversation_id: int) -> bool:
        conversation_id = int(conversation_id)
        with self._lock:
            self._conn.execute(
                "DELETE FROM messages WHERE conversation_id = ?", (conversation_id,)
            )
            cur = self._conn.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )
            self._conn.commit()
        if cur.rowcount and self._active_id == conversation_id:
            self._active_id = 0
            self._ensure_active_conversation()
        return cur.rowcount > 0

    def clear_all_conversations(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM messages")
            self._conn.execute("DELETE FROM conversations")
            self._conn.commit()
        self._active_id = 0
        self._ensure_active_conversation()

    # -------------------------------------------------------------- artifacts

    def list_artifacts(self, conversation_id: int) -> list[dict[str, Any]]:
        return self._all(
            "SELECT id, title, format, updated_at FROM artifacts "
            "WHERE conversation_id = ? ORDER BY updated_at DESC, id DESC",
            (conversation_id,),
        )

    def get_artifact(self, conversation_id: int, artifact_id: int) -> dict[str, Any] | None:
        return self._one(
            "SELECT * FROM artifacts WHERE conversation_id = ? AND id = ?",
            (conversation_id, artifact_id),
        )

    def create_artifact(self, conversation_id: int, title: str, format_name: str, content: str) -> int:
        stamp = now_iso()
        with self._lock, self._conn:
            result = self._conn.execute(
                "INSERT INTO artifacts (conversation_id, title, format, content, updated_at) "
                "SELECT id, ?, ?, ?, ? FROM conversations WHERE id = ?",
                (title, format_name, content, stamp, conversation_id),
            )
            if not result.rowcount:
                return 0
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (stamp, conversation_id),
            )
            return int(result.lastrowid)

    def update_artifact(
        self, conversation_id: int, artifact_id: int, title: str, format_name: str, content: str,
    ) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute(
                "UPDATE artifacts SET title = ?, format = ?, content = ?, updated_at = ? "
                "WHERE conversation_id = ? AND id = ?",
                (title, format_name, content, now_iso(), conversation_id, artifact_id),
            )
            return result.rowcount > 0

    def delete_artifact(self, conversation_id: int, artifact_id: int) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute(
                "DELETE FROM artifacts WHERE conversation_id = ? AND id = ?",
                (conversation_id, artifact_id),
            )
            return result.rowcount > 0

    def start_reviewed_draft(self, conversation_id: int, goal: str) -> int:
        with self._lock, self._conn:
            result = self._conn.execute(
                "INSERT OR REPLACE INTO reviewed_drafts (conversation_id, goal) "
                "SELECT id, ? FROM conversations WHERE id = ?",
                (goal, conversation_id),
            )
            return int(result.lastrowid) if result.rowcount else 0

    def get_reviewed_draft(self, conversation_id: int) -> dict[str, Any] | None:
        row = self._one(
            "SELECT * FROM reviewed_drafts WHERE conversation_id = ?",
            (conversation_id,),
        )
        if row is not None:
            row["steps"] = json.loads(row["steps"])
        return row

    def checkpoint_reviewed_draft(self, draft_id: int, steps: list[dict[str, str]]) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute(
                "UPDATE reviewed_drafts SET steps = ? WHERE id = ?",
                (json.dumps(steps, ensure_ascii=False), draft_id),
            )
            return result.rowcount > 0

    def start_website_build(self, conversation_id: int, goal: str) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute(
                "INSERT OR IGNORE INTO website_builds (conversation_id, goal) "
                "SELECT id, ? FROM conversations WHERE id = ?",
                (goal, conversation_id),
            )
            return result.rowcount > 0

    def get_website_build(self, conversation_id: int) -> dict[str, Any] | None:
        row = self._one("SELECT * FROM website_builds WHERE conversation_id = ?", (conversation_id,))
        if row is not None:
            row["state"] = json.loads(row["state"])
        return row

    def checkpoint_website_build(self, build_id: int, revision: int, state: dict[str, Any]) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute(
                "UPDATE website_builds SET state = ?, revision = revision + 1 "
                "WHERE id = ? AND revision = ?",
                (json.dumps(state, ensure_ascii=False), build_id, revision),
            )
            return result.rowcount > 0

    # ------------------------------------------------------------------- jobs

    def start_job(self, conversation_id: int, kind: str, goal: str) -> int:
        """Create a resumable job owned by an existing saved conversation."""
        stamp = now_iso()
        with self._lock, self._conn:
            result = self._conn.execute(
                "INSERT INTO jobs "
                "(conversation_id, kind, goal, status, state, revision, created_at, updated_at) "
                "SELECT id, ?, ?, 'active', '{}', 0, ?, ? FROM conversations WHERE id = ?",
                (kind, goal, stamp, stamp, conversation_id),
            )
            return int(result.lastrowid) if result.rowcount else 0

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        row = self._one("SELECT * FROM jobs WHERE id = ?", (job_id,))
        if row is not None:
            try:
                row["state"] = json.loads(row["state"])
            except (TypeError, ValueError):
                row["state"] = {}
        return row

    def latest_job(
        self,
        conversation_id: int,
        kind: str,
        statuses: tuple[str, ...] = ("active", "paused"),
    ) -> dict[str, Any] | None:
        """The newest unfinished job of one kind in a conversation."""
        if not statuses:
            return None
        placeholders = ", ".join("?" for _ in statuses)
        row = self._one(
            "SELECT * FROM jobs WHERE conversation_id = ? AND kind = ? "
            f"AND status IN ({placeholders}) ORDER BY created_at DESC, id DESC LIMIT 1",
            (conversation_id, kind, *statuses),
        )
        if row is not None:
            try:
                row["state"] = json.loads(row["state"])
            except (TypeError, ValueError):
                row["state"] = {}
        return row

    def list_jobs(self, conversation_id: int, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT * FROM jobs WHERE conversation_id = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (conversation_id, max(1, min(100, int(limit)))),
        )
        for row in rows:
            try:
                row["state"] = json.loads(row["state"])
            except (TypeError, ValueError):
                row["state"] = {}
        return rows

    def checkpoint_job(
        self,
        job_id: int,
        revision: int,
        state: dict[str, Any],
        status: str = "active",
    ) -> bool:
        """Save a job only if no other worker changed it since it was read."""
        payload = json.dumps(state, ensure_ascii=False)
        with self._lock, self._conn:
            result = self._conn.execute(
                "UPDATE jobs SET state = ?, revision = revision + 1, status = ?, "
                "updated_at = ? WHERE id = ? AND revision = ?",
                (payload, status, now_iso(), job_id, revision),
            )
            return result.rowcount > 0

    def set_job_status(self, job_id: int, status: str) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (status, now_iso(), job_id),
            )
            return result.rowcount > 0

    def delete_job(self, job_id: int) -> bool:
        with self._lock, self._conn:
            result = self._conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            return result.rowcount > 0

    # --------------------------------------------------------------- messages

    def add_message(
        self, role: str, content: str, conversation_id: int | None = None
    ) -> int:
        conversation_id = int(
            conversation_id or self._ensure_active_conversation()
        )
        stamp = now_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, ?, ?, ?)",
                (conversation_id, role, content, stamp),
            )
            message_id = int(cur.lastrowid or 0)
            row = self._conn.execute(
                "SELECT title FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            title = str(row["title"]) if row else ""
            update_title = role == "user" and title in (
                "",
                "New conversation",
                "New chat",
            )
            if update_title:
                title = self._clean_title(content)
            self._conn.execute(
                "UPDATE conversations SET updated_at = ?, title = ? WHERE id = ?",
                (stamp, title, conversation_id),
            )
            self._conn.commit()
        return message_id

    def get_message(self, message_id: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM messages WHERE id = ?", (int(message_id),))

    def conversation_messages(
        self, conversation_id: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        conversation_id = int(
            conversation_id or self._ensure_active_conversation()
        )
        if limit is not None and limit > 0:
            rows = self._all(
                "SELECT * FROM messages WHERE conversation_id = ? "
                "ORDER BY id DESC LIMIT ?",
                (conversation_id, int(limit)),
            )
            return list(reversed(rows))
        return self._all(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        )

    def recent_messages(
        self, limit: int = 30, conversation_id: int | None = None
    ) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT * FROM messages WHERE conversation_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (
                int(conversation_id or self._ensure_active_conversation()),
                max(1, int(limit)),
            ),
        )
        return list(reversed(rows))

    def clear_messages(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM messages")
            self._conn.execute("DELETE FROM reviewed_drafts")
            self._conn.execute("DELETE FROM website_builds")
            self._conn.execute("UPDATE conversations SET summary = ''")
            self._conn.commit()

    def delete_last_assistant(self, conversation_id: int | None = None) -> None:
        """Remove the newest answer so it can be regenerated, not repeated."""
        conversation_id = int(
            conversation_id or self._ensure_active_conversation()
        )
        self._write(
            "DELETE FROM messages WHERE id = ("
            "SELECT MAX(id) FROM messages WHERE role = 'assistant' "
            "AND conversation_id = ?)",
            (conversation_id,),
        )

    def edit_message_and_truncate(self, message_id: int, content: str) -> bool:
        """Edit a message and remove the answers that came after it.

        Branching keeps the old conversation; this is the in-place variant used
        after the interface has explained and confirmed what will be replaced.
        """
        row = self._one("SELECT * FROM messages WHERE id = ?", (int(message_id),))
        if row is None:
            return False
        conversation_id = int(row["conversation_id"])
        with self._lock:
            self._conn.execute(
                "UPDATE messages SET content = ? WHERE id = ?",
                (content, int(message_id)),
            )
            self._conn.execute(
                "DELETE FROM messages WHERE conversation_id = ? AND id > ?",
                (conversation_id, int(message_id)),
            )
            self._conn.execute(
                "UPDATE conversations SET summary = '', updated_at = ? WHERE id = ?",
                (now_iso(), conversation_id),
            )
            self._conn.commit()
        return True

    def branch_conversation(
        self,
        conversation_id: int,
        up_to_message_id: int,
        title: str | None = None,
    ) -> int:
        source = self.get_conversation(conversation_id)
        if source is None:
            raise ValueError("That conversation no longer exists.")
        rows = self._all(
            "SELECT * FROM messages WHERE conversation_id = ? AND id <= ? "
            "ORDER BY id ASC",
            (int(conversation_id), int(up_to_message_id)),
        )
        base = str(source.get("title") or "Conversation")
        branch_title = self._clean_title(
            title or f"{base} · branch",
            fallback="Branch",
        )
        new_id = self.create_conversation(
            branch_title,
            folder=str(source.get("folder") or ""),
            project=str(source.get("project") or ""),
            project_context=str(source.get("project_context") or ""),
        )
        with self._lock:
            for row in rows:
                self._conn.execute(
                    "INSERT INTO messages (conversation_id, role, content, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        new_id,
                        row["role"],
                        row["content"],
                        row["created_at"],
                    ),
                )
            self._conn.commit()
        if rows:
            self.update_conversation(new_id, title=branch_title)
        return new_id

    def set_conversation_summary(self, conversation_id: int, summary: str) -> None:
        self.update_conversation(
            conversation_id,
            summary=str(summary or "").strip(),
        )

    def conversation_markdown(self, conversation_id: int) -> str:
        conversation = self.get_conversation(conversation_id)
        if conversation is None:
            raise ValueError("That conversation no longer exists.")
        rows = self.conversation_messages(conversation_id)
        lines = [f"# {conversation.get('title') or 'Conversation'}", ""]
        lines.append(
            f"_Exported from Snugger on {datetime.now().strftime('%Y-%m-%d %H:%M')}._"
        )
        meta = []
        if conversation.get("folder"):
            meta.append(f"Folder: {conversation['folder']}")
        if conversation.get("project"):
            meta.append(f"Project: {conversation['project']}")
        if meta:
            lines.append("")
            lines.append(" · ".join(meta))
        if conversation.get("summary"):
            lines.extend(["", "## Summary", "", str(conversation["summary"]).strip()])
        for row in rows:
            role = "You" if row["role"] == "user" else "Snugger"
            stamp = str(row.get("created_at", ""))[:16].replace("T", " ")
            lines.extend(["", "---", "", f"**{role}** · {stamp}", "", str(row["content"])])
        lines.append("")
        return "\n".join(lines)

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
        attachments: str | list[dict[str, Any]] | None = None,
    ) -> None:
        if isinstance(attachments, list):
            payload = json.dumps(attachments, ensure_ascii=False)
        else:
            payload = str(attachments or "[]")
        self._write(
            "INSERT INTO mail (folder, uid, sender, subject, received_at, snippet, "
            "body, seen, attachments) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(folder, uid) DO UPDATE SET sender = excluded.sender, "
            "subject = excluded.subject, received_at = excluded.received_at, "
            "snippet = excluded.snippet, body = excluded.body, "
            "attachments = excluded.attachments",
            (
                folder,
                str(uid),
                sender,
                subject,
                received_at,
                snippet,
                body,
                1 if seen else 0,
                payload,
            ),
        )

    def list_mail(self, limit: int = 40) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM mail ORDER BY received_at DESC LIMIT ?", (limit,)
        )

    def search_mail(self, query: str, limit: int = 80) -> list[dict[str, Any]]:
        text = (query or "").strip()
        if not text:
            return self.list_mail(limit)
        q = f"%{text}%"
        return self._all(
            "SELECT * FROM mail WHERE sender LIKE ? OR subject LIKE ? "
            "OR snippet LIKE ? OR body LIKE ? ORDER BY received_at DESC LIMIT ?",
            (q, q, q, q, max(1, int(limit))),
        )

    @staticmethod
    def mail_thread_key(subject: str) -> str:
        text = re.sub(r"^\s*((re|fwd|fw)\s*:\s*)+", "", str(subject or ""), flags=re.I)
        return re.sub(r"\s+", " ", text).strip().lower()

    def mail_threads(
        self, limit: int = 60, query: str = "", include_seen: bool = True
    ) -> list[dict[str, Any]]:
        rows = self.search_mail(query, 500) if query else self.list_mail(500)
        if not include_seen:
            rows = [row for row in rows if not row.get("seen")]
        threads: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = self.mail_thread_key(str(row.get("subject") or ""))
            thread = threads.get(key)
            if thread is None:
                threads[key] = {
                    **row,
                    "thread_key": key,
                    "thread_count": 1,
                    "thread_unread": 0 if row.get("seen") else 1,
                }
            else:
                thread["thread_count"] += 1
                if not row.get("seen"):
                    thread["thread_unread"] += 1
        ordered = sorted(
            threads.values(),
            key=lambda row: str(row.get("received_at") or ""),
            reverse=True,
        )
        return ordered[: max(1, int(limit))]

    def thread_messages(
        self, thread_key: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT * FROM mail ORDER BY received_at ASC LIMIT 500"
        )
        return [
            row
            for row in rows
            if self.mail_thread_key(str(row.get("subject") or "")) == thread_key
        ][-max(1, int(limit)):]

    def get_mail(self, mail_id: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM mail WHERE id = ?", (mail_id,))

    def mail_attachments(self, mail_id: int) -> list[dict[str, Any]]:
        row = self.get_mail(mail_id)
        if not row:
            return []
        try:
            value = json.loads(str(row.get("attachments") or "[]"))
        except (TypeError, ValueError):
            return []
        return [item for item in value if isinstance(item, dict)]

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

    def delete_draft(self, draft_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM drafts WHERE id = ?", (int(draft_id),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    # -------------------------------------------------------------- documents

    def replace_document(
        self,
        path: str,
        title: str,
        suffix: str,
        pages: int,
        size: int,
        modified_at: str,
        chunks: list[dict[str, Any]],
    ) -> int:
        """Index one document atomically, replacing any earlier copy."""
        stamp = now_iso()
        original_path = str(path)
        canonical_path = self._document_path(original_path)
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM documents WHERE path IN (?, ?) "
                "ORDER BY (path = ?) DESC LIMIT 1",
                (canonical_path, original_path, canonical_path),
            ).fetchone()
            if row:
                document_id = int(row[0])
                self._conn.execute(
                    "UPDATE documents SET path = ?, title = ?, suffix = ?, pages = ?, "
                    "size = ?, modified_at = ?, indexed_at = ? WHERE id = ?",
                    (canonical_path, title, suffix, int(pages), int(size), modified_at, stamp, document_id),
                )
                self._conn.execute(
                    "DELETE FROM document_chunks WHERE document_id = ?",
                    (document_id,),
                )
            else:
                cur = self._conn.execute(
                    "INSERT INTO documents (path, title, suffix, pages, size, "
                    "modified_at, indexed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (canonical_path, title, suffix, int(pages), int(size), modified_at, stamp),
                )
                document_id = int(cur.lastrowid or 0)
            self._conn.executemany(
                "INSERT INTO document_chunks (document_id, page, heading, content) "
                "VALUES (?, ?, ?, ?)",
                [
                    (
                        document_id,
                        int(chunk.get("page", 1) or 1),
                        str(chunk.get("heading") or ""),
                        str(chunk.get("content") or ""),
                    )
                    for chunk in chunks
                    if str(chunk.get("content") or "").strip()
                ],
            )
            return document_id

    def list_documents(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._all(
            "SELECT d.*, (SELECT COUNT(*) FROM document_chunks c "
            "WHERE c.document_id = d.id) AS chunk_count "
            "FROM documents d ORDER BY d.indexed_at DESC LIMIT ?",
            (max(1, int(limit)),),
        )

    def get_document(self, document_id: int) -> dict[str, Any] | None:
        return self._one(
            "SELECT * FROM documents WHERE id = ?", (int(document_id),)
        )

    def get_document_by_path(self, path: str) -> dict[str, Any] | None:
        original_path = str(path)
        canonical_path = self._document_path(original_path)
        return self._one(
            "SELECT * FROM documents WHERE path IN (?, ?) "
            "ORDER BY (path = ?) DESC LIMIT 1",
            (canonical_path, original_path, canonical_path),
        )

    @staticmethod
    def _document_path(path: str) -> str:
        try:
            return str(Path(path).resolve())
        except (OSError, RuntimeError):
            return path

    def document_chunks(self, document_id: int) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM document_chunks WHERE document_id = ? "
            "ORDER BY page ASC, id ASC",
            (int(document_id),),
        )

    def delete_document(self, document_id: int) -> bool:
        with self._lock:
            self._conn.execute(
                "DELETE FROM document_chunks WHERE document_id = ?",
                (int(document_id),),
            )
            cur = self._conn.execute(
                "DELETE FROM documents WHERE id = ?", (int(document_id),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def search_documents(
        self, query: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        """Find indexed pages by words. Returns the page and a short excerpt."""
        text = (query or "").strip()
        tokens = [token for token in re.split(r"\W+", text.lower()) if len(token) >= 2]
        if not tokens:
            return []
        clauses = " OR ".join(
            "(lower(c.content) LIKE ? OR lower(c.heading) LIKE ? OR lower(d.title) LIKE ?)"
            for _token in tokens[:8]
        )
        params: list[str] = []
        for token in tokens[:8]:
            needle = f"%{token}%"
            params.extend((needle, needle, needle))
        rows = self._all(
            "SELECT c.id, c.document_id, c.page, c.heading, c.content, "
            "d.title, d.path, d.suffix FROM document_chunks c "
            "JOIN documents d ON d.id = c.document_id "
            f"WHERE {clauses} ORDER BY d.indexed_at DESC, c.page ASC LIMIT 500",
            params,
        )
        scored: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            haystack = (
                f"{row.get('title', '')} {row.get('heading', '')} "
                f"{row.get('content', '')}"
            ).lower()
            score = sum(1 for token in tokens if token in haystack)
            if not score:
                continue
            content = re.sub(r"\s+", " ", str(row.get("content") or ""))
            position = content.lower().find(tokens[0])
            if position < 0:
                position = 0
            start = max(0, position - 70)
            snippet = content[start : start + 220]
            if start:
                snippet = "…" + snippet
            if start + 220 < len(content):
                snippet += "…"
            scored.append(
                (
                    score,
                    {
                        "document_id": int(row["document_id"]),
                        "title": str(row.get("title") or ""),
                        "path": str(row.get("path") or ""),
                        "suffix": str(row.get("suffix") or ""),
                        "page": int(row.get("page", 1) or 1),
                        "heading": str(row.get("heading") or ""),
                        "snippet": snippet,
                        "score": score,
                    },
                )
            )
        scored.sort(key=lambda pair: (-pair[0], pair[1]["title"].lower()))
        return [row for _score, row in scored[: max(1, int(limit))]]

    # --------------------------------------------------------------- activity

    def briefing_schedule(self) -> dict[str, Any] | None:
        return self._one("SELECT clock, repeat, next_at, last_at FROM daily_briefing WHERE id = 1")

    def save_briefing_schedule(self, clock: str, repeat: str, next_at: str | None) -> None:
        self._write(
            "INSERT INTO daily_briefing (id, clock, repeat, next_at) VALUES (1, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET clock=excluded.clock, repeat=excluded.repeat, "
            "next_at=excluded.next_at",
            (clock, repeat, next_at),
        )

    def delete_briefing_schedule(self) -> None:
        self._write("DELETE FROM daily_briefing WHERE id = 1")

    def claim_briefing(
        self, expected_at: str, next_at: str | None, run_at: str, repeat: str,
    ) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE daily_briefing SET next_at = ?, last_at = ? "
                "WHERE id = 1 AND next_at = ? AND repeat = ?",
                (next_at, run_at, expected_at, repeat),
            )
            return cursor.rowcount == 1

    def briefing_counts(self, day: str) -> tuple[int, int]:
        result = self._one(
            "SELECT (SELECT COUNT(*) FROM tasks WHERE done = 0 AND due_at IS NOT NULL "
            "AND due_at < date(?, '+1 day')) AS tasks, "
            "(SELECT COUNT(*) FROM events WHERE starts_at >= ? "
            "AND starts_at < date(?, '+1 day')) AS events",
            (day, day, day),
        )
        return int(result["tasks"]), int(result["events"])

    def log_activity(self, kind: str, detail: str, risk: str = "safe") -> None:
        self._write(
            "INSERT INTO activity (kind, detail, risk, created_at) VALUES (?, ?, ?, ?)",
            (kind, detail, risk, now_iso()),
        )

    def recent_activity(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)
        )

    def clear_activity(self) -> None:
        self._write("DELETE FROM activity")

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
