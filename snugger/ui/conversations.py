"""Conversation picker, project context and message editing dialogs."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..knownfolders import documents
from ..ui.theme import PALETTE, display_font
from .widgets import ConfirmDialog, PillButton


def _filename(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', " ", title or "conversation")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()[:64] or "conversation"
    return cleaned


class ConversationRow(QWidget):
    def __init__(self, conversation: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(10)

        star = QLabel("★" if conversation.get("favourite") else "☆")
        star.setFixedWidth(18)
        star.setStyleSheet(
            f"color: {PALETTE['gold'] if conversation.get('favourite') else PALETTE['muted']};"
            " font-size: 15px;"
        )
        layout.addWidget(star)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel(str(conversation.get("title") or "Conversation"))
        title.setStyleSheet("font-weight: 600; font-size: 13px;")
        title.setTextFormat(Qt.TextFormat.PlainText)
        text.addWidget(title)

        bits = []
        count = int(conversation.get("message_count", 0) or 0)
        bits.append(f"{count} message{'s' if count != 1 else ''}")
        if conversation.get("folder"):
            bits.append(str(conversation["folder"]))
        if conversation.get("project"):
            bits.append(str(conversation["project"]))
        if conversation.get("archived"):
            bits.append("Archived")
        if conversation.get("summary"):
            bits.append("Summarised")
        stamp = str(conversation.get("updated_at", ""))[:16].replace("T", " ")
        if stamp:
            bits.append(stamp)
        subtitle = QLabel(" · ".join(bits))
        subtitle.setObjectName("Tiny")
        subtitle.setTextFormat(Qt.TextFormat.PlainText)
        text.addWidget(subtitle)
        layout.addLayout(text, 1)


class ConversationPicker(QDialog):
    """A searchable list of saved conversations and their controls."""

    FILTERS = (
        ("active", "Active"),
        ("favourites", "Favourites"),
        ("archived", "Archived"),
        ("all", "All"),
    )

    def __init__(self, window, *, projects_only: bool = False) -> None:
        super().__init__(window)
        self.window = window
        self.projects_only = projects_only
        title = "Projects" if projects_only else "Conversations"
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(780, 620)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)

        heading = QLabel(title)
        heading.setFont(display_font(22))
        layout.addWidget(heading)
        hint = QLabel(
            "Open an earlier project or start one with its own conversation and instructions."
            if projects_only else "Browse your saved conversations."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search projects…" if projects_only else "Search titles and messages…")
        self.search.textChanged.connect(self._schedule)
        filters.addWidget(self.search, 1)
        self.filter = QComboBox()
        for key, label in self.FILTERS:
            self.filter.addItem(label, key)
        self.filter.currentIndexChanged.connect(self._refresh)
        filters.addWidget(self.filter)
        self.folder = QComboBox()
        self.folder.currentIndexChanged.connect(self._refresh)
        filters.addWidget(self.folder)
        layout.addLayout(filters)

        self.list = QListWidget()
        self.list.setObjectName("ConversationList")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.itemActivated.connect(lambda _item: self._open())
        self.list.itemSelectionChanged.connect(self._sync_buttons)
        self.list.setStyleSheet(
            f"QListWidget#ConversationList {{ background: transparent; border: none; }}"
            f"QListWidget#ConversationList::item {{ border-radius: 10px; margin: 1px 0; }}"
            f"QListWidget#ConversationList::item:selected {{ background: {PALETTE['accent_soft']}; }}"
            f"QListWidget#ConversationList::item:hover {{ background: {PALETTE['card_alt']}; }}"
        )
        layout.addWidget(self.list, 1)

        self.count = QLabel("")
        self.count.setObjectName("Tiny")
        layout.addWidget(self.count)

        primary = QHBoxLayout()
        primary.setSpacing(8)
        self.open_button = PillButton("Open", "chat", "primary")
        self.open_button.clicked.connect(self._open)
        new_button = PillButton("New project" if projects_only else "New chat", "plus", "ghost")
        new_button.clicked.connect(self._new)
        primary.addWidget(new_button)
        if not projects_only:
            temporary = PillButton("Temporary", "sparkle", "ghost")
            temporary.clicked.connect(self._temporary)
            primary.addWidget(temporary)
        primary.addStretch(1)
        primary.addWidget(self.open_button)
        layout.addLayout(primary)

        secondary = QHBoxLayout()
        secondary.setSpacing(6)
        self.rename_button = PillButton("Rename", "edit", "quiet")
        self.rename_button.clicked.connect(self._rename)
        self.favourite_button = PillButton("Favourite", "star", "quiet")
        self.favourite_button.clicked.connect(self._favourite)
        self.folder_button = PillButton("Folder", "folder", "quiet")
        self.folder_button.clicked.connect(self._set_folder)
        self.project_button = PillButton("Project", "sparkle", "quiet")
        self.project_button.clicked.connect(self._project)
        self.archive_button = PillButton("Archive", "archive", "quiet")
        self.archive_button.clicked.connect(self._archive)
        self.summary_button = PillButton("Summarise", "file", "quiet")
        self.summary_button.clicked.connect(self._summarise)
        self.export_button = PillButton("Export", "download", "quiet")
        self.export_button.clicked.connect(self._export)
        self.delete_button = PillButton("Delete", "trash", "quiet")
        self.delete_button.clicked.connect(self._delete)
        for button in (
            self.rename_button,
            self.favourite_button,
            self.folder_button,
            self.project_button,
            self.archive_button,
            self.summary_button,
            self.export_button,
            self.delete_button,
        ):
            secondary.addWidget(button)
        secondary.addStretch(1)
        layout.addLayout(secondary)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._refresh)
        self._reload_folders()
        self._refresh()

    # ------------------------------------------------------------------ data

    def _reload_folders(self) -> None:
        current = self.folder.currentData()
        self.folder.blockSignals(True)
        self.folder.clear()
        self.folder.addItem("All folders", None)
        self.folder.addItem("No folder", "")
        for name in self.window.store.conversation_folders():
            self.folder.addItem(name, name)
        index = self.folder.findData(current)
        self.folder.setCurrentIndex(index if index >= 0 else 0)
        self.folder.blockSignals(False)

    def _schedule(self) -> None:
        self._timer.start()

    def _conversations(self) -> list[dict]:
        mode = str(self.filter.currentData() or "active")
        query = self.search.text().strip()
        folder = self.folder.currentData()
        if query:
            rows = self.window.store.search_conversations(query, 200, projects_only=self.projects_only)
        else:
            include_archived = mode in {"archived", "all"}
            rows = self.window.store.list_conversations(
                include_archived=include_archived, limit=300, projects_only=self.projects_only
            )
        if mode == "active":
            rows = [row for row in rows if not row.get("archived")]
        elif mode == "favourites":
            rows = [row for row in rows if row.get("favourite") and not row.get("archived")]
        elif mode == "archived":
            rows = [row for row in rows if row.get("archived")]
        if folder is not None:
            rows = [row for row in rows if str(row.get("folder") or "") == folder]
        return rows

    def _refresh(self) -> None:
        self._reload_folders()
        selected = self._selected_id()
        rows = self._conversations()
        self.list.clear()
        for conversation in rows:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, int(conversation["id"]))
            item.setSizeHint(ConversationRow(conversation).sizeHint())
            self.list.addItem(item)
            self.list.setItemWidget(item, ConversationRow(conversation))
        unit = "project" if self.projects_only else "conversation"
        self.count.setText(f"{len(rows)} {unit}{'s' if len(rows) != 1 else ''}")
        if selected:
            for index in range(self.list.count()):
                item = self.list.item(index)
                if int(item.data(Qt.ItemDataRole.UserRole)) == selected:
                    self.list.setCurrentRow(index)
                    break
        self._sync_buttons()

    def _selected_id(self) -> int:
        item = self.list.currentItem()
        if item is None:
            return 0
        try:
            return int(item.data(Qt.ItemDataRole.UserRole) or 0)
        except (TypeError, ValueError):
            return 0

    def _selected(self) -> dict | None:
        conversation_id = self._selected_id()
        if not conversation_id:
            return None
        return self.window.store.get_conversation(conversation_id)

    def _sync_buttons(self) -> None:
        conversation = self._selected()
        enabled = conversation is not None
        for button in (
            self.open_button,
            self.rename_button,
            self.folder_button,
            self.project_button,
            self.summary_button,
            self.export_button,
            self.delete_button,
        ):
            button.setEnabled(enabled)
        self.favourite_button.setEnabled(enabled)
        self.archive_button.setEnabled(enabled)
        if conversation is not None:
            self.favourite_button.setText(
                "Unfavourite" if conversation.get("favourite") else "Favourite"
            )
            self.archive_button.setText(
                "Unarchive" if conversation.get("archived") else "Archive"
            )

    # --------------------------------------------------------------- actions

    def _open(self) -> None:
        conversation_id = self._selected_id()
        if not conversation_id:
            return
        self.accept()
        self.window.show_page("chat")
        self.window.pages["chat"].load_conversation(conversation_id)

    def _new(self) -> None:
        if self.projects_only:
            dialog = ProjectDialog({}, self, require_name=True)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            project, context = dialog.values()
            conversation_id = self.window.store.create_conversation(
                title=project, project=project, project_context=context,
            )
            self.accept()
            self.window.open_conversation(conversation_id)
            return
        self.accept()
        self.window.new_conversation()

    def _temporary(self) -> None:
        self.accept()
        self.window.show_page("chat")
        self.window.pages["chat"].new_temporary()

    def _rename(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        title, ok = QInputDialog.getText(
            self,
            "Rename conversation",
            "Title",
            text=str(conversation.get("title") or ""),
        )
        if ok and title.strip():
            self.window.store.update_conversation(
                int(conversation["id"]), title=title.strip()
            )
            self._refresh()

    def _favourite(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        self.window.store.update_conversation(
            int(conversation["id"]),
            favourite=0 if conversation.get("favourite") else 1,
        )
        self._refresh()

    def _archive(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        archived = 0 if conversation.get("archived") else 1
        self.window.store.update_conversation(
            int(conversation["id"]), archived=archived
        )
        self._refresh()

    def _set_folder(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        folder, ok = QInputDialog.getText(
            self,
            "Conversation folder",
            "Folder (leave empty for none)",
            text=str(conversation.get("folder") or ""),
        )
        if ok:
            self.window.store.update_conversation(
                int(conversation["id"]), folder=folder.strip()
            )
            self._refresh()

    def _project(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        dialog = ProjectDialog(conversation, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            project, context = dialog.values()
            self.window.store.update_conversation(
                int(conversation["id"]),
                project=project,
                project_context=context,
            )
            self._refresh()

    def _summarise(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        self.accept()
        self.window.show_page("chat")
        self.window.pages["chat"].summarise_conversation(int(conversation["id"]))

    def _export(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        suggested = documents() / f"{_filename(str(conversation.get('title') or 'conversation'))}.md"
        path, _filter = QFileDialog.getSaveFileName(
            self,
            "Export conversation",
            str(suggested),
            "Markdown (*.md);;Text (*.txt)",
        )
        if not path:
            return
        try:
            Path(path).write_text(
                self.window.store.conversation_markdown(int(conversation["id"])),
                encoding="utf-8",
            )
        except OSError as exc:
            self.window.notify("Could not export", str(exc))
            return
        self.window.notify("Conversation exported", path)

    def _delete(self) -> None:
        conversation = self._selected()
        if conversation is None:
            return
        dialog = ConfirmDialog(
            "Delete this conversation?",
            f"“{conversation.get('title')}” and its messages and artifacts will be "
            "removed from this laptop. Other conversations are not affected.",
            self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        chat = self.window.pages["chat"]
        if chat.busy:
            self.window.notify("One moment", "Finish or stop the current reply before deleting a conversation.")
            return
        deleted_id = int(conversation["id"])
        if self.window.store.delete_conversation(deleted_id):
            chat.conversation_deleted(deleted_id)
        self._refresh()


class MessageEditDialog(QDialog):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit message")
        self.setModal(True)
        self.resize(640, 420)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        heading = QLabel("Edit message")
        heading.setFont(display_font(20))
        layout.addWidget(heading)
        hint = QLabel(
            "Saving replaces this message and removes the messages after it. "
            "Use Branch first if you want to keep the original."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.editor = QTextEdit()
        self.editor.setAcceptRichText(False)
        self.editor.setPlainText(text)
        layout.addWidget(self.editor, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        save = PillButton("Save and resend", "send", "primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def value(self) -> str:
        return self.editor.toPlainText().strip()


class ProjectDialog(QDialog):
    def __init__(
        self, conversation: dict, parent: QWidget | None = None, *, require_name: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("New project" if require_name else "Project context")
        self.setModal(True)
        self.resize(600, 460)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        heading = QLabel("Project context")
        heading.setFont(display_font(20))
        layout.addWidget(heading)
        hint = QLabel(
            "Project context is added to this conversation's prompt. Keep it "
            "short: goals, conventions, decisions and anything Snugger should "
            "not have to ask again. It is sent with the conversation when a "
            "model provider is used."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(QLabel("Project name"))
        self.name = QLineEdit(str(conversation.get("project") or ""))
        self.name.setPlaceholderText("e.g. Snugger 1.1")
        layout.addWidget(self.name)
        layout.addWidget(QLabel("Project instructions and context"))
        self.context = QTextEdit()
        self.context.setAcceptRichText(False)
        self.context.setPlainText(str(conversation.get("project_context") or ""))
        self.context.setPlaceholderText(
            "e.g. Python 3.11, PySide6, tests run with unittest. Never publish "
            "without approval."
        )
        layout.addWidget(self.context, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        save = PillButton("Create project" if require_name else "Save", "check", "primary")
        if require_name:
            save.setEnabled(bool(self.name.text().strip()))
            self.name.textChanged.connect(lambda text: save.setEnabled(bool(text.strip())))
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def values(self) -> tuple[str, str]:
        return self.name.text().strip(), self.context.toPlainText().strip()


class SummaryDialog(QDialog):
    def __init__(self, title: str, summary: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Conversation summary")
        self.setModal(True)
        self.resize(640, 480)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        heading = QLabel(title or "Conversation summary")
        heading.setFont(display_font(20))
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText(summary)
        layout.addWidget(self.text, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = PillButton("Close", variant="ghost")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
