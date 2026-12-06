"""A conversation's local editor, with previews and explicit export."""

from __future__ import annotations

import csv
import io
import logging
import re
import sqlite3
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
)

from ..artifact_export import office_bytes
from ..knownfolders import documents
from .markdown import render_markdown
from .theme import display_font, mono_font
from .widgets import ConfirmDialog, IconButton, PillButton

log = logging.getLogger(__name__)

FORMATS = {
    "md": "Markdown",
    "txt": "Plain text",
    "csv": "CSV",
    "py": "Python",
    "js": "JavaScript",
    "ts": "TypeScript",
    "html": "HTML source",
    "css": "CSS",
    "json": "JSON",
    "sql": "SQL",
}
CODE_FORMATS = {
    "markdown": "md", "text": "txt", "python": "py", "javascript": "js",
    "typescript": "ts",
}
MAX_CONTENT = 300_000


def code_format(language: str) -> str:
    key = CODE_FORMATS.get(language, language)
    return key if key in FORMATS else "txt"


def _csv_preview(source: str) -> str:
    from html import escape
    from itertools import islice
    try:
        rows = list(islice(csv.reader(io.StringIO(source)), 26))
    except csv.Error:
        return "<p>Could not read this CSV. Check the source tab.</p>"
    if not rows:
        return ""
    heading, *body = rows[:25]
    header = "".join(f"<th>{escape(cell)}</th>" for cell in heading[:12])
    cells = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row[:12]) + "</tr>"
        for row in body
    )
    return '<table border="1" cellpadding="5"><tr>' + header + "</tr>" + cells + "</table>"


def write_artifact(path: Path, data: bytes) -> None:
    """Commit a user-selected export atomically, including on Windows."""
    target = QSaveFile(str(path))
    if not target.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(target.errorString())
    if target.write(data) != len(data):
        target.cancelWriting()
        raise OSError(target.errorString())
    if not target.commit():
        raise OSError(target.errorString())


