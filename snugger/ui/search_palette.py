"""The search palette: one box for pages, tasks, mail, files and actions."""

from __future__ import annotations

import os
import webbrowser
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QColor

from ..knownfolders import desktop, documents, downloads, pictures, videos
from ..localsearch import SearchEngine, SearchHit
from . import icons
from .theme import PALETTE, display_font, kicker_font

EXECUTABLE_SUFFIXES = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".reg", ".scr", ".lnk"}


class SearchInput(QLineEdit):
    moved = Signal(int)
    chosen = Signal()
    dismissed = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Down:
            self.moved.emit(1)
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            self.moved.emit(-1)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.chosen.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class HitRow(QWidget):
    def __init__(self, hit: SearchHit) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(11)

        badge = QFrame()
        badge.setFixedSize(36, 36)
        badge.setStyleSheet(
            f"background: {PALETTE['accent_soft']}; border-radius: 10px;"
        )
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon = QLabel()
        icon.setPixmap(icons.pixmap(hit.icon, PALETTE["accent_dark"], 18))
        badge_layout.addWidget(icon)
        layout.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel(hit.title if len(hit.title) <= 80 else hit.title[:77] + "…")
        title.setStyleSheet("font-weight: 600; font-size: 13px;")
        subtitle = QLabel(
            hit.subtitle if len(hit.subtitle) <= 108 else hit.subtitle[:105] + "…"
        )
        subtitle.setObjectName("Tiny")
        text.addWidget(title)
        if hit.subtitle:
            text.addWidget(subtitle)
        layout.addLayout(text, 1)

        category = QLabel(hit.category.upper())
        category.setObjectName("Tiny")
        category.setFont(kicker_font())
        layout.addWidget(category, 0, Qt.AlignmentFlag.AlignVCenter)


