"""Inbox: read-only mail, a local cache, and no surprises."""

from __future__ import annotations

import re
import threading
from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...mailbox import MailError, fetch_inbox
from ...timeparse import human_when
from .. import icons
from ..theme import PALETTE, display_font
from ..utils import clear_layout, scroll_page
from ..widgets import (
    Card,
    EmptyState,
    IconButton,
    PageHeader,
    PillButton,
)


def _short_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value[:10]
    if parsed.date() == datetime.now().date():
        return parsed.strftime("%H:%M")
    return parsed.strftime("%b %d")


class MailRow(QFrame):
    clicked = pyqtSignal(int)

    def __init__(self, message: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.message = message
        self.setObjectName("FlatCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._selected = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        sender = QLabel(message.get("sender", "Unknown sender"))
        sender.setStyleSheet(
            "font-weight: 600; font-size: 12px;"
            if not message.get("seen")
            else "font-weight: 500; font-size: 12px; color: #4E463C;"
        )
        sender.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(sender, 1)
        if not message.get("seen"):
            dot = QLabel()
            dot.setPixmap(icons.pixmap("dot", PALETTE["accent"], 7))
            top.addWidget(dot)
        date = QLabel(_short_date(message.get("received_at")))
        date.setObjectName("Tiny")
        top.addWidget(date)
        layout.addLayout(top)

        subject = QLabel(message.get("subject", "(no subject)"))
        subject.setStyleSheet(
            "font-weight: 600;" if not message.get("seen") else "font-weight: 500;"
        )
        subject.setWordWrap(False)
        subject.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(subject)

        snippet = QLabel(message.get("snippet", ""))
        snippet.setObjectName("Tiny")
        snippet.setWordWrap(True)
        snippet.setMaximumHeight(32)
        layout.addWidget(snippet)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        if selected:
            self.setStyleSheet(
                f"QFrame#FlatCard {{ background: #FFF8F2; border: 1px solid {PALETTE['accent']}; border-radius: 12px; }}"
            )
        else:
            self.setStyleSheet("")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(int(self.message["id"]))
        super().mousePressEvent(event)


class MailPage(QWidget):
    loaded = pyqtSignal(object, str)

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._fetching = False
        self._selected_id: int | None = None
        self._rows: dict[int, MailRow] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Inbox",
            "Inbox",
            "Read-only by default. Opening a message here does not mark it read on the server.",
        )
        self.refresh_button = PillButton("Check now", "refresh", "primary")
        self.refresh_button.clicked.connect(self.refresh_inbox)
        self.header.add_action(self.refresh_button)
        settings_button = IconButton("settings", "Email settings", 34)
        settings_button.clicked.connect(lambda: self.window.show_page("settings"))
        self.header.add_action(settings_button)
        layout.addWidget(self.header)

        self.status = QLabel("")
        self.status.setObjectName("Tiny")
        layout.addWidget(self.status)

        self.empty = EmptyState(
            "mail",
            "Connect your inbox.",
            "Add your address and an app password in Settings. Snugger reads over "
            "IMAP and keeps a local cache; it never marks messages read on the server.",
            "Open email settings",
            lambda: self.window.show_page("settings"),
        )
        layout.addWidget(self.empty)

        self.split = QWidget()
        split_layout = QHBoxLayout(self.split)
        split_layout.setContentsMargins(0, 0, 0, 0)
        split_layout.setSpacing(14)

        list_card = Card(padding=8)
        list_card.setFixedWidth(360)
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(2, 2, 2, 2)
        self.list_layout.setSpacing(6)
        self.list_scroll.setWidget(self.list_host)
        list_card.body.addWidget(self.list_scroll)
        split_layout.addWidget(list_card)

        self.preview = Card()
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.subject = QLabel("Select a message")
        self.subject.setFont(display_font(21))
        self.subject.setWordWrap(True)
        self.sender = QLabel("")
        self.sender.setObjectName("Muted")
        self.sender.setWordWrap(True)
        self.date = QLabel("")
        self.date.setObjectName("Tiny")
        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.body.setMinimumHeight(220)
        self.body.setStyleSheet("font-size: 13px;")
        self.preview.body.addWidget(self.subject)
        self.preview.body.addWidget(self.sender)
        self.preview.body.addWidget(self.date)
        self.preview.body.addWidget(self.body, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.reply_button = PillButton("Draft a reply", "edit", "ghost")
        self.reply_button.clicked.connect(self._draft_reply)
        summarize = PillButton("Summarize inbox", "sparkle", "ghost")
        summarize.clicked.connect(self._summarize)
        actions.addWidget(self.reply_button)
        actions.addWidget(summarize)
        actions.addStretch(1)
        self.preview.body.addLayout(actions)
        split_layout.addWidget(self.preview, 1)
        layout.addWidget(self.split, 1)

        privacy = QLabel(
            "Mail is fetched directly from your provider over TLS. The cache stays in "
            "this laptop's data folder. Nothing is uploaded by Snugger."
        )
        privacy.setObjectName("Tiny")
        privacy.setWordWrap(True)
        layout.addWidget(privacy)

        self.loaded.connect(self._on_loaded)
        self.refresh()

    # ------------------------------------------------------------------ state

    def refresh(self) -> None:
        configured = bool(
            self.window.config.get("email_address")
            and self.window.config.secret("email_password")
        )
        self.empty.setVisible(not configured)
        self.split.setVisible(configured)
        self.refresh_button.setVisible(configured)
        self.refresh_button.setEnabled(configured and not self._fetching)
        if configured:
            self.reload_cache()
        else:
            self.status.setText("")

    def reload_cache(self) -> None:
        messages = self.window.store.list_mail(40)
        clear_layout(self.list_layout)
        self._rows.clear()
        if not messages:
            hint = QLabel("No messages cached yet. Use “Check now”.")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            hint.setContentsMargins(10, 16, 10, 16)
            self.list_layout.addWidget(hint)
            self.list_layout.addStretch(1)
            return
        for message in messages:
            row = MailRow(message)
            row.clicked.connect(self._select)
            self._rows[int(message["id"])] = row
            self.list_layout.addWidget(row)
        self.list_layout.addStretch(1)
        if self._selected_id and self._selected_id in self._rows:
            self._rows[self._selected_id].set_selected(True)
        elif messages:
            self._select(int(messages[0]["id"]))

    def refresh_inbox(self) -> None:
        if self._fetching:
            return
        if not self.window.config.get("email_address"):
            self.window.show_page("settings")
            return
        self._fetching = True
        self.refresh_button.setEnabled(False)
        self.status.setText("Checking the inbox…")
        threading.Thread(target=self._fetch, name="snugger-mail", daemon=True).start()

    def _fetch(self) -> None:
        try:
            messages = fetch_inbox(self.window.config, limit=20)
            for message in messages:
                self.window.store.upsert_mail(
                    str(self.window.config.get("email_folder", "INBOX")),
                    message.uid,
                    message.sender,
                    message.subject,
                    message.received_at,
                    message.snippet,
                    message.body[:12000],
                )
            self.loaded.emit(len(messages), "")
        except MailError as exc:
            self.loaded.emit(-1, str(exc))
        except Exception as exc:
            self.loaded.emit(-1, f"Unexpected mail error: {exc}")

    def _on_loaded(self, count: int, error: str) -> None:
        self._fetching = False
        self.refresh_button.setEnabled(True)
        if error:
            self.status.setStyleSheet(f"color: {PALETTE['danger']}; font-size: 11px;")
            self.status.setText(error)
            return
        self.status.setStyleSheet("")
        stamp = datetime.now().strftime("%H:%M")
        self.status.setText(f"Checked at {stamp}. {count} message(s) in the latest batch.")
        self.reload_cache()
        self.window.refresh("home")

    # ---------------------------------------------------------------- preview

    def open_mail(self, mail_id: int) -> None:
        self._select(int(mail_id))

    def _select(self, mail_id: int) -> None:
        message = self.window.store.get_mail(mail_id)
        if not message:
            return
        self._selected_id = mail_id
        for row_id, row in self._rows.items():
            row.set_selected(row_id == mail_id)
        self.subject.setText(message.get("subject", "(no subject)"))
        self.sender.setText(f"From {message.get('sender', 'Unknown sender')}")
        self.date.setText(human_when(message.get("received_at")))
        body = message.get("body") or message.get("snippet") or ""
        self.body.setPlainText(body)
        self.window.store.mark_mail_seen(mail_id)
        row = self._rows.get(mail_id)
        if row:
            row.message["seen"] = 1
        self.window.refresh("home")

    def _summarize(self) -> None:
        self.window.send_to_chat(
            "Read the latest messages in my inbox and summarize what matters. "
            "Group by urgency, name the sender, and mention any deadline."
        )

    def _draft_reply(self) -> None:
        if self._selected_id is None:
            return
        message = self.window.store.get_mail(self._selected_id)
        if not message:
            return
        sender = re.sub(r".*<([^>]+)>.*", r"\1", message.get("sender", ""))
        self.window.send_to_chat(
            "Draft a short, polite reply to this email. Do not send it; save it as a draft.\n\n"
            f"From: {sender}\nSubject: {message.get('subject')}\n\n"
            f"{message.get('body', '')[:3000]}"
        )
