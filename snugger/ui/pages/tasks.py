"""Tasks and reminders, kept deliberately plain."""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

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
    RoundCheck,
)


class TaskDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, task: dict | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit task" if task else "New task")
        self.setModal(True)
        self.setFixedWidth(500)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.values: dict | None = None
        self._task = task

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Edit task" if task else "New task")
        heading.setFont(display_font(21))
        layout.addWidget(heading)

        layout.addWidget(self._label("What needs doing?"))
        self.title = QLineEdit()
        self.title.setPlaceholderText("Call the dentist")
        self.title.setText((task or {}).get("title", ""))
        layout.addWidget(self.title)

        row = QHBoxLayout()
        row.setSpacing(10)
        due_box = QVBoxLayout()
        due_box.setSpacing(4)
        due_box.addWidget(self._label("When"))
        self.due = QLineEdit()
        self.due.setPlaceholderText("tomorrow at 5pm (optional)")
        if task and task.get("due_at"):
            self.due.setText(str(task["due_at"])[:16].replace("T", " "))
        due_box.addWidget(self.due)
        row.addLayout(due_box, 1)

        priority_box = QVBoxLayout()
        priority_box.setSpacing(4)
        priority_box.addWidget(self._label("Priority"))
        self.priority = QComboBox()
        self.priority.addItems(["Low", "Normal", "High"])
        self.priority.setCurrentIndex(int((task or {}).get("priority", 1)))
        priority_box.addWidget(self.priority)
        row.addLayout(priority_box)
        layout.addLayout(row)

        layout.addWidget(self._label("Notes"))
        self.notes = QTextEdit()
        self.notes.setPlaceholderText("Anything useful to remember.")
        self.notes.setFixedHeight(82)
        self.notes.setPlainText((task or {}).get("notes", ""))
        layout.addWidget(self.notes)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.hide()
        layout.addWidget(self.error)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        save = PillButton("Save task", variant="primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addSpacing(2)
        layout.addLayout(buttons)
        self.title.setFocus()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _save(self) -> None:
        title = self.title.text().strip()
        if not title:
            self.error.setText("A task needs a title.")
            self.error.show()
            return
        due_text = self.due.text().strip()
        due = parse_when(due_text) if due_text else None
        if due_text and not due:
            self.error.setText("I could not read that date. Try “tomorrow at 5pm”.")
            self.error.show()
            return
        self.values = {
            "title": title,
            "notes": self.notes.toPlainText().strip(),
            "due_at": iso(due),
            "priority": self.priority.currentIndex(),
        }
        self.accept()


class TaskRow(QFrame):
    toggled = pyqtSignal(int, bool)
    delete_requested = pyqtSignal(int)
    edit_requested = pyqtSignal(int)

    def __init__(self, task: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FlatCard")
        self.task = task
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 8, 9)
        layout.setSpacing(10)

        check = RoundCheck(bool(task.get("done")))
        check.toggled.connect(lambda checked: self.toggled.emit(int(task["id"]), checked))
        layout.addWidget(check, 0, Qt.AlignmentFlag.AlignTop)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        title = QLabel(task["title"])
        title.setWordWrap(True)
        if task.get("done"):
            title.setStyleSheet(
                f"color: {PALETTE['muted']}; text-decoration: line-through;"
            )
        else:
            title.setStyleSheet("font-weight: 500;")
        text.addWidget(title)

        meta_bits: list[str] = []
        due = task.get("due_at")
        if due:
            when = human_when(due)
            meta_bits.append(when)
        if task.get("notes"):
            note = str(task["notes"]).strip().replace("\n", " ")
            if len(note) > 70:
                note = note[:70] + "…"
            meta_bits.append(note)
        if meta_bits:
            meta = QLabel(" · ".join(meta_bits))
            meta.setObjectName("Tiny")
            if due and not task.get("done") and due < datetime.now().isoformat():
                meta.setStyleSheet(f"color: {PALETTE['danger']}; font-size: 10px;")
            text.addWidget(meta)
        layout.addLayout(text, 1)

        priority = int(task.get("priority", 1))
        if priority >= 2:
            dot = QLabel()
            dot.setPixmap(icons.pixmap("dot", PALETTE["danger"], 8))
            dot.setToolTip("High priority")
            layout.addWidget(dot)

        edit = IconButton("edit", "Edit task", 30)
        edit.clicked.connect(lambda: self.edit_requested.emit(int(task["id"])))
        layout.addWidget(edit)
        delete = IconButton("trash", "Delete task", 30, PALETTE["muted"])
        delete.clicked.connect(lambda: self.delete_requested.emit(int(task["id"])))
        layout.addWidget(delete)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_requested.emit(int(self.task["id"]))
        super().mouseDoubleClickEvent(event)


class TasksPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self.view = "all"
        self._filters: dict[str, PillButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Tasks",
            "Tasks",
            "Small things, kept in one place.",
        )
        new_task = PillButton("New task", "plus", "primary")
        new_task.clicked.connect(self.open_new_task)
        self.header.add_action(new_task)
        layout.addWidget(self.header)

        filters = QHBoxLayout()
        filters.setSpacing(7)
        for key, text in (
            ("today", "Today"),
            ("upcoming", "Upcoming"),
            ("all", "All"),
            ("done", "Done"),
        ):
            button = PillButton(text, variant="chip")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, k=key: self.set_view(k))
            self._filters[key] = button
            filters.addWidget(button)
        filters.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        filters.addWidget(self.count_label)
        layout.addLayout(filters)
        self._filters[self.view].setChecked(True)

        self.list_card = Card(padding=8)
        self.list_layout = QVBoxLayout()
        self.list_layout.setContentsMargins(4, 4, 4, 4)
        self.list_layout.setSpacing(6)
        self.list_card.body.addLayout(self.list_layout)
        layout.addWidget(self.list_card)
        layout.addStretch(1)
        self.refresh()

    def set_view(self, view: str) -> None:
        self.view = view
        for key, button in self._filters.items():
            button.blockSignals(True)
            button.setChecked(key == view)
            button.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        clear_layout(self.list_layout)
        tasks = self.window.store.list_tasks(self.view)
        self.count_label.setText(f"{len(tasks)} item{'s' if len(tasks) != 1 else ''}")
        if not tasks:
            empty = EmptyState(
                "tasks",
                "Nothing here.",
                "A clear list is a good thing. Add a task when something comes up.",
                "New task",
                self.open_new_task,
            )
            self.list_layout.addWidget(empty)
            return
        for task in tasks:
            row = TaskRow(task)
            row.toggled.connect(self._toggle)
            row.delete_requested.connect(self._delete)
            row.edit_requested.connect(self._edit)
            self.list_layout.addWidget(row)

    def open_new_task(self) -> None:
        dialog = TaskDialog(self.window, None)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.values:
            values = dialog.values
            self.window.store.add_task(
                values["title"],
                notes=values["notes"],
                due_at=values["due_at"],
                priority=values["priority"],
            )
            self.window.store.log_activity("task", f"added: {values['title']}", "safe")
            self.refresh()
            self.window.refresh("home")

    def _toggle(self, task_id: int, checked: bool) -> None:
        self.window.store.complete_task(task_id, checked)
        self.window.store.log_activity(
            "task", f"{'completed' if checked else 'reopened'} task #{task_id}", "safe"
        )
        self.refresh()
        self.window.refresh("home")

    def open_task(self, task_id: int) -> None:
        self._edit(int(task_id))

    def _edit(self, task_id: int) -> None:
        task = self.window.store.get_task(task_id)
        if not task:
            return
        dialog = TaskDialog(self.window, task)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.values:
            values = dialog.values
            self.window.store.update_task(
                task_id,
                title=values["title"],
                notes=values["notes"],
                due_at=values["due_at"],
                priority=values["priority"],
                reminded=0,
            )
            self.refresh()
            self.window.refresh("home")

    def _delete(self, task_id: int) -> None:
        task = self.window.store.get_task(task_id)
        if not task:
            return
        dialog = ConfirmDialog(
            "Delete this task?",
            f"“{task['title']}” will be removed. This cannot be undone.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.store.delete_task(task_id)
            self.window.store.log_activity("task", f"deleted: {task['title']}", "safe")
            self.refresh()
            self.window.refresh("home")
