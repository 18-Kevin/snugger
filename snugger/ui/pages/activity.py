"""Activity: what Snugger is doing now and what it has done.

Background services are already threaded; this page makes them visible. The
audit rows come from the same local activity log shown in Settings, so there is
one history to reason about rather than a second store.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .. import icons
from ..theme import PALETTE
from ..utils import clear_layout, scroll_page
from ..widgets import Card, ConfirmDialog, PageHeader, PillButton

_KIND_ICONS = {
    "task": "tasks",
    "calendar": "calendar",
    "mail": "mail",
    "memory": "sparkle",
    "privacy": "lock",
    "tool": "activity",
    "file": "file",
}

_KIND_LABELS = {
    "tool": "Tools",
    "task": "Tasks",
    "calendar": "Calendar",
    "mail": "Mail",
    "memory": "Memory",
    "privacy": "Privacy",
    "file": "Files",
}

_RISK_COLOURS = {
    "blocked": "danger",
    "denied": "danger",
    "failed": "danger",
    "invalid": "danger",
    "cancelled": "gold",
    "duplicate": "gold",
    "confirmed": "sage",
    "ok": "sage",
    "allowed": "sage",
}


class ActivityPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._rows: list[dict] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        self.scroll = scroll
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Activity",
            "What Snugger is doing",
            "The local services, the current reply and a plain record of every "
            "tool call and confirmation.",
        )
        refresh = PillButton("Refresh", "refresh", "ghost")
        refresh.clicked.connect(self.refresh)
        self.header.add_action(refresh)
        layout.addWidget(self.header)

        layout.addWidget(self._build_now())
        layout.addWidget(self._build_history())
        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(2500)
        self._timer.timeout.connect(self._refresh_now)
        self.refresh()

    # ------------------------------------------------------------------- build

    def _build_now(self) -> Card:
        card = Card()
        title = QLabel("Right now")
        title.setObjectName("CardTitle")
        card.body.addWidget(title)
        subtitle = QLabel(
            "Nothing here is waiting on the interface. Voice, search and the "
            "reminder clock run in the background."
        )
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        card.body.addWidget(subtitle)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        self.voice_value = self._status_row(grid, 0, "Microphone")
        self.speech_value = self._status_row(grid, 1, "Speech")
        self.reply_value = self._status_row(grid, 2, "Reply")
        self.reminder_value = self._status_row(grid, 3, "Reminder clock")
        self.index_value = self._status_row(grid, 4, "Local search")
        self.provider_value = self._status_row(grid, 5, "AI provider")
        card.body.addLayout(grid)
        return card

    def _status_row(
        self, grid: QGridLayout, row: int, label: str
    ) -> QLabel:
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(
            f"background: {PALETTE['muted']}; border-radius: 4px;"
        )
        name = QLabel(label)
        name.setObjectName("Muted")
        value = QLabel("Checking…")
        value.setWordWrap(False)
        value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        line = QWidget()
        line_layout = QHBoxLayout(line)
        line_layout.setContentsMargins(0, 2, 0, 2)
        line_layout.setSpacing(9)
        line_layout.addWidget(dot)
        line_layout.addWidget(name)
        line_layout.addStretch(1)
        line_layout.addWidget(value)
        grid.addWidget(line, row, 0)
        value._dot = dot  # type: ignore[attr-defined]
        return value

    def _build_history(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        title = QLabel("Recent activity")
        title.setObjectName("CardTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.filter = QComboBox()
        self.filter.setAccessibleName("Filter activity")
        self.filter.addItem("Everything", "")
        for kind, label in _KIND_LABELS.items():
            self.filter.addItem(label, kind)
        self.filter.currentIndexChanged.connect(self._render_history)
        head.addWidget(self.filter)
        card.body.addLayout(head)

        note = QLabel(
            "Tool calls, confirmations and file work, newest first. The log "
            "stays in the local database and never leaves this laptop."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        card.body.addWidget(note)

        self.history_host = QWidget()
        self.history_layout = QVBoxLayout(self.history_host)
        self.history_layout.setContentsMargins(0, 0, 0, 0)
        self.history_layout.setSpacing(4)
        card.body.addWidget(self.history_host)

        footer = QHBoxLayout()
        footer.addStretch(1)
        clear = PillButton("Clear activity log", "trash", "quiet")
        clear.clicked.connect(self._clear_history)
        footer.addWidget(clear)
        card.body.addLayout(footer)
        return card

    # ------------------------------------------------------------------ state

    def _set_status(self, label: QLabel, text: str, colour: str) -> None:
        label.setText(text)
        dot = getattr(label, "_dot", None)
        if dot is not None:
            dot.setStyleSheet(f"background: {colour}; border-radius: 4px;")

    def _refresh_now(self) -> None:
        if not hasattr(self, "voice_value"):
            return
        window = self.window
        voice = str(getattr(window, "_voice_state", "idle"))
        speech = str(getattr(window, "_speech_state", "idle"))
        wake = bool(window.config.get("wake_enabled", True))
        if voice == "listening":
            self._set_status(self.voice_value, "Listening now", PALETTE["sage"])
        elif voice == "error":
            self._set_status(
                self.voice_value, "Microphone unavailable", PALETTE["danger"]
            )
        elif not wake:
            self._set_status(self.voice_value, "Off · Ctrl+Space to talk", PALETTE["muted"])
        else:
            self._set_status(
                self.voice_value,
                "Ready for “Hey Snugger”",
                PALETTE["sage"],
            )
        if speech == "speaking":
            self._set_status(self.speech_value, "Speaking aloud", PALETTE["accent"])
        else:
            self._set_status(self.speech_value, "Quiet", PALETTE["muted"])

        pages = getattr(window, "pages", {})
        chat = pages.get("chat") if pages else None
        if chat is not None and getattr(chat, "busy", False):
            self._set_status(
                self.reply_value, "Writing a reply", PALETTE["accent"]
            )
        else:
            self._set_status(self.reply_value, "Ready", PALETTE["sage"])

        scheduler = getattr(window, "scheduler", None)
        running = bool(scheduler is not None and scheduler.is_alive())
        if running:
            self._set_status(
                self.reminder_value, "Running", PALETTE["sage"]
            )
        elif getattr(window, "_services_started", False):
            self._set_status(
                self.reminder_value, "Stopped", PALETTE["muted"]
            )
        else:
            self._set_status(
                self.reminder_value, "Starts with Snugger", PALETTE["muted"]
            )

        try:
            documents = window.store.list_documents(500)
        except Exception:
            documents = []
        try:
            recent_files = len(window.search.files())
        except Exception:
            recent_files = 0
        detail = (
            f"{len(documents)} indexed document"
            f"{'s' if len(documents) != 1 else ''} · "
            f"{recent_files} recent file"
            f"{'s' if recent_files != 1 else ''}"
        )
        self._set_status(self.index_value, detail, PALETTE["sage"])

        try:
            provider = window.assistant.llm.label()
        except Exception:
            provider = "Not available"
        self._set_status(
            self.provider_value,
            provider,
            PALETTE["sage"] if window.assistant.llm.has_any_provider() else PALETTE["muted"],
        )

    def refresh(self) -> None:
        self._rows = self.window.store.recent_activity(160)
        self._refresh_now()
        self._render_history()

    # ---------------------------------------------------------------- history

    def _render_history(self) -> None:
        clear_layout(self.history_layout)
        selected = str(self.filter.currentData() or "")
        rows = [
            row
            for row in self._rows
            if not selected or str(row.get("kind") or "") == selected
        ]
        if not rows:
            empty = QLabel(
                "Nothing recorded here yet. Tool calls and confirmations will "
                "appear as you use Snugger."
            )
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            self.history_layout.addWidget(empty)
            return
        for row in rows[:80]:
            self.history_layout.addWidget(self._history_row(row))

    def _history_row(self, row: dict) -> QWidget:
        kind = str(row.get("kind") or "tool")
        line = QFrame()
        line.setObjectName("FlatCard")
        layout = QHBoxLayout(line)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(10)

        badge = QFrame()
        badge.setFixedSize(26, 26)
        badge.setStyleSheet(
            f"background: {PALETTE['accent_soft']}; border-radius: 7px;"
        )
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph = QLabel()
        glyph.setPixmap(
            icons.pixmap(
                _KIND_ICONS.get(kind, "activity"),
                PALETTE["accent_dark"],
                14,
            )
        )
        badge_layout.addWidget(glyph)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        detail = QLabel(str(row.get("detail") or ""))
        detail.setObjectName("Muted")
        detail.setWordWrap(True)
        text.addWidget(detail)
        stamp = QLabel(
            f"{_KIND_LABELS.get(kind, kind.title())} · "
            f"{str(row.get('created_at', ''))[5:16].replace('T', ' ')}"
        )
        stamp.setObjectName("Tiny")
        text.addWidget(stamp)
        layout.addLayout(text, 1)

        risk = str(row.get("risk") or "safe")
        colour = PALETTE[_RISK_COLOURS.get(risk, "muted")]
        chip = QLabel(risk)
        chip.setStyleSheet(
            f"color: {colour}; font-size: 10px; font-weight: 600;"
        )
        layout.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
        return line

    def _clear_history(self) -> None:
        dialog = ConfirmDialog(
            "Clear the activity log?",
            "Every recorded tool call, confirmation and outcome is removed. "
            "Tasks, mail, notes and memories are not changed.",
            self.window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.window.store.clear_activity()
        self.refresh()

    # ----------------------------------------------------------------- events

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._timer.start()
        self.refresh()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)
