"""Conversation screen with local voice input."""

from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...tools.base import ToolContext
from ..theme import PALETTE
from ..utils import clear_layout
from ..widgets import (
    Avatar,
    Card,
    ChatBubble,
    IconButton,
    PageHeader,
    PillButton,
    TypingIndicator,
)


class ChatMessages(QWidget):
    """Scroll content whose height follows its wrapped layout hint.

    QVBoxLayout reports a much taller minimum height for word-wrapped labels
    (it measures them at their narrowest width). QScrollArea trusts that
    minimum, so scrolling to the bottom landed in blank space below the last
    message. The actual size hint is the height the messages really need.
    """

    def minimumSizeHint(self) -> QSize:
        hint = self.sizeHint()
        return QSize(hint.width(), hint.height())


class ChatInput(QTextEdit):
    send_requested = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.send_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ChatPage(QWidget):
    reply_ready = Signal(str)
    status_changed = Signal(str)
    failed = Signal(str)

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._busy = False
        self._typing_widget: QWidget | None = None
        self._stop_event = threading.Event()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header_wrap = QWidget()
        header_layout = QVBoxLayout(header_wrap)
        header_layout.setContentsMargins(34, 28, 34, 8)
        self.header = PageHeader(
            "Conversation",
            "Talk to Snugger",
            "Ask in your own words. The microphone is local; answers use the "
            "provider you choose in Settings.",
        )
        search = PillButton("Search everything", "search", "ghost")
        search.clicked.connect(self.window.open_search)
        self.header.add_action(search)
        new_chat = PillButton("New chat", "refresh", "ghost")
        new_chat.clicked.connect(self.new_chat)
        self.header.add_action(new_chat)
        header_layout.addWidget(self.header)
        outer.addWidget(header_wrap)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.messages_host = ChatMessages()
        self.messages = QVBoxLayout(self.messages_host)
        self.messages.setContentsMargins(34, 8, 34, 16)
        self.messages.setSpacing(2)
        self.messages.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.messages_host)
        outer.addWidget(self.scroll, 1)

        composer = QWidget()
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(34, 4, 34, 22)
        composer_layout.setSpacing(6)

        self.connection = QFrame()
        self.connection.setObjectName("FlatCard")
        connection_layout = QHBoxLayout(self.connection)
        connection_layout.setContentsMargins(12, 8, 12, 8)
        connection_layout.setSpacing(8)
        connection_text = QLabel(
            "No AI provider is connected yet. Add a Gemini, ChatGPT, Claude or "
            "local model key to start chatting."
        )
        connection_text.setObjectName("Muted")
        connection_text.setWordWrap(True)
        connection_layout.addWidget(connection_text, 1)
        connection_button = PillButton("Set up providers", variant="quiet")
        connection_button.clicked.connect(
            lambda: self.window.open_provider_settings()
        )
        connection_layout.addWidget(connection_button)
        self.connection.hide()
        composer_layout.addWidget(self.connection)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Tiny")
        composer_layout.addWidget(self.status_label)

        box = Card(padding=10)
        box_layout = QHBoxLayout()
        box_layout.setContentsMargins(4, 0, 4, 0)
        box_layout.setSpacing(6)
        self.input = ChatInput()
        self.input.setPlaceholderText("Message Snugger…")
        self.input.setAcceptRichText(False)
        self.input.setFixedHeight(48)
        self.input.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.input.send_requested.connect(self.send)
        self.input.textChanged.connect(self._resize_input)
        box_layout.addWidget(self.input, 1)
        search_button = IconButton("search", "Search everything (Ctrl+K)", 38)
        search_button.clicked.connect(self.window.open_search)
        box_layout.addWidget(search_button)
        self.mic_button = IconButton("mic", "Talk to Snugger (Ctrl+Space)", 38)
        self.mic_button.clicked.connect(self.window.listen_now)
        box_layout.addWidget(self.mic_button)
        self.send_button = PillButton("Send", "send", "primary")
        self.send_button.clicked.connect(self.send)
        box_layout.addWidget(self.send_button)
        box.body.addLayout(box_layout)
        composer_layout.addWidget(box)

        hint = QLabel(
            "Enter to send  ·  Shift+Enter for a new line  ·  Ctrl+K to search  "
            "·  Ctrl+Space to talk"
        )
        hint.setObjectName("Tiny")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        composer_layout.addWidget(hint)
        outer.addWidget(composer)

        self.reply_ready.connect(self._on_reply)
        self.status_changed.connect(self._on_status)
        self.failed.connect(self._on_failed)
        self._load_history()
        self.refresh_connection()

    # ---------------------------------------------------------------- history

    def _load_history(self) -> None:
        clear_layout(self.messages)
        rows = self.window.store.recent_messages(60)
        if not rows:
            self._add_welcome()
            return
        for row in rows:
            timestamp = row.get("created_at", "")[11:16]
            self._add_bubble(row["role"], row["content"], timestamp)
        self._scroll_bottom()

    def _add_welcome(self) -> None:
        welcome = Card(padding=22)
        title = QLabel("What can I take off your plate?")
        title.setStyleSheet("font-family: Georgia; font-size: 22px;")
        body = QLabel(
            "Ask me to check the laptop, sort the inbox, set a reminder, open an app, "
            "or make a plan for the day. I will ask before anything risky."
        )
        body.setObjectName("Muted")
        body.setWordWrap(True)
        body.setMaximumWidth(560)
        welcome.body.addWidget(title)
        welcome.body.addWidget(body)

        chips = QHBoxLayout()
        chips.setSpacing(7)
        for text, prompt in (
            ("What's on today?", "What is on my plate today?"),
            ("Check my inbox", "Check my inbox and tell me what needs attention."),
            ("Set a reminder", "Set a reminder for tomorrow at 9am to review my tasks."),
            ("Open Spotify", "Open Spotify."),
        ):
            chip = PillButton(text, variant="chip")
            chip.clicked.connect(lambda _checked=False, p=prompt: self.send(p))
            chips.addWidget(chip)
        chips.addStretch(1)
        welcome.body.addLayout(chips)
        self.messages.addWidget(welcome)

    def _add_bubble(self, role: str, text: str, timestamp: str = "") -> None:
        bubble = ChatBubble(role, text, timestamp)
        self.messages.addWidget(bubble)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # The scroll range is only final after the page becomes visible. Without
        # this, returning to Chat can leave the newest message just below the
        # viewport because the old maximum was restored.
        self._scroll_bottom()

    def _scroll_bottom(self) -> None:
        QTimer.singleShot(
            30,
            lambda: self.scroll.verticalScrollBar().setValue(
                self.scroll.verticalScrollBar().maximum()
            ),
        )

    # ------------------------------------------------------------------ send

    def refresh_connection(self) -> None:
        connected = self.window.assistant.llm.has_any_provider()
        self.connection.setVisible(not connected)
        self.send_button.setEnabled(connected and not self._busy)
        self.input.setEnabled(connected and not self._busy)

    def send(self, text: str | None = None) -> None:
        if self._busy:
            return
        if isinstance(text, bool):
            text = None
        message = (text if isinstance(text, str) else self.input.toPlainText()).strip()
        if not message:
            return
        if not self.window.assistant.llm.has_any_provider():
            self.window.open_provider_settings()
            return
        if not isinstance(text, str):
            self.input.clear()
        self._add_bubble("user", message, datetime.now().strftime("%H:%M"))
        self._scroll_bottom()
        self._set_busy(True)
        self._show_typing()
        self.status_label.setText("Thinking…")
        threading.Thread(
            target=self._work, args=(message,), name="snugger-chat", daemon=True
        ).start()

    def _work(self, message: str) -> None:
        try:
            ctx = ToolContext(
                config=self.window.config,
                store=self.window.store,
                speak=self.window.speak,
                notify=self.window.notify,
                refresh=self.window.refresh,
                open_page=self.window.show_page,
                stop_event=self._stop_event,
            )
            reply = self.window.assistant.respond(
                message, ctx, on_status=self.status_changed.emit
            )
            self.reply_ready.emit(reply)
        except Exception as exc:
            self.failed.emit(str(exc))

    def _on_reply(self, reply: str) -> None:
        self._hide_typing()
        self._set_busy(False)
        self.status_label.setText("")
        self._add_bubble("assistant", reply, datetime.now().strftime("%H:%M"))
        self._scroll_bottom()
        if self.window.config.get("speak_replies", True):
            self.window.speak(reply)
        self.window.refresh("all")

    def _on_status(self, status: str) -> None:
        self.status_label.setText(status)

    def _on_failed(self, error: str) -> None:
        self._hide_typing()
        self._set_busy(False)
        self.status_label.setText("")
        self._add_bubble(
            "assistant",
            f"I hit a problem while working on that: {error}",
            datetime.now().strftime("%H:%M"),
        )
        self._scroll_bottom()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        connected = self.window.assistant.llm.has_any_provider()
        self.input.setEnabled(connected and not busy)
        self.send_button.setEnabled(connected and not busy)
        if not busy:
            self.input.setFocus()

    # ---------------------------------------------------------------- typing

    def _show_typing(self) -> None:
        self._hide_typing()
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(10)
        layout.addWidget(Avatar("s", 28, accent=True), 0, Qt.AlignmentFlag.AlignTop)
        dots = TypingIndicator()
        dots.start()
        layout.addWidget(dots)
        layout.addStretch(1)
        self._typing_widget = row
        self.messages.addWidget(row)
        self._scroll_bottom()

    def _hide_typing(self) -> None:
        if self._typing_widget is not None:
            self._typing_widget.deleteLater()
            self._typing_widget = None

    def _resize_input(self) -> None:
        height = self.input.document().size().height()
        self.input.setFixedHeight(max(48, min(126, int(height) + 20)))

    # --------------------------------------------------------------- actions

    def new_chat(self) -> None:
        self.window.store.clear_messages()
        self._load_history()
        self.status_label.setText("")

    def submit_voice(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        self.send(text)

    def set_voice_state(self, state: str) -> None:
        if state == "listening":
            self.status_label.setText("Listening…")
            self.mic_button.setIcon(self.mic_button.icon())
        elif state == "idle" and not self._busy:
            self.status_label.setText("")
        elif state == "speaking":
            self.status_label.setText("Speaking…")

    def focus_input(self) -> None:
        self.input.setFocus()
        self.refresh_connection()