class ArtifactPanel(QFrame):
    closed = Signal()
    changed = Signal()
    visibility_changed = Signal()

    def __init__(self, store) -> None:
        super().__init__()
        self.store = store
        self.setObjectName("ArtifactPanel")
        self.setMinimumWidth(298)
        self.conversation_id = 0
        self.artifact_id = 0
        self._loading = False
        self._dirty = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        heading = QLabel("Artifacts")
        heading.setFont(display_font(18))
        header.addWidget(heading)
        header.addStretch()
        close = IconButton("close", "Close artifacts")
        close.clicked.connect(self.close_panel)
        header.addWidget(close)
        layout.addLayout(header)

        pick = QHBoxLayout()
        self.selector = QComboBox()
        self.selector.setMinimumContentsLength(12)
        self.selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setAccessibleName("Saved artifacts")
        self.selector.activated.connect(self._pick)
        pick.addWidget(self.selector, 1)
        new = IconButton("plus", "New artifact")
        new.clicked.connect(lambda: self.create())
        pick.addWidget(new)
        layout.addLayout(pick)

        self.title = QLineEdit()
        self.title.setMaxLength(100)
        self.title.setPlaceholderText("Artifact title")
        self.title.setAccessibleName("Artifact title")
        self.title.textEdited.connect(self._changed)
        layout.addWidget(self.title)

        self.format = QComboBox()
        self.format.setAccessibleName("Artifact format")
        for key, name in FORMATS.items():
            self.format.addItem(name, key)
        self.format.currentIndexChanged.connect(self._changed)
        layout.addWidget(self.format)

        self.tabs = QTabWidget()
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName("Artifact source")
        self.editor.setPlaceholderText("Write or paste content…")
        self.editor.textChanged.connect(self._changed)
        self.tabs.addTab(self.editor, "Edit")
        self.preview = QTextBrowser()
        self.preview.setAccessibleName("Artifact preview")
        self.preview.setOpenLinks(False)
        self.preview.setOpenExternalLinks(False)
        self.tabs.addTab(self.preview, "Preview")
        self.tabs.currentChanged.connect(self._refresh_preview)
        layout.addWidget(self.tabs, 1)

        actions = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setObjectName("Tiny")
        actions.addWidget(self.status, 1)
        self.delete_button = IconButton("trash", "Delete artifact")
        self.delete_button.clicked.connect(self._delete)
        actions.addWidget(self.delete_button)
        self.export_button = PillButton("Export")
        self.export_button.clicked.connect(self._export)
        actions.addWidget(self.export_button)
        layout.addLayout(actions)

        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(450)
        self._autosave.timeout.connect(self.flush)
        self._show_artifact(None)

    def set_scope(self, conversation_id: int) -> None:
        if self.conversation_id != conversation_id:
            self._autosave.stop()
            self.conversation_id = conversation_id
            self._show_artifact(None)
            self.hide()
            self._reload_list()

    def open_panel(self, artifact_id: int = 0) -> None:
        if not self.conversation_id:
            return
        self._reload_list()
        if artifact_id or not self.artifact_id:
            index = self.selector.findData(artifact_id)
            if self.selector.count():
                self._pick(max(0, index))
        self.show()
        self.selector.setFocus()

    def close_panel(self) -> None:
        if self.flush():
            self.hide()
            self.closed.emit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.visibility_changed.emit()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.visibility_changed.emit()

    def create(self, title: str = "Untitled artifact", kind: str = "md", source: str = "") -> None:
        if not self.conversation_id or not self.flush():
            return
        self.show()
        if len(source) > MAX_CONTENT:
            self.status.setText("This artifact exceeds the editor limit.")
            return
        try:
            artifact_id = self.store.create_artifact(self.conversation_id, title, kind, source)
            row = self.store.get_artifact(self.conversation_id, artifact_id)
        except sqlite3.Error:
            log.exception("Could not create the artifact")
            self.status.setText("Could not create the artifact.")
            return
        if row is None:
            self.status.setText("This conversation is no longer available.")
            return
        self._show_artifact(row)
        self._reload_list()
        self.changed.emit()
        self.editor.setFocus()

    def _pick(self, index: int) -> None:
        wanted = self.selector.itemData(index)
        if not self.flush():
            self.selector.setCurrentIndex(self.selector.findData(self.artifact_id))
            return
        self._show_artifact(self.store.get_artifact(self.conversation_id, wanted))
        self._reload_list()

    def _reload_list(self) -> None:
        self.selector.clear()
        for row in self.store.list_artifacts(self.conversation_id):
            self.selector.addItem(row["title"], row["id"])
        self.selector.setCurrentIndex(self.selector.findData(self.artifact_id))

    def _show_artifact(self, row: dict | None) -> None:
        self._loading = True
        self.artifact_id = row["id"] if row else 0
        self.title.setText(row["title"] if row else "")
        self.format.setCurrentIndex(max(0, self.format.findData(row["format"] if row else "md")))
        self.editor.setPlainText(row["content"] if row else "")
        self.tabs.setCurrentIndex(0)
        for widget in (self.title, self.format, self.tabs, self.export_button, self.delete_button):
            widget.setEnabled(row is not None)
        self.status.setText("Saved locally" if row else "Use + to create an artifact.")
        self._dirty = False
        self._loading = False
        self._refresh_preview()

    def _changed(self) -> None:
        if self._loading or not self.artifact_id:
            return
        self._dirty = True
        self.status.setText("Saving…")
        self._autosave.start()
        self._refresh_preview()

    def flush(self) -> bool:
        self._autosave.stop()
        if not self._dirty:
            return True
        content = self.editor.toPlainText()
        if len(content) > MAX_CONTENT:
            self.status.setText("Shorten this artifact before saving.")
            return False
        title = self.title.text().strip() or "Untitled artifact"
        kind = self.format.currentData()
        try:
            saved = self.store.update_artifact(
                self.conversation_id, self.artifact_id, title, kind, content,
            )
        except sqlite3.Error:
            log.exception("Could not save the artifact")
            saved = False
        if not saved:
            self.status.setText("Could not save. You can still export your edits.")
            return False
        self._dirty = False
        self.status.setText("Saved locally")
        self._reload_list()
        return True

    def _refresh_preview(self) -> None:
        kind = self.format.currentData()
        self.editor.setFont(mono_font(11) if kind not in {"md", "txt"} else self.font())
        if self.tabs.currentIndex() != 1:
            return
        source = self.editor.toPlainText()[:MAX_CONTENT]
        if kind == "md":
            self.preview.setHtml(render_markdown(source))
        elif kind == "csv":
            self.preview.setHtml(_csv_preview(source))
        else:
            self.preview.setPlainText(source)

    def _export(self) -> None:
        kind = self.format.currentData()
        menu = QMenu(self.export_button)
        menu.addAction(f"{FORMATS[kind]} (.{kind})", lambda: self._export_as(kind))
        formats = (
            [("Word document", "docx"), ("PowerPoint presentation", "pptx")]
            if kind in {"md", "txt"}
            else [("Excel workbook", "xlsx")] if kind == "csv" else []
        )
        for label, extension in formats:
            action = menu.addAction(f"{label} (.{extension})")
            action.triggered.connect(lambda _, ext=extension: self._export_as(ext))
        menu.exec(self.export_button.mapToGlobal(self.export_button.rect().bottomLeft()))
        menu.deleteLater()

    def _export_as(self, extension: str) -> None:
        name = re.sub(r"[^\w -]", "", self.title.text()).strip()[:80] or "Artifact"
        dialog = QFileDialog(self, "Export artifact", str(documents()))
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter(f"{extension.upper()} files (*.{extension})")
        dialog.setDefaultSuffix(extension)
        dialog.selectFile(f"{name}.{extension}")
        if not dialog.exec():
            return
        try:
            source = self.editor.toPlainText()
            data = (
                office_bytes(source, extension)
                if extension in {"docx", "pptx", "xlsx"}
                else source.encode("utf-8")
            )
            write_artifact(Path(dialog.selectedFiles()[0]), data)
        except (OSError, ValueError, csv.Error) as exc:
            self.status.setText(f"Export failed. {exc}")
            return
        self.status.setText("Exported")

    def _delete(self) -> None:
        dialog = ConfirmDialog(
            "Delete artifact?", "The local artifact and its current edits will be removed.", self,
        )
        if not dialog.exec():
            return
        try:
            self.store.delete_artifact(self.conversation_id, self.artifact_id)
        except sqlite3.Error:
            log.exception("Could not delete the artifact")
            self.status.setText("Could not delete the artifact.")
            return
        self._autosave.stop()
        self._show_artifact(None)
        self._reload_list()
        self.changed.emit()