class NoteDialog(QDialog):
    def __init__(self, note: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Note")
        self.setModal(True)
        self.resize(620, 480)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        title = QLabel(note.get("title", "Note"))
        title.setFont(display_font(22))
        title.setWordWrap(True)
        layout.addWidget(title)
        stamp = QLabel(str(note.get("updated_at") or note.get("created_at") or "")[:16])
        stamp.setObjectName("Tiny")
        layout.addWidget(stamp)

        body = QTextEdit()
        body.setReadOnly(True)
        body.setPlainText(note.get("body", ""))
        layout.addWidget(body, 1)
        close = QPushButton("Close")
        close.setProperty("variant", "ghost")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        layout.addLayout(row)


class SearchPalette(QDialog):
    files_changed = Signal()

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self.engine: SearchEngine = window.search
        self._hits: list[SearchHit] = []
        self._row = 0
        self._online = False

        self.setWindowTitle("Search Snugger")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedSize(760, 600)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)

        card = QFrame()
        card.setObjectName("SearchCard")
        card.setStyleSheet(
            f"QFrame#SearchCard {{ background: {PALETTE['card']}; "
            f"border: 1px solid {PALETTE['line']}; border-radius: 18px; }}"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(42)
        shadow.setOffset(0, 14)
        shadow.setColor(QColor(35, 31, 26, 85))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        body = QVBoxLayout(card)
        body.setContentsMargins(18, 16, 18, 14)
        body.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        glyph = QLabel()
        glyph.setPixmap(icons.pixmap("search", PALETTE["accent_dark"], 21))
        top.addWidget(glyph)
        self.input = SearchInput()
        self.input.setObjectName("SearchBox")
        self.input.setPlaceholderText(
            "Search pages, conversations, notes, tasks, mail, files, documents and actions…"
        )
        self.input.setStyleSheet(
            f"QLineEdit#SearchBox {{ border: none; background: transparent; "
            f"color: {PALETTE['ink']}; font-size: 19px; padding: 6px 2px; }}"
        )
        self.input.textChanged.connect(self._schedule)
        self.input.moved.connect(self._move)
        self.input.chosen.connect(self._choose)
        self.input.dismissed.connect(self.reject)
        top.addWidget(self.input, 1)
        esc = QLabel("ESC")
        esc.setObjectName("Tiny")
        esc.setStyleSheet(
            f"border: 1px solid {PALETTE['line_strong']}; border-radius: 6px; "
            "padding: 2px 6px; font-size: 9px;"
        )
        top.addWidget(esc)
        body.addLayout(top)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {PALETTE['line']};")
        body.addWidget(line)

        self.list = QListWidget()
        self.list.setObjectName("SearchResults")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setStyleSheet(
            f"QListWidget#SearchResults {{ background: transparent; border: none; }}"
            f"QListWidget#SearchResults::item {{ border-radius: 10px; margin: 1px 0; }}"
            f"QListWidget#SearchResults::item:selected {{ background: {PALETTE['accent_soft']}; }}"
            f"QListWidget#SearchResults::item:hover {{ background: {PALETTE['card_alt']}; }}"
        )
        self.list.itemClicked.connect(self._choose)
        self.list.itemActivated.connect(self._choose)
        body.addWidget(self.list, 1)

        footer = QHBoxLayout()
        hint = QLabel("↑ ↓ to move   ·   Enter to open   ·   Esc to close")
        hint.setObjectName("Tiny")
        footer.addWidget(hint)
        footer.addStretch(1)
        self.count = QLabel("")
        self.count.setObjectName("Tiny")
        footer.addWidget(self.count)
        body.addLayout(footer)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._populate)
        self.files_changed.connect(self._on_files_changed)

        self._populate()
        QTimer.singleShot(0, self.input.setFocus)

    # ------------------------------------------------------------------ results

    def _schedule(self) -> None:
        self._timer.start()

    def _on_files_changed(self) -> None:
        if self.input.text().strip():
            self._populate(keep_row=True)

    def _populate(self, keep_row: bool = False) -> None:
        current = self._row if keep_row else 0
        self._hits = self.engine.search(self.input.text(), 40)
        self.list.clear()
        self._row = 0
        for index, hit in enumerate(self._hits):
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 54))
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.list.addItem(item)
            self.list.setItemWidget(item, HitRow(hit))
        self.count.setText(
            f"{len(self._hits)} result{'s' if len(self._hits) != 1 else ''}"
        )
        if self._hits:
            self._row = max(0, min(current, len(self._hits) - 1))
            self.list.setCurrentRow(self._row)
        self.input.setFocus()

    def _move(self, delta: int) -> None:
        if not self._hits:
            return
        self._row = (self._row + delta) % len(self._hits)
        self.list.setCurrentRow(self._row)

    def _choose(self, *_args) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        if index is None or not (0 <= int(index) < len(self._hits)):
            return
        self._activate(self._hits[int(index)])

    def _activate(self, hit: SearchHit) -> None:
        self.accept()
        self._run(hit)

    def _run(self, hit: SearchHit) -> None:
        window = self.window
        if hit.action == "page":
            window.show_page(hit.payload)
            return
        if hit.action == "action":
            self._action(hit.payload)
            return
        if hit.action == "conversation":
            window.open_conversation(int(hit.payload))
            return
        if hit.action == "task":
            window.show_page("tasks")
            window.pages["tasks"].open_task(int(hit.payload))
            return
        if hit.action == "mail":
            window.show_page("mail")
            window.pages["mail"].open_mail(int(hit.payload))
            return
        if hit.action == "event":
            window.show_page("calendar")
            window.pages["calendar"].open_event(int(hit.payload))
            return
        if hit.action == "note":
            note = window.store.get_note(int(hit.payload))
            if note:
                NoteDialog(note, window).exec()
            return
        if hit.action == "file":
            self._open_file(Path(hit.payload))
            return
        if hit.action == "document":
            try:
                document_id, page = hit.payload.split(":", 1)
            except ValueError:
                return
            window.show_page("files")
            window.pages["files"].open_document(int(document_id), int(page or 0))
            return
        if hit.action == "ask":
            window.send_to_chat(hit.payload)
            return
        if hit.action == "browser":
            webbrowser.open(f"https://duckduckgo.com/?q={quote(hit.payload)}")
            return

    def _open_file(self, path: Path) -> None:
        if path.suffix.lower() in EXECUTABLE_SUFFIXES:
            if not self.window.confirm(
                "Open this program?",
                f"{path.name}\n\nSnugger found this in your files. Only continue if "
                "you recognise it.",
            ):
                return
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError as exc:
            self.window.notify("Could not open", f"{path.name}: {exc}")

    def _action(self, action: str) -> None:
        window = self.window
        if action == "new_task":
            window.show_page("tasks")
            QTimer.singleShot(0, window.pages["tasks"].open_new_task)
        elif action == "new_event":
            window.show_page("calendar")
            QTimer.singleShot(0, window.pages["calendar"].open_new_event)
        elif action == "check_inbox":
            window.show_page("mail")
        elif action == "talk":
            window.listen_now()
        elif action == "share_file":
            window.show_page("files")
            QTimer.singleShot(0, window.pages["files"].open_share_picker)
        elif action == "index_document":
            window.show_page("files")
            QTimer.singleShot(0, window.pages["files"].open_index_picker)
        elif action == "organise_file":
            window.show_page("files")
            QTimer.singleShot(0, window.pages["files"].open_organise_picker)
        elif action == "providers":
            window.show_page("settings")
            QTimer.singleShot(0, window.pages["settings"].focus_providers)
        elif action == "open_downloads":
            os.startfile(str(downloads()))  # type: ignore[attr-defined]
        elif action == "open_documents":
            os.startfile(str(documents()))  # type: ignore[attr-defined]
        elif action == "open_pictures":
            os.startfile(str(pictures()))  # type: ignore[attr-defined]
        elif action == "open_videos":
            os.startfile(str(videos()))  # type: ignore[attr-defined]

    # ------------------------------------------------------------------- window

    def showEvent(self, event) -> None:
        parent = self.window
        if parent is not None:
            center: QPoint = parent.frameGeometry().center()
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)
        super().showEvent(event)
        self.engine.on_files_changed = self.files_changed.emit
        self.engine.refresh_files()

    def closeEvent(self, event) -> None:
        if self.engine.on_files_changed is not None:
            self.engine.on_files_changed = None
        super().closeEvent(event)
