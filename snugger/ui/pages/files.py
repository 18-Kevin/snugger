"""Photos, videos and files, with calm ways to open or share them."""

from __future__ import annotations

import re
import shutil
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import Qt, QTimer, Signal
from shiboken6 import isValid
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...documents import (
    DocumentError,
    SUPPORTED_SUFFIXES,
    index_document as index_local_document,
    ocr_status,
)
from ...media import MediaItem, counts, kind_for, recent_media
from ...safety import SafetyError, resolve_read_path, resolve_write_path
from .. import icons
from ..theme import PALETTE, display_font
from ..utils import clear_layout, scroll_page
from ..widgets import Card, ConfirmDialog, EmptyState, IconButton, PageHeader, PillButton

KIND_LABELS = {"photo": "Photo", "video": "Video", "file": "File"}


def _preview(item: MediaItem, width: int = 96, height: int = 66) -> QLabel:
    label = QLabel()
    label.setFixedSize(width, height)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet(
        f"background: {PALETTE['paper_deep']}; border-radius: 9px;"
    )
    if item.kind == "photo":
        pixmap = QPixmap(str(item.path))
        if not pixmap.isNull():
            label.setPixmap(
                pixmap.scaled(
                    width,
                    height,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            label.setStyleSheet("border-radius: 9px;")
            return label
    name = "video" if item.kind == "video" else "file"
    label.setPixmap(icons.pixmap(name, PALETTE["accent_dark"], 28))
    return label


def _copy_text(text: str) -> None:
    QApplication.clipboard().setText(text)


class DocumentDialog(QDialog):
    """Preview the locally indexed pages, without uploading the file."""

    def __init__(
        self,
        window,
        document: dict,
        start_page: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or window)
        self.window = window
        self.document = document
        self.chunks = window.store.document_chunks(int(document["id"]))
        self.setWindowTitle(document.get("title", "Document"))
        self.setModal(True)
        self.resize(760, 640)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(9)
        title = QLabel(document.get("title", "Document"))
        title.setFont(display_font(22))
        title.setWordWrap(True)
        layout.addWidget(title)
        meta = QLabel(
            f"{int(document.get('pages', 1) or 1)} page(s) · "
            f"indexed {str(document.get('indexed_at') or '')[:16].replace('T', ' ')} · "
            f"{document.get('path', '')}"
        )
        meta.setObjectName("Tiny")
        meta.setWordWrap(True)
        layout.addWidget(meta)
        note = QLabel(
            "This preview comes from Snugger's local index. Ask about the document "
            "to get a fuller summary with page references."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        row = QHBoxLayout()
        row.addWidget(QLabel("Page"))
        self.page_choice = QComboBox()
        self.page_choice.addItem("All indexed pages", 0)
        for number in sorted({int(chunk.get("page", 1) or 1) for chunk in self.chunks}):
            self.page_choice.addItem(f"Page {number}", number)
        if start_page:
            index = self.page_choice.findData(int(start_page))
            if index >= 0:
                self.page_choice.setCurrentIndex(index)
        self.page_choice.currentIndexChanged.connect(self._show_page)
        row.addWidget(self.page_choice, 1)
        open_file = PillButton("Open file", "arrow-up-right", "quiet")
        open_file.clicked.connect(self._open_file)
        row.addWidget(open_file)
        layout.addLayout(row)

        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(False)
        layout.addWidget(self.text, 1)

        buttons = QHBoxLayout()
        ask = PillButton("Ask about this document", "sparkle", "primary")
        ask.clicked.connect(self._ask)
        close = PillButton("Close", variant="ghost")
        close.clicked.connect(self.accept)
        buttons.addWidget(ask)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._show_page()

    def _show_page(self) -> None:
        selected = int(self.page_choice.currentData() or 0)
        blocks: list[str] = []
        for chunk in self.chunks:
            page = int(chunk.get("page", 1) or 1)
            if selected and page != selected:
                continue
            heading = str(chunk.get("heading") or "").strip()
            label = f"Page {page}" + (f" · {heading}" if heading else "")
            blocks.append(f"{label}\n{'-' * len(label)}\n{chunk.get('content', '')}")
        self.text.setPlainText(
            "\n\n".join(blocks) if blocks else "This document has no indexed text."
        )

    def _open_file(self) -> None:
        path = Path(str(self.document.get("path") or ""))
        if not path.exists():
            self.window.notify("File not found", f"{path} is no longer there.")
            return
        try:
            import os

            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError as exc:
            self.window.notify("Could not open", f"{path.name}: {exc}")

    def _ask(self) -> None:
        page = int(self.page_choice.currentData() or 0)
        page_hint = f" (pages='{page}')" if page else ""
        self.window.send_to_chat(
            f"Read the document at {self.document.get('path')}{page_hint} and "
            "summarise its important points. Give page references for each point."
        )
        self.accept()


class DocumentRow(QFrame):
    open_requested = Signal(int)
    ask_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, document: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.setObjectName("FlatCard")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 8)
        layout.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(icons.pixmap("file", PALETTE["accent_dark"], 18))
        layout.addWidget(icon)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel(document.get("title", "Document"))
        title.setStyleSheet("font-weight: 600;")
        title.setWordWrap(True)
        meta = QLabel(
            f"{int(document.get('pages', 1) or 1)} page(s) · "
            f"{int(document.get('chunk_count', 0) or 0)} indexed section(s) · "
            f"{str(document.get('path') or '')}"
        )
        meta.setObjectName("Tiny")
        meta.setWordWrap(True)
        text.addWidget(title)
        text.addWidget(meta)
        layout.addLayout(text, 1)
        preview = IconButton("arrow-up-right", "Preview indexed pages", 30)
        preview.clicked.connect(
            lambda: self.open_requested.emit(int(document.get("id", 0) or 0))
        )
        layout.addWidget(preview)
        ask = IconButton("sparkle", "Ask about this document", 30)
        ask.clicked.connect(
            lambda: self.ask_requested.emit(int(document.get("id", 0) or 0))
        )
        layout.addWidget(ask)
        remove = IconButton("trash", "Remove from the index", 30, PALETTE["muted"])
        remove.clicked.connect(
            lambda: self.delete_requested.emit(int(document.get("id", 0) or 0))
        )
        layout.addWidget(remove)


class DocumentHitRow(QFrame):
    open_requested = Signal(int, int)

    def __init__(self, hit: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hit = hit
        self.setObjectName("FlatCard")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 8)
        layout.setSpacing(10)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        title = QLabel(f"{hit.get('title', 'Document')} — page {hit.get('page', 1)}")
        title.setStyleSheet("font-weight: 600;")
        title.setWordWrap(True)
        snippet = QLabel(str(hit.get("snippet") or ""))
        snippet.setObjectName("Tiny")
        snippet.setWordWrap(True)
        text.addWidget(title)
        text.addWidget(snippet)
        layout.addLayout(text, 1)
        open_button = IconButton("arrow-up-right", "Preview this page", 30)
        open_button.clicked.connect(
            lambda: self.open_requested.emit(
                int(hit.get("document_id", 0) or 0),
                int(hit.get("page", 1) or 1),
            )
        )
        layout.addWidget(open_button)


class ShareDialog(QDialog):
    """Copy, save or point at a file. Snugger never uploads anything itself."""

    def __init__(self, item: MediaItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.setWindowTitle("Share")
        self.setModal(True)
        self.setFixedWidth(510)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        heading = QLabel(f"Share {item.name}")
        heading.setFont(display_font(21))
        heading.setWordWrap(True)
        layout.addWidget(heading)

        body = QLabel(
            "Choose how to hand this file over. Copying the path is handy for "
            "chat and email; saving a copy makes a separate file you can drop "
            "into a shared folder or a USB drive. Snugger does not upload it."
        )
        body.setObjectName("Muted")
        body.setWordWrap(True)
        layout.addWidget(body)

        details = QLabel(
            f"{KIND_LABELS[item.kind]} · {item.size_label} · {item.modified_label}"
        )
        details.setObjectName("Tiny")
        layout.addWidget(details)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        copy_path = PillButton("Copy path", "share", "primary")
        copy_path.clicked.connect(self._copy_path)
        save_copy = PillButton("Save a copy", "download", "ghost")
        save_copy.clicked.connect(self._save_copy)
        actions.addWidget(copy_path)
        actions.addWidget(save_copy)
        actions.addStretch(1)
        layout.addLayout(actions)

        secondary = QHBoxLayout()
        secondary.setSpacing(8)
        show = PillButton("Show in folder", "folder", "quiet")
        show.clicked.connect(self._show)
        email = PillButton("Email a note", "mail", "quiet")
        email.clicked.connect(self._email)
        secondary.addWidget(show)
        secondary.addWidget(email)
        secondary.addStretch(1)
        close = PillButton("Close", variant="ghost")
        close.clicked.connect(self.accept)
        secondary.addWidget(close)
        layout.addLayout(secondary)

        self.status = QLabel("")
        self.status.setObjectName("Tiny")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def _copy_path(self) -> None:
        _copy_text(str(self.item.path))
        self.status.setText("Path copied. Paste it into a message or an email.")

    def _save_copy(self) -> None:
        suggested = Path.home() / "Documents" / "Snugger" / "Shared" / self.item.name
        suggested.parent.mkdir(parents=True, exist_ok=True)
        target, _filter = QFileDialog.getSaveFileName(
            self, "Save a shareable copy", str(suggested)
        )
        if not target:
            return
        destination = Path(target)
        try:
            if destination.resolve() == self.item.path.resolve():
                self.status.setText("That is the same file. Choose another name.")
                return
            shutil.copy2(self.item.path, destination)
        except OSError as exc:
            self.status.setText(f"Could not save the copy: {exc}")
            return
        self.status.setText(f"Saved a copy at {destination}")

    def _show(self) -> None:
        import subprocess

        subprocess.Popen(["explorer.exe", f"/select,{self.item.path}"])

    def _email(self) -> None:
        subject = quote(f"File: {self.item.name}")
        body = quote(
            f"Here is the file path:\n{self.item.path}\n\n"
            f"({self.item.size_label}, modified {self.item.modified_label})"
        )
        webbrowser.open(f"mailto:?subject={subject}&body={body}")
        self.status.setText("Opened your mail app with the file details.")


class KindCard(QFrame):
    clicked = Signal(str)

    def __init__(self, kind: str, title: str, icon_name: str) -> None:
        super().__init__()
        self.kind = kind
        self.setObjectName("Card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(94)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(12)

        badge = QFrame()
        badge.setFixedSize(42, 42)
        badge.setStyleSheet(
            f"background: {PALETTE['accent_soft']}; border-radius: 12px;"
        )
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon = QLabel()
        icon.setPixmap(icons.pixmap(icon_name, PALETTE["accent_dark"], 21))
        badge_layout.addWidget(icon)
        layout.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        self.value = QLabel("—")
        self.value.setFont(display_font(20))
        self.label = QLabel(title)
        self.label.setObjectName("Tiny")
        text.addWidget(self.value)
        text.addWidget(self.label)
        layout.addLayout(text, 1)

    def set_count(self, value: int, active: bool) -> None:
        self.value.setText(str(value))
        self.setStyleSheet(
            f"QFrame#Card {{ border: 1px solid "
            f"{PALETTE['accent'] if active else PALETTE['line']}; "
            f"border-radius: 16px; "
            f"background: {PALETTE['card_alt'] if active else PALETTE['card']}; }}"
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.kind)
        super().mousePressEvent(event)


class MediaRow(QFrame):
    share_requested = Signal(object)
    open_requested = Signal(object)

    def __init__(self, item: MediaItem) -> None:
        super().__init__()
        self.item = item
        self.setObjectName("FlatCard")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(12)

        layout.addWidget(_preview(item))

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        name = QLabel(item.name if len(item.name) <= 64 else item.name[:61] + "…")
        name.setStyleSheet("font-weight: 600;")
        name.setToolTip(str(item.path))
        meta = QLabel(
            f"{KIND_LABELS[item.kind]} · {item.size_label} · {item.modified_label}"
        )
        meta.setObjectName("Tiny")
        folder = QLabel(str(item.path.parent))
        folder.setObjectName("Tiny")
        folder.setToolTip(str(item.path.parent))
        text.addWidget(name)
        text.addWidget(meta)
        text.addWidget(folder)
        layout.addLayout(text, 1)

        open_button = IconButton("arrow-up-right", "Open this file", 34)
        open_button.clicked.connect(lambda: self.open_requested.emit(self.item))
        share_button = IconButton("share", "Share this file", 34)
        share_button.clicked.connect(lambda: self.share_requested.emit(self.item))
        layout.addWidget(open_button)
        layout.addWidget(share_button)


class FilesPage(QWidget):
    scan_finished = Signal(object)
    scan_failed = Signal(str)
    index_finished = Signal(object)
    index_failed = Signal(str)

    def __init__(self, window, defer_scan: bool = False) -> None:
        super().__init__(window)
        self.window = window
        self._items: list[MediaItem] = []
        self._kind = "all"
        self._query = ""
        self._loading = False
        self._last_scan = 0.0
        self._scan_lock = threading.Lock()
        self._indexing = False
        self._disposed = False
        self._documents: list[dict] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Library",
            "Photos, videos and files",
            "Everything already on this laptop. Open it, find it, index a document "
            "for local search, or make a copy to share. Nothing is uploaded.",
        )
        refresh = PillButton("Refresh", "refresh", "ghost")
        refresh.clicked.connect(self.scan)
        self.header.add_action(refresh)
        layout.addWidget(self.header)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.kind_cards: dict[str, KindCard] = {}
        for kind, title, icon_name in (
            ("all", "Everything", "folder"),
            ("photo", "Photos", "photo"),
            ("video", "Videos", "video"),
            ("file", "Files", "file"),
        ):
            card = KindCard(kind, title, icon_name)
            card.clicked.connect(self._set_kind)
            self.kind_cards[kind] = card
            cards.addWidget(card, 1)
        layout.addLayout(cards)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by file name…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_query)
        toolbar.addWidget(self.search, 1)
        self.share_file = PillButton("Share a file…", "share", "primary")
        self.share_file.clicked.connect(self._pick_and_share)
        toolbar.addWidget(self.share_file)
        self.organise_file = PillButton("Organise a file…", "folder", "ghost")
        self.organise_file.clicked.connect(self._pick_and_organise)
        toolbar.addWidget(self.organise_file)
        layout.addLayout(toolbar)

        self.status = QLabel("")
        self.status.setObjectName("Tiny")
        layout.addWidget(self.status)

        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        layout.addWidget(self.list_host)

        self.docs_card = Card()
        docs_head = QHBoxLayout()
        docs_head.setContentsMargins(0, 0, 0, 0)
        docs_title = QLabel("Document index")
        docs_title.setObjectName("CardTitle")
        docs_head.addWidget(docs_title)
        docs_head.addStretch(1)
        ask_docs = PillButton("Ask about documents", "sparkle", "quiet")
        ask_docs.clicked.connect(self._ask_documents)
        docs_head.addWidget(ask_docs)
        index_button = PillButton("Index a document…", "plus", "primary")
        index_button.clicked.connect(self._pick_and_index)
        docs_head.addWidget(index_button)
        self.docs_card.body.addLayout(docs_head)
        docs_note = QLabel(
            "PDF, Word, Excel, PowerPoint, text and images. Text is read locally and "
            "stored in this laptop's database; files are never uploaded."
        )
        docs_note.setObjectName("Muted")
        docs_note.setWordWrap(True)
        self.docs_card.body.addWidget(docs_note)
        supported, ocr_note = ocr_status()
        ocr_label = QLabel(
            ("Local OCR is ready. " if supported else "") + ocr_note
        )
        ocr_label.setObjectName("Tiny")
        ocr_label.setWordWrap(True)
        self.docs_card.body.addWidget(ocr_label)
        self.ocr_toggle = QCheckBox("Use local OCR for scanned pages (opt-in)")
        self.ocr_toggle.setChecked(False)
        self.ocr_toggle.setEnabled(supported)
        self.ocr_toggle.setToolTip(
            "When ticked, Snugger asks Tesseract on this laptop to read scans. "
            "Nothing is uploaded."
        )
        self.docs_card.body.addWidget(self.ocr_toggle)

        self.doc_search = QLineEdit()
        self.doc_search.setPlaceholderText("Search inside indexed documents…")
        self.doc_search.setClearButtonEnabled(True)
        self.doc_search.textChanged.connect(self._render_documents)
        self.docs_card.body.addWidget(self.doc_search)
        self.doc_status = QLabel("")
        self.doc_status.setObjectName("Tiny")
        self.doc_status.setWordWrap(True)
        self.docs_card.body.addWidget(self.doc_status)
        self.doc_list = QVBoxLayout()
        self.doc_list.setSpacing(6)
        self.docs_card.body.addLayout(self.doc_list)
        layout.addWidget(self.docs_card)

        self.scan_finished.connect(self._show_items)
        self.scan_failed.connect(self._show_error)
        self.index_finished.connect(self._on_indexed)
        self.index_failed.connect(self._on_index_failed)
        self._render_documents()
        # A theme rebuild recreates this page only to recolour it. Scanning
        # 180 files and building thumbnails during the switch would stall the
        # interface, so hold the scan until the page is actually opened.
        if not defer_scan:
            QTimer.singleShot(160, self.scan)

    # ------------------------------------------------------------------ scanning

    def scan(self, force: bool = True) -> None:
        if not isValid(self):
            return
        now = time.monotonic()
        if not force and now - self._last_scan < 30:
            return
        if self._loading or not self._scan_lock.acquire(blocking=False):
            return
        self._loading = True
        self._last_scan = now
        self.status.setText("Looking through Pictures, Videos, Downloads, Desktop and Documents…")
        threading.Thread(target=self._work, name="snugger-files", daemon=True).start()

    def _work(self) -> None:
        try:
            items = recent_media("all", 180)
        except Exception as exc:  # pragma: no cover - depends on the file system
            self._scan_lock.release()
            if isValid(self):
                self.scan_failed.emit(str(exc))
            return
        self._scan_lock.release()
        # The page can close while the daemon thread is still walking folders.
        if isValid(self):
            self.scan_finished.emit(items)

    def prepare_for_removal(self) -> None:
        """Ignore a scan that finishes while the page is being replaced."""
        self._disposed = True
        for signal, slot in (
            (self.scan_finished, self._show_items),
            (self.scan_failed, self._show_error),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _show_error(self, error: str) -> None:
        if self._disposed:
            return
        self._loading = False
        self.status.setText(f"Could not read the folders: {error}")

    def _show_items(self, items: list[MediaItem]) -> None:
        if self._disposed:
            return
        self._loading = False
        self._items = list(items)
        self._render()

    # ------------------------------------------------------------- documents

    def _pick_and_index(self) -> None:
        if self._indexing:
            return
        start = str(Path.home() / "Documents")
        filters = " ".join(
            f"*{suffix}" for suffix in sorted(SUPPORTED_SUFFIXES)
        )
        filter_text = f"Documents ({filters});;All files (*)"
        target, _filter = QFileDialog.getOpenFileName(
            self, "Choose a document to index", start, filter_text
        )
        if not target:
            return
        path = Path(target)
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            self.window.notify(
                "Unsupported file",
                f"{path.suffix or 'That file'} is not one of the supported document "
                "types.",
            )
            return
        allow_ocr = self.ocr_toggle.isChecked()
        self._indexing = True
        self.doc_status.setStyleSheet("")
        self.doc_status.setText(f"Indexing {path.name}…")
        threading.Thread(
            target=self._index_worker,
            args=(path, allow_ocr),
            name="snugger-index-document",
            daemon=True,
        ).start()

    def open_index_picker(self) -> None:
        self._pick_and_index()

    def _index_worker(self, path: Path, allow_ocr: bool) -> None:
        try:
            result = index_local_document(
                self.window.store, path, allow_ocr=allow_ocr
            )
        except DocumentError as exc:
            self.index_failed.emit(str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            self.index_failed.emit(f"I could not index {path.name}: {exc}")
        else:
            self.index_finished.emit(result)

    def _on_indexed(self, result: dict) -> None:
        self._indexing = False
        warning = f" Note: {result.get('warning')}" if result.get("warning") else ""
        self.doc_status.setStyleSheet(f"color: {PALETTE['sage']};")
        self.doc_status.setText(
            f"Indexed {result.get('title')} · {result.get('pages')} page(s), "
            f"{result.get('chunks')} section(s).{warning}"
        )
        self.window.store.log_activity(
            "file", f"indexed document: {result.get('title')}", "safe"
        )
        self._render_documents()

    def _on_index_failed(self, error: str) -> None:
        self._indexing = False
        self.doc_status.setStyleSheet(f"color: {PALETTE['danger']};")
        self.doc_status.setText(error)

    def _render_documents(self) -> None:
        clear_layout(self.doc_list)
        query = self.doc_search.text().strip()
        if query:
            hits = self.window.store.search_documents(query, 12)
            if not hits:
                self.doc_status.setStyleSheet("")
                self.doc_status.setText(
                    "No indexed document matches those words. Index a document first."
                )
                return
            self.doc_status.setStyleSheet("")
            self.doc_status.setText(
                f"{len(hits)} matching page{'s' if len(hits) != 1 else ''}."
            )
            for hit in hits:
                row = DocumentHitRow(hit)
                row.open_requested.connect(self._open_document)
                self.doc_list.addWidget(row)
            return
        documents = self.window.store.list_documents(100)
        if not documents:
            self.doc_status.setStyleSheet("")
            self.doc_status.setText(
                "No documents indexed yet. Choose one above to search inside it later."
            )
            return
        self.doc_status.setStyleSheet("")
        self.doc_status.setText(
            f"{len(documents)} indexed document{'s' if len(documents) != 1 else ''}."
        )
        for document in documents:
            row = DocumentRow(document)
            row.open_requested.connect(self._open_document)
            row.ask_requested.connect(self._ask_document)
            row.delete_requested.connect(self._delete_document)
            self.doc_list.addWidget(row)

    def _open_document(self, document_id: int, page: int = 0) -> None:
        document = self.window.store.get_document(int(document_id))
        if not document:
            return
        DocumentDialog(self.window, document, int(page or 0), self).exec()

    def open_document(self, document_id: int, page: int = 0) -> None:
        self._open_document(int(document_id), int(page or 0))

    def _ask_document(self, document_id: int) -> None:
        document = self.window.store.get_document(int(document_id))
        if not document:
            return
        self.window.send_to_chat(
            f"Read the document at {document['path']} and summarise its main points, "
            "with page references. Tell me if anything is unclear or missing."
        )

    def _ask_documents(self) -> None:
        self.window.send_to_chat(
            "Look through my indexed documents and tell me what is available. Then "
            "ask which one I want to summarise or search."
        )

    def _delete_document(self, document_id: int) -> None:
        document = self.window.store.get_document(int(document_id))
        if not document:
            return
        dialog = ConfirmDialog(
            "Remove this from the index?",
            f"“{document['title']}” will no longer be searchable in Snugger. "
            "The original file is not deleted.",
            self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.store.delete_document(int(document_id))
            self.window.store.log_activity(
                "file", f"removed from index: {document['title']}", "safe"
            )
            self._render_documents()

    # -------------------------------------------------------------------- display

    def _set_kind(self, kind: str) -> None:
        self._kind = kind
        self._render()

    def _on_query(self, text: str) -> None:
        self._query = text.strip().lower()
        self._render()

    def _filtered(self) -> list[MediaItem]:
        tokens = [token for token in self._query.split() if token]
        rows = []
        for item in self._items:
            if self._kind != "all" and item.kind != self._kind:
                continue
            name = item.name.lower()
            if tokens and not all(token in name for token in tokens):
                continue
            rows.append(item)
        return rows

    def _render(self) -> None:
        totals = counts(self._items)
        self.kind_cards["all"].set_count(len(self._items), self._kind == "all")
        for kind in ("photo", "video", "file"):
            self.kind_cards[kind].set_count(totals[kind], self._kind == kind)

        clear_layout(self.list_layout)
        rows = self._filtered()
        if not rows:
            if self._loading:
                return
            self.list_layout.addWidget(
                EmptyState(
                    "folder",
                    "Nothing here yet",
                    "Files from Pictures, Videos, Downloads, Desktop and Documents "
                    "appear here. Save something in one of those folders, then press "
                    "Refresh.",
                )
            )
            self.status.setText("")
            return

        self.status.setText(
            f"{len(rows)} item{'s' if len(rows) != 1 else ''} shown. "
            "Double-check anything you send."
        )
        for item in rows:
            row = MediaRow(item)
            row.open_requested.connect(self._open)
            row.share_requested.connect(self._share)
            self.list_layout.addWidget(row)

    def _open(self, item: MediaItem) -> None:
        try:
            import os

            os.startfile(str(item.path))  # type: ignore[attr-defined]
        except OSError as exc:
            self.window.toast.show_message("Could not open", f"{item.name}: {exc}")

    def _share(self, item: MediaItem) -> None:
        ShareDialog(item, self).exec()

    def open_share_picker(self) -> None:
        self._pick_and_share()

    def open_organise_picker(self) -> None:
        self._pick_and_organise()

    def _pick_and_organise(self) -> None:
        target, _filter = QFileDialog.getOpenFileName(
            self, "Choose a file to organise", str(Path.home() / "Documents")
        )
        if not target:
            return
        try:
            source = resolve_read_path(target)
        except SafetyError as exc:
            self.window.notify("Cannot organise that file", str(exc))
            return
        if not source.is_file():
            self.window.notify("Cannot organise that", "That path is not a file.")
            return
        raw_folder, accepted = QInputDialog.getText(
            self,
            "Organise file",
            "Optional subfolder, for example Receipts or Work:",
        )
        if not accepted:
            return
        folder = re.sub(
            r"\s+", " ", re.sub(r'[<>:"/\\|?*]+', "-", str(raw_folder or ""))
        ).strip(" .")
        try:
            destination_dir = resolve_write_path(
                Path("Organised") / folder if folder else "Organised"
            )
        except SafetyError as exc:
            self.window.notify("Cannot use that folder", str(exc))
            return
        destination = destination_dir / source.name
        if destination.exists():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            destination = (
                destination_dir / f"{source.stem} ({stamp}){source.suffix}"
            )
        if destination.resolve() == source.resolve():
            self.window.notify(
                "Nothing to move", f"{source.name} is already in that folder."
            )
            return
        detail = (
            f"Move:\n{source}\n\nTo:\n{destination}\n\n"
            "Snugger never overwrites an existing file; it adds a timestamped name "
            "if needed. The original location will no longer contain the file."
        )
        if not self.window.confirm("Move this file?", detail):
            return
        try:
            destination_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
        except OSError as exc:
            self.window.notify("Could not move that file", str(exc))
            return
        self.window.store.log_activity(
            "file", f"organised: {source.name}", "safe"
        )
        self.status.setStyleSheet(f"color: {PALETTE['sage']};")
        self.status.setText(f"Moved {source.name} to {destination}.")
        self.scan()

    def _pick_and_share(self) -> None:
        start = str(Path.home() / "Documents")
        target, _filter = QFileDialog.getOpenFileName(
            self, "Choose a file to share", start
        )
        if not target:
            return
        path = Path(target)
        try:
            stat = path.stat()
        except OSError as exc:
            self.window.toast.show_message("Could not read that file", str(exc))
            return
        ShareDialog(
            MediaItem(
                path=path,
                kind=kind_for(path),
                size=stat.st_size,
                modified=stat.st_mtime,
            ),
            self,
        ).exec()

    def refresh(self) -> None:
        self.scan(force=False)
        self._render_documents()
