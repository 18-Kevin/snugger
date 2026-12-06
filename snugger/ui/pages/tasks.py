"""Tasks and reminders, kept deliberately plain."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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

from ...store import RECURRENCE_LABELS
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


class SnoozeDialog(QDialog):
    def __init__(self, task: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Snooze reminder")
        self.setModal(True)
        self.setFixedWidth(430)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.until: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("Snooze reminder")
        heading.setFont(display_font(21))
        layout.addWidget(heading)
        detail = QLabel(f"“{task.get('title', 'Task')}” stays open and visible.")
        detail.setObjectName("Muted")
        detail.setWordWrap(True)
        layout.addWidget(detail)

        presets = QHBoxLayout()
        presets.setSpacing(7)
        for label, value in (
            ("30 minutes", "in 30 minutes"),
            ("1 hour", "in 1 hour"),
            ("Tomorrow", "tomorrow 9am"),
        ):
            button = PillButton(label, variant="chip")
            button.clicked.connect(lambda _checked=False, text=value: self._choose(text))
            presets.addWidget(button)
        layout.addLayout(presets)

        layout.addWidget(self._label("Or another time"))
        self.when = QLineEdit()
        self.when.setPlaceholderText("in 2 hours, tomorrow at 8am, friday 9am")
        self.when.returnPressed.connect(self._save)
        layout.addWidget(self.when)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.hide()
        layout.addWidget(self.error)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        save = PillButton("Snooze", "bell", "primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        row.addWidget(cancel)
        row.addWidget(save)
        layout.addLayout(row)
        self.when.setFocus()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _choose(self, text: str) -> None:
        self.when.setText(text)
        self._save()

    def _save(self) -> None:
        parsed = parse_when(self.when.text().strip())
        if parsed is None:
            self.error.setText("I could not read that time. Try “in 2 hours”.")
            self.error.show()
            return
        self.until = iso(parsed)
        self.accept()


class TaskDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        task: dict | None = None,
        parent_task: dict | None = None,
    ) -> None:
        super().__init__(parent)
        editing = task is not None
        self._task = task
        self._parent_task = parent_task
        title_text = "Edit task" if editing else "New subtask" if parent_task else "New task"
        self.setWindowTitle(title_text)
        self.setModal(True)
        self.setFixedWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.values: dict | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel(title_text)
        heading.setFont(display_font(21))
        layout.addWidget(heading)
        if parent_task:
            parent_label = QLabel(f"Under “{parent_task.get('title', '')}”")
            parent_label.setObjectName("Muted")
            parent_label.setWordWrap(True)
            layout.addWidget(parent_label)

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
        row.addLayout(due_box, 2)

        priority_box = QVBoxLayout()
        priority_box.setSpacing(4)
        priority_box.addWidget(self._label("Priority"))
        self.priority = QComboBox()
        self.priority.addItems(["Low", "Normal", "High"])
        self.priority.setCurrentIndex(int((task or {}).get("priority", 1)))
        priority_box.addWidget(self.priority)
        row.addLayout(priority_box, 1)

        repeat_box = QVBoxLayout()
        repeat_box.setSpacing(4)
        repeat_box.addWidget(self._label("Repeats"))
        self.recurrence = QComboBox()
        for value, label in RECURRENCE_LABELS.items():
            self.recurrence.addItem(label, value)
        current_repeat = str((task or {}).get("recurrence") or "")
        index = self.recurrence.findData(current_repeat)
        self.recurrence.setCurrentIndex(max(0, index))
        repeat_box.addWidget(self.recurrence)
        row.addLayout(repeat_box, 2)
        layout.addLayout(row)

        layout.addWidget(self._label("Tags"))
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("home, errand, phone (comma separated)")
        self.tags.setText(str((task or {}).get("tags") or ""))
        layout.addWidget(self.tags)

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
        recurrence = str(self.recurrence.currentData() or "")
        if recurrence and not due:
            self.error.setText("A repeating task needs a due date.")
            self.error.show()
            return
        self.values = {
            "title": title,
            "notes": self.notes.toPlainText().strip(),
            "due_at": iso(due),
            "priority": self.priority.currentIndex(),
            "recurrence": recurrence,
            "tags": self.tags.text().strip(),
            "parent_id": int((self._parent_task or {}).get("id", 0) or 0)
            if self._parent_task
            else int((self._task or {}).get("parent_id", 0) or 0),
        }
        self.accept()


class SubtaskRow(QFrame):
    """A compact row used under its parent task."""

    toggled = Signal(int, bool)
    edit_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, task: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task = task
        self.setObjectName("SubtaskRow")
        self.setStyleSheet(
            f"QFrame#SubtaskRow {{ border: none; border-left: 2px solid "
            f"{PALETTE['line_strong']}; background: transparent; border-radius: 0; }}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 3, 4, 3)
        layout.setSpacing(8)
        check = RoundCheck(bool(task.get("done")))
        check.setAccessibleName(f"Complete {task.get('title', 'subtask')}")
        check.toggled.connect(
            lambda checked: self.toggled.emit(int(task["id"]), checked)
        )
        layout.addWidget(check)
        title = QLabel(task.get("title", "Subtask"))
        title.setWordWrap(True)
        if task.get("done"):
            title.setStyleSheet(
                f"color: {PALETTE['muted']}; text-decoration: line-through;"
            )
        layout.addWidget(title, 1)
        if task.get("due_at"):
            due = QLabel(human_when(task["due_at"]))
            due.setObjectName("Tiny")
            layout.addWidget(due)
        edit = IconButton("edit", "Edit subtask", 26)
        edit.clicked.connect(lambda: self.edit_requested.emit(int(task["id"])))
        layout.addWidget(edit)
        delete = IconButton("trash", "Delete subtask", 26, PALETTE["muted"])
        delete.clicked.connect(lambda: self.delete_requested.emit(int(task["id"])))
        layout.addWidget(delete)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_requested.emit(int(self.task["id"]))
        super().mouseDoubleClickEvent(event)


class TaskRow(QFrame):
    toggled = Signal(int, bool)
    delete_requested = Signal(int)
    edit_requested = Signal(int)
    subtask_requested = Signal(int)
    snooze_requested = Signal(int)

    def __init__(self, task: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FlatCard")
        self.task = task
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 8, 9)
        layout.setSpacing(10)

        check = RoundCheck(bool(task.get("done")))
        check.setAccessibleName(f"Complete {task.get('title', 'task')}")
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
        if task.get("recurrence"):
            meta_bits.append(RECURRENCE_LABELS.get(str(task["recurrence"]), "Repeats"))
        if task.get("tags"):
            meta_bits.append(str(task["tags"]))
        if task.get("snoozed_until"):
            meta_bits.append("snoozed until " + human_when(task["snoozed_until"]))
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

        add = IconButton("plus", "Add a subtask", 30)
        add.clicked.connect(lambda: self.subtask_requested.emit(int(task["id"])))
        layout.addWidget(add)
        if not task.get("done"):
            snooze = IconButton("bell", "Snooze this reminder", 30)
            snooze.clicked.connect(lambda: self.snooze_requested.emit(int(task["id"])))
            layout.addWidget(snooze)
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
        self._tag = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Tasks",
            "Tasks",
            "Small things, kept in one place. Repeating tasks make their next "
            "occurrence when you tick them off.",
        )
        new_task = PillButton("New task", "plus", "primary")
        new_task.clicked.connect(self.open_new_task)
        self.header.add_action(new_task)
        layout.addWidget(self.header)

        self.recovery = QLabel("")
        self.recovery.setWordWrap(True)
        self.recovery.setStyleSheet(
            f"background: {PALETTE['accent_soft']}; color: {PALETTE['accent_dark']}; "
            f"border: 1px solid {PALETTE['bubble_border']}; border-radius: 10px; padding: 9px 12px; "
            "font-size: 12px;"
        )
        self.recovery.hide()
        layout.addWidget(self.recovery)

        filters = QHBoxLayout()
        filters.setSpacing(7)
        for key, text in (
            ("today", "Today"),
            ("upcoming", "Upcoming"),
            ("all", "All"),
            ("overdue", "Overdue"),
            ("done", "Done"),
        ):
            button = PillButton(text, variant="chip")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, k=key: self.set_view(k))
            self._filters[key] = button
            filters.addWidget(button)
        filters.addStretch(1)
        self.tag_filter = QComboBox()
        self.tag_filter.setMinimumWidth(130)
        self.tag_filter.addItem("All tags", "")
        self.tag_filter.currentIndexChanged.connect(self._change_tag)
        filters.addWidget(self.tag_filter)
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

    def _change_tag(self) -> None:
        self._tag = str(self.tag_filter.currentData() or "")
        self.refresh()

    def _refresh_tags(self) -> None:
        tags = self.window.store.task_tags()
        current = self._tag
        self.tag_filter.blockSignals(True)
        self.tag_filter.clear()
        self.tag_filter.addItem("All tags", "")
        for tag in tags:
            self.tag_filter.addItem(tag, tag)
        index = self.tag_filter.findData(current)
        self.tag_filter.setCurrentIndex(max(0, index))
        self.tag_filter.blockSignals(False)
        if index < 0:
            self._tag = ""

    def refresh(self) -> None:
        clear_layout(self.list_layout)
        self._refresh_tags()
        tasks = self.window.store.list_tasks(self.view, tag=self._tag)
        self.count_label.setText(f"{len(tasks)} item{'s' if len(tasks) != 1 else ''}")
        missed = self.window.store.missed_reminders()
        if missed and self.view == "all":
            names = ", ".join(str(item["title"]) for item in missed[:3])
            extra = f" and {len(missed) - 3} more" if len(missed) > 3 else ""
            self.recovery.setText(
                f"{len(missed)} reminder(s) passed without a notification: "
                f"{names}{extra}. They are still open below."
            )
            self.recovery.show()
        else:
            self.recovery.hide()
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
            row.subtask_requested.connect(self._new_subtask)
            row.snooze_requested.connect(self._snooze)
            self.list_layout.addWidget(row)
            for child in self.window.store.subtasks(int(task["id"])):
                child_row = SubtaskRow(child)
                child_row.toggled.connect(self._toggle)
                child_row.edit_requested.connect(self._edit)
                child_row.delete_requested.connect(self._delete)
                self.list_layout.addWidget(child_row)

    def open_new_task(self, parent_id: int = 0) -> None:
        parent_task = self.window.store.get_task(int(parent_id)) if parent_id else None
        dialog = TaskDialog(self.window, None, parent_task)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.values:
            values = dialog.values
            self.window.store.add_task(
                values["title"],
                notes=values["notes"],
                due_at=values["due_at"],
                priority=values["priority"],
                recurrence=values["recurrence"],
                tags=values["tags"],
                parent_id=values["parent_id"],
            )
            self.window.store.log_activity("task", f"added: {values['title']}", "safe")
            self.refresh()
            self.window.refresh("home")

    def _new_subtask(self, parent_id: int) -> None:
        self.open_new_task(int(parent_id))

    def _snooze(self, task_id: int) -> None:
        task = self.window.store.get_task(task_id)
        if not task:
            return
        dialog = SnoozeDialog(task, self.window)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.until:
            self.window.store.snooze_task(task_id, dialog.until)
            self.window.store.log_activity(
                "task", f"snoozed reminder: {task['title']}", "safe"
            )
            self.refresh()
            self.window.refresh("home")

    def _toggle(self, task_id: int, checked: bool) -> None:
        ok, next_task = self.window.store.complete_task_and_schedule(task_id, checked)
        if ok:
            self.window.store.log_activity(
                "task",
                f"{'completed' if checked else 'reopened'} task #{task_id}",
                "safe",
            )
            if next_task:
                self.window.store.log_activity(
                    "task",
                    f"next occurrence #{next_task['id']} created",
                    "safe",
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
                recurrence=values["recurrence"],
                tags=values["tags"],
                reminded=0,
                snoozed_until=None,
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
