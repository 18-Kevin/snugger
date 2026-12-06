"""Inbox: read-only mail, a local cache, and no surprises."""

from __future__ import annotations

import io
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...mailbox import MailError, fetch_attachment, fetch_inbox, send_message
from ...mailtasks import deadline_phrase, extract_task_candidates
from ...paths import DRAFT_DIR
from ...timeparse import human_when, iso, parse_when
from .. import icons
from ..theme import PALETTE, display_font
from ..utils import clear_layout, scroll_page
from ..widgets import (
    Card,
    ConfirmDialog,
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


def _email_address(sender: str) -> str:
    match = re.search(r"<([^>]+)>", sender or "")
    if match:
        return match.group(1).strip()
    if "@" in (sender or ""):
        return sender.strip()
    return ""


class MailRow(QFrame):
    clicked = Signal(str)

    def __init__(self, message: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.message = message
        self.setObjectName("FlatCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._selected = False
        unread = (
            int(message.get("thread_unread", 0) or 0) > 0
            if "thread_unread" in message
            else not message.get("seen")
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        sender = QLabel(message.get("sender", "Unknown sender"))
        self._sender_label = sender
        sender.setStyleSheet(
            "font-weight: 600; font-size: 12px;"
            if unread
            else f"font-weight: 500; font-size: 12px; color: {PALETTE['ink_soft']};"
        )
        sender.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(sender, 1)
        count = int(message.get("thread_count", 1) or 1)
        if count > 1:
            badge = QLabel(str(count))
            badge.setStyleSheet(
                f"background: {PALETTE['paper_deep']}; color: {PALETTE['ink_soft']}; "
                "border-radius: 7px; padding: 0 5px; font-size: 10px;"
            )
            badge.setToolTip(f"{count} messages in this thread")
            top.addWidget(badge)
        if unread:
            dot = QLabel()
            self._dot = dot
            dot.setPixmap(icons.pixmap("dot", PALETTE["accent"], 7))
            top.addWidget(dot)
        else:
            self._dot = None
        date = QLabel(_short_date(message.get("received_at")))
        date.setObjectName("Tiny")
        top.addWidget(date)
        layout.addLayout(top)

        subject = QLabel(message.get("subject", "(no subject)"))
        self._subject_label = subject
        subject.setStyleSheet(
            "font-weight: 600;" if unread else "font-weight: 500;"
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
                f"QFrame#FlatCard {{ background: {PALETTE['card']}; "
                f"border: 1px solid {PALETTE['accent']}; border-radius: 12px; }}"
            )
        else:
            self.setStyleSheet("")

    def mark_seen(self) -> None:
        self.message["seen"] = 1
        self.message["thread_unread"] = 0
        self._sender_label.setStyleSheet(
            f"font-weight: 500; font-size: 12px; color: {PALETTE['ink_soft']};"
        )
        self._subject_label.setStyleSheet("font-weight: 500;")
        if self._dot is not None:
            self._dot.hide()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(str(self.message.get("thread_key") or self.message["id"]))
        super().mousePressEvent(event)


class ComposeDialog(QDialog):
    """Write, save or explicitly send one message."""

    send_finished = Signal(bool, str)

    def __init__(
        self,
        window,
        recipient: str = "",
        subject: str = "",
        body: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or window)
        self.window = window
        self.setWindowTitle("Reply" if subject.lower().startswith("re:") else "New email")
        self.setModal(True)
        self.setFixedWidth(620)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._sending = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("Reply" if subject.lower().startswith("re:") else "New email")
        heading.setFont(display_font(21))
        layout.addWidget(heading)

        layout.addWidget(self._label("To"))
        self.recipient = QLineEdit(recipient)
        self.recipient.setPlaceholderText("name@example.com")
        layout.addWidget(self.recipient)
        layout.addWidget(self._label("Subject"))
        self.subject = QLineEdit(subject)
        layout.addWidget(self.subject)
        layout.addWidget(self._label("Message"))
        self.body = QTextEdit()
        self.body.setPlainText(body)
        self.body.setMinimumHeight(220)
        layout.addWidget(self.body, 1)

        self.status = QLabel("")
        self.status.setObjectName("Tiny")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        save = PillButton("Save draft", "file", "ghost")
        save.clicked.connect(self._save_draft)
        permissions = PillButton("Email permissions", "settings", "quiet")
        permissions.clicked.connect(self._open_permissions)
        self.send = PillButton("Send", "send", "primary")
        self.send.clicked.connect(self._send)
        self.send.setEnabled(bool(self.window.config.get("allow_send_email", False)))
        if not self.send.isEnabled():
            self.send.setToolTip(
                "Sending is switched off in Settings. Ask before sending is still "
                "required when it is on."
            )
        close = PillButton("Close", variant="ghost")
        close.clicked.connect(self.reject)
        buttons.addWidget(save)
        buttons.addWidget(permissions)
        buttons.addStretch(1)
        buttons.addWidget(close)
        buttons.addWidget(self.send)
        layout.addLayout(buttons)
        self.send_finished.connect(self._on_sent)

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _save_draft(self) -> None:
        recipient = self.recipient.text().strip()
        subject = self.subject.text().strip() or "(no subject)"
        body = self.body.toPlainText().strip()
        if not recipient:
            self.status.setStyleSheet(f"color: {PALETTE['danger']};")
            self.status.setText("A draft needs a recipient.")
            return
        draft_id = self.window.store.add_draft(recipient, subject, body)
        safe = re.sub(r'[<>:"/\\|?*]+', "-", subject)[:60].strip() or "draft"
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M")
        path = DRAFT_DIR / f"{stamp} {safe}.txt"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                f"To: {recipient}\nSubject: {subject}\n\n{body}\n", encoding="utf-8"
            )
        except OSError as exc:
            self.status.setStyleSheet(f"color: {PALETTE['danger']};")
            self.status.setText(f"Draft #{draft_id} is saved in Snugger, but the file "
                                f"could not be written: {exc}")
            return
        self.window.store.log_activity("mail", f"saved draft: {subject}", "safe")
        self.status.setStyleSheet(f"color: {PALETTE['sage']};")
        self.status.setText(f"Draft #{draft_id} saved. Nothing was sent.")

    def _open_permissions(self) -> None:
        self.window.show_page("settings")
        self.window.pages["settings"].focus_email()
        self.status.setText(
            "Email details and sending permission are in Settings → Email and "
            "Permissions."
        )

    def _send(self) -> None:
        if self._sending:
            return
        recipient = self.recipient.text().strip()
        subject = self.subject.text().strip() or "(no subject)"
        body = self.body.toPlainText()
        if not recipient or not body.strip():
            self.status.setStyleSheet(f"color: {PALETTE['danger']};")
            self.status.setText("Add a recipient and a message first.")
            return
        if not self.window.config.get("allow_send_email", False):
            self.status.setStyleSheet(f"color: {PALETTE['danger']};")
            self.status.setText(
                "Sending is switched off. Turn it on in Settings → Permissions."
            )
            return
        detail = (
            f"To: {recipient}\nSubject: {subject}\n\n{body}\n\n"
            "This sends immediately. It cannot be unsent."
        )
        if not self.window.confirm("Send this email?", detail):
            return
        self._sending = True
        self.send.setEnabled(False)
        self.status.setStyleSheet("")
        self.status.setText("Sending…")
        thread = threading.Thread(
            target=self._send_worker,
            args=(recipient, subject, body),
            name="snugger-send-mail",
            daemon=True,
        )
        thread.start()

    def _send_worker(self, recipient: str, subject: str, body: str) -> None:
        try:
            result = send_message(self.window.config, recipient, subject, body)
        except MailError as exc:
            self.send_finished.emit(False, str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            self.send_finished.emit(False, f"Unexpected mail error: {exc}")
        else:
            self.send_finished.emit(True, result)

    def _on_sent(self, ok: bool, message: str) -> None:
        self._sending = False
        self.send.setEnabled(bool(self.window.config.get("allow_send_email", False)))
        if ok:
            self.window.store.log_activity("mail", "sent an email", "ask")
            self.status.setStyleSheet(f"color: {PALETTE['sage']};")
            self.status.setText(message)
            self.accept()
            return
        self.status.setStyleSheet(f"color: {PALETTE['danger']};")
        self.status.setText(message)


class EmailTasksDialog(QDialog):
    def __init__(
        self,
        window,
        subject: str,
        candidates: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or window)
        self.window = window
        self.added = 0
        self.setWindowTitle("Possible tasks")
        self.setModal(True)
        self.setFixedWidth(600)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("Possible tasks")
        heading.setFont(display_font(21))
        layout.addWidget(heading)
        note = QLabel(
            f"From “{subject}”. These are suggestions from the message text, not "
            "instructions. Tick the ones you want; nothing is added until you choose."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.checks: list[tuple[QCheckBox, str]] = []
        for text in candidates:
            check = QCheckBox(text)
            check.setChecked(True)
            check.setWordWrap(True)
            layout.addWidget(check)
            self.checks.append((check, text))
        if not candidates:
            empty = QLabel("No clear action lines were found in this message.")
            empty.setObjectName("Muted")
            layout.addWidget(empty)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        add = PillButton("Add selected tasks", "plus", "primary")
        add.setEnabled(bool(candidates))
        cancel.clicked.connect(self.reject)
        add.clicked.connect(self._add)
        buttons.addWidget(cancel)
        buttons.addWidget(add)
        layout.addLayout(buttons)

    def _add(self) -> None:
        for check, text in self.checks:
            if not check.isChecked():
                continue
            due_text = deadline_phrase(text)
            due = None
            if due_text:
                cleaned = re.sub(
                    r"^(?:by|before|due(?:\s+is)?|deadline(?:\s+is)?|on)\s+",
                    "",
                    due_text,
                    flags=re.I,
                )
                due = parse_when(cleaned)
            self.window.store.add_task(
                text,
                notes="Suggested from email.",
                due_at=iso(due),
            )
            self.added += 1
        if self.added:
            self.window.store.log_activity(
                "mail", f"added {self.added} task(s) from email", "safe"
            )
        self.accept()


class DraftsDialog(QDialog):
    """Browse locally saved email drafts and reopen one in the composer."""

    def __init__(self, window, parent: QWidget | None = None) -> None:
        super().__init__(parent or window)
        self.window = window
        self.chosen: dict | None = None
        self.setWindowTitle("Saved drafts")
        self.setModal(True)
        self.resize(680, 580)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("Saved drafts")
        heading.setFont(display_font(21))
        layout.addWidget(heading)
        note = QLabel(
            "Drafts are stored on this laptop. Opening one only fills the "
            "composer; nothing is sent unless you confirm it."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        drafts = self.window.store.list_drafts(50)
        if not drafts:
            empty = QLabel(
                "No drafts saved yet. Use Reply or Draft reply on a message to "
                "write one."
            )
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            empty.setContentsMargins(0, 20, 0, 20)
            layout.addWidget(empty)
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            host = QWidget()
            rows = QVBoxLayout(host)
            rows.setContentsMargins(2, 2, 2, 2)
            rows.setSpacing(7)
            for draft in drafts:
                rows.addWidget(self._row(draft))
            rows.addStretch(1)
            scroll.setWidget(host)
            layout.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        folder = PillButton("Open drafts folder", "folder", "quiet")
        folder.clicked.connect(self._open_folder)
        close = PillButton("Close", variant="ghost")
        close.clicked.connect(self.reject)
        buttons.addWidget(folder)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    def _row(self, draft: dict) -> QFrame:
        row = QFrame()
        row.setObjectName("FlatCard")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(11, 9, 9, 9)
        row_layout.setSpacing(9)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        subject = QLabel(str(draft.get("subject") or "(no subject)"))
        subject.setStyleSheet("font-weight: 600;")
        subject.setWordWrap(True)
        meta = QLabel(
            f"To {draft.get('recipient') or 'unknown'} · "
            f"{str(draft.get('created_at') or '')[:16].replace('T', ' ')}"
        )
        meta.setObjectName("Tiny")
        meta.setWordWrap(True)
        preview = QLabel(
            re.sub(r"\s+", " ", str(draft.get("body") or "")).strip()[:180]
        )
        preview.setObjectName("Muted")
        preview.setWordWrap(True)
        text.addWidget(subject)
        text.addWidget(meta)
        text.addWidget(preview)
        row_layout.addLayout(text, 1)
        open_button = PillButton("Open in composer", "edit", "quiet")
        open_button.clicked.connect(
            lambda _checked=False, item=dict(draft): self._choose(item)
        )
        row_layout.addWidget(open_button)
        return row

    def _choose(self, draft: dict) -> None:
        self.chosen = draft
        self.accept()

    def _open_folder(self) -> None:
        try:
            DRAFT_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(DRAFT_DIR))  # type: ignore[attr-defined]
        except OSError as exc:
            self.window.notify("Could not open the drafts folder", str(exc))


class AttachmentPreviewDialog(QDialog):
    """A local preview of one attachment. Nothing leaves the laptop."""

    def __init__(
        self,
        window,
        filename: str,
        content_type: str,
        payload: bytes,
        save_callback,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or window)
        self.setWindowTitle(f"Preview — {filename}")
        self.setModal(True)
        self.resize(760, 620)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(9)
        heading = QLabel(filename)
        heading.setFont(display_font(21))
        heading.setWordWrap(True)
        layout.addWidget(heading)
        meta = QLabel(
            f"{content_type or 'unknown type'} · {max(1, len(payload) // 1024)} KB · "
            "previewed locally"
        )
        meta.setObjectName("Tiny")
        meta.setWordWrap(True)
        layout.addWidget(meta)

        kind, value = _attachment_preview(filename, content_type, payload)
        if kind == "image":
            pixmap = QPixmap()
            pixmap.loadFromData(value)
            if pixmap.isNull():
                browser = QTextBrowser()
                browser.setPlainText("This image could not be displayed.")
                layout.addWidget(browser, 1)
            else:
                image = QLabel()
                image.setAlignment(Qt.AlignmentFlag.AlignCenter)
                image.setPixmap(
                    pixmap.scaled(
                        700,
                        480,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                layout.addWidget(image, 1)
        else:
            browser = QTextBrowser()
            browser.setOpenExternalLinks(False)
            browser.setPlainText(str(value))
            layout.addWidget(browser, 1)

        note = QLabel(
            "This is a local copy fetched from your mail provider for this preview. "
            "Snugger has not uploaded or changed anything."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QHBoxLayout()
        save = PillButton("Save a copy…", "download", "ghost")
        save.clicked.connect(lambda: self._save(save_callback))
        close = PillButton("Close", variant="ghost")
        close.clicked.connect(self.accept)
        buttons.addWidget(save)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    def _save(self, save_callback) -> None:
        self.accept()
        save_callback()


def _attachment_preview(
    filename: str, content_type: str, payload: bytes
) -> tuple[str, str | bytes]:
    content_type = (content_type or "").lower()
    suffix = Path(filename or "").suffix.lower()
    images = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"}
    if content_type.startswith("image/") or suffix in images:
        return "image", payload
    if content_type == "application/pdf" or suffix == ".pdf":
        try:
            from PyPDF2 import PdfReader

            reader = PdfReader(io.BytesIO(payload))
            blocks: list[str] = []
            for index, page in enumerate(reader.pages[:30]):
                try:
                    text = str(page.extract_text() or "").strip()
                except Exception:
                    text = ""
                if text:
                    blocks.append(f"Page {index + 1}\n{text}")
            if blocks:
                return "text", "\n\n".join(blocks)[:200_000]
            return (
                "note",
                "This PDF has no selectable text. Save a copy and open it in "
                "your usual PDF reader.",
            )
        except Exception as exc:
            return (
                "note",
                f"Could not preview this PDF here: {exc}\n\n"
                "Save a copy and open it in your usual PDF reader.",
            )
    text_suffixes = {
        ".txt",
        ".md",
        ".csv",
        ".tsv",
        ".json",
        ".log",
        ".html",
        ".htm",
        ".xml",
        ".yaml",
        ".yml",
        ".ini",
        ".cfg",
        ".rst",
        ".py",
    }
    if content_type.startswith("text/") or suffix in text_suffixes:
        match = re.search(r"charset=([^;]+)", content_type, re.I)
        encoding = match.group(1).strip().strip("\"'") if match else "utf-8"
        try:
            text = payload.decode(encoding, errors="replace")
        except LookupError:
            text = payload.decode("utf-8", errors="replace")
        if content_type.startswith("text/html") or suffix in {".html", ".htm"}:
            text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\r\n?", "\n", text)
        return "text", text[:200_000] or "(empty)"
    return (
        "note",
        "Snugger can preview images, text files and PDFs. Save a copy to open "
        "this attachment in its usual program.",
    )


class MailPage(QWidget):
    loaded = Signal(object, str)
    attachment_ready = Signal(str, object, str)
    attachment_failed = Signal(str)
    preview_ready = Signal(object, str, str, object)
    preview_failed = Signal(str)

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._fetching = False
        self._previewing = False
        self._selected_id: int | None = None
        self._selected_thread: str = ""
        self._rows: dict[str, MailRow] = {}
        self._attachment_refs: list[dict] = []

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

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search sender, subject or message text…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        toolbar.addWidget(self.search, 1)
        self.drafts_button = PillButton("Drafts", "file", "ghost")
        self.drafts_button.clicked.connect(self._show_drafts)
        toolbar.addWidget(self.drafts_button)
        layout.addLayout(toolbar)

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
        list_card.setFixedWidth(380)
        self.thread_label = QLabel("Threads")
        self.thread_label.setObjectName("SectionLabel")
        list_card.body.addWidget(self.thread_label)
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
        self.attachment_label = QLabel("")
        self.attachment_label.setObjectName("SectionLabel")
        self.attachment_layout = QVBoxLayout()
        self.attachment_layout.setSpacing(4)
        self.preview.body.addWidget(self.subject)
        self.preview.body.addWidget(self.sender)
        self.preview.body.addWidget(self.date)
        self.preview.body.addWidget(self.body, 1)
        self.preview.body.addWidget(self.attachment_label)
        self.preview.body.addLayout(self.attachment_layout)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.reply_button = PillButton("Reply", "edit", "ghost")
        self.reply_button.clicked.connect(self._reply)
        self.draft_button = PillButton("Draft reply", "sparkle", "ghost")
        self.draft_button.clicked.connect(self._draft_reply)
        self.tasks_button = PillButton("Find tasks", "plus", "ghost")
        self.tasks_button.clicked.connect(self._find_tasks)
        actions.addWidget(self.reply_button)
        actions.addWidget(self.draft_button)
        actions.addWidget(self.tasks_button)
        actions.addStretch(1)
        self.preview.body.addLayout(actions)

        summary_actions = QHBoxLayout()
        summary_actions.setSpacing(8)
        self.thread_summary_button = PillButton(
            "Summarize thread", "sparkle", "quiet"
        )
        self.thread_summary_button.clicked.connect(self._summarize_thread)
        self.inbox_summary_button = PillButton(
            "Summarize inbox", "sparkle", "quiet"
        )
        self.inbox_summary_button.clicked.connect(self._summarize)
        summary_actions.addWidget(self.thread_summary_button)
        summary_actions.addWidget(self.inbox_summary_button)
        summary_actions.addStretch(1)
        self.preview.body.addLayout(summary_actions)
        split_layout.addWidget(self.preview, 1)
        layout.addWidget(self.split, 1)

        privacy = QLabel(
            "Mail is fetched directly from your provider over TLS. The cache stays in "
            "this laptop's data folder. Attachments are downloaded only when you "
            "preview or save one. Nothing is uploaded by Snugger."
        )
        privacy.setObjectName("Tiny")
        privacy.setWordWrap(True)
        layout.addWidget(privacy)

        self.loaded.connect(self._on_loaded)
        self.attachment_ready.connect(self._on_attachment_ready)
        self.attachment_failed.connect(self._on_attachment_failed)
        self.preview_ready.connect(self._on_preview_ready)
        self.preview_failed.connect(self._on_preview_failed)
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

    def _on_search(self) -> None:
        if self.window.config.get("email_address"):
            self.reload_cache()

    def reload_cache(self) -> None:
        query = self.search.text().strip()
        threads = self.window.store.mail_threads(60, query=query)
        clear_layout(self.list_layout)
        self._rows.clear()
        if not threads:
            hint = QLabel(
                "No cached messages match that search."
                if query
                else "No messages cached yet. Use “Check now”."
            )
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            hint.setContentsMargins(10, 16, 10, 16)
            self.list_layout.addWidget(hint)
            self.list_layout.addStretch(1)
            return
        for thread in threads:
            key = str(thread.get("thread_key") or thread["id"])
            row = MailRow(thread)
            row.clicked.connect(self._select_thread)
            self._rows[key] = row
            self.list_layout.addWidget(row)
        self.list_layout.addStretch(1)
        if self._selected_thread and self._selected_thread in self._rows:
            self._rows[self._selected_thread].set_selected(True)
        else:
            self._select_thread(str(threads[0].get("thread_key") or threads[0]["id"]))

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
                    attachments=message.attachments,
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
        message = self.window.store.get_mail(int(mail_id))
        if not message:
            return
        key = self.window.store.mail_thread_key(str(message.get("subject") or ""))
        if key not in self._rows:
            self.search.clear()
            self.reload_cache()
        self._select_thread(key)

    def _select_thread(self, key: str) -> None:
        rows = self.window.store.thread_messages(key)
        if not rows:
            return
        self._selected_thread = key
        latest = rows[-1]
        self._selected_id = int(latest["id"])
        for row_key, row in self._rows.items():
            row.set_selected(row_key == key)
        self.subject.setText(latest.get("subject", "(no subject)"))
        count = len(rows)
        self.sender.setText(
            f"{count} message{'s' if count != 1 else ''} · latest from "
            f"{latest.get('sender', 'Unknown sender')}"
            if count > 1
            else f"From {latest.get('sender', 'Unknown sender')}"
        )
        self.date.setText(human_when(latest.get("received_at")))
        blocks: list[str] = []
        self._attachment_refs = []
        for index, message in enumerate(rows):
            body = str(message.get("body") or message.get("snippet") or "").strip()
            if count > 1:
                blocks.append(
                    f"{message.get('sender', 'Unknown sender')} · "
                    f"{human_when(message.get('received_at'))}\n{body}"
                )
            else:
                blocks.append(body)
            for attachment_index, item in enumerate(
                self.window.store.mail_attachments(int(message["id"]))
            ):
                self._attachment_refs.append(
                    {
                        "mail_id": int(message["id"]),
                        "uid": str(message.get("uid") or ""),
                        "folder": str(message.get("folder") or "INBOX"),
                        "index": attachment_index,
                        "attachment": item,
                    }
                )
            self.window.store.mark_mail_seen(int(message["id"]))
            row = self._rows.get(key)
            if row:
                row.mark_seen()
        self.body.setPlainText("\n\n────────────────\n\n".join(blocks))
        self._render_attachments()
        self.window.refresh("home")

    def _render_attachments(self) -> None:
        clear_layout(self.attachment_layout)
        if not self._attachment_refs:
            self.attachment_label.hide()
            return
        self.attachment_label.show()
        self.attachment_label.setText(
            f"ATTACHMENT{'S' if len(self._attachment_refs) != 1 else ''}"
        )
        for ref in self._attachment_refs[:12]:
            item = ref["attachment"]
            row = QFrame()
            row.setObjectName("FlatCard")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(9, 5, 5, 5)
            row_layout.setSpacing(8)
            icon = QLabel()
            icon.setPixmap(icons.pixmap("file", PALETTE["accent_dark"], 16))
            row_layout.addWidget(icon)
            size = int(item.get("size", 0) or 0)
            label = QLabel(
                f"{item.get('filename') or 'attachment'} · "
                f"{max(1, size // 1024)} KB"
            )
            label.setWordWrap(True)
            row_layout.addWidget(label, 1)
            preview = PillButton("Preview", "arrow-up-right", "quiet")
            preview.clicked.connect(
                lambda _checked=False, chosen=ref: self._preview_attachment(chosen)
            )
            row_layout.addWidget(preview)
            save = PillButton("Save a copy", "download", "quiet")
            save.clicked.connect(
                lambda _checked=False, chosen=ref: self._save_attachment(chosen)
            )
            row_layout.addWidget(save)
            self.attachment_layout.addWidget(row)

    def _save_attachment(self, ref: dict) -> None:
        filename = str(ref["attachment"].get("filename") or "attachment")
        safe = re.sub(r'[<>:"/\\|?*]+', "-", filename).strip(" .-") or "attachment"
        suggested = Path.home() / "Downloads" / safe
        target, _filter = QFileDialog.getSaveFileName(
            self, "Save attachment", str(suggested)
        )
        if not target:
            return
        self.status.setText(f"Downloading {safe}…")
        thread = threading.Thread(
            target=self._attachment_worker,
            args=(ref, target),
            name="snugger-mail-attachment",
            daemon=True,
        )
        thread.start()

    def _attachment_worker(self, ref: dict, target: str) -> None:
        try:
            filename, _content_type, payload = fetch_attachment(
                self.window.config,
                ref["uid"],
                int(ref["index"]),
                folder=ref["folder"],
            )
        except MailError as exc:
            self.attachment_failed.emit(str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            self.attachment_failed.emit(f"Unexpected attachment error: {exc}")
        else:
            self.attachment_ready.emit(filename, payload, target)

    def _on_attachment_ready(self, filename: str, payload: object, target: str) -> None:
        try:
            Path(target).write_bytes(payload if isinstance(payload, bytes) else b"")
        except OSError as exc:
            self.attachment_failed.emit(f"Could not save {filename}: {exc}")
            return
        self.window.store.log_activity("mail", f"saved attachment: {filename}", "safe")
        self.status.setStyleSheet(f"color: {PALETTE['sage']};")
        self.status.setText(f"Saved {filename} to {target}.")

    def _preview_attachment(self, ref: dict) -> None:
        if self._previewing:
            return
        self._previewing = True
        filename = str(ref["attachment"].get("filename") or "attachment")
        self.status.setStyleSheet("")
        self.status.setText(f"Fetching {filename} for a local preview…")
        threading.Thread(
            target=self._preview_worker,
            args=(ref,),
            name="snugger-mail-preview",
            daemon=True,
        ).start()

    def _preview_worker(self, ref: dict) -> None:
        try:
            filename, content_type, payload = fetch_attachment(
                self.window.config,
                ref["uid"],
                int(ref["index"]),
                folder=ref["folder"],
            )
        except MailError as exc:
            self.preview_failed.emit(str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            self.preview_failed.emit(f"Unexpected attachment error: {exc}")
        else:
            self.preview_ready.emit(ref, filename, content_type, payload)

    def _on_preview_ready(
        self, ref: dict, filename: str, content_type: str, payload: object
    ) -> None:
        self._previewing = False
        data = payload if isinstance(payload, bytes) else b""
        self.status.setStyleSheet("")
        self.status.setText(f"Previewing {filename} locally.")
        AttachmentPreviewDialog(
            self.window,
            filename,
            content_type,
            data,
            lambda: self._save_attachment(ref),
            self,
        ).exec()
        self.status.setText(f"Closed the preview of {filename}. Nothing was changed.")

    def _on_preview_failed(self, error: str) -> None:
        self._previewing = False
        self.status.setStyleSheet(f"color: {PALETTE['danger']};")
        self.status.setText(error)

    def _on_attachment_failed(self, error: str) -> None:
        self.status.setStyleSheet(f"color: {PALETTE['danger']};")
        self.status.setText(error)

    # --------------------------------------------------------------- actions

    def _summarize(self) -> None:
        self.status.setText("Asking Snugger to summarize the inbox…")
        self.window.send_to_chat(
            "Use summarize_inbox to read the latest messages in full and "
            "summarize what matters. Group by urgency, name the sender, and "
            "mention any deadline. Do not send or change any mail."
        )

    def _thread_head(self) -> tuple[str, str]:
        if self._selected_thread:
            rows = self.window.store.thread_messages(self._selected_thread)
        elif self._selected_id:
            row = self.window.store.get_mail(self._selected_id)
            rows = [row] if row else []
        else:
            rows = []
        if not rows:
            return "", ""
        latest = rows[-1]
        return (
            str(latest.get("subject") or "(no subject)"),
            str(latest.get("sender") or "the sender"),
        )

    def _summarize_thread(self) -> None:
        subject, sender = self._thread_head()
        if not subject:
            return
        self.status.setText("Asking Snugger to summarize this thread…")
        self.window.send_to_chat(
            f"Read my cached email thread {subject!r} with read_email_thread and "
            f"summarize it. The latest message is from {sender}. List the key "
            "points, any decision, and anything I need to do. Do not send or "
            "change any mail."
        )

    def _show_drafts(self) -> None:
        dialog = DraftsDialog(self.window, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.chosen:
            return
        draft = dialog.chosen
        ComposeDialog(
            self.window,
            str(draft.get("recipient") or ""),
            str(draft.get("subject") or ""),
            str(draft.get("body") or ""),
            self,
        ).exec()

    def _draft_reply(self) -> None:
        subject, sender = self._thread_head()
        if not subject:
            return
        self.status.setText("Asking Snugger to draft a reply…")
        self.window.send_to_chat(
            f"Read my cached email thread {subject!r} with read_email_thread, then "
            f"draft a concise, friendly reply to {sender}. Use draft_email to save "
            "it locally. Do not send it and do not change any mail."
        )

    def _reply(self) -> None:
        if self._selected_id is None:
            return
        message = self.window.store.get_mail(self._selected_id)
        if not message:
            return
        recipient = _email_address(str(message.get("sender") or ""))
        subject = str(message.get("subject") or "")
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}" if subject else "Re:"
        original = str(message.get("body") or message.get("snippet") or "")
        quoted = "\n".join(f"> {line}" for line in original.splitlines()[:40])
        body = (
            f"\n\nOn {human_when(message.get('received_at'))}, "
            f"{message.get('sender', '')} wrote:\n{quoted}"
        )
        ComposeDialog(self.window, recipient, subject, body, self).exec()

    def _find_tasks(self) -> None:
        if self._selected_thread:
            rows = self.window.store.thread_messages(self._selected_thread)
        elif self._selected_id:
            row = self.window.store.get_mail(self._selected_id)
            rows = [row] if row else []
        else:
            rows = []
        if not rows:
            return
        latest = rows[-1]
        candidates: list[str] = []
        for message in rows[-3:]:
            for item in extract_task_candidates(
                subject=str(latest.get("subject") or ""),
                body=str(message.get("body") or message.get("snippet") or ""),
            ):
                if item not in candidates:
                    candidates.append(item)
        dialog = EmailTasksDialog(
            self.window,
            str(latest.get("subject") or "(no subject)"),
            candidates[:8],
            self,
        )
        dialog.exec()
        if dialog.added:
            self.status.setStyleSheet(f"color: {PALETTE['sage']};")
            self.status.setText(
                f"Added {dialog.added} task(s) to your list. Nothing was sent."
            )
            self.window.refresh("tasks")
            self.window.refresh("home")
