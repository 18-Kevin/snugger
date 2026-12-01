"""Photos, videos and files, with calm ways to open or share them."""

from __future__ import annotations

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
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ...media import MediaItem, counts, kind_for, recent_media
from .. import icons
from ..theme import PALETTE, display_font
from ..utils import clear_layout, scroll_page
from ..widgets import EmptyState, IconButton, PageHeader, PillButton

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

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._items: list[MediaItem] = []
        self._kind = "all"
        self._query = ""
        self._loading = False
        self._last_scan = 0.0
        self._scan_lock = threading.Lock()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Library",
            "Photos, videos and files",
            "Everything already on this laptop. Open it, find it, or make a copy "
            "to share. Nothing is uploaded.",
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
        layout.addLayout(toolbar)

        self.status = QLabel("")
        self.status.setObjectName("Tiny")
        layout.addWidget(self.status)

        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        layout.addWidget(self.list_host)

        self.scan_finished.connect(self._show_items)
        self.scan_failed.connect(self._show_error)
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

    def _show_error(self, error: str) -> None:
        self._loading = False
        self.status.setText(f"Could not read the folders: {error}")

    def _show_items(self, items: list[MediaItem]) -> None:
        self._loading = False
        self._items = list(items)
        self._render()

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
