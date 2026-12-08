"""One search box for the whole laptop, with the web as the last resort.

This is deliberately not a crawler. It looks at Snugger's own tasks, events,
notes, cached mail and recent files, plus every screen and action, and only
suggests the web when the local answer is not there.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .media import MediaItem, kind_for, recent_media
from .store import Store

PAGE_ENTRIES = (
    (
        "home",
        "Home",
        "Today, the laptop at a glance, and what is next",
        "home",
        "home today dashboard overview",
    ),
    (
        "chat",
        "Conversation",
        "Talk to Snugger, ask a question, or start a task",
        "chat",
        "chat ask talk conversation assistant",
    ),
    (
        "tasks",
        "Tasks",
        "Reminders and things to do",
        "tasks",
        "tasks to do reminder checklist",
    ),
    (
        "mail",
        "Inbox",
        "Read and draft email",
        "mail",
        "mail email inbox messages",
    ),
    (
        "calendar",
        "Calendar",
        "Events and the month view",
        "calendar",
        "calendar events schedule agenda",
    ),
    (
        "files",
        "Files and media",
        "Photos, videos, documents and sharing",
        "folder",
        "files photos videos pictures media documents share",
    ),
    (
        "activity",
        "Activity",
        "Background services and the local tool-call log",
        "activity",
        "activity log status background services tools audit",
    ),
    (
        "settings",
        "Settings",
        "Voice, AI providers, mail, permissions and privacy",
        "settings",
        "settings preferences config api key voice permissions",
    ),
)

ACTION_ENTRIES = (
    ("new_task", "New task", "Add a reminder or something to do", "plus", "new task reminder add"),
    ("new_event", "New event", "Put something on the calendar", "plus", "new event calendar add"),
    ("check_inbox", "Check inbox", "Fetch the latest mail", "mail", "check inbox email fetch"),
    ("talk", "Talk to Snugger", "Start listening with the microphone", "mic", "talk voice listen microphone"),
    ("share_file", "Share a file", "Copy, save or open a file to hand over", "share", "share file send copy"),
    ("index_document", "Index a document", "Add a PDF, Office file or image to local search", "file", "index document search pdf word local"),
    ("organise_file", "Organise a file", "Move a file into Documents\\Snugger\\Organised", "folder", "organise move file folder tidy"),
    ("open_downloads", "Open Downloads", "Show the Downloads folder", "folder", "downloads folder open"),
    ("open_documents", "Open Documents", "Show the Documents folder", "folder", "documents folder open"),
    ("open_pictures", "Open Pictures", "Show the Pictures folder", "photo", "pictures photos folder open"),
    ("open_videos", "Open Videos", "Show the Videos folder", "video", "videos folder open"),
    ("providers", "AI providers and keys", "Connect Gemini, ChatGPT, Claude, xAI, DeepSeek, Mistral, Groq or a local model", "sparkle", "ai providers keys settings gemini chatgpt claude openrouter xai deepseek mistral groq ollama"),
)

CATEGORY_ORDER = {
    "Page": 0,
    "Action": 1,
    "Conversation": 2,
    "Task": 3,
    "Calendar": 4,
    "Inbox": 5,
    "Note": 6,
    "Document": 7,
    "File": 8,
    "Web": 9,
}


@dataclass(frozen=True)
class SearchHit:
    title: str
    subtitle: str
    category: str
    icon: str
    action: str
    payload: str = ""
    score: int = 0


def _score(query: str, title: str, subtitle: str, keywords: str = "") -> int:
    query = query.strip().lower()
    if not query:
        return 0
    title_l = title.lower()
    haystack = f"{title_l} {subtitle.lower()} {keywords.lower()}"
    if title_l == query:
        return 220
    if title_l.startswith(query):
        return 180
    if query in title_l:
        return 140
    tokens = [token for token in re.split(r"\W+", query) if token]
    if tokens and all(token in title_l for token in tokens):
        return 115
    if tokens and all(token in haystack for token in tokens):
        return 75
    if tokens and any(token in title_l for token in tokens):
        return 45
    if len(query) >= 3 and query in haystack:
        return 35
    return 0


class SearchEngine:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._files: list[MediaItem] = []
        self._files_at = 0.0
        self._files_loading = False
        self._lock = threading.Lock()
        self.on_files_changed = None

    # --------------------------------------------------------------------- files

    def refresh_files(self, force: bool = False) -> None:
        if self._files_loading:
            return
        if not force and time.monotonic() - self._files_at < 90:
            return
        self._files_loading = True
        thread = threading.Thread(target=self._load_files, name="snugger-search-files", daemon=True)
        thread.start()

    def _load_files(self) -> None:
        try:
            items = recent_media("all", 320, max_depth=3, max_folders=500)
        except Exception:
            items = []
        with self._lock:
            self._files = items
            self._files_at = time.monotonic()
            self._files_loading = False
        callback = self.on_files_changed
        if callable(callback):
            try:
                callback()
            except Exception:
                pass

    def set_files(self, items: list[MediaItem]) -> None:
        """Used by tests and by a page that already scanned the folders."""
        with self._lock:
            self._files = list(items)
            self._files_at = time.monotonic()

    def files(self) -> list[MediaItem]:
        with self._lock:
            return list(self._files)

    # -------------------------------------------------------------------- search

    def search(self, query: str, limit: int = 36) -> list[SearchHit]:
        query = (query or "").strip()
        hits: list[SearchHit] = []

        for key, title, subtitle, icon, keywords in PAGE_ENTRIES:
            score = _score(query, title, subtitle, keywords) if query else 30
            if score or not query:
                hits.append(
                    SearchHit(title, subtitle, "Page", icon, "page", key, score)
                )

        for action, title, subtitle, icon, keywords in ACTION_ENTRIES:
            score = _score(query, title, subtitle, keywords) if query else 10
            if score or not query:
                hits.append(
                    SearchHit(title, subtitle, "Action", icon, "action", action, score)
                )

        if query:
            hits.extend(self._conversation_hits(query))
            hits.extend(self._task_hits(query))
            hits.extend(self._event_hits(query))
            hits.extend(self._note_hits(query))
            hits.extend(self._mail_hits(query))
            hits.extend(self._file_hits(query))
            hits.extend(self._document_hits(query))
            web_score = 20 if len(query) >= 2 else 0
            if web_score:
                hits.append(
                    SearchHit(
                        f"Ask Snugger about “{query}”",
                        "Use the assistant and web search, and get a short answer",
                        "Web",
                        "sparkle",
                        "ask",
                        query,
                        web_score,
                    )
                )
                hits.append(
                    SearchHit(
                        f"Search the web for “{query}”",
                        "Open a private web search in your browser",
                        "Web",
                        "search",
                        "browser",
                        query,
                        5,
                    )
                )
        else:
            for conversation in self.store.list_conversations(limit=6):
                if int(conversation.get("message_count", 0) or 0) == 0:
                    continue
                hits.append(
                    SearchHit(
                        str(conversation.get("title") or "Conversation"),
                        self._conversation_subtitle(conversation),
                        "Conversation",
                        "chat",
                        "conversation",
                        str(conversation["id"]),
                        24,
                    )
                )
            for task in self.store.list_tasks("today", 6):
                hits.append(
                    SearchHit(
                        task["title"],
                        self._task_subtitle(task),
                        "Task",
                        "tasks",
                        "task",
                        str(task["id"]),
                        25,
                    )
                )

        hits.sort(
            key=lambda hit: (
                -hit.score,
                CATEGORY_ORDER.get(hit.category, 20),
                hit.title.lower(),
            )
        )
        seen: set[tuple[str, str]] = set()
        unique: list[SearchHit] = []
        for hit in hits:
            key = (hit.category, hit.title.lower())
            if key in seen:
                continue
            seen.add(key)
            unique.append(hit)
            if len(unique) >= max(1, limit):
                break
        return unique

    # ------------------------------------------------------------------- sources

    @staticmethod
    def _conversation_subtitle(conversation: dict[str, Any]) -> str:
        count = int(conversation.get("message_count", 0) or 0)
        bits = [f"{count} message{'s' if count != 1 else ''}"]
        if conversation.get("folder"):
            bits.append(str(conversation["folder"]))
        if conversation.get("project"):
            bits.append(str(conversation["project"]))
        stamp = str(conversation.get("updated_at") or "")[:16].replace("T", " ")
        if stamp:
            bits.append(stamp)
        preview = re.sub(
            r"\s+", " ", str(conversation.get("preview") or "")
        ).strip()
        if preview:
            bits.append(preview[:90])
        return " · ".join(bits)

    def _conversation_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        for conversation in self.store.search_conversations(query, 25):
            title = str(conversation.get("title") or "Conversation")
            subtitle = self._conversation_subtitle(conversation)
            score = _score(query, title, subtitle) or 30
            rows.append(
                SearchHit(
                    title,
                    subtitle,
                    "Conversation",
                    "chat",
                    "conversation",
                    str(conversation["id"]),
                    score,
                )
            )
        return rows

    @staticmethod
    def _task_subtitle(task: dict[str, Any]) -> str:
        bits = ["Done" if task.get("done") else "Open"]
        if task.get("due_at"):
            bits.append(str(task["due_at"])[:16].replace("T", " "))
        if task.get("notes"):
            bits.append(str(task["notes"])[:70])
        return " · ".join(bits)

    def _task_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        for task in self.store.list_tasks("all", 250):
            score = _score(query, task["title"], self._task_subtitle(task))
            if score:
                rows.append(
                    SearchHit(
                        task["title"],
                        self._task_subtitle(task),
                        "Task",
                        "tasks",
                        "task",
                        str(task["id"]),
                        score,
                    )
                )
        return rows

    def _event_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        for event in self.store.upcoming_events(120):
            subtitle = str(event.get("starts_at") or "")[:16].replace("T", " ")
            if event.get("location"):
                subtitle += f" · {event['location']}"
            score = _score(query, event["title"], subtitle)
            if score:
                rows.append(
                    SearchHit(
                        event["title"],
                        subtitle,
                        "Calendar",
                        "calendar",
                        "event",
                        str(event["id"]),
                        score,
                    )
                )
        return rows

    def _note_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        for note in self.store.list_notes(80):
            body = str(note.get("body") or "")
            score = _score(query, note["title"], body[:160])
            if score:
                rows.append(
                    SearchHit(
                        note["title"],
                        body[:100].replace("\n", " "),
                        "Note",
                        "edit",
                        "note",
                        str(note["id"]),
                        score,
                    )
                )
        return rows

    def _mail_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        # Search the cached body and subject, not only the newest messages.
        for message in self.store.search_mail(query, 80):
            subtitle = f"{message.get('sender', '')} · {message.get('subject', '')}"
            score = _score(query, str(message.get("subject") or ""), subtitle) or 30
            rows.append(
                SearchHit(
                    str(message.get("subject") or "(no subject)"),
                    subtitle,
                    "Inbox",
                    "mail",
                    "mail",
                    str(message["id"]),
                    score,
                )
            )
        return rows

    def _file_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        for item in self.files():
            score = _score(query, item.name, str(item.path.parent))
            if score:
                icon = "photo" if item.kind == "photo" else "video" if item.kind == "video" else "file"
                rows.append(
                    SearchHit(
                        item.name,
                        f"{item.size_label} · {item.modified_label} · {item.path.parent}",
                        "File",
                        icon,
                        "file",
                        str(item.path),
                        score,
                    )
                )
        return rows

    def _document_hits(self, query: str) -> list[SearchHit]:
        rows: list[SearchHit] = []
        for hit in self.store.search_documents(query, 8):
            title = f"{hit['title']} — page {hit['page']}"
            subtitle = str(hit.get("snippet") or "").replace("\n", " ")
            score = _score(query, hit["title"], subtitle) or 25
            rows.append(
                SearchHit(
                    title,
                    subtitle,
                    "Document",
                    "file",
                    "document",
                    f"{hit['document_id']}:{hit['page']}",
                    score,
                )
            )
        return rows


def text_recipe(hit: SearchHit) -> str:
    """A safe chat prompt for a search hit that is not a direct action."""
    if hit.category == "Task":
        return (
            f"Look at the task “{hit.title}” and help me plan the next step. "
            "Do not mark it done without asking me."
        )
    if hit.category == "Calendar":
        return f"Tell me what I need to know about the event “{hit.title}”."
    if hit.category == "Inbox":
        return f"Summarise the email “{hit.title}” and what I need to do about it."
    if hit.category == "Document":
        return (
            f"Open the indexed document “{hit.title}” and explain the page, with "
            "the important details and any action it suggests."
        )
    if hit.category == "File":
        return f"Read the file {hit.payload} and summarise the important parts."
    return hit.payload or hit.title
